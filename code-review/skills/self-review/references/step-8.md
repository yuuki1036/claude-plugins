### 8. worktree teardown 連携（非 embed のみ）

レビュー完了後に作業用 worktree が放置されるのを防ぐ後片付け。Step 7 の修正フロー（指摘の修正と報告）まで**すべて完了した後**の最終ステップとして実行する（teardown は cwd＝worktree 自体を削除するため、後続ステップを残した状態で起動してはならない）。

**`--embed` 指定時は skip**（呼び出し元の UX を阻害しない）。**呼び出し元のフローの途中で、この後に手順が残る回も skip**（worktree を消すと残りの手順を実行する場所が無くなる）。それ以外では `${CLAUDE_PLUGIN_ROOT}/references/worktree-teardown-flow.md` を Read し、発動条件（worktree 内か / worktree-setup 由来か / tree が clean か / dev-workflow が有効か）と AskUserQuestion の確認手順に従う。**条件が 1 つでも欠けたら silent skip**。削除の同意が取れたときだけ `Skill` tool で `dev-workflow:worktree-teardown` を起動する。

**呼び出し元のフローの途中なら、同じターンのまま呼び出し元の次の手順へ進む**（`--embed` の無い回）。どこへ進むかは呼び出し元の手順が決める。指摘 0 件の回と、この Step を skip した回も同じ。Skill tool で呼ばれた skill は呼び出し元と同じ会話の中で動くので、Step 7 の報告で止まると、読み合わせから後ろが実行されない（GitHub issue #715）。Step 7 で利用者に聞いた回は、返信を受けて残りを済ませてから進む。単独で起動した回は、ここで終える。

**ここで終わり**
