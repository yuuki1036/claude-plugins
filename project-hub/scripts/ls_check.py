#!/usr/bin/env python3
"""living spec の機械判定（maintain の段 1-3・5-8 と今も有効な決定）を JSON で返す CLI.

判定の定義の正本は `skills/living-spec-maintain/references/check-rules.md`、入力の契約は
`skills/living-spec/references/format-spec.md` の 9・10 節で、このスクリプトはその実装
（GitHub issue #738）。LLM が Bash で判定すると、1 回に手順の文書と living spec を読んで
Bash を何度も回すので、hub の status のたびに回すには重い。段 4（外部 URL の HTTP 確認）と
段 9（LLM の判断）は対象外。読むだけで、ファイルには書かない。

  python3 ls_check.py <path> [--today YYYY-MM-DD] [--repo-root DIR]

exit code: 0 判定できた（指摘の有無によらない。frontmatter・必須セクションが取れない回も 0 で、
              parsed: false と段 1 の Critical を返す）/
           2 引数の誤り（argparse が弾いた回と、--today が日付として読めない回。python3 がこのスクリプトを開けない回も 2）/
           3 対象のファイルが無い・読めない（stdout は空。呼び出し側が段 1 の Critical として扱う）/
           4 想定外の失敗（「問題なし」と取り違えさせない）
2 と 3 を分けるのは、スクリプトの側の失敗（パスの展開漏れなど）を living spec の Critical と取り違えさせないため。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

STAGES = (1, 2, 3, 5, 6, 7, 8)
SEVERITY = {1: "Critical", 2: "Critical", 3: "Critical", 5: "Warning", 6: "Warning", 7: "Info", 8: "Warning"}
DEFAULT_STALE_DAYS = 15

# format-spec.md 9 節・10 節の文字列をそのまま持つ。テストがフェンスの中身との一致を確かめる
# （.py には SSoT pin を置けないので、契約の変更はそこで止まる）
CELL = r"(?:[^|\\\s]|\\.)(?:[^|\\]|\\.)*?"
ISSUE = r"(?:#\d+|[A-Za-z][A-Za-z0-9]*-\d+)"
ISSUES = r"-|ISSUE(?:,\s*ISSUE)*"
TEMPLATES = {
    "spec6": r"^\|\s*(CELL)\s*\|\s*(CELL)\s*\|\s*(確定|方向性\(仮\)|未定)\s*\|\s*(-|P[1-9]\d*|先送り)\s*\|\s*(ISSUES)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|$",
    "spec4": r"^\|\s*(CELL)\s*\|\s*(CELL)\s*\|\s*(確定|方向性\(仮\)|未定)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|$",
    "oq": r"^\|\s*OQ(\d+)\s*\|\s*(CELL)\s*\|\s*(open|closed)\s*\|\s*(-|D\d+(?:,\s*D\d+)*)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|$",
    "dec_head": r"^### D(\d+): (.+)$",
    "dec_review_head": r"^### D(\d+): (D\d+ の見直し(?:, D\d+ の見直し)*)(?:: (.+))?$",
    "日付": r"^- 日付: (\d{4}-\d{2}-\d{2})$",
    "確信度": r"^- 確信度: (高|中|低)$",
    "根拠": r"^- 根拠: (.+)$",
    "出典": r"^- 出典: (.+)$",
    "残": r"^- 残: (.+)$",
    "関連 OQ": r"^- 関連 OQ: (-|OQ\d+(?:,\s*OQ\d+)*)$",
    "関連 Issue": r"^- 関連 Issue: (ISSUES)$",
    "dec_child": r"^ {2,}- (.+)$",
    "dec_premise": r"^ {2,}- 前提[:：] ?(.+)[（(]出典[:：] ?(.+)[）)]\s*$",
    "fm_spec_table": r"^spec_table: frozen$",
    "fm_frozen_by": r"^spec_table_frozen_by: D(\d+)$",
    "fm_current_phase": r"^current_phase: P([1-9]\d*)$",
}


def build(template: str) -> re.Pattern:
    # ISSUE は ISSUES の部分文字列なので、ISSUES を先に差し込んでから ISSUE を展開する
    expanded = template.replace("ISSUES", ISSUES).replace("ISSUE", ISSUE).replace("CELL", CELL)
    # 9 節は perl -CSD で読むので \s は全角空白も含める。\d だけは全角数字を受けないよう ASCII に絞る
    return re.compile(expanded.replace(r"\d", "[0-9]"))


RE = {name: build(t) for name, t in TEMPLATES.items()}
SPEC_HEADER6 = ["項目", "内容", "確度", "phase", "関連 Issue", "since"]
SPEC_HEADER4 = ["項目", "内容", "確度", "since"]
OQ_HEADER = ["OQ#", "問い", "status", "関連 D#", "since"]
DEC_KEYS = ["日付", "確信度", "根拠", "出典", "残", "関連 OQ"]
DEC_OPTIONAL = "関連 Issue"
REQUIRED_SECTIONS = ("仕様", "Open Questions", "Decision log")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
SEPARATOR_RE = re.compile(r"^\|(\s*:?-+:?\s*\|)+$")
# 番号だけを拾う前方一致。書き損じ（`| OQ 2 |`・`### D2：`・`### D2 決定`）で欠番や参照切れが連鎖しないよう、行の形より緩く受ける
LOOSE_OQ_RE = re.compile(r"^\|\s*OQ\s*([0-9]+)\s*\|")
LOOSE_D_RE = re.compile(r"^###\s*D\s*([0-9]+)(?![0-9])")
REVIEW_TARGET_RE = re.compile(r"D(\d+) の見直し", re.ASCII)
# check-rules 段 8: \b・\w はかなと漢字も単語の文字に数えるので使わない
CITE_RE = re.compile(r"(?<![A-Za-z0-9_./#-])D(\d+)(?!\d)", re.ASCII)
PREMISE_START_RE = re.compile(r"^ {2,}- 前提[:：]")
NO_SOURCE = ("", "-", "なし", "不明", "未確認")
LAST_UPDATED_RE = re.compile(r"^last_updated: (\d{4}-\d{2}-\d{2})$", re.ASCII)
DATE_ARG_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$", re.ASCII)
HTTP = r"(?i:https?)://"
# 「参照ソース」の URL。前の候補から順に試す
URL_RE = re.compile(
    # リンクの表示名。URL が書いてあっても、確かめるのは宛先だけにする（`https://a.example/...` のような略記もある）
    rf"\[(?:[^\[\]]|\[[^\[\]]*\])*(?=\]\(\s*<?{HTTP})"
    # `<URL>` と `](URL)` は閉じる記号までが URL なので、日本語も含める。空白を書けるのは `](<URL>)` だけ
    rf"|\]\(\s*<(?P<dest>{HTTP}[^<>]+)>"
    # `<URL|表示名>` は Slack から貼った形。表の中では `|` を `\|` と書く
    rf"|<(?P<angle>{HTTP}(?:[^\s<>|\\]|\\(?!\|))+)(?:\\?\|[^<>]*)?>"
    rf"|\]\(\s*(?P<link>{HTTP}(?:[^\s()<>\\]|\\\S|\((?:[^\s()<>]|\([^\s()<>]*\))*\))+)(?=\s*\)|\s+[\"'(])"
    # 囲みの無い URL は ASCII の文字だけを取る（全角の括弧や後ろの日本語を URL に含めない）
    rf"|(?P<bare>{HTTP}[A-Za-z0-9\-._~:/?#@!$&*+,;=%()\[\]']*)")
# 囲みの無い URL の後ろに空白なしで続く、リンクか括弧書きの URL
NEXT_LINK_RE = re.compile(rf"\[[^\[\]]*\]\(\s*<?{HTTP}|\({HTTP}")
# `*` や `)` の直後にこれが続けば、記法の閉じではなく URL の途中とみなす
URL_GOES_ON = r"\.?[A-Za-z0-9/%?=&#-]"
BARE_TAIL_RE = re.compile(r"(?:[.,;:'*(\[]|~~)+$")
ESCAPE_RE = re.compile(r"\\([!-/:-@\[-`{-~])")

FIX = {
    "parse.frontmatter": "frontmatter（先頭の --- から次の --- まで）を format-spec.md 10 節の形に直す",
    "parse.section": "H2 見出しを format-spec.md 1 節の固定文字列で 1 つずつ置く",
    "schema.header": "ヘッダ行を format-spec.md 2 節（6 列か旧 4 列）/ 3 節のセル名に直す",
    "schema.separator": "ヘッダの次の行を、ヘッダと同じセル数の区切り行にする",
    "schema.row": "行を format-spec.md の該当節の書式に直す（空セルは -、セル内の | は \\|、括弧は半角）",
    "schema.dup_item": "項目はファイル内で一意にする",
    "schema.date": "日付を暦として正しい YYYY-MM-DD に直す",
    "schema.dec_heading": "見出しを ### D<数値>: <要約> の形に直す",
    "schema.dec_bullet": "bullet を format-spec.md 4 節の 6 つのキーと任意の 関連 Issue のどれかにする",
    "schema.dec_value": "bullet の値を format-spec.md 4 節・9 節の形に直す",
    "schema.dec_order": "6 bullet を 日付 / 確信度 / 根拠 / 出典 / 残 / 関連 OQ の順でそろえる（関連 Issue は最後）",
    "schema.dec_child_pos": "子 bullet は 日付 の bullet より後に置く",
    "schema.dec_line": "Decision log には見出し・bullet・インデントした子 bullet だけを書く",
    "schema.freeze": "/living-spec spec --unfreeze を D# なしで実行して凍結の 2 行を消す",
    "schema.phase": "current_phase を P<n>（n は 1 以上）の形に直す",
    "number.dup": "後から書かれた方を新しい ID（max+1）に振り直す",
    "number.gap": "git log -p で削除された行を元の ID のまま復元する。採番し直して詰めない",
    "xref.missing": "参照先を確かめ、欠けている側を書き足す（Decision log 側を優先する）",
    "xref.oneway": "欠けている側を書き足す（Decision log 側を優先する）",
    "xref.freeze": "/living-spec spec --unfreeze を D# なしで実行して凍結の 2 行を消す（Decision を書き足して合わせない）",
    "xref.review_missing": "見出しの D# を意図した番号に直す。無ければその目印を見出しから消す",
    "xref.review_order": "見出しの D# を自分より小さい意図した番号に直す。無ければその目印を見出しから消す",
    "oq.closed_no_d": "対応する Decision を探して紐づけるか、対応が無いなら open に戻す",
    "oq.open_with_d": "closed にする",
    "stale.label": "/living-spec spec <項目> <確度> で見直すか、OQ に起票して論点を明示する",
    "stale.frozen_edit": "表の手編集を戻す（git log -p）か、経緯を Decision に残して凍結を解除する",
    "lu.stale": "last_updated をファイル内の最新日付に更新する",
    "review.cited": "見直しの後も成り立つかを確かめ、成り立たなければ /living-spec decision で見直す",
    "premise.no_source": "その Decision を見直す Decision に、出典つきの前提を書き直す（確かめられなければ残してよい）",
}


class InputError(Exception):
    """exit 3 にする入力の誤り（対象のファイルが無い・読めない）."""


def to_date(value: str | None) -> dt.date | None:
    if value is None:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def ids(text: str, prefix: str) -> list[int]:
    if text == "-":
        return []  # mutation-ok: 外しても findall が "-" から何も拾わず [] になる。意図を読めるように残す
    return [int(m) for m in re.findall(rf"{prefix}(\d+)", text)]


def cut_bare_url(raw: str, before: str) -> str:
    """囲みの無い URL を、隣の記法の手前で切る。before は同じ行の、URL より前の部分."""
    # URL の中にも `**` や `_` はありうるので、URL の直前で開いた強調だけを閉じる
    marks = re.findall(r"\*+|_+|~~", re.sub(r"^\s*[*+-]\s", "", before))
    if marks and before.endswith(marks[-1]) and marks.count(marks[-1]) % 2:
        mark, ch = re.escape(marks[-1]), re.escape(marks[-1][0])
        if m := re.search(rf"(?<!{ch}){mark}(?!{ch}|{URL_GOES_ON})", raw):
            raw = raw[:m.start()]
    if m := NEXT_LINK_RE.search(raw):
        raw = raw[:m.start()]
    # `?u=https://a,https://b` のカンマは値の区切りとみなす
    if (m := re.search(rf"[,;]+(?={HTTP})", raw)) and not re.search(rf"={HTTP}", raw[:m.start()]):
        raw = raw[:m.start()]
    opened: list[int] = []
    for i, ch in enumerate(raw):
        if ch in "([":
            opened.append(i)
        elif ch in ")]":
            pair = "()" if ch == ")" else "[]"
            if opened and raw[opened[-1]] == pair[0]:
                opened.pop()
            elif before.count(pair[0]) > before.count(ch) or not re.match(URL_GOES_ON, raw[i + 1:]):
                raw = raw[:i]
                break
    if (opened and
            opened[0] < len(raw)):  # mutation-ok: 位置が長さと同じなら、切っても raw は変わらない
        raw = raw[:opened[0]]
    return BARE_TAIL_RE.sub("", raw)


def ascii_host(host: str) -> str:
    """日本語などのホスト名を xn-- の形にする."""
    labels = []
    for label in re.split("[.。．｡]", host):
        if re.search("[ßς\u200c\u200d]", label):
            # 標準の idna は旧規格で、ß を ss に変えるなど別のドメインにしてしまう
            labels.append("xn--" + label.lower().encode("punycode").decode("ascii"))
        else:
            labels.append(label.encode("idna").decode("ascii") if label else "")
    return ".".join(labels)


def request_url(url: str) -> str | None:
    """curl に渡す形。ASCII だけにし、シェルのシングルクォートを閉じる ' と curl が展開する [] {} も %XX にする.

    ホストの [] は IPv6 のアドレスなので残す。ホストが無ければ確かめようがないので None。
    """
    scheme, user, host, port, rest = re.fullmatch(
        rf"({HTTP})((?:[^/?#]*@)?)([^/?#]*?)((?::\d*)?)((?:[/?#].*)?)", url).groups()
    if not host:
        return None
    if not host.isascii():
        try:
            host = ascii_host(host)
        except UnicodeError:
            pass  # ホスト名として成り立たない。下で %XX にして渡す
    return (scheme + quote(user, safe="%:@") + quote(host, safe="%:[]") + port
            + quote(rest, safe="%/:?#@!$&*+,;=()~"))


def is_truncated(url: str, dropped: str, after: str) -> bool:
    """囲みの無い URL の直後の文字が、URL の続きか本文かを決められないか.

    dropped は URL の末尾から外した文字、after はその後ろの行末まで。
    """
    # 強調の閉じや引用符を外した回は、そこで URL が終わっている。`Category:日本` のような記号と開き括弧は続きでもありうる
    if not re.fullmatch(r"[.,;:]*|[(\[](?!.*://).*", dropped):
        return False
    # 句読点と括弧は isalnum が偽で、URL の終わりとみなす
    if after[:1].isalnum() or after[:1] in ("{", "\\"):
        return True
    # `A・B` のような名前の途中の記号と、`/「設計」` のように値が始まる位置のかぎ括弧は、続きに数える
    return bool(re.match(rf"[・〜～](?!{HTTP})\w", after) or (url[-1] in "/=" and re.match("[「『【〈《〔]", after)))


def find_urls(line: str) -> list[dict]:
    found = []
    pos = 0
    while m := URL_RE.search(line, pos):
        pos = m.end()
        truncated = False
        if m["bare"]:
            url = cut_bare_url(m["bare"], line[:m.start()])
            pos = m.start() + len(url)
            truncated = is_truncated(url, m["bare"][len(url):], line[m.end():])
            if url.endswith("://") and not truncated:
                continue
        elif not (url := ESCAPE_RE.sub(r"\1", m["dest"] or m["angle"] or m["link"] or "")):
            continue
        url = url.replace("&amp;", "&")
        found.append({"url": url, "request_url": request_url(url), "truncated": truncated})
    return found


def strip_comments(text: str) -> list[tuple[int, str]]:
    """HTML コメントを perl の s/<!--.*?-->//gs と同じく除去し、行ごとに元の行番号を付けて返す.

    コメントを改行に置き換えないのは、`- 根拠: a <!--\\n補足\\n--> b` を perl が 1 行にまとめるのと
    判定をそろえるため（置き換えると ` b` が単独の行になり、段 1 が偽陽性を出す）。まとまった行は
    始まった行の番号を持つ。
    """
    out: list[str] = []
    starts = [1]
    cur = 1
    pos = 0

    def copy(chunk: str) -> None:
        nonlocal cur
        for ch in chunk:
            out.append(ch)
            if ch == "\n":
                cur += 1
                starts.append(cur)

    for m in COMMENT_RE.finditer(text):
        copy(text[pos:m.start()])
        cur += m.group().count("\n")
        pos = m.end()
    copy(text[pos:])
    # splitlines は U+2028 や \x0b でも割り、行も行番号もずれるので使わない
    return list(zip(starts, "".join(out).split("\n")))


class Checker:
    def __init__(self, path: Path, today: dt.date, stale_days: dict):
        self.path = path
        self.today = today
        self.stale_days = stale_days
        self.findings: list[dict] = []
        self.skipped: list[dict] = []
        self.source_urls: list[dict] = []

    def add(self, stage: int, code: str, line: int | None, message: str) -> None:
        self.findings.append({"stage": stage, "severity": SEVERITY[stage], "code": code, "line": line,
                              "message": message, "fix": FIX[code]})

    def skip(self, stage: int, reason: str, undecided: bool = False) -> None:
        """undecided は、対象外にしたのではなく、書式の不備か番号の重複で判定できなかった回."""
        self.skipped.append({"stage": stage, "reason": reason, "undecided": undecided})

    # --- 構造 -------------------------------------------------------------

    def split(self, lines):
        if not lines or lines[0][1].rstrip() != "---":
            return None, None, "frontmatter が無い（1 行目が --- でない）"
        close = next((i for i in range(1, len(lines)) if lines[i][1].rstrip() == "---"), None)
        if close is None:
            return None, None, "frontmatter が閉じていない（2 つ目の --- が無い）"
        fm = lines[1:close]
        sections: dict[str, list] = {}
        heads: dict[str, list[int]] = {}
        current = None
        for no, line in lines[close + 1:]:
            if line.startswith("## "):
                current = line[3:].rstrip()
                heads.setdefault(current, []).append(no)
                sections[current] = []
                continue
            if current is not None:
                sections[current].append((no, line))
                if current == "参照ソース":
                    # 段 4 は curl で LLM が回す。コメントを除いた後の URL を渡し、前処理を 2 か所に書かない
                    self.source_urls += [{"line": no, **u} for u in find_urls(line)]
        for name in REQUIRED_SECTIONS:
            found = heads.get(name, [])
            if not found:
                return None, None, f"「## {name}」の見出しが無い"
            if len(found) > 1:
                return None, None, f"「## {name}」の見出しが {len(found)} つある（{', '.join(map(str, found))} 行目）"
        return fm, {name: (heads[name][0], sections[name]) for name in REQUIRED_SECTIONS}, None

    # --- 段 1: 表 -----------------------------------------------------------

    def parse_table(self, head_line: int, lines, kind: str):
        body = [(no, line) for no, line in lines if line.strip()]
        header_idx = next((i for i, (_, line) in enumerate(body) if line.lstrip().startswith("|")), None)
        label = "仕様表" if kind == "spec" else "Open Questions 台帳"
        # 段 2・3 が使う OQ# は、表の形が崩れた行からも前方一致で拾う（ヘッダの欠落で参照が連鎖して切れないように）
        loose_ids = [(int(m.group(1)), no) for no, line in body if kind == "oq" and (m := LOOSE_OQ_RE.match(line))]
        if header_idx is None:
            self.add(1, "schema.header", head_line, f"{label}のヘッダ行が無い")
            for no, _ in body:
                self.add(1, "schema.row", no, f"{label}の行の形に一致しない")
            return [], head_line, loose_ids
        for no, _ in body[:header_idx]:
            self.add(1, "schema.row", no, f"{label}のヘッダより前に表の外の行がある")
        header_no, header = body[header_idx]
        cells = [c.strip() for c in header.strip().strip("|").split("|")]
        if kind == "spec":
            if cells == SPEC_HEADER6:
                patterns = [RE["spec6"]]
            elif cells == SPEC_HEADER4:
                patterns = [RE["spec4"]]
            else:
                self.add(1, "schema.header", header_no, f"仕様表のヘッダが 6 列・旧 4 列のどちらでもない: {cells}")
                patterns = [RE["spec6"], RE["spec4"]]
        else:
            patterns = [RE["oq"]]
            if cells != OQ_HEADER:
                self.add(1, "schema.header", header_no, f"Open Questions 台帳のヘッダが定義と違う: {cells}")
        rest = body[header_idx + 1:]
        if rest and SEPARATOR_RE.match(rest[0][1].strip()):
            sep_no, sep = rest[0]
            if sep.strip().count("|") - 1 != len(cells):
                self.add(1, "schema.separator", sep_no, "区切り行のセル数がヘッダと違う")
            rest = rest[1:]
        else:
            self.add(1, "schema.separator", header_no, "ヘッダの次に区切り行が無い")
        rows = []
        for no, line in rest:
            m = next((p.match(line) for p in patterns if p.match(line)), None)
            if m is None:
                self.add(1, "schema.row", no, f"{label}の行の形に一致しない: {line.strip()}")
                continue
            if kind == "spec":
                g = m.groups()
                row = ({"item": g[0], "label": g[2], "phase": g[3], "since": g[5], "line": no} if len(g) == 6
                       else {"item": g[0], "label": g[2], "phase": "-", "since": g[3], "line": no})
            else:
                row = {"id": int(m.group(1)), "status": m.group(3), "rel_d": ids(m.group(4), "D"),
                       "since": m.group(5), "line": no}
            if to_date(row["since"]) is None:
                self.add(1, "schema.date", no, f"since が暦として成り立たない: {row['since']}")
                row["since"] = None
            rows.append(row)
        if kind == "spec":
            seen: dict[str, int] = {}
            for row in rows:
                if row["item"] in seen:
                    self.add(1, "schema.dup_item", row["line"],
                             f"項目「{row['item']}」が {seen[row['item']]} 行目と重複している")
                else:
                    seen[row["item"]] = row["line"]
        return rows, header_no, loose_ids

    # --- 段 1: Decision log ------------------------------------------------

    def parse_decisions(self, lines):
        entries = []
        entry = None

        def close():
            if entry is None:
                return
            order = entry["order"]
            if order not in (DEC_KEYS, DEC_KEYS + [DEC_OPTIONAL]):
                missing = [k for k in DEC_KEYS if k not in order]
                detail = f"無い: {', '.join(missing)}" if missing else f"順序が違う: {', '.join(order)}"
                self.add(1, "schema.dec_order", entry["line"], f"D{entry['id']} の bullet が 4 節の形でない（{detail}）"
                         if entry["id"] is not None else f"Decision の bullet が 4 節の形でない（{detail}）")

        for no, line in lines:
            if not line.strip():
                continue
            # `###D2:` のように空白を欠いた見出しも新しいエントリとして始める（前の Decision に bullet を混ぜない）
            if line.startswith("###") and not line.startswith("####"):
                close()
                loose = LOOSE_D_RE.match(line)
                head = RE["dec_head"].match(line)
                entry = {"id": int(loose.group(1)) if loose else None, "line": no, "valid_head": bool(head),
                         "title": head.group(2) if head else None, "targets": [], "order": [], "date": None,
                         "rel_oq": None, "basis": [], "children": [], "parent": None}
                if not head:
                    self.add(1, "schema.dec_heading", no, f"Decision の見出しの形に一致しない: {line.strip()}")
                else:
                    review = RE["dec_review_head"].match(line)
                    if review:
                        entry["targets"] = [int(t) for t in REVIEW_TARGET_RE.findall(review.group(2))]
                entries.append(entry)
                continue
            if entry is None:
                self.add(1, "schema.dec_line", no, f"最初の Decision の見出しより前に行がある: {line.strip()}")
                continue
            if line.startswith("- "):
                key = next((k for k in DEC_KEYS + [DEC_OPTIONAL] if line.startswith(f"- {k}:")), None)
                entry["parent"] = key
                if key is None:
                    self.add(1, "schema.dec_bullet", no, f"bullet のキーが 4 節の 7 種のどれでもない: {line.strip()}")
                    continue
                entry["order"].append(key)
                m = RE[key].match(line)
                if m is None:
                    self.add(1, "schema.dec_value", no, f"「{key}」の値の形に一致しない: {line.strip()}")
                    if key == "根拠":
                        # 段 8 は段 1 の Critical があっても回すので、形の崩れた 根拠 の引用も見る
                        entry["basis"].append((no, line[len("- 根拠:"):]))
                    continue
                if key == "日付":
                    entry["date"] = m.group(1)
                    if to_date(m.group(1)) is None:
                        self.add(1, "schema.date", no, f"日付が暦として成り立たない: {m.group(1)}")
                        entry["date"] = None
                elif key == "関連 OQ":
                    entry["rel_oq"] = ids(m.group(1), "OQ")
                elif key == "根拠":
                    entry["basis"].append((no, m.group(1)))
                continue
            if RE["dec_child"].match(line):
                if not entry["order"]:
                    self.add(1, "schema.dec_child_pos", no, "子 bullet が見出しと 日付 の間にある")
                    # 位置が誤っていても段 8 の前提の検査からは外さない（check-rules 段 8: 子 bullet の位置は問わない）
                    entry["children"].append((no, line, None))
                    continue
                # 親は直前の bullet。未知のキーの下の子を手前の 根拠 に数えない（check-rules 段 8: 根拠の範囲は次の bullet の手前まで）
                parent = entry["parent"]
                entry["children"].append((no, line, parent))
                if parent == "根拠":
                    entry["basis"].append((no, line))
                continue
            self.add(1, "schema.dec_line", no, f"見出し・bullet・子 bullet のどれでもない行: {line.strip()}")
        close()
        return entries

    # --- 段 1: frontmatter -------------------------------------------------

    def parse_frontmatter(self, fm):
        st = [(no, line) for no, line in fm if line.startswith("spec_table:")]
        fb = [(no, line) for no, line in fm if line.startswith("spec_table_frozen_by:")]
        cp = [(no, line) for no, line in fm if line.startswith("current_phase:")]
        lu = [line for _, line in fm if line.startswith("last_updated:")]
        state = {"freeze_declared": bool(st or fb), "frozen_by": None, "current_phase": None, "last_updated": None}
        if st or fb:
            bad = [no for no, line in st if not RE["fm_spec_table"].match(line)]
            bad += [no for no, line in fb if not RE["fm_frozen_by"].match(line)]
            if len(st) != 1 or len(fb) != 1:
                self.add(1, "schema.freeze", (st or fb)[0][0], "凍結の 2 行（spec_table / spec_table_frozen_by）が対になっていない")
            elif bad:
                for no in bad:
                    self.add(1, "schema.freeze", no, "凍結の行が 10 節の形に一致しない")
            else:
                state["frozen_by"] = int(RE["fm_frozen_by"].match(fb[0][1]).group(1))
        for no, line in cp:
            m = RE["fm_current_phase"].match(line)
            if len(cp) > 1:
                self.add(1, "schema.phase", no, f"current_phase の行が {len(cp)} 行ある")
            elif m is None:
                self.add(1, "schema.phase", no, f"current_phase が 10 節の形に一致しない: {line.strip()}")
            else:
                state["current_phase"] = int(m.group(1))
        state["last_updated_lines"] = len(lu)
        if len(lu) == 1:
            m = LAST_UPDATED_RE.match(lu[0])
            state["last_updated"] = to_date(m.group(1)) if m else None
        return state

    # --- 全体 -------------------------------------------------------------

    def run(self, text: str) -> dict:
        lines = strip_comments(text)
        fm, sections, error = self.split(lines)
        if error:
            is_fm = error.startswith("frontmatter")
            self.add(1, "parse.frontmatter" if is_fm else "parse.section", 1 if is_fm else None, error)
            return self.result(parsed=False, stages=[1], active=None, freeze=None)

        state = self.parse_frontmatter(fm)
        spec_rows, _, _ = self.parse_table(sections["仕様"][0], sections["仕様"][1], "spec")
        oq_rows, oq_header, oq_loose = self.parse_table(sections["Open Questions"][0], sections["Open Questions"][1], "oq")
        entries = self.parse_decisions(sections["Decision log"][1])

        # 段 2（ID の拾い方と理由は LOOSE_OQ_RE の定義の上）
        self.check_numbering("OQ", oq_loose, oq_header)
        dup_d = self.check_numbering("D", [(e["id"], e["line"]) for e in entries if e["id"] is not None],
                                     sections["Decision log"][0])
        d_ids = {e["id"] for e in entries if e["id"] is not None}
        oq_ids = {i for i, _ in oq_loose}

        edges, freeze_valid = self.check_xref(oq_rows, oq_ids, entries, d_ids, state)
        self.check_oq_status(oq_rows)
        self.check_stale(spec_rows, state, freeze_valid, entries, dup_d)
        self.check_last_updated(state, spec_rows, oq_rows, entries)
        active = self.check_reviews(entries, edges, dup_d)
        freeze = {"declared": state["freeze_declared"], "valid": freeze_valid, "decision": state["frozen_by"]}
        return self.result(parsed=True, stages=list(STAGES), active=active, freeze=freeze)

    def result(self, parsed: bool, stages: list[int], active, freeze) -> dict:
        counts = {"Critical": 0, "Warning": 0, "Info": 0}
        by_stage = {str(s): 0 for s in stages}
        for f in self.findings:
            counts[f["severity"]] += 1
            by_stage[str(f["stage"])] = by_stage.get(str(f["stage"]), 0) + 1
        return {"path": str(self.path), "today": self.today.isoformat(), "parsed": parsed, "stages_run": stages,
                "stale_days": self.stale_days, "counts": counts, "by_stage": by_stage, "findings": self.findings,
                "skipped": self.skipped, "freeze": freeze, "active_decisions": active,
                "source_urls": self.source_urls if parsed else None}

    # --- 段 2 -------------------------------------------------------------

    def check_numbering(self, prefix: str, found: list[tuple[int, int]], anchor: int) -> set[int]:
        where: dict[int, list[int]] = {}
        for i, no in found:
            where.setdefault(i, []).append(no)
        dups = {i for i, nos in where.items() if len(nos) > 1}
        for i in sorted(dups):
            self.add(2, "number.dup", where[i][0], f"{prefix}{i} が {len(where[i])} つある（{', '.join(map(str, where[i]))} 行目）")
        if where:
            # 欠番は範囲でまとめる。番号を 1 つずつ並べると、桁の大きい書き損じ（`OQ20261221`）で出力が膨らむ
            present = sorted(where)
            gaps, prev = [], 0
            for i in present:
                if i - prev in (2, 3):
                    gaps += [f"{prefix}{n}" for n in range(prev + 1, i)]
                elif i - prev > 3:
                    gaps.append(f"{prefix}{prev + 1}〜{prefix}{i - 1}")
                prev = i
            if gaps:
                shown = ", ".join(f"{prefix}{i}" for i in present[:20]) + (f" ほか {len(present) - 20} 件" if len(present) > 20 else "")
                self.add(2, "number.gap", anchor, f"{', '.join(gaps[:20])}{f' ほか {len(gaps) - 20} 件' if len(gaps) > 20 else ''} が欠番（{shown} は存在）")
        return dups

    # --- 段 3 -------------------------------------------------------------

    def check_xref(self, oq_rows, oq_ids, entries, d_ids, state):
        # 見出しから D# を取れないエントリは段 1 が既に Critical にしており、参照の主語を書けないので見ない
        entries = [e for e in entries if e["id"] is not None]
        for e in entries:
            # 同じ参照を 2 回書いても指摘は 1 件にする
            for oq in dict.fromkeys(e["rel_oq"] or []):
                if oq not in oq_ids:
                    self.add(3, "xref.missing", e["line"], f"D{e['id']} が参照する OQ{oq} が存在しない")
                    continue
                rows = [r for r in oq_rows if r["id"] == oq]
                if rows and not any(r["status"] == "closed" and e["id"] in r["rel_d"] for r in rows):
                    r = rows[0]
                    lists = "挙げている" if e["id"] in r["rel_d"] else "挙げていない"
                    self.add(3, "xref.oneway", e["line"],
                             f"D{e['id']} は OQ{oq} を閉じたとしているが、OQ{oq} は status が {r['status']} で、関連 D# に D{e['id']} を{lists}")
        for r in oq_rows:
            for d in dict.fromkeys(r["rel_d"]):
                if d not in d_ids:
                    self.add(3, "xref.missing", r["line"], f"OQ{r['id']} が参照する D{d} が存在しない")
                    continue
                cands = [e for e in entries if e["id"] == d and e["rel_oq"] is not None]
                if cands and not any(r["id"] in e["rel_oq"] for e in cands):
                    self.add(3, "xref.oneway", r["line"], f"OQ{r['id']} は D{d} を挙げているが、D{d} の 関連 OQ に OQ{r['id']} が無い")
        freeze_valid = False
        if state["frozen_by"] is not None:
            if state["frozen_by"] in d_ids:
                freeze_valid = True
            else:
                self.add(3, "xref.freeze", None, f"spec_table_frozen_by の D{state['frozen_by']} が Decision log に無い（凍結の宣言を無効として扱う）")
        edges = []
        for e in entries:
            for m in e["targets"]:
                if m not in d_ids:
                    self.add(3, "xref.review_missing", e["line"], f"D{e['id']} の見出しが見直すとする D{m} が存在しない")
                elif m >= e["id"]:
                    self.add(3, "xref.review_order", e["line"], f"D{e['id']} の見出しが自分以上の番号の D{m} を見直すとしている")
                else:
                    edges.append((e["id"], m))
        return edges, freeze_valid

    # --- 段 5 -------------------------------------------------------------

    def check_oq_status(self, oq_rows):
        for r in oq_rows:
            if r["status"] == "closed" and not r["rel_d"]:
                self.add(5, "oq.closed_no_d", r["line"], f"OQ{r['id']} が closed なのに 関連 D# が -")
            elif r["status"] == "open" and r["rel_d"]:
                self.add(5, "oq.open_with_d", r["line"],
                         f"OQ{r['id']} が open なのに 関連 D# が入っている（{', '.join(f'D{d}' for d in r['rel_d'])}）")

    # --- 段 6 -------------------------------------------------------------

    def check_stale(self, spec_rows, state, freeze_valid, entries, dup_d):
        if freeze_valid:
            d = state["frozen_by"]
            self.skip(6, f"段 6（塩漬け判定）: skip（仕様表は凍結済み / D{d}）")
            entry = next((e for e in entries if e["id"] == d), None)
            frozen_on = to_date(entry["date"]) if entry else None
            if d in dup_d or frozen_on is None:
                self.skip(6, f"段 6（凍結後の更新）: skip（凍結の D{d} が重複しているか、日付を読めない）", undecided=True)
                return
            for r in spec_rows:
                since = to_date(r["since"])
                if since and since > frozen_on:
                    self.add(6, "stale.frozen_edit", r["line"],
                             f"「{r['item']}」の since {r['since']} が凍結の D{d}（{frozen_on.isoformat()}）より新しい")
            return
        n = self.stale_days["value"]
        cp = state["current_phase"]
        deferred = {"先送り": 0, "later": 0}
        for r in spec_rows:
            if r["label"] == "確定":
                continue
            if r["phase"] == "先送り":
                deferred["先送り"] += 1
                continue
            if cp is not None and r["phase"].startswith("P") and int(r["phase"][1:]) > cp:
                deferred["later"] += 1
                continue
            since = to_date(r["since"])
            if since is None:
                continue
            days = (self.today - since).days
            if days > n:
                self.add(6, "stale.label", r["line"], f"「{r['item']}」が {r['label']} のまま {days} 日（閾値 {n} 日）")
        total = deferred["先送り"] + deferred["later"]
        if total:
            detail = f"先送り {deferred['先送り']}"
            if cp is not None:
                detail += f" / P{cp + 1} 以降 {deferred['later']}"
            self.skip(6, f"段 6: 先送りの {total} 行を対象外（{detail}）")

    # --- 段 7 -------------------------------------------------------------

    def check_last_updated(self, state, spec_rows, oq_rows, entries):
        lu = state["last_updated"]
        if state["last_updated_lines"] > 1:
            self.skip(7, f"段 7: skip（frontmatter の last_updated が {state['last_updated_lines']} 行ある）", undecided=True)
            return
        if lu is None:
            self.skip(7, "段 7: skip（frontmatter の last_updated が無いか、日付でない）", undecided=True)
            return
        dated = [(to_date(r["since"]), r["line"], "since") for r in spec_rows + oq_rows]
        dated += [(to_date(e["date"]), e["line"], "Decision の日付") for e in entries]
        dated = [d for d in dated if d[0] is not None]
        if not dated:
            return
        latest, line, kind = max(dated, key=lambda d: d[0])
        if lu < latest:
            self.add(7, "lu.stale", line,
                     f"last_updated が {lu.isoformat()} だが、ファイル内の最新の{kind}は {latest.isoformat()}（{line} 行目）")

    # --- 段 8 と今も有効な決定 --------------------------------------------

    def check_reviews(self, entries, edges, dup_d):
        reviewers: dict[int, list[int]] = {}
        for n, m in edges:
            # 重複した D# は、見直した側としても見直された側としても数えない（どちらのエントリか決まらない）
            if n not in dup_d and m not in dup_d:
                reviewers.setdefault(m, []).append(n)
        reviewed = set(reviewers)
        for e in entries:
            k = e["id"]
            if k is None or k in reviewed:
                continue
            own = {m for n, m in edges if n == k}
            reported: set[int] = set()
            for no, text in e["basis"]:
                for cite in CITE_RE.findall(text):
                    m = int(cite)
                    if m in reported or m not in reviewers:
                        continue
                    prior = sorted(n for n in reviewers[m] if n < k)
                    # 前に見直しが無い（D<m> と最初の見直しの間・最初の見直しの当人）か、見出しが先行する見直しを
                    # すべて挙げている（check-rules 段 8）なら、書いた時点の D<m> の扱いを踏まえている
                    if not prior or set(prior) <= own:
                        continue
                    reported.add(m)
                    self.add(8, "review.cited", no,
                             f"D{k} の根拠が D{m} を引いているが、D{m} は {', '.join(f'D{n}' for n in prior)} で見直されている")
            for no, line, _ in e["children"]:
                if not PREMISE_START_RE.match(line):
                    continue
                m = RE["dec_premise"].match(line)
                if m is None or m.group(2).strip() in NO_SOURCE:
                    self.add(8, "premise.no_source", no, f"D{k} の前提に出典が無い: {line.strip()}")
        # 見出しが壊れた Decision も、番号が取れれば見直されていない決定として並べる（title は null）
        heads = [e for e in entries if e["id"] is not None]
        items = [{"id": e["id"], "title": e["title"], "date": e["date"], "line": e["line"]}
                 for e in sorted(heads, key=lambda e: e["id"])
                 if e["id"] not in dup_d and e["id"] not in reviewed]
        return {"total": len({e["id"] for e in entries if e["id"] is not None}),
                "excluded_duplicates": sorted(dup_d), "items": items}


def load_stale_days(path: Path, repo_root: str | None) -> dict:
    if repo_root:
        root = Path(repo_root)
    else:
        # symlink を辿らずに判定する（辿ると、共有の dir へのリンクで別の repo の設定を読む）。`..` だけは畳む
        p = Path(os.path.abspath(path))
        if p.parent.name != "living-specs" or p.parent.parent.name != ".claude":
            return {"value": DEFAULT_STALE_DAYS, "source": "既定（living spec が .claude/living-specs/ の下に無く、repo を決められない）"}
        root = p.parent.parent.parent
    config = root / ".claude" / "doc-freshness.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"value": DEFAULT_STALE_DAYS, "source": f"既定（{config} が無い）"}
    except (OSError, ValueError):
        return {"value": DEFAULT_STALE_DAYS, "source": f"既定（{config} を読めない）"}
    target = data.get("thresholds", {}).get("target") if isinstance(data, dict) and isinstance(data.get("thresholds"), dict) else None
    if isinstance(target, int) and not isinstance(target, bool) and target > 0:
        return {"value": target, "source": str(config)}
    return {"value": DEFAULT_STALE_DAYS, "source": f"既定（{config} の thresholds.target が正の整数でない）"}


def check(path: Path, today: dt.date | None = None, repo_root: str | None = None) -> dict:
    """1 本の living spec を判定する（hub.py から import して呼ぶための入口）. 読めなければ InputError."""
    if not path.is_file():
        raise InputError(f"ファイルが無い: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")  # 先頭の BOM で frontmatter を見失わない
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"読めない: {path}: {e}") from e
    checker = Checker(path, today or dt.date.today(), load_stale_days(path, repo_root))
    return checker.run(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="living spec の機械判定（maintain の段 1-3・5-8）")
    parser.add_argument("path", help="living spec のファイル")
    parser.add_argument("--today", help="今日の日付（YYYY-MM-DD。段 6 の経過日数に使う）")
    parser.add_argument("--repo-root", help="段 6 の閾値を読む repo（既定は .claude/living-specs/ の 2 つ上）")
    args = parser.parse_args(argv)
    today = None
    if args.today is not None:
        today = to_date(args.today) if DATE_ARG_RE.match(args.today) else None
        if today is None:
            parser.error(f"--today が YYYY-MM-DD の日付でない: {args.today}")
    try:
        result = check(Path(args.path), today, args.repo_root)
        # stdout の符号化によらず UTF-8 で書く（書けない回も 4 に落とし、契約の外の exit 1 を出さない）
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        sys.stdout.flush()
    except InputError as e:
        print(f"ls_check: {e}", file=sys.stderr)
        return 3
    except Exception as e:  # 想定外の失敗を「問題なし」と取り違えさせない
        print(f"ls_check: 想定外の失敗: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
