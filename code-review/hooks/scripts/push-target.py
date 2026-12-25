#!/usr/bin/env python3
"""Bash のコマンド文字列から git push を探し、push する作業ツリーを出す（unreviewed-fix-guard.sh が呼ぶ / #637）.

stdin にコマンド、argv[1] に hook の cwd を受け、push なら `push\t<作業ツリーの絶対パス>` を 1 行出す。
push でなければ何も出さない。判定は字句の近似で、迷う形は push と見なさない側（ガードを止めない側）に倒す。

近似の手順と、それぞれが防いでいる取り違え（#637 のセルフレビューで実測した形）:
- heredoc の本文を外す（コミットや PR の本文に書いた push を push と読まない）。`<<\\EOF` も区切りに数え、
  here-string の `<<<` は heredoc に数えない。本文の行末の `\\` はつながない（bash も引用付きの heredoc ではつながない）
- 行末の `\\` の継続行をつなぐ（`git push \\` の次の行の `--dry-run` を別のコマンドと読まない）
- 引用は目印に置き換え、コメントを外す（`echo "git push"`、`# push する`）。引用の中身は cd と `-C` の
  パスを解くときだけ戻す。`$` やバッククォートを含む中身は解けないので、その push 先は決めずに何も出さない
- `;` `&&` `||` `|` `&` 改行 `(` `)` `{` `}` でコマンドに分け、push の引数はそのコマンドの中だけで見る
  （`git push | tail -n 20` の `-n` を --dry-run と読まない）。`-nv` のようにまとめた短いオプションと、
  `:<branch>` の削除の refspec も dry-run・削除として外す
- コマンドの先頭の `git` は、前に `timeout 120` `env X=1` `if` `!` などが付いていても拾う（語の境界で探す）。
  前に TEXT_COMMANDS（`echo` `rg` など）があれば、git は引数なので拾わない（`timeout 5 echo git push` / #647）。
  ほかの語は、一覧に無いコマンド（`op run --`）や変数（`$SUDO`）でも拾う
- 作業ツリーは `cd`（`pushd`）と `git -C` を積み上げて決める。`~` を展開し、`( … )` の中の cd は `)` で戻す
"""
import os
import re
import sys

HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(?:\\|['\"])?([A-Za-z_][A-Za-z0-9_]*)")
# 選択肢が重ならないようにする（`-C x` に両方が合うと、push で終わらない長い列でバックトラックが指数的に増える）
GIT_PUSH = re.compile(r"(?:^|[\s!{(;])(?:\S*/)?git\s+((?:-[Cc]\s+\S+\s+|--?(?![Cc]\s)\S+\s+)*)push(?=\s|$)")
CD = re.compile(r"^\s*(?:cd|pushd)(?:\s+--)?(?:\s+([^\s<>&|]+))?(?:\s|$)")
SPLIT = re.compile(r"(\|\||&&|[;|&\n(){}])")
MARK = re.compile(r"\x00(\d+)\x00")
# 引数を実行しないコマンド。前にこれがあれば、後ろの git push は引数
TEXT_COMMANDS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "ack", "gh", "man", "which", "type"}


def strip_heredocs(text):
    out, term = [], None
    for line in text.split("\n"):
        if term is not None:
            if line.strip() == term:
                term = None
            continue
        out.append(line)
        m = HEREDOC.search(line)
        if m:
            term = m.group(1)
    return "\n".join(out)


def mark_quotes_and_strip_comments(text, quoted):
    # 引用を `\x00<番号>\x00` に置き換え、中身を quoted に積む（解けない中身は None）。閉じていない引用は None を返す
    res, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            res.append(text[i + 1] if text[i + 1] not in " \t\n" else " ")
            i += 2
            continue
        if c in "'\"":
            j = i + 1
            while j < n and text[j] != c:
                # `"…"` の中だけ `\` が次の 1 文字を外す（`"C:\\"` の閉じ引用符は `\` の直後でも閉じる）
                j += 2 if c == '"' and text[j] == "\\" else 1
            if j >= n:
                return None
            body = text[i + 1:j]
            # 印は行の変異をすべて外すので、等価でない `and` → `or`（`"…"` の中身をすべて None にする）だけを印の無い行に分ける
            unsafe = "$" in body or "`" in body  # mutation-ok: None にする範囲を狭めても、`$` やバッククォートを含むパスは resolve が捨てるので結果は同じ
            quoted.append(None if (c == '"'  # mutation-ok: `!=` にしても同上
                                   and unsafe) else body)
            res.append("\x00%d\x00" % (len(quoted) - 1))
            i = j + 1
            continue
        if c == "#" and (i == 0 or text[i - 1] in " \t\n;&|("):
            j = text.find("\n", i)
            # `j < 0` と書くと `<=` の変異が等価で生き残る（j は 0 にならない）。印は同じ行の等価でない変異まで外すので、-1 と比べる
            i = n if j == -1 else j
            continue
        res.append(c)
        i += 1
    return "".join(res)


def unquote(word, quoted):
    # 目印を中身に戻す。解けない中身を含めば None
    parts, pos = [], 0
    for m in MARK.finditer(word):
        body = quoted[int(m.group(1))]
        if body is None:
            return None
        parts.append(word[pos:m.start()])
        parts.append(body)
        pos = m.end()
    parts.append(word[pos:])
    return "".join(parts)


def resolve(base, arg, quoted):
    if base is None:
        return None
    path = unquote(arg, quoted)
    if path is None or "$" in path or "`" in path:
        return None
    return os.path.normpath(os.path.join(base, os.path.expanduser(path)))


def is_argument(lead):
    return any(os.path.basename(word) in TEXT_COMMANDS for word in lead.split())


def is_dry_run_or_delete(args):
    for a in args:
        if a in ("--dry-run", "--delete") or a.startswith(":"):
            return True
        if a.startswith("-") and not a.startswith("--") and ("n" in a[1:] or "d" in a[1:]):
            return True
    return False


def main():
    text = sys.stdin.read()
    cwd = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else os.getcwd()
    text = strip_heredocs(text).replace("\\\n", " ")
    quoted = []
    text = mark_quotes_and_strip_comments(text, quoted)
    if text is None:
        return
    here, stack = cwd, []
    for part in SPLIT.split(text):
        if part == "(":
            stack.append(here)
            continue  # mutation-ok: 抜けなくても、下の区切りの判定が同じ「(」を読み飛ばす
        if part == ")":
            here = stack.pop() if stack else here
            continue  # mutation-ok: 抜けなくても、下の区切りの判定が同じ「)」を読み飛ばす
        if SPLIT.fullmatch(part or "x"):  # mutation-ok: 区切りだけの部分は CD にも GIT_PUSH にも合わず、下の `if not m` が読み飛ばす
            continue  # mutation-ok: 同上
        m = CD.match(part)
        if m:
            here = resolve(here, m.group(1), quoted) if m.group(1) else os.path.expanduser("~")
            continue
        m = GIT_PUSH.search(part)
        if not m or is_argument(part[:m.start()]):
            continue
        if is_dry_run_or_delete(part[m.end():].split()):
            continue
        target, opts = here, m.group(1).split()
        for k, opt in enumerate(opts[:-1]):
            if opt == "-C":
                target = resolve(target, opts[k + 1], quoted)
        if target is None:
            return
        print("push\t" + target)
        return


if __name__ == "__main__":
    main()
