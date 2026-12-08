#!/usr/bin/env python3
"""reply-language-check の判定（GitHub issue #420）。

stdin に Stop hook の入力（JSON）を受け、最終応答の地の文が settings の `language` と違えば
その言語名を 1 行で出す。違わない・判定しない回は何も出さない（exit 0）。

判定するのは `language` が日本語のときだけ（かなの有無で決められる言語に絞る）。英語の応答と見なすのは:
  - コード（フェンス・行内）・URL・パス・ファイル名を除いた地の文に、ひらがな・カタカナが 1 字も無い
  - かつ英単語（2 字以上の ASCII 語）が 15 語以上ある
閾値は m1 の transcript（2026-10-01〜12-08）で測った値。この形で当たった最終応答 18 件のうち
17 件が英語の応答で、残る 1 件は CC が出した API エラーの文だった（その形は下で外す）。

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
MIN_WORDS = 15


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


def prose(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", " ", text)
    # パス・URL（/ を含む語）とファイル名（拡張子つきの語）は言語に関わらず ASCII なので数えない。
    # \S ではなく ASCII の印字文字に絞る: 日本語は語の間に空白を置かないので、\S だと
    # 「src/a.tsに入れた」の「に入れた」までかなごと消え、日本語の応答を英語と判定する
    return re.sub(r"[!-~]+/[!-~]+|[!-~]+\.[A-Za-z0-9]{1,4}(?![A-Za-z0-9])", " ", text)


def is_english(text):
    body = prose(text)
    return not KANA.search(body) and len(ASCII_WORD.findall(body)) >= MIN_WORDS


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
