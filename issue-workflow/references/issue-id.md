# Issue ID とスラッグの形

- **Issue ID**: `[A-Z][A-Z0-9]*-\d+`（例: `TEAM-3`、`TEAM2-3`）。ブランチ名・引数・本文から読むときは、手順書もスクリプトも hook もこの形を使う。ブランチ名では、当たる語が 2 つ以上でも（`fix/H2-1-TEAM-3-y`）、1 つだけでも（`fix/S3-403-error`）、`{DATA_DIR}` に接頭辞の小文字の dir がある最初のものを ID とする。どれにも dir が無ければ、接頭辞に数字の入らない最初のもの（まだ dir の無いプロジェクトの ID でありうる）とし、それも無ければ ID は無い。セッション名の hook はタイトルを読むため、Issue ファイルがある最初のものを使う
- **スラッグ**: Issue ID のハイフンより前を小文字にしたもの。英小文字で始め、英小文字と数字だけを使う（`[a-z][a-z0-9]*`）。ハイフンは使えない。`my-team` を認めると Issue ID が `MY-TEAM-3` になり、`TEAM-3`（別のプロジェクトの ID）と見分けられない

## 既にハイフン入りのスラッグを使っているとき

`{DATA_DIR}/my-team/` のような dir がある場合、ブランチ名から Issue ID を読む処理（start・follow-up・セッション名の hook など）は正しく動かない。ブランチ名から抽出した ID の直前が「大文字と数字の並び + ハイフン」（`feat/MY-TEAM-3-x` の `MY-`）で、つなげたスラッグ（`my-team`）の dir があれば、別のプロジェクトの ID（`TEAM-3`）と読み違えている。その ID では進めない。

**データもブランチもこちらでは書き換えない。** 次の手順を案内し、書き換えるかは利用者に任せる:

1. ハイフンの無いスラッグを決める（例: `my-team` → `myteam`）。BACKEND=linear では Linear の Issue ID の接頭辞で決まるので、Linear 側でチームの識別子を変えられるかを先に確かめる
2. `{DATA_DIR}/my-team/` の名前を `{DATA_DIR}/myteam/` に変える
3. `issues/MY-TEAM-3.md` などのファイル名と、frontmatter の ID（`id:` / `linear:`）・`parent:`、`project.md` の `project:`、follow-up の `source_issue` / `promoted_to`、本文の参照を `MYTEAM-3` の形にそろえる
4. 作業中のブランチの名前も変える（`git branch -m`）。push 済みなら、origin には古い名前が残る
5. 作業中の worktree に `.claude/session-context.md` があれば、`issue_id` も新しい ID に変える（detached HEAD の worktree は、この値で Issue と結び付く）
