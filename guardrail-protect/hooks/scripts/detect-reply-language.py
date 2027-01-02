#!/usr/bin/env python3
"""reply-language-check の判定（GitHub issue #420）。

stdin に Stop hook の入力（JSON）を受け、最終応答の地の文が settings の `language` と違えば
その言語名を 1 行で出す。違わない・判定しない回は何も出さない（exit 0）。

判定するのは `language` が日本語のときだけ（かなの量で決められる言語に絞る）。コード（フェンス・行内）・URL・
パス・ファイル名を除いた地の文を、次の順で見る（英単語は 2 字以上の ASCII 語）:
  1. 引用（「」『』・" "・“ ”・行頭の >）とリンクも除き、日本語の行が 1 つでも残れば日本語の応答。日本語の行は、
     「。！？」で終わる日本語の文がある行か、日本語の字数が英単語の数の 2 倍より多い行（見出しと表の行を除く）
  2. 残りにかなが無ければ、英単語（引用・リンク・表の中も数える）が 15 語以上で英語の応答
  3. 残りにかながあれば、表の外の英単語がかなの字数の 20 倍より多ければ英語の応答
かなが 1 字でもあれば日本語と見なすと、会話の題の引用や見出しの名前など、日本語の語が混じった英語の応答を見逃す。
1 で行を見るのは、「直した。」のような短い行に長い英文の一覧や、除けない形のコード（`~~~`・字下げ）が続く
日本語の応答では、3 の割合だけだと鳴るため。
20 倍は m1 の最終応答 14,478 件（2026-06-27〜2027-01-02）で決めた。かなの字数をそのまま英単語の数と比べると、
かなが無い応答だけを英語とする判定より増えた 19 回のうち 9 回が、表や識別子の多い日本語の応答だった。

黙る条件:
  - `stop_hook_active` が true（Stop hook の注入で再開したターン。この hook 以外の注入でも立つ。
    同じ検出を繰り返し注入しない /
    CLAUDE.md の「品質チェック」節。Stop の additionalContext は会話を継続させる）
  - `language` が無い・日本語でない
  - `last_assistant_message` が無い・CC のエラー文（`API Error:` で始まる）
  - 入力が JSON として読めない（fail-open。守るのは応答の言語で、安全性ではない）

`language` は settings の優先順（`.claude/settings.local.json` → `.claude/settings.json` →
ユーザーの `settings.json`）で最初に見つかった値を使う。
"""

import json
import os
import re
import sys

JA_VALUES = {"japanese", "ja", "ja-jp", "日本語"}
KANA = re.compile(r"[぀-ヿ]")
ASCII_WORD = re.compile(r"\b[A-Za-z]{2,}\b")
JA_CHAR = re.compile(r"[぀-ヿ一-鿿]")
# 英語の文は「。」で終わらないので、間に英字が入ってもよい
JA_SENTENCE = re.compile(r"[぀-ヿ一-鿿][^\n。！？぀-ヿ一-鿿]*[。！？]")
HEADING = re.compile(r"^[ \t]*#+ .*$", re.M)
# 引用とリンクの文字（会話の題・issue の題など）は、応答の言語に関わらず元の言語のまま入る。
# " " はかなの有無で絞らず左から対で取る: 絞ると、`"a" を直した。"b"` の閉じと次の開きの間を引用と取り違える
QUOTE_OR_LINK = re.compile(
    r"^[ \t]*>.*$|「(?:[^「」\n]|「[^「」\n]*」)*」|『[^』\n]*』|\"[^\"\n]*\"|“[^”\n]*”"
    r"|\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\([^)\n]*\)", re.M)
TABLE_ROW = re.compile(r"^[ \t]*\|.*$", re.M)
MIN_WORDS = 15
KANA_WEIGHT = 20
JA_LINE_WEIGHT = 2


def settings_language(env):
    project = env.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    config = env.get("CLAUDE_CONFIG_DIR") or os.path.join(env.get("HOME", ""), ".claude")
    for path in (os.path.join(project, ".claude", "settings.local.json"),
                 os.path.join(project, ".claude", "settings.json"),
                 os.path.join(config, "settings.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("language"), str):
            return data["language"]
    return None


def strip_code(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", " ", text)


def strip_paths(text):
    # パス・URL（/ を含む語）とファイル名（拡張子つきの語）は言語に関わらず ASCII なので数えない。
    # \S ではなく ASCII の印字文字に絞る: 日本語は語の間に空白を置かないので、\S だと
    # 「src/a.tsに入れた」の「に入れた」までかなごと消え、日本語の応答を英語と判定する
    return re.sub(r"[!-~]+/[!-~]+|[!-~]+\.[A-Za-z0-9]{1,4}(?![A-Za-z0-9])", " ", text)


def count_words(text):
    return len(ASCII_WORD.findall(strip_paths(text)))


def has_japanese_line(text):
    if JA_SENTENCE.search(text):
        return True
    lines = HEADING.sub(" ", TABLE_ROW.sub(" ", text)).splitlines()
    return any(len(JA_CHAR.findall(strip_paths(line))) > count_words(line) * JA_LINE_WEIGHT for line in lines)


def is_english(text):
    text = strip_code(text)
    rest = QUOTE_OR_LINK.sub(" ", text)
    if has_japanese_line(rest):
        return False
    kana = len(KANA.findall(strip_paths(rest)))
    if not kana:
        return count_words(text) >= MIN_WORDS
    # 表の英単語を数えると、日本語の表に英語の名前が並ぶだけの応答で鳴る。かなは表の中も数える
    return kana * KANA_WEIGHT < count_words(TABLE_ROW.sub(" ", rest))


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    if not isinstance(data, dict) or data.get("stop_hook_active") is True:
        return 0
    message = data.get("last_assistant_message")
    if not isinstance(message, str) or message.lstrip().startswith("API Error:"):
        return 0
    lang = settings_language(os.environ)
    if lang is None or lang.strip().lower() not in JA_VALUES:
        return 0
    if is_english(message):
        print(lang.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
