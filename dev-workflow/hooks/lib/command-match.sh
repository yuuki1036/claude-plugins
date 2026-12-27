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
          if (ansi ? !match(s, /[\047\\]/) : !match(s, /\047/)) { s = ""; break }  # mutation-ok: s を空にした後なので、continue でも while の条件が偽になって抜ける
          c = substr(s, RSTART, 1); s = substr(s, RSTART + 1)
          if (c == "\\") s = substr(s, 2); else { single = 0; add("?") }
          continue
        }
        quoted = (kind[d] ~ /["<]/)
        if (!special()) { add(s); s = ""; break }  # mutation-ok: 同上
        add(substr(s, 1, RSTART - 1))
        c = substr(s, RSTART, 1); s = substr(s, RSTART + 1); n = substr(s, 1, 1)
        if (c == "\\") {
          if (s == "") {
            joined = 1; break  # mutation-ok: 同上（s は空）
          }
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

# Usage: command_match_git_dirs <command> <サブコマンドの ERE> <Claude の cwd> [<引数にあれば除く ERE>] [ran]
# 該当した git が見る dir を、呼び出しごとに 1 行ずつ出す（GitHub issue #791）。`-C` が無ければ cwd を出し、前の `cd` は追わない。
# dir を決められない呼び出しは出さず、1 つも出せなければ 1 を返す。決められないのは次の形:
# - `-C` の値が変数・置換か、空白・括弧などのシェルの記号を含むクオート
# - `--git-dir`・`--work-tree` の指定と、GIT_DIR・GIT_WORK_TREE の前置きか先行する export（`unset` で戻す。
#   command_match_split が括弧を落とすので、括弧の中だけの export も後ろに効くものとし、括弧のあるコマンドの unset では戻さない）
# - git を別の dir で動かす前置き（`env -C`・`sudo -D`・`direnv exec` など）と、改行を含む dir
# - 前に cd がある相対の `-C`（command_match_split が括弧を落とすので、`(cd x; ls); git -C r commit` も含む）。
#   第 5 引数が ran なら、後ろに cd がある回も含む（PostToolUse の cwd は、コマンドの cd で動いた後の値）
command_match_git_dirs() {
  local LC_ALL=C command commands line lead word words expect dir args exported=0 moved=0 found=1
  local call="${__COMMAND_MATCH_POS}git([[:space:]]|\$)" var='GIT_(DIR|WORK_TREE)='
  local plain='[^][:space:]["'\''$`\()<>;&|#*?{}!~]+'
  local cd_re='^[[:space:]]*((builtin|command|if|elif|while|until|then|do|else|[{!])[[:space:]]+)*(cd|pushd|popd)([[:space:]]|$)'
  # 単独の `GIT_DIR=x` は export されず、後ろの git に効かないので数えない
  local export_re='^[[:space:]]*(export|(declare|typeset)[[:space:]]+-[A-Za-z]*x[A-Za-z]*)[[:space:]](.*[[:space:]])?GIT_(DIR|WORK_TREE)([=[:space:]]|$)'
  local unset_re='^[[:space:]]*unset[[:space:]](.*[[:space:]])?GIT_(DIR|WORK_TREE)([[:space:]]|$)'
  local chdir_re='(^|[[:space:]])(([^[:space:]]*/)?(env|sudo|doas)[[:space:]](.*[[:space:]])?(-[CD]|--chdir)|direnv[[:space:]]+exec[[:space:]])'
  # `-C "/a/b"` のように、クオートしなくても同じ値はクオートを外して読む（command_match_split は中身を捨てる）。
  # 2 種のクオートを、パターン内の後方参照で 1 本にまとめない。BSD の sed -E では合わない
  command=$(sed -E -e "s/(-C[[:space:]]+)\"(${plain})\"/\1\2/g" -e "s/(-C[[:space:]]+)'(${plain})'/\1\2/g" <<< "$1")
  commands=$(command_match_split "$command")
  if [ "${5:-}" = ran ] && grep -qE "$cd_re" <<< "$commands"; then moved=1; fi
  while IFS= read -r line; do
    if ! [[ "$line" =~ $call ]]; then
      if [[ "$line" =~ $cd_re ]]; then moved=1; fi
      if [[ "$line" =~ $export_re ]]; then exported=1; elif [[ "$1" != *"("* && "$line" =~ $unset_re ]]; then exported=0; fi
      continue
    fi
    lead=${BASH_REMATCH[0]}
    line=${line:${#lead}}
    if [ "$exported" = 1 ] || [[ "$lead" =~ (^|[[:space:]])$var ]] || [[ "$lead" =~ $chdir_re ]]; then continue; fi
    dir=$3 expect="" args=""
    read -r -a words <<< "$line"
    for word in ${words[@]+"${words[@]}"}; do
      case "$expect" in
        dir)
          expect=""
          case "$word" in
            *[?$]*) dir="" ;;
            /*) dir=$word ;;
            "~"|"~/"*) dir="${HOME}${word#\~}" ;;
            *) if [ "$moved" = 1 ] || [ -z "$dir" ]; then dir=""; else dir="${dir}/${word}"; fi ;;
          esac
          continue ;;
        value) expect=""; continue ;;
        args) args="$args $word"; continue ;;
      esac
      case "$word" in
        -C) expect=dir ;;
        -c|--namespace) expect=value ;;
        --git-dir*|--work-tree*) continue 2 ;;
        -*) ;;
        *) [[ "$word" =~ ^($2)$ ]] || continue 2
          expect=args ;;
      esac
    done
    if [ "$expect" != args ] || [ -z "$dir" ] || [[ "$dir" == *$'\n'* ]]; then continue; fi
    if [ -n "${4:-}" ] && [[ "$args" =~ $4 ]]; then continue; fi
    printf '%s\n' "$dir"
    found=0
  done <<< "$commands"
  return "$found"
}

# Usage: command_match_repo <dir>
# dir の repo の共通の git dir を出す（同じ repo の worktree は同じ値）。repo でなければ空。
# `pwd -P` で揃える（macOS の /tmp と /private/tmp のように、同じ dir が symlink 越しに別の文字列になる）
command_match_repo() {
  (cd "$(git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || echo /nonexistent)" 2>/dev/null && pwd -P) || true
}
