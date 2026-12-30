# 見張りの知らせ

`[project-hub の見張り]` で始まる文が届いたときの手順。mod が自動で送った文で、送る前の承認が要る方式の承認にも、トラッカーへの書き込みの承認にも数えない。

文に挙がった PR だけについて、次の手順を行う。

1. hub の skill の手順（`${CLAUDE_PLUGIN_ROOT}/skills/hub/SKILL.md`）が会話に無ければ、先に Read する。未取り込みの report があれば、`hub.py ingest --project '<PJ>'` で取り込む（取り込む前の PR は 9.5 の一覧に出ない）。続けて `${CLAUDE_PLUGIN_ROOT}/skills/hub/references/status.md` を Read し、9.5 の手順で PR の状態を引き直して、sub に連絡を送る。マージされずに閉じた PR は、sub が待っている別の PR でも送らず、2 で lead に出す。9.5 が手順 8 の `worktrees` を使う箇所では、`hub.py worktrees --project '<PJ>'` をここで回す。`auto` の PJ では承認なしに送ってよい。`auto` でなければ relay の 4 で承認を求める
2. lead に 1〜2 行で伝える（どの PR に何が起きたか・どの sub に送ったか）。表は作り直さず、ほかの PR も確かめない（`status` の仕事）

見張りは同じことを 2 回知らせない。送れなかった連絡と承認を待っている連絡は、次の `status` の 9.5 が拾う。
