# shellcheck shell=bash
# PR の題と本文から、gitignore されたパスを見つける（pr-title-check.sh と pr-body-check.sh が source する）。
#
# 使い方: ignored_paths "$text"
# 出力: 1 行 1 件の `<種類><TAB><パス>`。git で追跡しているパスは出さない
#   ignored  gitignore されている
#   maybe    gitignore のパターンに当たるが、コードの式・拡張子・ファイル名の一部かもしれない
#   common   このリポジトリでは無視していないが、無視されることの多いパス
# exit: 0 = 調べた / 2 = 候補を取り出せなかった（何も見ていないので、呼び出し側は ok にしない）

# 候補を 1 行 1 件の `<word か part><TAB><パス>` で出す。part は、日本語の直後の `.` で始まる断片（`設定.env` の `.env`）で、
# ファイル名の一部かもしれない。本文は長いので、区切りの置き換えは awk の 1 回の呼び出しで済ませる
# （bash 3.2 の `${text//…}` を区切りごとに重ねると、時間が長さの 2 乗で伸びる）
path_candidates() {
  LC_ALL=C awk '
    function emit(path, kind) {
      sub(/\.+$/, "", path)  # 文末のピリオドと `...`
      if (path !~ /[.\/]/) return
      gsub(/\003/, "[", path)
      gsub(/\004/, "]", path)
      if (!(path in kinds)) order[++total] = path
      if (kinds[path] != "word") kinds[path] = kind
    }
    {
      gsub(/　|、|。|，|：|・|！|？|；|→|「|」|『|』|（|）|【|】|[\t\r"`<>|\047]/, " ")
      # URL の中は、パスとして読まない。日本語は `/` が続くときだけを URL の一部とみなす（`…/を見てsecret/a.md` を URL に含めないため）
      gsub(/https?:\/\/(\([^()\/ ]*\)|\[[^][\/ ]*\]\/|[^ -~]+\/|[A-Za-z0-9._~:\/?@!$&*+,;=%#{}-])+/, " ")
      # `app/[id]/a.ts` の角括弧は区切りにしない
      while (match($0, /\/\[[^][\/ ]+\]\//))
        $0 = substr($0, 1, RSTART) "\003" substr($0, RSTART + 2, RLENGTH - 4) "\004" substr($0, RSTART + RLENGTH - 1)
      gsub(/\*\*/, " ")
      # `*.env` や `f().env` の後ろ半分は式の一部なので、`/` を含まなければ下のループで候補から外す印（\001）を付ける。`(root).env` には付けない
      gsub(/[*?}]\.|[A-Za-z0-9_$)]\([^()]*\)\.|[A-Za-z0-9_$)]\[[^][]*\]\.|[])][])]\./, "&\001")
      gsub(/.\.\001/, " \001.")
      gsub(/[][(),:;*]/, " ")
      count = split($0, words, / +/)
      for (i = 1; i <= count; i++) {
        word = words[i]
        if (sub(/^\001/, "", word) && word !~ /\//) continue
        emit(word, "word")
        if (match(word, /\.[A-Za-z0-9]+[^ -~]/)) emit(substr(word, 1, RSTART + RLENGTH - 2), "word")  # `メモ.mdを直す`
        # 助詞が続くパス（`secret/a.mdを直す`）を拾うため、英数字の並びも候補に入れる
        rest = word
        before = ""
        while (match(rest, /[A-Za-z0-9._\/-]+/)) {
          if (RSTART > 1) before = substr(rest, RSTART - 1, 1)
          part = substr(rest, RSTART, RLENGTH)
          # `資料/build/a.md` の `/build/a.md` は元の語の途中なので、候補にしない
          if (before == "" || part !~ /^\//) emit(part, before ~ /[^ -~]/ && part ~ /^\./ ? "part" : "word")
          before = substr(part, RLENGTH, 1)
          rest = substr(rest, RSTART + RLENGTH)
        }
      }
    }
    END { for (i = 1; i <= total; i++) print kinds[order[i]] "\t" order[i] }
  ' <<<"$1"
}

ignored_paths() {
  local candidates candidate source path kind top
  candidates=$(path_candidates "$1") || return 2
  # 題と本文のパスはリポジトリのルートから書くので、cwd によらずルートで判定する
  top=$(git rev-parse --show-toplevel 2>/dev/null) || top=""
  while IFS=$'\t' read -r source candidate; do
    # ルートを `/` で始めて書いたパスも、ルートからのパスとして調べる
    path=${candidate#"$top"/}
    path=${path#"${path%%[!/]*}"}
    # process.env などのコードの式と、Node.js などの製品名を除く。`prod.env` のように実在するファイルなら調べる
    case "$path" in */*) ;; [!.]*.env|[[:upper:]]*.js) [ -e "$top/$path" ] || continue ;; esac
    kind=""
    if git -C "$top" check-ignore -q -- "$path" 2>/dev/null; then
      kind=ignored
      # `*.log` があるときの `console.log` や、拡張子だけの `.log` のような語。実在するファイルだけを ignored にする
      case "$source:$path" in word:*/*|word:.env|word:.env.*) ;; part:*) kind=maybe ;; *) [ -e "$top/$path" ] || kind=maybe ;; esac
    elif [[ "/$path" =~ /(\.claude|\.next|node_modules|dist|build|coverage)/|/\.env(\.[A-Za-z0-9_-]+)?$ ]]; then
      case "$path" in *.env.example|*.env.sample|*.env.template) ;; *) kind=common ;; esac
    fi
    if [ -n "$kind" ] && ! git -C "$top" --literal-pathspecs ls-files --error-unmatch -- "$path" >/dev/null 2>&1; then
      printf '%s\t%s\n' "$kind" "$candidate"
    fi
  done <<<"$candidates"
  return 0
}
