#!/usr/bin/env python3
"""Bash のコマンド文字列から git push か git commit を探し、その作業ツリーを出す（#637・#791）.

unreviewed-fix-guard.sh が push に、external-id-reminder.sh が commit に使う。

stdin にコマンド、argv[1] に hook の cwd、argv[2] に `push`（既定）か `commit` を受け、該当すれば
`<push か commit>\t<作業ツリーの絶対パス>` を出す。push は最初の 1 件だけ、commit はパスごとに 1 行。
該当しなければ何も出さない。以下の push の説明は commit にも当たる。
commit で該当から除くのは `--dry-run` 付きだけ（push で除く `-n` や削除の形は見ない）。commit では、`--git-dir`・`--work-tree`
付きと、GIT_DIR・GIT_WORK_TREE を前置きか先行する export で渡した形、`env -C`・`sudo -D` などを前に置いた形は、作業ツリーを
決めずに飛ばす。
判定は字句の近似で、迷う形は push と見なさない側（ガードを止めない側）に倒す。

近似の手順と、それぞれが防いでいる取り違え（#637 のセルフレビューで実測した形）:
- heredoc の本文を外す（コミットや PR の本文に書いた push を push と読まない）。`<<\\EOF` も区切りに数え、
  here-string の `<<<` は heredoc に数えない。`$( )` の中では、終わりの行に閉じ括弧が続く形（`EOF)"`）も
  終わりと読む。本文の行末の `\\` はつながない（bash も引用付きの heredoc ではつながない）
- 行末の `\\` の継続行をつなぐ（`git push \\` の次の行の `--dry-run` を別のコマンドと読まない）
- 引用・コメント・`(( ))`・`$(( ))` の中の `<<` は heredoc に数えない（`let x=1<<n`・`$[1<<n]`・`a[1<<n]` は、右辺が数字の
  ときだけ除く）。`"$( … )"` の中の引用は、外側の引用を閉じない
- 引用は目印に置き換え、コメントを外す（`echo "git push"`、`# push する`）。引用の中身は cd と `-C` の
  パスを解くときだけ戻す。`$` やバッククォートを含む中身は解けないので、その push 先は決めずに何も出さない
- `;` `&&` `||` `|` `&` 改行 `(` `)` `{` `}` でコマンドに分け、push の引数はそのコマンドの中だけで見る
  （`git push | tail -n 20` の `-n` を --dry-run と読まない）。`-nv` のようにまとめた短いオプションと、
  `:<branch>` の削除の refspec も dry-run・削除として外す
- コマンドの先頭の `git` は、前に `timeout 120` `env X=1` `if` `!` などが付いていても拾う（語の境界で探す）。
  前に TEXT_COMMANDS（`echo` `rg` など）があれば、git は引数なので拾わない（`timeout 5 echo git push` / #647）。
  ほかの語は、一覧に無いコマンド（`op run --`）や変数（`$SUDO`）でも拾う
- 作業ツリーは `cd`（`pushd`）と `git -C` を積み上げて決める。`~` を展開し、`( … )` の中の cd は `)` で戻す。
  `popd` は積んだ dir へ戻す。`cd -`・引数なしの `pushd`・戻り先の分からない `popd` は決められない形として扱い、後の絶対パスの
  移動で決め直す
"""
import os
import re
import sys

# 選択肢が重ならないようにする（`-C x` に両方が合うと、push で終わらない長い列でバックトラックが指数的に増える）
GIT_CALL = r"(?:^|[\s!{(;])(?:\S*/)?git\s+((?:-[Cc]\s+\S+\s+|--?(?![Cc]\s)\S+\s+)*)%s(?=\s|$)"
GIT_CALLS = {"push": re.compile(GIT_CALL % "push"), "commit": re.compile(GIT_CALL % "commit")}
CD = re.compile(r"^\s*(?:(?:builtin|command|if|elif|while|until|then|do|else|!)\s+)*(cd|pushd|popd)(?:\s+-[LPe@]+)*(?:\s+--)?(?:\s+([^\s<>&|]+))?(?:\s|$)")
SPLIT = re.compile(r"(\|\||&&|[;|&\n(){}])")
MARK = re.compile(r"\x00(\d+)\x00")
# 後ろのコマンドにも効く設定。単独の `GIT_DIR=x` は export されないので数えない
GIT_EXPORT = re.compile(r"^\s*(?:export|(?:declare|typeset)\s+-\w*x\w*)\s(?:.*\s)?GIT_(?:DIR|WORK_TREE)(?:[=\s]|$)")
GIT_UNSET = re.compile(r"^\s*unset\s(?:.*\s)?GIT_(?:DIR|WORK_TREE)(?:\s|$)")
GIT_ENV = re.compile(r"(?:^|\s)GIT_(?:DIR|WORK_TREE)=")
# git を別のディレクトリで動かす前置き
LEAD_CHDIR = re.compile(r"(?:^|\s)(?:(?:\S*/)?(?:env|sudo|doas)\s(?:.*\s)?(?:-[CD]|--chdir)|direnv\s+exec\s)")
# 引数を実行しないコマンド。前にこれがあれば、後ろの git push は引数
TEXT_COMMANDS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "ack", "gh", "man", "which", "type"}


def heredoc_word(text, i):
    # `<<` の直後から区切りの語を読む。語が無いか、数字で始まる（`1<<2` のシフト）なら None
    if text.startswith("-", i):
        i += 1
    while text[i:i + 1] in (" ", "\t"):
        i += 1
    word, n = "", len(text)
    while i < n and text[i] not in " \t\n;&|<>()":
        if text[i] in "'\"":
            j = text.find(text[i], i + 1)
            if j == -1:
                raise ValueError("unclosed quote")
            word, i = word + text[i + 1:j], j + 1
        elif text[i] == "\\":
            word, i = word + text[i + 1:i + 2], i + 2
        else:
            word, i = word + text[i], i + 1
    return (None if not word or word[0].isdigit() else word), i


def skip_heredocs(text, i, pending):
    # 改行の直後の i から、積んだ heredoc の本文を順に飛ばし、続きの位置を返す
    for term, inner in pending:
        while i < len(text):
            end = text.find("\n", i)
            end = len(text) if end == -1 else end
            line = text[i:end]
            if inner and line.lstrip().startswith(term + ")"):
                return end - len(line.lstrip()) + len(term)
            i = end + 1
            # 改行が CRLF だと、区切りの語にも行にも `\r` が付く
            if line.strip() == term.strip():
                break
    return i


def arithmetic_end(text, i):
    # i の `((` が算術式なら、閉じる `))` の次の位置を返す。入れ子の括弧（`((a); b)`）なら None
    depth = 0
    for j in range(i, len(text)):
        depth += {"(": 1, ")": -1}.get(text[j], 0)
        if j > i and depth == 1 and text[j] == ")":
            return j + 2 if text[j + 1:j + 2] == ")" else None
    return None


def closing_quote(text, i, ansi):
    # i で開いた引用の、閉じる位置を返す。`"…"` と `$'…'` の中だけ `\` が次の 1 文字を外す
    # （`"C:\\"` の閉じ引用符は `\` の直後でも閉じる）
    c, j = text[i], i + 1
    while j < len(text) and text[j] != c:
        if (c == '"' or ansi) and text[j] == "\\":
            j += 2
        elif c == '"' and text.startswith("$(", j):
            j = (text.startswith("((", j + 1) and arithmetic_end(text, j + 1)) or scan(text, j + 2, [], True)[1]
        else:
            j += 1
    if j >= len(text):
        raise ValueError("unclosed quote")
    return j


def scan(text, i, quoted, nested):
    """heredoc の本文・コメントを外し、引用を `\x00<番号>\x00` に置き換えた文字列と、読み終えた位置を返す.

    引用の中身は quoted に積む（解けない中身は None）。閉じていない引用は ValueError。
    nested は `"$( … )"` の中を読む回で、対応する `)` の次で終わる。
    引用・コメント・算術式の中の `<<` を heredoc と読まないよう、全部を 1 回の走査で見る。
    """
    res, opened, pending, n = [], [], [], len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            res.append(text[i + 1] if text[i + 1] not in " \t\n" else " ")
            i += 2
        elif c in "'\"":
            # `$'…'` は `$` が残るので、パスとしては resolve が捨てる
            j = closing_quote(text, i, c == "'" and res[-1:] == ["$"])
            body = text[i + 1:j]
            # 印は行の変異をすべて外すので、等価でない `and` → `or`（`"…"` の中身をすべて None にする）だけを印の無い行に分ける
            unsafe = "$" in body or "`" in body  # mutation-ok: None にする範囲を狭めても、`$` やバッククォートを含むパスは resolve が捨てるので結果は同じ
            quoted.append(None if (c == '"'  # mutation-ok: `!=` にしても同上
                                   and unsafe) else body)
            res.append("\x00%d\x00" % (len(quoted) - 1))
            i = j + 1
        elif c == "#" and (i == 0 or text[i - 1] in " \t\n;&|("):
            j = text.find("\n", i)
            # `j < 0` と書くと `<=` の変異が等価で生き残る（j は 0 にならない）。印は同じ行の等価でない変異まで外すので、-1 と比べる
            i = n if j == -1 else j
        elif text.startswith("((", i) and arithmetic_end(text, i):
            res.append("0")
            i = arithmetic_end(text, i)
        elif text.startswith("<<<", i):
            res.append("<<<")
            i += 3
        elif text.startswith("<<", i):
            word, i = heredoc_word(text, i + 2)
            if word:
                pending.append((word, nested or True in opened))
            res.append(" ")
        elif c == "\n":
            res.append(c)
            i = skip_heredocs(text, i + 1, pending)
            pending = []
        else:
            if c == "(":
                opened.append(text[i - 1:i] == "$")
            elif c == ")" and opened:
                opened.pop()
            elif c == ")" and nested:
                return "".join(res), i + 1
            res.append(c)
            i += 1
    if nested:
        raise ValueError("unclosed substitution")
    return "".join(res), i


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
    path = unquote(arg, quoted)
    if path is None or "$" in path or "`" in path:
        return None
    path = os.path.expanduser(path)
    if base is None and not os.path.isabs(path):
        return None
    return os.path.normpath(os.path.join(base or "/", path))


def is_argument(lead):
    return any(os.path.basename(word) in TEXT_COMMANDS for word in lead.split())


def is_push_dry_run_or_delete(args):
    for a in args:
        if a in ("--dry-run", "--delete") or a.startswith(":"):
            return True
        if a.startswith("-") and not a.startswith("--") and ("n" in a[1:] or "d" in a[1:]):
            return True
    return False


def directory_after(here, dirs, m, quoted):
    # cd / pushd / popd の後の作業ツリー。分からなければ None。dirs は pushd で積んだ dir
    cmd, arg = m.group(1), m.group(2)
    if cmd == "popd":
        return dirs.pop() if dirs and not arg else None
    if cmd == "pushd":
        dirs.append(here)
    if arg == "-" or (cmd == "pushd" and not arg):
        return None
    return resolve(here, arg, quoted) if arg else os.path.expanduser("~")


def targets(text, cwd, sub):
    """該当する呼び出しごとに作業ツリーを返す（決められない呼び出しは None）."""
    quoted = []
    try:
        text = scan(text, 0, quoted, False)[0]
    except (ValueError, RecursionError):
        return
    here, dirs, stack, exported = cwd, [], [], False
    for part in SPLIT.split(text):
        if part == "(":
            stack.append((here, list(dirs), exported))
            continue  # mutation-ok: 抜けなくても、下の区切りの判定が同じ「(」を読み飛ばす
        if part == ")":
            here, dirs, exported = stack.pop() if stack else (here, dirs, exported)
            continue  # mutation-ok: 抜けなくても、下の区切りの判定が同じ「)」を読み飛ばす
        if SPLIT.fullmatch(part or "x"):  # mutation-ok: 区切りだけの部分は CD にも GIT_CALLS にも合わず、下の `if not m` が読み飛ばす
            continue  # mutation-ok: 同上
        m = CD.match(part)
        if m:
            here = directory_after(here, dirs, m, quoted)
            continue
        m = GIT_CALLS[sub].search(part)
        if not m or is_argument(part[:m.start()]):
            if not m and GIT_EXPORT.search(part):
                exported = True
            elif not m and GIT_UNSET.search(part):
                exported = False
            continue
        args, opts, lead = part[m.end():].split(), m.group(1).split(), part[:m.start() + 1]
        if is_push_dry_run_or_delete(args) if sub == "push" else "--dry-run" in args:
            continue
        if sub == "commit" and (exported or GIT_ENV.search(lead) or LEAD_CHDIR.search(lead)
                                or any(o.startswith(("--git-dir", "--work-tree")) for o in opts)):
            yield None
            continue
        target = here
        for k, opt in enumerate(opts[:-1]):
            if opt == "-C":
                target = resolve(target, opts[k + 1], quoted)
        yield target


def main():
    text = sys.stdin.read()
    cwd = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else os.getcwd()
    sub = sys.argv[2] if len(sys.argv) > 2 else "push"
    found = list(targets(text, cwd, sub))
    if sub == "push":
        found = found[:1]
    # 1 行 1 件なので、改行を含むパスは出せない
    for target in dict.fromkeys(t for t in found if t is not None and "\n" not in t):
        print(sub + "\t" + target)


if __name__ == "__main__":
    main()
