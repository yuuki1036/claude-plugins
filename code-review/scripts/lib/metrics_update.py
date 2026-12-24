"""計測の更新（`/code-review:metrics-update`）の決定的な部分。GitHub issue #480。

なぜ script か: 計測ストアを集計して関連 issue に返す作業を手で 6 回回したところ、集計を毎回その場で
python で書き直し、フィルタ（世代・再レビューの除外・transcript の取り違えが直った版）が揃わず、
前回どこまで見たかも残らなかった。比較表・前回からの差分・`## 15` の更新条件・語彙落ちの特定は
件数と比率で決まるので、ここに閉じる。どの issue にコメントするか・起票するか・ベースラインを
書き換えるかは SKILL.md の手順に残す。

入口は `metrics-update.sh`（手元のログを `review_event_logs` で解決して渡す）。`review-retro.sh` の出力は変えない
（publish 直後に毎回出す 40 行・⚠️ のときだけ行動する、の出力契約を崩さない）。

判定は retro と揃える: 世代（`gen_of`）・再レビュー（`is_rereview`）・delta（`scope_mode_of`）と版マーカー・数値の
読み方は、retro と同じ `lib/payload_judge.py` から import する（GitHub issue #536）。

出力にマシンの生の名前とリポジトリのパスを出さない（retro と同じく `lib/machine_label.py` で伏せる）。
語彙落ちの差分（生の値を含みうる）は手元表示用で、公開先に貼らない。

終了コード: 0 = 正常（0 件・ストアが無いときも `--json` は必ず JSON を返す）/
2 = 判定不能（引数の誤り・明示したパスが読めない・状態ファイルが壊れている・書き込みの失敗・未捕捉の例外）。
"""

import argparse
import ast
import copy
from collections import Counter
import json
import os
import re
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone

sys.dont_write_bytecode = True    # mutation-ok: 配布物の `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない

# 上の行より後に import する（前に置くと、この import で `lib/__pycache__` が作られる）
from event_dedup import EventDeduper, SANITIZED, REWRITTEN_TOP_KEYS  # noqa: E402
from machine_label import STORE_DIR, Aliaser, hmac8, tilde  # noqa: E402
from payload_judge import TOK_SCALE_MIN_SCHEMA, gen_of, is_rereview, num, schema_of, scope_mode_of  # noqa: E402
from report_counts import REPORT_KEYS, lift_nested_report_counts  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(os.path.dirname(HERE))
DEFAULT_BASELINE_DOC = os.path.join(PLUGIN_ROOT, "references", "orchestration-measurement.md")
DEFAULT_PLUGIN_JSON = os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json")
DEFAULT_STATE = os.path.join(os.path.expanduser("~"), ".claude", "code-review", "metrics-update-state.json")

STATE_SCHEMA = 1
#: dispatch と tokens を読んでよい最小の版。transcript の取り違え（#246）が直った版（`## 15` の注記）
RELIABLE_SINCE = "2.130.6"
#: `## 15` の更新条件の既定（xhigh 以上の review の件数）
DEFAULT_XHIGH_NEED = 5
BASELINE_SECTION = "## 15."
BASELINE_RE = re.compile(r"<!--\s*METRICS-BASELINE:(.*?)-->", re.S)
VERSION_RE = re.compile(r"[0-9]+(?:\.[0-9]+)*")
#: 世代の分かる直近のこの回数に印の世代が 1 回も無ければ「世代が変わった」とする
ABSENT_WINDOW = 4
#: 差分に出す commit の上限（超えた分は件数だけ出す）
LOG_LIMIT = 30
#: 語彙落ちの回を列挙する上限
DROPS_LIMIT = 20
#: 層どうしを比べるとき、両方の層にこの件数（指標ごとの母数）が要る。下回る層の中央値は 1〜2 回の外れ値で動く
MIN_LAYER_N = 5
#: 前回比で並べる指標（比較表の行のキー）と、その中央値の母数のキー
COMPARE_METRICS = (("reported", "reported_n"), ("sub_output_k", "sub_output_n"), ("sub_cache_read_k", "sub_cache_read_n"),
                   ("main_output_k", "main_output_n"), ("fleet_min", "fleet_n"))
#: 食い違いを探す指標。effort を上げれば増えると読める 2 つ（#644 の例）
INVERSION_METRICS = ("reported", "sub_output_k")
EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")


def median(xs):
    if not xs:
        return None
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def version_tuple(v):
    t = tuple(int(x) for x in v.split("."))
    return t + (0,) * (3 - len(t))


def version_of(p):
    """payload の `plugin_version`。数字とドットの形でなければ None（推測で層に入れない）."""
    v = p.get("plugin_version")
    return v if isinstance(v, str) and VERSION_RE.fullmatch(v) else None


def reliable(p):
    v = version_of(p)
    return v is not None and version_tuple(v) >= version_tuple(RELIABLE_SINCE)


# ---- 入力 -------------------------------------------------------------------

def read_events(path):
    """1 ファイルの `review:completed` 行を返す。JSON として読めない行と payload が dict でない行は飛ばし、
    文字列でない `ts` / `plugin` はここで空と None に倒す（dict のキーに使うので、配列のままだと集計全体が落ちる。
    `ts` が空の行は dedup が payload 全体をキーにする）。`effort` / `size_tier` は `comparison` が `?` に倒す."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            # JSON を読む前に行を減らす近道（空行もここで落ちる）
            if '"review:completed"' not in line:
                continue  # mutation-ok: 読み進めても、空行は json.loads が、他の event は下の判定が落とす（違うのは event 名を \u でエスケープした行だけ）
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict) and ev.get("event") == "review:completed" \
                    and isinstance(ev.get("payload"), dict):
                ev["ts"] = text_of(ev.get("ts"), "")
                ev["plugin"] = text_of(ev.get("plugin"), None)
                out.append(ev)
    return out


def store_files(store):
    d = os.path.join(store, "events")
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, n) for n in os.listdir(d) if n.endswith(".jsonl"))


def resolve_store(arg, no_store):
    """(ストアの dir か None, 明示されたか)。既定の場所に無ければ飛ばし、明示して無ければ呼び出し側が止める."""
    if no_store:
        return None, False
    if arg:
        return arg, True
    d = os.environ.get("REVIEW_METRICS_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "review-metrics")
    return (d if os.path.isdir(os.path.join(d, "events")) else None), False


def text_of(v, default):
    """文字列の値だけを採る。型の崩れた行（`ts` が数値・`effort` が配列など）1 行で集計全体を止めない."""
    return v if isinstance(v, str) and v else default


def load_population(store_paths, local_paths):
    """ストア → 手元の順に dedup する。語彙落ちの照合用に、昇格前の payload の索引も返す."""
    dedup = EventDeduper()
    store_index, local_index, rows_by_src = {}, {}, {}
    seen_real = set()
    for kind, paths in (("store", store_paths), ("local", local_paths)):
        for path in paths:
            real = os.path.realpath(path)
            if real in seen_real:
                continue
            seen_real.add(real)
            evs = read_events(path)
            rows_by_src[path] = (kind, len(evs))
            for ev in evs:
                key = (ev.get("ts"), ev.get("plugin"))
                (store_index if kind == "store" else local_index)[key] = copy.deepcopy(ev["payload"])
                dedup.add(ev, path)
    rows = []
    for ev, src in dedup.events():
        p = ev["payload"]
        lift_nested_report_counts(p)
        rows.append({"ts": text_of(ev.get("ts"), ""), "plugin": text_of(ev.get("plugin"), ""), "p": p, "src": src})
    return rows, dedup, store_index, local_index, rows_by_src


# ---- 状態（前回の実行時点） --------------------------------------------------------

class StateError(Exception):
    pass


def load_state(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError) as exc:
        raise StateError("状態ファイルを読めない: %s（%s）" % (state_display(path), exc.__class__.__name__))
    if not isinstance(st, dict) or st.get("schema_version") != STATE_SCHEMA:
        raise StateError("状態ファイルの形が違う（schema_version %d を期待）: %s" % (STATE_SCHEMA, state_display(path)))
    seen = st.get("last_ts_by_machine")
    if not (isinstance(seen, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in seen.items())):
        raise StateError("状態ファイルの last_ts_by_machine が「マシン → ts の文字列」の辞書でない: %s" % state_display(path))
    if not (st.get("main_commit") is None or isinstance(st.get("main_commit"), str)):
        raise StateError("状態ファイルの main_commit が文字列でない: %s" % state_display(path))
    return st


def state_display(path):
    """状態ファイルの表示名。既定の場所だけ `~` 始まりで出し、`--state` で渡した場所はパスを出さない."""
    if os.path.abspath(path) == os.path.abspath(DEFAULT_STATE):
        return tilde(os.path.abspath(path))
    return "--state のファイル"


def save_state(path, st):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".metrics-update-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2, sort_keys=True)  # mutation-ok(2): 書式だけの違いで、load_state が読み戻す値は同じ
            f.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ---- git -----------------------------------------------------------------------

def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def git_info(repo):
    """main の commit。origin/main を先に見る（手元の main は取り込みを忘れると古い）."""
    if not repo or git(repo, "rev-parse", "--git-dir") is None:
        return {"present": False, "main_commit": None, "ref": None}
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        sha = git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if sha:
            return {"present": True, "main_commit": sha, "ref": ref.split("/", 2)[2]}
    return {"present": True, "main_commit": None, "ref": None}


def git_log_since(repo, prev, cur):
    """前回の main から今の main までに `code-review/` を触った commit."""
    if not (prev and cur):
        return {"reason": "no-previous" if not prev else "no-main", "commits": [], "total": 0}
    if prev == cur:
        return {"reason": None, "commits": [], "total": 0}  # mutation-ok: 外しても下の git log の範囲 prev..prev が空で、同じ値を返す
    if git(repo, "cat-file", "-e", prev + "^{commit}") is None:
        return {"reason": "prev-unreachable", "commits": [], "total": 0}
    out = git(repo, "log", "--format=%h %cs %s", "%s..%s" % (prev, cur), "--", "code-review/")
    if out is None:
        return {"reason": "log-failed", "commits": [], "total": 0}
    lines = [ln for ln in out.splitlines() if ln]
    return {"reason": None, "commits": lines[:LOG_LIMIT], "total": len(lines)}


# ---- 前回からの差分 ---------------------------------------------------------------

def machine_of(row, aliaser):
    return aliaser.machine(row["p"].get("machine_id")) or "未記録"


def last_ts_by_machine(rows, aliaser):
    out = {}
    for r in rows:
        m = machine_of(r, aliaser)
        if r["ts"] > out.get(m, ""):
            out[m] = r["ts"]
    return out


def is_new(row, state, aliaser):
    """前回の記録より後の回か。マシンごとの最新の ts で切る — 別のマシンの回は後から同期されるので、
    全体の最新の ts で切ると、前回より前の時刻で publish されて後から届いた回を落とす."""
    return row["ts"] > state["last_ts_by_machine"].get(machine_of(row, aliaser), "")


def diff_since(rows, state, aliaser):
    if state is None:
        return {"first_run": True, "n": len(rows), "by_machine": {}, "by_plugin": {}, "by_version": {}}
    new = [r for r in rows if is_new(r, state, aliaser)]
    return {
        "first_run": False,
        "n": len(new),
        "by_machine": dict(sorted(Counter(machine_of(r, aliaser) for r in new).items())),
        "by_plugin": dict(sorted(Counter(r["plugin"] for r in new).items())),
        "by_version": dict(sorted(Counter(version_of(r["p"]) or "未記録" for r in new).items())),
    }


# ---- 比較表 ----------------------------------------------------------------------

def version_group(p, split):
    if split is None:
        return None
    v = version_of(p)
    if v is None:
        return "版未記録"
    return ("%s 以上" if version_tuple(v) >= version_tuple(split) else "%s より前") % split


def tokens_ok(p):
    t = p.get("tokens")
    return (isinstance(t, dict) and schema_of(t, "schema") >= TOK_SCALE_MIN_SCHEMA
            and t.get("window") == "since-t0" and reliable(p))


def dispatch_missing(p):
    gaps = p.get("measurement_gaps")
    return not isinstance(p.get("dispatch"), dict) or (isinstance(gaps, list) and "dispatch" in gaps)


def group_layers(rows, split=None, generation=None):
    """(層 → payload の list, 除いた再レビューの件数)。層は世代 × effort × size_tier × delta/full（× 版の前後）."""
    groups = {}
    rereview = 0
    for r in rows:
        p = r["p"]
        if generation is not None and gen_of(p) != generation:
            continue
        if is_rereview(p):
            rereview += 1
            continue
        key = (gen_of(p), text_of(p.get("effort"), "?"), text_of(p.get("size_tier"), "?"), scope_mode_of(p),
               version_group(p, split))
        groups.setdefault(key, []).append(p)
    return groups, rereview


def layer_order(key):
    return tuple("" if x is None else str(x) for x in key)


def layer_fields(key):
    return {"generation": key[0], "effort": key[1], "size_tier": key[2], "scope": key[3], "version_group": key[4]}


def layer_stats(ps):
    """1 つの層の中央値。比較表の 1 行から層のキーを除いたもの."""
    def vals(field):
        return [v for v in (num(q.get(field)) for q in ps) if v is not None and v >= 0]

    def med(field):
        return median(vals(field))

    reported = [sum(q[k] for k in REPORT_KEYS) for q in ps
                if all(num(q.get(k)) is not None for k in REPORT_KEYS)]
    tok = [q["tokens"] for q in ps if tokens_ok(q)]
    rel = [q for q in ps if reliable(q)]
    miss = [q for q in rel if dispatch_missing(q)]
    inter = [num(q["dispatch"].get("max_inter_wave_sec")) for q in rel if not dispatch_missing(q)]

    # publish は sub の体数を数えられなかった回（tokens-sub）で sub_* だけを None にするので、母数は指標ごとに数える
    def tvals(field):
        return [v for v in (num(t.get(field)) for t in tok) if v is not None]

    return {
        "n": len(ps),
        "fleet_min": med("duration_fleet_min"), "fleet_n": len(vals("duration_fleet_min")),
        "duration_min": med("duration_min"),
        "reported": median(reported), "reported_n": len(reported),
        "main_output_k": median(tvals("main_output_k")), "main_output_n": len(tvals("main_output_k")),
        "sub_output_k": median(tvals("sub_output_k")), "sub_output_n": len(tvals("sub_output_k")),
        "sub_cache_read_k": median(tvals("sub_cache_read_k")), "sub_cache_read_n": len(tvals("sub_cache_read_k")),
        "tokens_n": len(tok),
        "dispatch_missing": len(miss), "dispatch_n": len(rel),
        "max_inter_wave_sec": median([v for v in inter if v is not None and v >= 0]),
    }


def comparison(rows, split=None, generation=None):
    """世代 × effort × size_tier × delta/full（× 版の前後）で割った中央値の表。`generation` で 1 世代に絞る."""
    groups, rereview = group_layers(rows, split, generation)
    table = [dict(layer_fields(key), **layer_stats(groups[key])) for key in sorted(groups, key=layer_order)]
    return {"rereview_excluded": rereview, "split_version": split, "generation": generation, "rows": table}


def since_previous_comparison(rows, state, aliaser, split=None, generation=None):
    """前回の記録以降の回がある層ごとに、前回以前の回と以降の回の中央値を並べる（GitHub issue #644）。

    全期間の比較表は前回以降の回を古い回と混ぜて割るので、崩れても中央値に出にくい。前回の比較表を
    状態ファイルに残して差を取る形にしなかったのは、残した表も全期間の累計で同じく薄まるうえ、状態ファイルの
    形を変えずに済むから（前回以降の回の切り分けは `last_ts_by_machine` で足りる）。
    `comparable` は、前回以前と以降の両方の母数が `MIN_LAYER_N` 以上の指標."""
    if state is None:
        return {"first_run": True, "min_n": MIN_LAYER_N, "generation": generation, "rows": []}
    new = [r for r in rows if is_new(r, state, aliaser)]
    old = [r for r in rows if not is_new(r, state, aliaser)]
    gnew, _ = group_layers(new, split, generation)
    gold, _ = group_layers(old, split, generation)
    table = []
    for key in sorted(gnew, key=layer_order):
        since, before = layer_stats(gnew[key]), layer_stats(gold.get(key, []))
        metrics = {}
        for m, n_key in COMPARE_METRICS:
            metrics[m] = {"before": before[m], "since": since[m], "n_before": before[n_key], "n_since": since[n_key],
                          "comparable": before[n_key] >= MIN_LAYER_N and since[n_key] >= MIN_LAYER_N}
        table.append(dict(layer_fields(key), n_before=before["n"], n_since=since["n"], metrics=metrics))
    return {"first_run": False, "min_n": MIN_LAYER_N, "generation": generation, "rows": table}


# ---- 組み込みの /code-review の CC の版（GitHub issue #706） ---------------------------------

#: `builtin_run.cc_version` の形。`VERSION_RE` は plugin_version 用で `2` のような 1 段も通すので、CC の版には使わない
CC_VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
#: 報告件数の分布に使う `builtin_review.returned` のキー（契約は self-review の step-4.md と review の step-5.md）
BUILTIN_RETURNED_KEYS = ("important", "nit", "pre_existing")
#: 前の版と比べる指標。`total` は important と nit の和（pre_existing は G-V ループに入れないので別に並べる）
BUILTIN_DIFF_METRICS = ("total",) + BUILTIN_RETURNED_KEYS
BUILTIN_MIXED, BUILTIN_UNRECORDED = "混在", "未記録"


def builtin_cc_group(run):
    """`builtin_run` の版のグループ。版は fork の transcript から集めるので、組み込みを起動しなかった回は
    `cc_versions` が空で「未記録」に入る（`measure-tokens.sh` の `cc_versions`）."""
    v = run.get("cc_version")
    if isinstance(v, str) and CC_VERSION_RE.fullmatch(v):
        return v
    vs = run.get("cc_versions")
    if isinstance(vs, list) and len([x for x in vs if isinstance(x, str)]) > 1:
        return BUILTIN_MIXED
    return BUILTIN_UNRECORDED


def builtin_seen_versions(run):
    """その回で見えた CC の版（混在の回は中の版すべて）."""
    vs = [run.get("cc_version")] + (run["cc_versions"] if isinstance(run.get("cc_versions"), list) else [])
    return {v for v in vs if isinstance(v, str) and CC_VERSION_RE.fullmatch(v)}


def builtin_returned(p):
    """報告件数を読んでよい回の `builtin_review.returned`。組み込みが動かなかった回・再レビュー・
    publish が戻り値の食い違いを見つけた回（`builtin-relay-mismatch`）は None."""
    br = p.get("builtin_review")
    if not isinstance(br, dict) or br.get("fired") is not True or is_rereview(p):
        return None
    gaps = p.get("measurement_gaps")
    if isinstance(gaps, list) and "builtin-relay-mismatch" in gaps:
        return None
    ret = br.get("returned")
    if not isinstance(ret, dict) or not all(type(ret.get(k)) is int and ret[k] >= 0 for k in BUILTIN_RETURNED_KEYS):
        return None
    return dict({k: ret[k] for k in BUILTIN_RETURNED_KEYS}, total=ret["important"] + ret["nit"])


def builtin_stats(ps):
    """1 つの版の集計。モデルの不一致は、fork（`builtin_run.model`）と包む agent（`wrapper.model`）が
    どちらも 1 つに決まった回だけで数える."""
    runs = [p["builtin_run"] for p in ps]
    known = [(r["model"], r["wrapper"]["model"]) for r in runs
             if isinstance(r.get("model"), str) and isinstance(r.get("wrapper"), dict)
             and isinstance(r["wrapper"].get("model"), str)]
    rets = [x for x in (builtin_returned(p) for p in ps) if x is not None]
    out = {"n": len(ps), "invoked": sum(1 for r in runs if r.get("invoked") is True),
           "model_known": len(known), "model_mismatch": sum(1 for f, w in known if f != w),
           "returned_n": len(rets), "zero_runs": sum(1 for x in rets if x["total"] == 0)}
    for m in BUILTIN_DIFF_METRICS:
        out[m] = median([x[m] for x in rets])
    return out


def builtin_version_order(v):
    if v == BUILTIN_MIXED:
        return (1,)
    if v == BUILTIN_UNRECORDED:
        return (2,)
    return (0,) + version_tuple(v)


def builtin_versions(rows, state, aliaser, generation=None):
    """self-review と review（#712 から）の `builtin_run` を CC の版ごとに集計し、前回の記録以降に初めて現れた版を前の版と比べる。

    「初めて現れた」は前回の記録以降の回（混在の回は中の版も）にあり、前回以前の最新の版より新しい版（前回以前の版
    には混在の回の中の版も含める。前回の前後は `since_previous_comparison` と同じく状態ファイルの last_ts_by_machine
    で切り、状態ファイルに版は足さない）。`generation` で表と統計を 1 世代に絞る（上の比較表と同じ母集団にする）。
    CC の版は世代によらないので、「初めて現れた版」と前の版は全世代の回から決め、`generation` の有無で変えない
    （その世代に単一の版の回が無い版は統計を None にする）。起動しなかった回は版を持たないので、起動の割合は版ごとでなく
    前回の前後の期間で並べる。報告件数の中央値は範囲（delta / full）と規模を混ぜた値で、差の当たりを付ける目安."""
    every = [r for r in rows if isinstance(r["p"].get("builtin_run"), dict)]
    rs = [r for r in every if generation is None or gen_of(r["p"]) == generation]
    groups = {}
    for r in rs:
        groups.setdefault(builtin_cc_group(r["p"]["builtin_run"]), []).append(r["p"])
    table = [dict(cc_version=v, **builtin_stats(groups[v])) for v in sorted(groups, key=builtin_version_order)]
    if state is None:
        return {"first_run": True, "min_n": MIN_LAYER_N, "generation": generation, "rows": table, "new_versions": [],
                "invoked_by_period": {"before": None, "since": builtin_period(rs)}}
    new = [r for r in rs if is_new(r, state, aliaser)]
    old = [r for r in rs if not is_new(r, state, aliaser)]
    real = {v for v in groups if CC_VERSION_RE.fullmatch(v)}
    # 遅れて同期したマシンの古い版を、版が上がったと読ませない
    old_top = max((version_tuple(v) for r in every if not is_new(r, state, aliaser)
                   for v in builtin_seen_versions(r["p"]["builtin_run"])), default=None)
    new_versions = []
    seen_all = {v for r in every for v in builtin_seen_versions(r["p"]["builtin_run"])}
    candidates = {v for r in every if is_new(r, state, aliaser) for v in builtin_seen_versions(r["p"]["builtin_run"])}
    for v in sorted(candidates, key=version_tuple):
        if old_top is not None and version_tuple(v) <= old_top:
            continue
        lower = [u for u in seen_all if version_tuple(u) < version_tuple(v)]
        prev = max(lower, key=version_tuple) if lower else None
        since = builtin_stats(groups[v]) if v in groups else None
        before = builtin_stats(groups[prev]) if prev in groups else None
        diff = {m: {"before": before[m] if before else None, "since": since[m] if since else None,
                    "n_before": before["returned_n"] if before else 0, "n_since": since["returned_n"] if since else 0,
                    "comparable": bool(before) and bool(since) and before["returned_n"] >= MIN_LAYER_N
                    and since["returned_n"] >= MIN_LAYER_N}
                for m in BUILTIN_DIFF_METRICS}
        new_versions.append({"cc_version": v, "previous": prev, "stats": since, "diff": diff})
    return {"first_run": False, "min_n": MIN_LAYER_N, "generation": generation, "rows": table,
            "new_versions": new_versions,
            "invoked_by_period": {"before": builtin_period(old), "since": builtin_period(new)}}


def builtin_period(rs):
    return {"n": len(rs), "invoked": sum(1 for r in rs if r["p"]["builtin_run"].get("invoked") is True)}


def inversions(table_rows):
    """同じ世代・規模・範囲（・版）で effort を 1 段上げた層の中央値が、下の層より小さい指標（GitHub issue #644）。

    改善の仮説の候補で、誤りの判定ではない（上の effort で偽陽性が減って報告件数が下がるのは正常でありうる）。
    比べるのは、その指標の母数が `MIN_LAYER_N` 以上の層だけを effort の順に並べたときに隣り合う層どうし
    （母数の足りない中間の層は飛ばす）."""
    by_layer = {}
    for r in table_rows:
        if r["effort"] in EFFORT_ORDER:
            key = (r["generation"], r["size_tier"], r["scope"], r["version_group"])
            by_layer.setdefault(key, {})[r["effort"]] = r
    n_key = dict(COMPARE_METRICS)
    out = []
    for key in sorted(by_layer, key=layer_order):
        efs = by_layer[key]
        for m in INVERSION_METRICS:
            levels = [e for e in EFFORT_ORDER if e in efs and efs[e][n_key[m]] >= MIN_LAYER_N
                      and efs[e][m] is not None]
            for lo, hi in zip(levels, levels[1:]):
                if efs[hi][m] < efs[lo][m]:
                    out.append({"generation": key[0], "size_tier": key[1], "scope": key[2], "version_group": key[3],
                                "metric": m, "lower_effort": lo, "lower": efs[lo][m], "n_lower": efs[lo][n_key[m]],
                                "higher_effort": hi, "higher": efs[hi][m], "n_higher": efs[hi][n_key[m]]})
    return {"min_n": MIN_LAYER_N, "metrics": list(INVERSION_METRICS), "rows": out}


# ---- `## 15` の更新条件 -----------------------------------------------------------

def parse_baseline_marker(text):
    """`## 15.` の節にある `<!-- METRICS-BASELINE: k=v ... -->`。無い・壊れているときは status で返す."""
    start = text.find("\n" + BASELINE_SECTION)
    if start < 0:
        return {"status": "no-section"}
    end = text.find("\n## ", start + 1)
    if end == -1:
        end = len(text)
    m = BASELINE_RE.search(text[start:end])
    if not m:
        return {"status": "no-marker"}
    kv = {}
    for tok in m.group(1).split():
        k, sep, v = tok.partition("=")
        if not sep or not v:
            return {"status": "malformed"}
        kv[k] = v
    gen, taken = kv.get("generation"), kv.get("taken")
    try:
        datetime.strptime(taken or "", "%Y-%m-%d")
        need = int(kv.get("review_xhigh_need", DEFAULT_XHIGH_NEED))
    except ValueError:
        return {"status": "malformed"}
    if not gen:
        return {"status": "malformed"}
    if gen.startswith("claude-"):
        gen = gen[len("claude-"):]
    return {"status": "ok", "generation": gen, "taken": taken, "review_xhigh_need": need}


def baseline_due(rows, marker):
    if marker.get("status") != "ok":
        return {"marker": marker, "due": None}
    taken = marker["taken"]
    # `taken` は表に入れた最後の回の翌日なので、その日の回から数える。ts は UTC の日付で比べる
    after = [r for r in rows if r["ts"][:10] >= taken]
    counter = Counter(gen_of(r["p"]) for r in after)
    gen_counts = dict(sorted(counter.items()))
    # 印の世代が直近 ABSENT_WINDOW 回から消えたら「変わった」とする（マシンをまたいで時刻順）。最新の 1 回で決めると
    # 比べるために別のモデルで 1 回回しただけで変わり、件数の多さで決めると旧世代の累計を新しい世代が上回るまで
    # （実測で数百件）変わらない。「新しい世代が 2 回続いた」で決めると、マシンごとに世代が違う時期に
    # 旧世代のマシンが 1 回回るたびに判定が戻る
    known = sorted((r for r in after if gen_of(r["p"]) not in ("unrecorded", "mixed")), key=lambda r: r["ts"])
    window = [gen_of(r["p"]) for r in known[-ABSENT_WINDOW:]]
    changed = len(window) == ABSENT_WINDOW and marker["generation"] not in window
    xhigh = sum(1 for r in after
                if r["plugin"] == "code-review:review" and r["p"].get("effort") in ("xhigh", "max")
                and not is_rereview(r["p"]) and gen_of(r["p"]) == marker["generation"])
    need = marker["review_xhigh_need"]
    # need が 0 の印は「xhigh の条件は消化済みで、次は世代が変わったとき」（`## 15` の更新の条件の文面）
    return {"marker": marker, "window_generations": window, "generation_changed": changed,
            "gen_counts_since_taken": gen_counts, "xhigh_review_n": xhigh, "xhigh_need": need,
            "due": changed or (need > 0 and xhigh >= need)}


# ---- 語彙落ち ---------------------------------------------------------------------

def deny_keys(store):
    """計測ストアの `bin/sanitize.py` の `DENY_KEYS`（意図して落とすキー）。読めなければ空."""
    if not store:
        return frozenset()
    try:
        with open(os.path.join(store, "bin", "sanitize.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (OSError, SyntaxError, ValueError):
        return frozenset()
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "DENY_KEYS"):
            value = node.value
            if isinstance(value, ast.Call) and len(value.args) == 1:
                value = value.args[0]
            try:
                keys = ast.literal_eval(value)
            except (ValueError, TypeError):
                return frozenset()
            if isinstance(keys, (set, frozenset, list, tuple)) and all(isinstance(k, str) for k in keys):
                return frozenset(keys)
    return frozenset()


def sanitize_diff(rich, poor, deny, path="", top=True, out=None):
    """生の payload（rich）とストアの payload（poor）の差。`event_dedup.covers` と同じ規則の裏返し."""
    if out is None:
        out = {"keys": [], "denied_keys": [], "values": [], "coverage": []}
    if isinstance(rich, dict) and isinstance(poor, dict):
        for k, v in rich.items():
            if top and k in REWRITTEN_TOP_KEYS:
                continue
            sub = "%s.%s" % (path, k) if path else k
            if k not in poor:
                out["denied_keys" if k in deny else "keys"].append(sub)
            else:
                sanitize_diff(v, poor[k], deny, sub, False, out)
    elif isinstance(rich, list) and isinstance(poor, list):
        for i, (r, q) in enumerate(zip(rich, poor)):
            sanitize_diff(r, q, deny, "%s[%d]" % (path, i), False, out)
    elif isinstance(rich, str) and isinstance(poor, str) and rich != poor:
        replaced = poor == SANITIZED or SANITIZED in poor.split(":")
        if replaced:
            bucket = "coverage" if path.startswith("missing_coverage[") else "values"
            out[bucket].append({"path": path, "value": rich})
    return out


def vocab_drops(store_index, local_index, deny):
    runs = []
    for (ts, plugin), p in sorted(store_index.items(), key=lambda kv: str(kv[0][0])):
        d = p.get("sanitize_drops")
        counts = {k: num(d.get(k)) or 0 for k in ("keys", "coverage", "values")} if isinstance(d, dict) else {}
        if not any(counts.values()):
            continue
        raw = local_index.get((ts, plugin))
        runs.append({"ts": ts, "plugin": plugin, "counts": counts, "version": version_of(p),
                     "raw_found": raw is not None,
                     "diff": sanitize_diff(raw, p, deny) if raw is not None else None})
    return runs


# ---- 組み立てと出力 ------------------------------------------------------------------

def plugin_version(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f).get("version")
        return v if isinstance(v, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def store_display(store, aliaser):
    """ストアの表示名。`$HOME` 配下の `review-metrics` だけ `~` 始まりで出し、それ以外は HMAC にする
    （dir の名前に何が入っているか分からない。`Aliaser.path` がストアを名前で判定するのと同じ方針）."""
    shown = tilde(os.path.abspath(store), aliaser.home)
    if shown.startswith("~") and os.path.basename(os.path.normpath(store)) == STORE_DIR:
        return shown
    return "<store sha=%s>" % hmac8(aliaser.salt, os.path.realpath(store))


def store_file_display(path, store_shown, aliaser):
    stem = os.path.splitext(os.path.basename(path))[0]
    return "%s/events/%s.jsonl" % (store_shown, aliaser.machine(stem))


def build(args, aliaser):
    store, store_explicit = resolve_store(args.store, args.no_store)
    if store_explicit and not os.path.isdir(os.path.join(store, "events")):
        raise StateError("--store に events/ が無い: %s" % store_display(store, aliaser))
    for path in args.logs:
        if not os.path.isfile(path):
            raise StateError("--logs のパスが読めない: %s" % aliaser.path(path))
    store_paths = store_files(store) if store else []
    rows, dedup, store_index, local_index, rows_by_src = load_population(store_paths, args.logs)
    state = load_state(args.state)
    gi = git_info(args.repo)
    try:
        with open(args.baseline_doc, encoding="utf-8") as f:
            marker = parse_baseline_marker(f.read())
    except OSError:
        marker = {"status": "no-doc"}
    drops = vocab_drops(store_index, local_index, deny_keys(store))
    store_shown = store_display(store, aliaser) if store else None
    comp = comparison(rows, args.split_version, args.generation)
    return {
        "scope": {
            "store": store_shown,
            "store_files": [{"path": store_file_display(p, store_shown, aliaser), "rows": rows_by_src[p][1]}
                            for p in store_paths if p in rows_by_src],
            "local_logs": [{"path": aliaser.path(p), "rows": rows_by_src[p][1]}
                           for p in args.logs if p in rows_by_src],
            "n": len(rows), "dedup_dropped": dedup.dropped, "dedup_conflicts": len(dedup.conflicts),
            "main_commit": gi["main_commit"], "main_ref": gi["ref"],
            "plugin_version": plugin_version(args.plugin_json),
            "previous": ({k: state.get(k) for k in ("recorded_at", "main_commit", "n", "plugin_version")}
                         if state else None),
        },
        "since_previous": diff_since(rows, state, aliaser),
        "commits": git_log_since(args.repo, state.get("main_commit") if state else None, gi["main_commit"]),
        "comparison": comp,
        "since_previous_comparison": since_previous_comparison(rows, state, aliaser, args.split_version,
                                                               args.generation),
        "inversions": inversions(comp["rows"]),
        "builtin_versions": builtin_versions(rows, state, aliaser, args.generation),
        "baseline": baseline_due(rows, marker),
        "vocab_drops": {"local_only": True, "runs": drops},
        "_state": {
            "schema_version": STATE_SCHEMA,
            "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "main_commit": gi["main_commit"], "n": len(rows),
            "store_rows": sum(rows_by_src[p][1] for p in store_paths if p in rows_by_src),
            "plugin_version": plugin_version(args.plugin_json),
            "last_ts_by_machine": last_ts_by_machine(rows, aliaser),
        },
    }


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return ("%.1f" % v).rstrip("0").rstrip(".")
    return str(v)


def short(sha):
    return sha[:7] if sha else "未取得"


METRIC_LABELS = {"reported": "報告件数", "sub_output_k": "sub out k", "sub_cache_read_k": "sub cache_read k",
                 "main_output_k": "main out k", "fleet_min": "fleet 分"}


def layer_cells(r, split):
    return [r["generation"], r["effort"], r["size_tier"], r["scope"]] + ([r["version_group"]] if split else [])


def render_since_previous(sp, split):
    out = ["### 前回の記録以降の層（前回以前の回との比較）"]
    if sp["first_run"]:
        return out + ["- 前回の記録が無いので出さない", ""]
    if not sp["rows"]:
        gen = "世代 %s 以外と" % sp["generation"] if sp.get("generation") else ""
        return out + ["- 前回の記録以降の回が無い（%s再レビューを除く）" % gen, ""]
    out.append("> 中央値の「前回以前 → 以降」。* は前回以前か以降の母数が %d 未満で、比べる材料にしない" % sp["min_n"])
    head = ["世代", "effort", "size", "範囲"] + (["版"] if split else []) + ["n 以前/以降"] + \
        [METRIC_LABELS[m] for m, _ in COMPARE_METRICS]
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "---|" * len(head))
    for r in sp["rows"]:
        cells = layer_cells(r, split) + ["%d/%d" % (r["n_before"], r["n_since"])]
        for m, _ in COMPARE_METRICS:
            c = r["metrics"][m]
            cells.append("%s → %s%s" % (fmt(c["before"]), fmt(c["since"]), "" if c["comparable"] else " *"))
        out.append("| " + " | ".join(cells) + " |")
    out.append("")
    return out


def render_inversions(inv, split):
    out = ["### 層どうしの食い違い（effort を上げた層で下がる指標）: %d 件" % len(inv["rows"])]
    if inv["rows"]:
        out.append("> 改善の仮説の候補で、誤りの判定ではない。母数 %d 以上の層どうしだけを比べた" % inv["min_n"])
    for r in inv["rows"]:
        layer = " / ".join([r["generation"], r["size_tier"], r["scope"]] + ([r["version_group"]] if split else []))
        out.append("- %s: %s が %s %s（n=%d）→ %s %s（n=%d）"
                   % (layer, METRIC_LABELS[r["metric"]], r["lower_effort"], fmt(r["lower"]), r["n_lower"],
                      r["higher_effort"], fmt(r["higher"]), r["n_higher"]))
    out.append("")
    return out


def render_builtin_versions(bv):
    gen = "世代 %s・" % bv["generation"] if bv.get("generation") else ""
    out = ["### 組み込みの /code-review の CC の版（%sself-review と review の builtin_run）" % gen]
    if not bv["rows"]:
        return out + ["- builtin_run を持つ回が無い", ""]
    out.append("> 起動しなかった回は fork の transcript が無いので版を持たない（未記録に入る）。報告件数は "
               "builtin_review.returned の中央値で、範囲と規模を混ぜた目安。n・起動・モデルの不一致は再レビューの回も数え、"
               "報告件数と 0 件の回は再レビューを除く（母数の欄）")
    head = ["版", "n", "起動", "モデルが包む側と違う回（判定できた回）",
            "報告件数 important/nit/pre_existing（母数）", "0 件の回"]
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "---|" * len(head))
    for r in bv["rows"]:
        out.append("| " + " | ".join([
            r["cc_version"], str(r["n"]), "%d/%d" % (r["invoked"], r["n"]),
            "%d/%d" % (r["model_mismatch"], r["model_known"]),
            "%s/%s/%s（%d）" % (fmt(r["important"]), fmt(r["nit"]), fmt(r["pre_existing"]), r["returned_n"]),
            str(r["zero_runs"])]) + " |")
    out.append("")
    out.append("#### 前回の記録以降に初めて現れた版")
    if bv["first_run"]:
        return out + ["- 前回の記録が無いので新しい版は判定しない", ""]
    # 版が上がって組み込みが起動しなくなった回は版を持たず新しい版に出ないので、起動の割合は新しい版の有無によらず出す
    pb, ps = bv["invoked_by_period"]["before"], bv["invoked_by_period"]["since"]
    out.append("- 起動の割合（前回以前 → 以降。版を問わない）: %d/%d → %d/%d"
               % (pb["invoked"], pb["n"], ps["invoked"], ps["n"]))
    if not bv["new_versions"]:
        return out + ["- 新しい版: なし", ""]
    starred = False
    for nv in bv["new_versions"]:
        st = nv["stats"]
        out.append("- %s（前の版 %s）" % (nv["cc_version"], nv["previous"] or "なし"))
        if st is None:
            out.append("  - この表の回（世代・単一の版）に無い。混在の回か別の世代の回でだけ現れた")
            continue
        out.append("  - fork のモデルが包む agent と違う回: %d/%d" % (st["model_mismatch"], st["model_known"]))
        d = nv["diff"]
        comparable = all(d[m]["comparable"] for m in BUILTIN_DIFF_METRICS)  # mutation-ok: 比べられるかは回数だけで決まり、どの指標も同じ値になる
        starred = starred or not comparable
        out.append("  - 報告件数の中央値（前の版 → この版）: " + " / ".join(
            "%s %s → %s%s" % (m, fmt(d[m]["before"]), fmt(d[m]["since"]), "" if d[m]["comparable"] else " *")
            for m in BUILTIN_DIFF_METRICS))
    if starred:
        out.append("> * は前の版かこの版の母数が %d 未満で、比べる材料にしない" % bv["min_n"])
    out.append("")
    return out


def render_text(res):
    sc, out = res["scope"], []
    out.append("## 計測の更新（metrics-update）")
    files = ", ".join("%s %d 行" % (f["path"], f["rows"]) for f in sc["store_files"])
    out.append("- ストア: %s" % ("%s（%s）" % (sc["store"], files or "events なし") if sc["store"] else "なし（手元のログだけで集計）"))
    logs = ", ".join("%s %d 行" % (f["path"], f["rows"]) for f in sc["local_logs"])
    out.append("- 手元のログ: %s" % (logs or "なし"))
    out.append("- 合算: n=%d（重複で除いた行 %d・食い違い %d）" % (sc["n"], sc["dedup_dropped"], sc["dedup_conflicts"]))
    out.append("- main: %s（%s）/ code-review %s" % (short(sc["main_commit"]), sc["main_ref"] or "-",
                                                    sc["plugin_version"] or "未取得"))
    pv = sc["previous"]
    out.append("- 前回の記録: %s" % ("%s（main %s・n=%s・版 %s）" % (pv["recorded_at"], short(pv["main_commit"]), pv["n"],
                                                                pv["plugin_version"]) if pv else "なし（初回）"))
    out.append("")
    out.append("### 前回からの差分")
    sp = res["since_previous"]
    if sp["first_run"]:
        out.append("- 前回の記録が無いので差分は出さない（全 %d 件を見た）。`--record` で今回を記録する" % sp["n"])
    else:
        out.append("- 新しい回: %d 件" % sp["n"])
        for label, key in (("マシン", "by_machine"), ("plugin", "by_plugin"), ("版", "by_version")):
            if sp[key]:
                out.append("  - %s: %s" % (label, " / ".join("%s %d" % kv for kv in sp[key].items())))
    cm = res["commits"]
    if cm["reason"]:
        out.append("- code-review/ の commit: 出せない（%s）" % cm["reason"])
    else:
        out.append("- code-review/ を触った commit: %d 件" % cm["total"])
        out.extend("  - %s" % c for c in cm["commits"])
        if cm["total"] > len(cm["commits"]):
            out.append("  - ほか %d 件" % (cm["total"] - len(cm["commits"])))
    out.append("")
    cp = res["comparison"]
    out.append("### 比較表（%s再レビューを除く。除いた回 %d 件）"
               % ("世代 %s・" % cp["generation"] if cp["generation"] else "", cp["rereview_excluded"]))
    out.append("> 中央値。トークンと dispatch は %s 以上・tokens.schema %d 以上の回だけ（括弧内は母数）"
               % (RELIABLE_SINCE, TOK_SCALE_MIN_SCHEMA))
    head = ["世代", "effort", "size", "範囲"] + (["版"] if cp["split_version"] else []) + \
        ["n", "fleet 分", "全体 分", "報告件数", "main out k", "sub out k", "sub cache_read k",
         "dispatch 欠測", "最大 wave 間隔 秒"]
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "---|" * len(head))
    for r in cp["rows"]:
        cells = [r["generation"], r["effort"], r["size_tier"], r["scope"]] + \
            ([r["version_group"]] if cp["split_version"] else []) + \
            [fmt(r["n"]), fmt(r["fleet_min"]), fmt(r["duration_min"]),
             "%s（%d）" % (fmt(r["reported"]), r["reported_n"]),
             "%s（%d）" % (fmt(r["main_output_k"]), r["tokens_n"]), fmt(r["sub_output_k"]),
             fmt(r["sub_cache_read_k"]), "%d/%d" % (r["dispatch_missing"], r["dispatch_n"]),
             fmt(r["max_inter_wave_sec"])]
        out.append("| " + " | ".join(cells) + " |")
    out.append("")
    out.extend(render_since_previous(res["since_previous_comparison"], cp["split_version"]))
    out.extend(render_inversions(res["inversions"], cp["split_version"]))
    out.extend(render_builtin_versions(res["builtin_versions"]))
    bl = res["baseline"]
    out.append("### `## 15` の更新条件")
    mk = bl["marker"]
    if mk.get("status") != "ok":
        out.append("- 判定できない（印: %s）。orchestration-measurement.md `## 15` の METRICS-BASELINE の印を確かめる"
                   % mk.get("status"))
    else:
        out.append("- 印: 世代 %s・取り直し %s" % (mk["generation"], mk["taken"]))
        xh = ("取り直し以降の xhigh 以上の review %d/%d 件" % (bl["xhigh_review_n"], bl["xhigh_need"])
              if bl["xhigh_need"] > 0 else "xhigh の条件は消化済み（取り直し以降の xhigh 以上の review %d 件）"
              % bl["xhigh_review_n"])
        out.append("- 判定: %s（直近 4 回の世代 %s%s・%s）"
                   % ("更新の時期" if bl["due"] else "まだ", " → ".join(bl["window_generations"]) or "-",
                      "（変わった）" if bl["generation_changed"] else "", xh))
    out.append("")
    runs = res["vocab_drops"]["runs"]
    out.append("### 語彙落ち（計測ストアの同期で落とした回）: %d 件" % len(runs))
    if runs:
        out.append("> 下の値は手元表示のみ。公開先に貼らない（業務の語を含みうる）")
    for r in runs[-DROPS_LIMIT:]:
        line = "- %s %s（版 %s）キー %d・観点 %d・値 %d" % (r["ts"], r["plugin"], r["version"] or "未記録",
                                                    r["counts"]["keys"], r["counts"]["coverage"], r["counts"]["values"])
        if not r["raw_found"]:
            line += " — 手元に生の行なし（publish したマシンで回す）"
        out.append(line)
        if r["diff"]:
            d = r["diff"]
            for k in d["keys"]:
                out.append("  - 落ちたキー: %s" % k)
            for v in d["values"] + d["coverage"]:
                out.append("  - other になった値: %s = %s" % (v["path"], v["value"]))
            if d["denied_keys"]:
                out.append("  - 意図して落とすキー（DENY_KEYS）: %s" % ", ".join(d["denied_keys"]))
    if len(runs) > DROPS_LIMIT:
        out.append("- ほか %d 件（古い順に省略）" % (len(runs) - DROPS_LIMIT))
    return "\n".join(out)


def parse_args(argv):
    ap = argparse.ArgumentParser(prog="metrics-update.sh")
    ap.add_argument("--logs", nargs="*", default=[])
    ap.add_argument("--store")
    ap.add_argument("--no-store", action="store_true")
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--split-version")
    ap.add_argument("--generation", help="比較表を 1 世代に絞る（`opus-5-5` の形。`claude-` は付けても外す）")
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--baseline-doc", default=DEFAULT_BASELINE_DOC)
    ap.add_argument("--plugin-json", default=DEFAULT_PLUGIN_JSON)
    ap.add_argument("--list-sources", action="store_true",
                    help="retro に渡すログ（ストアの events と手元のログ）を 1 行ずつ出して終える")
    args = ap.parse_args(argv)
    if args.split_version is not None and not VERSION_RE.fullmatch(args.split_version):
        ap.error("--split-version は数字とドットの版で指定する（受領: %r）" % args.split_version)
    if args.generation and args.generation.startswith("claude-"):
        args.generation = args.generation[len("claude-"):]
    if args.store and args.no_store:
        ap.error("--store と --no-store は同時に指定しない")
    return args


def main(argv):
    try:
        args = parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    try:
        if args.list_sources:
            store, explicit = resolve_store(args.store, args.no_store)
            if explicit and not os.path.isdir(os.path.join(store, "events")):
                raise StateError("--store に events/ が無い: %s" % store_display(store, Aliaser()))
            for p in (store_files(store) if store else []) + args.logs:
                print(p)
            return 0
        aliaser = Aliaser()
        res = build(args, aliaser)
        state = res.pop("_state")
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else render_text(res))
        if args.record:
            save_state(args.state, state)
            sys.stderr.write("記録した: %s（main %s・n=%d・版 %s）\n"
                             % (state_display(args.state), short(state["main_commit"]), state["n"],
                                state["plugin_version"] or "未取得"))
        return 0
    except StateError as exc:
        sys.stderr.write("FATAL: %s\n" % exc)
        return 2
    except Exception as exc:
        # traceback 全体は出さない（例外のメッセージと引数に生のパスが入る）。型と発生した行だけを出す
        tb = traceback.extract_tb(exc.__traceback__)
        where = "%s:%d" % (os.path.basename(tb[-1].filename), tb[-1].lineno) if tb else "?"
        sys.stderr.write("FATAL: 集計が異常終了した（%s at %s）\n" % (exc.__class__.__name__, where))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
