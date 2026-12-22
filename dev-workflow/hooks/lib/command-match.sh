# shellcheck shell=bash
# command-match.sh — Bash のコマンド文字列から、コマンドの位置にある git / gh pr のサブコマンドを探す（GitHub issue #650）
#
#   ARGS=$(command_match_git "$COMMAND" commit) || safe_hook_error Validation "not a git commit command"
#
# 該当した呼び出しごとに、サブコマンドより後ろの引数を 1 行ずつ出す（引数が無ければ空行）。1 つも無ければ 1 を返す。
# 引数の中のクオートされた文字列・`$( )`・`${ }` は `?` に置き換わっている（本文に書いた `--draft` を引数と読まないため）。
# `$( )` の中のコマンドは、別の呼び出しとして探す。
#
# 字句の近似なので、次の形は見落とす: クオートで渡したコマンド（`bash -c 'git push'`・`eval "git push"`）、
# heredoc でシェルに渡したコマンド（`bash <<'EOF'`）、
# 下の一覧に無いコマンドを前に置いた形、変数や alias に入れた git。

# 行頭と git / gh の間に許すもの: 予約語・環境変数の代入・別のコマンドを起動するコマンドとそのオプション・
# 数値（`timeout -k 5 60`）・値が分からない語（`?` と変数）・git / gh のパス。`echo git push` のように引数として
# 並んだだけのものは合わない
__COMMAND_MATCH_POS='^[[:space:]]*(([A-Za-z_][A-Za-z0-9_]*(\[[^]]*\])?\+?=[^[:space:]]*|[?]|[$][A-Za-z_][A-Za-z0-9_]*|!|[{]|function[[:space:]]+[^[:space:]]+|then|do|else|elif|if|while|until|env|command|exec|eval|time|nohup|nice|sudo|doas|g?timeout|xargs|stdbuf|caffeinate|setsid|ionice|arch|noglob|mise([[:space:]]+(x|exec)([[:space:]]+[^[:space:]]+)*[[:space:]]+--)?|direnv[[:space:]]+exec[[:space:]]+[^[:space:]]+|(uv|poetry|pipenv)[[:space:]]+run|nix[[:space:]]+(develop|shell)([[:space:]]+[^[:space:]-][^[:space:]]*)*|(-[ugCDksPIdaE]|--(user|group|unset|chdir|signal|kill-after|max-procs))[[:space:]]+[^[:space:]]+|-[^[:space:]]+|[0-9]*[.]?[0-9]+[smhd]?)[[:space:]]+)*([^[:space:]]*/)?'

# Usage: command_match_split <command>
# 単純コマンドを 1 行に 1 つずつ出す。区切り（`;` `&` `|` 改行・括弧）で切り、heredoc の本文・コメント・リダイレクトを除く
command_match_split() {
  LC_ALL=C awk '
    # 文脈は積む。kind: "" 最も外側 / "$" 置換 / "(" 括弧 / "`" バッククォート / "\"" ダブルクオート /
    # "A" 配列の代入 / "{" 変数展開 / "[" 旧式の算術式 / "<" クオートしていない heredoc の本文（`$( )` だけが実行される）。
    # "\"" と後ろの 3 つは中身を捨てる。"<" のほかは、全体を `?` にする
    function push(k) { d++; kind[d] = k; buf[d] = ""; cases[d] = 0; arith[d] = arith[d - 1]; literal[d] = 0 }
    function opaque() { return kind[d] ~ /["{[<]/ }
    function add(t) { if (!opaque()) buf[d] = buf[d] t }
    # 文脈ごとの、次に見る文字の位置（RSTART）。無ければ 0
    function special() {
      if (kind[d] == "\"") return match(s, /["\\`$]/)
      if (kind[d] == "{") return literal[d] ? match(s, /["\\`$}]/) : match(s, /["\047\\`$}]/)
      if (kind[d] == "<") return match(s, /[\\`$]/)
      if (kind[d] == "[") return match(s, /["\047\\`$[]|\]/)
      return match(s, /["\047\\`$#;&|()<>]/)
    }
    # リダイレクトの跡（\001）と、それに続く語（リダイレクト先）は引数でない
    function flush() {
      gsub(/\001[^ \t]*/, "", buf[d])
      if (buf[d] ~ /^[ \t]*((then|do|else|[{])[ \t]+)*case[ \t]/) cases[d]++
      else if (cases[d] && buf[d] ~ /^[ \t]*esac([ \t]|$)/) cases[d]--
      if (buf[d] ~ /[^ \t]/) print buf[d]
      buf[d] = ""
    }
    function pop(  k) { k = kind[d]; flush(); d--; if (k != "(") add("?") }
    # `let x=1<<2`・`a[1<<n]=x` の `<<` は、heredoc でなくシフト
    function shift_op() { return (buf[d] ~ /[A-Za-z0-9_]$/ && s ~ /^<[0-9]/) || buf[d] ~ /\[[^] \t]*$/ }
    # s の先頭にある heredoc の区切り語を読み、終わりの行として積む
    function heredoc(  dash, word, c, i, lit) {
      lit = 0; dash = sub(/^-/, "", s); sub(/^[ \t]+/, "", s); word = ""
      while (s != "" && s !~ /^[ \t;&|<>()]/) {
        c = substr(s, 1, 1); s = substr(s, 2)
        if (c == "\\") { lit = 1; word = word substr(s, 1, 1); s = substr(s, 2) }
        else if (c == "\047" || c == "\"") {
          lit = 1; i = index(s, c); if (!i) i = length(s) + 1
          word = word substr(s, 1, i - 1); s = substr(s, i + 1)
        } else word = word c
      }
      # 本文の `$( )` の中で開いた heredoc は追わない
      if (body) return
      docs++; delim[docs] = word; tabs[docs] = dash; quotedoc[docs] = lit; insub[docs] = (kind[d] == "$" && word != "")
    }
    BEGIN { d = 0; kind[0] = ""; arith[0] = 0; docs = 0; doc = 1; body = 0; joined = 0 }
    # 本文は、heredoc を開いた論理行が終わってから始まる（`\` やクオートで続く行は、まだコマンドの側）
    # body は、読んでいる本文の文脈の深さ
    doc <= docs && !joined && (body || (!single && !opaque())) {
      line = $0; if (tabs[doc]) sub(/^\t+/, "", line)
      # `$( )` の中では、閉じ括弧を終わりの行に続けて書ける（`EOF)`）
      rest = (insub[doc] && index(line, delim[doc] ")") == 1)
      if (line == delim[doc] || rest) {
        if (body) { d = body - 1; body = 0; single = 0 }
        if (rest) $0 = substr(line, length(delim[doc]) + 1)
        doc++
        if (!rest) next
      } else if (quotedoc[doc]) next
      else if (!body) { push("<"); body = d }
    }
    {
      s = $0; joined = 0
      while (s != "") {
        if (single) {
          if (ansi ? !match(s, /[\047\\]/) : !match(s, /\047/)) { s = ""; break }
          c = substr(s, RSTART, 1); s = substr(s, RSTART + 1)
          if (c == "\\") s = substr(s, 2); else { single = 0; add("?") }
          continue
        }
        quoted = (kind[d] ~ /["<]/)
        if (!special()) { add(s); s = ""; break }
        add(substr(s, 1, RSTART - 1))
        c = substr(s, RSTART, 1); s = substr(s, RSTART + 1); n = substr(s, 1, 1)
        if (c == "\\") {
          if (s == "") { joined = 1; break }
          # マルチバイト文字の残りのバイトも捨てる（残すと不正な UTF-8 になり、受け手の sed が落ちる）
          s = substr(s, 2); if (n > "\177") sub(/^[\200-\277]+/, "", s)
          add(n ~ /[A-Za-z0-9]/ ? n : "?")
        } else if (c == "\"") { if (quoted) pop(); else push("\"") }
        else if (c == "`") { if (kind[d] == "`") pop(); else push("`") }
        else if (c == "$" || ((c == "<" || c == ">") && n == "(")) {
          if (n == "(") { s = substr(s, 2); push("$"); if (c == "$" && s ~ /^\(/) arith[d] = 1 }
          else if (c == "$" && n == "{") {
            # ダブルクオートの中の `${x:-…}` では、アポストロフィはただの文字
            s = substr(s, 2); push("{")
            literal[d] = quoted && s ~ /^!?[A-Za-z0-9_@*#?]+(\[[^]]*\])?:?[-=+?]/
          } else if (c == "$" && n == "[") { s = substr(s, 2); push("[") }
          else if (n == "\047" && !quoted) { s = substr(s, 2); single = 1; ansi = 1 }
          else add(c)
        } else if (c == "\047") { single = 1; ansi = 0 }
        else if (c == "}" || c == "]") pop()
        else if (c == "[") push("[")
        else if (c == "#") {
          # バッククォートの中のコメントは、閉じのバッククォートで終わる
          if (buf[d] !~ /(^|[ \t])$/) add(c)
          else if (kind[d] == "`" && (i = index(s, "`"))) s = substr(s, i)
          else s = ""
        }
        else if (c == "(" && !arith[d] && buf[d] ~ /[]A-Za-z0-9_][+]?=$/) push("A")
        else if (c == "(") { flush(); push("("); if (s ~ /^\(/) arith[d] = 1 }
        else if (c == ")") {
          # 配列には後から引数を足せるので、分からない引数（`?`）を足しておく
          if (kind[d] == "A") { add(" ?"); pop(); continue }
          # case の分岐の `)` は閉じ括弧に数えない
          flush(); if (!cases[d] && (kind[d] == "$" || kind[d] == "(")) pop()
        } else if (c == "<" && n == "<" && !arith[d] && !shift_op()) {
          s = substr(s, 2)
          if (s ~ /^</) { s = substr(s, 2); sub(/^[ \t]+/, "", s); add(" \001") } else heredoc()
        } else if (c == "<" || c == ">" || (c == "&" && n == ">")) {
          if (c != "&") sub(/(^|[ \t])[0-9]+$/, " ", buf[d])
          sub(/^[<>&|]+/, "", s); sub(/^[ \t]+/, "", s); add(" \001")
        } else flush()
      }
      if (kind[d] == "A") add(" ")
      else if (!joined && !single && !opaque()) flush()
    }
    END { while (d > 0) { flush(); d-- } flush() }' <<< "$1"
}

__command_match_calls() {
  local call="${__COMMAND_MATCH_POS}$2" commands found
  commands=$(command_match_split "$1")
  # `grep -q` にパイプで流す形へ替えない: pipefail の下で、大きなコマンドの書き手が SIGPIPE で死ぬと「一致なし」に化ける
  found=$(LC_ALL=C grep -E "${call}([[:space:]]|\$)" <<< "$commands") || return 1
  LC_ALL=C sed -E "s/${call//\//\\/}//" <<< "$found"
}

# Usage: command_match_git <command> <サブコマンドの ERE>
command_match_git() {
  __command_match_calls "$1" "git[[:space:]]+((-C|-c|--git-dir|--work-tree|--namespace)[[:space:]]+[^[:space:]]+[[:space:]]+|--?[^[:space:]]+[[:space:]]+)*($2)"
}

# Usage: command_match_gh_pr <command> <サブコマンドの ERE>（例: 'create|new'。`new` は create の別名）
command_match_gh_pr() {
  local opts='((-R|--repo)[[:space:]]+[^[:space:]]+[[:space:]]+|--?[^[:space:]]+[[:space:]]+)*'
  __command_match_calls "$1" "gh[[:space:]]+${opts}pr[[:space:]]+${opts}($2)"
}
