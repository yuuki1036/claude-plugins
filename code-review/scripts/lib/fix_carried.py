"""Step 7 で直した行が、今の作業ツリーの「main との差」に残っているかを決める（GitHub issue #804・#868）.

`prior-fixes.sh` の push-check と review-started が呼ぶ。呼び出し側は、出力が無い回（git の失敗など）を「持っている」
「レビューに入っていない」と同じに扱う。

使い方:
- `fix_carried.py <直す前> <直した後> <今> <記録した時の main> <今取り込んでいる main>`（最初の 3 つは tree）:
  stdout に `carried=yes` か `carried=no` を出す。記録した時の、main にまだ無いコミットを引き継いだブランチは呼び出し側が
  先に「持っている」と決めるので、見るのは、引き継ぎが履歴に出ない回（未コミットの修正の持ち越し・cherry-pick・
  rebase して改名）と、関係の無いブランチ。`no` は、直した行がそのままの形では残っていない回。持ち越した先で
  直した行をすべて書き換えたか、別のファイルへ移した回も `no` になる
- `--same-name`（同じ引数）: 記録と同じ名前のブランチ。書き換えた修正を持っていることが多いので、修正がすべて main に
  入ったか、どこにも見当たらない回だけ `no` にする。今の HEAD が記録した時の HEAD の続きなら `--same-name-inherited`
  を渡し、main に入った回だけ `no` にする
- `--reviewed <直す前> <直した後> <今> <main を合わせた直す前> <レビューした tree> <差分の起点> <分岐点> <元から持つ中身>`:
  レビューした差分に修正が入っていれば `reviewed=yes`。修正を持っていないと言い切れない回すべてで呼ぶ。`--since` の回は
  差分の起点を空で渡す。<分岐点> は、記録した時の HEAD と差分の起点の分岐点で、起点が修正の後かもしれない回だけ渡す。
  <元から持つ中身> は、修正したのと違うブランチかもしれない回だけ渡す（記録した時の HEAD の続きならその HEAD、ほかは
  記録した時の main）。元から持つ行では修正を持つかを決められないので、それ以外の直した行がすべて残っているかを見る

git の起動は、直したファイルの数によらず一定（hook の制限時間の中で終わらせる）。
"""

from __future__ import annotations

import re
import subprocess
import sys

sys.dont_write_bytecode = True    # mutation-ok: 配布物の `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない

#: 英数字も日本語も含まない行（`}` など）は、関係の無い変更どうしでも一致するので手がかりにしない
_WORD_RE = re.compile(rb"[0-9A-Za-z\x80-\xff]")


def _git(*args: str, stdin: bytes = b"") -> bytes:
    return subprocess.run(["git", *args], check=True, input=stdin, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL).stdout


def _changed(src: str, dst: str) -> list[bytes]:
    return [p for p in _git("diff", "--no-renames", "--name-only", "-z", src, dst).split(b"\0") if p]


def _renames(src: str, dst: str) -> dict[bytes, bytes]:
    parts = _git("diff", "-M", "--diff-filter=R", "--name-status", "-z", src, dst).split(b"\0")
    return {parts[i + 1]: parts[i + 2] for i in range(0, len(parts) - 2, 3)}


def _line_sets(specs: list[tuple[str, bytes]]) -> dict[tuple[str, bytes], set[bytes]]:
    """(tree, path) ごとの行の集合。字下げだけの違いは同じ行とみなす。path が無ければ空."""
    if any(b"\n" in path for _, path in specs):
        raise ValueError("改行を含むパスは cat-file --batch に渡せない")
    out = _git("cat-file", "--batch", stdin=b"".join(tree.encode() + b":" + path + b"\n" for tree, path in specs))
    sets, pos = {}, 0
    for spec in specs:
        end = out.index(b"\n", pos)
        header, pos = out[pos:end], end + 1
        if header.endswith(b" missing"):
            sets[spec] = set()
            continue
        size = int(header.rsplit(b" ", 1)[1])
        sets[spec] = {line.strip() for line in out[pos:pos + size].splitlines() if _WORD_RE.search(line)}
        pos += size + 1
    return sets


def _clues(sets: dict, prev: str, fixed: str, old_main: str, path: bytes) -> tuple[set[bytes], set[bytes]]:
    """修正で足した行（<old_main> に無い行だけ）と、消した行（<old_main> にある行だけ）."""
    before, after, old = sets[prev, path], sets[fixed, path], sets[old_main, path]
    return after - before - old, (before - after) & old


def carried(prev: str, fixed: str, now: str, old_main: str, new_main: str) -> bool:
    renames = _renames(fixed, now)
    pushed = set(_changed(new_main, now))
    # main と同じファイルには、この push に入る修正が無い
    paths = [(path, renames.get(path, path)) for path in _changed(prev, fixed) if renames.get(path, path) in pushed]
    sets = _line_sets([spec for path, here in paths for spec in (
        (prev, path), (fixed, path), (old_main, path), (new_main, here), (now, here))])
    for path, here in paths:
        added, removed = _clues(sets, prev, fixed, old_main, path)
        main, current = sets[new_main, here], sets[now, here]
        if not added and not removed:
            return True    # 手がかりになる行が無い（自分で足した行を消しただけ・main の行を戻しただけなど）
        # 足した行が main に入っていれば、その修正はマージ済み
        if (added - main) & current or (removed & main) - current:
            return True
    return False


def carried_same_name(prev: str, fixed: str, now: str, old_main: str, new_main: str, inherited: bool) -> bool:
    """記録と同じ名前のブランチ（detached HEAD どうしを含む）で、修正を持っていないと言い切れなければ True."""
    renames = _renames(fixed, now)
    pushed = _changed(new_main, now)
    not_merged = set(_changed(fixed, new_main))
    paths = [(path, renames.get(path, path)) for path in _changed(prev, fixed)]
    sets = _line_sets([spec for path, here in paths for spec in (
        (prev, path), (fixed, path), (old_main, path), (new_main, here))]
        + [(tree, path) for path in pushed for tree in (new_main, now)])
    # 記録した時の main と同じ中身に戻した修正（自分で足したファイルの削除を含む）は、main に入ったかを見分けられない
    if set(_changed(prev, fixed)) - set(_changed(old_main, fixed)):
        return True
    left = []
    for path, here in paths:
        added, removed = _clues(sets, prev, fixed, old_main, path)
        main = sets[new_main, here]
        if path in not_merged and (not (added or removed) or added - main or removed & main):
            left.append((here, added))
    if not left:
        return False    # 修正はすべて main に入っている
    # 記録した時の HEAD の続きなら、直した行を書き換えて別のファイルへ移していても見分けられない
    if inherited or any(here in pushed for here, _ in left):
        return True
    new_lines = set().union(*(sets[now, path] - sets[new_main, path] for path in pushed))
    return any(added & new_lines for _, added in left)


def _all_in(added: set[bytes], removed: set[bytes], lines: set[bytes]) -> bool:
    """足した行がすべて <lines> にあり、消した行が 1 つも無いか。手がかりになる行が無ければ False."""
    return bool(added or removed) and added <= lines and not removed & lines


def reviewed(prev: str, fixed: str, now: str, since: str, tree: str, base: str, fork: str, known: str) -> bool:
    """レビューした差分（<base> と <tree> の差。`--since` の回は base が空）に、修正がすべて入っているか."""
    fixes = _changed(prev, fixed)
    changed = set(_changed(since, now))
    unseen = set(_changed(tree, now)) & changed    # 未追跡のファイル
    sets = _line_sets([(t, path) for path in fixes for t in (prev, fixed, now, base, fork, known) if t])
    differs = set(_changed(fixed, now)) if known else set()
    # 起点が分岐点から変えていないファイルには、修正も入っていない。分岐点と同じ中身に戻した修正は、見直すものが残っていない
    maybe_in_base = set(_changed(fork, base)) & set(_changed(fork, fixed)) if base and fork else set()
    for path in fixes:
        if path not in changed:
            # 取り消したか、別のファイルへ移した修正。移した先は見分けず、未追跡の変更があれば、レビューが見ていないとみなす
            if known or unseen:
                return False
            continue
        if path in unseen:
            return False
        if path in differs and not _all_in(*_clues(sets, prev, fixed, known, path), sets[now, path]):
            return False
        if path in maybe_in_base:
            added, removed = _clues(sets, prev, fixed, fork, path)
            # 自分が足した行を消しただけの修正は、残りの自分の行が起点にあるかで見る
            if not added and not removed:
                added = sets[fixed, path] - sets[fork, path]
            if not (added or removed) or _all_in(added, removed, sets[base, path]):
                return False
    return True


def main(argv: list[str]) -> int:
    flags = {a for a in argv if a.startswith("--")}
    args = [a for a in argv if not a.startswith("--")]
    if "--reviewed" in flags and len(args) == 8:
        print("reviewed=" + ("yes" if reviewed(*args) else "no"))
        return 0
    if "--reviewed" in flags or len(args) != 5:
        print("usage: fix_carried.py [--same-name | --same-name-inherited] <prev> <fixed> <now> <old-main> <new-main>\n"
              "       fix_carried.py --reviewed <prev> <fixed> <now> <since> <reviewed> <base> <fork> <known>",
              file=sys.stderr)
        return 2
    if flags:
        found = carried_same_name(*args, "--same-name-inherited" in flags)
    else:
        found = carried(*args)
    print("carried=" + ("yes" if found else "no"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
