## issue-dir `<path|off>`

tracker が github の PJ で、GitHub の issue を立てない作業（調べものなど）も sub に任せられるようにする。issue-workflow の local の dir（`{DATA_DIR}/<slug>`。`issues/` を持つ dir）を結ぶと、そこに Issue ファイルのある `ABC-12` の形の ID でも report を置ける。lead が頼んだときだけ切り替える。

- 結ぶ: `hub.py set-issue-dir --project '<PJ>' --dir '<path>'`。cwd が worktree なら、メインのチェックアウト側のパスを渡す
- 外す: `hub.py set-issue-dir --project '<PJ>' --off`。登録済みの sub は、外した後もその Issue のまま report を置ける
- PJ の repo で git に載る dir と、その worktree の中の dir は、exit 3 の `local_dir_tracked` で断る
- 結んだ dir は `refresh-hub` の出力の `tracker.issue_dir` に出る。tracker が github でない PJ では exit 3 の `issue_dir_not_github` で止まる

結んだ PJ で変わること:

- Issue ファイルの無い ID は今までどおり断る。Issue ファイルを作ってから start する。ファイルの有無を確かめるのは、sub がその ID で最初に置く report のときだけ。その後に Issue ファイルが片付いても、sub は done まで report を置ける
- Issue ファイルの起票は hub のセッションで、lead が issue-workflow を呼んだときだけにする（複数のセッションが起票すると採番がぶつかる）。lead が貼る 1 行は `/issue-workflow:issue-create <slug> --create-only`（`<slug>` は結んだ dir の最後の dir 名。`--create-only` が無いと、起票の後にブランチの作成へ進む）
- `ABC-12` の Issue の本文と状態は、`gh` ではなく `hub.py issue --project '<PJ>' --issue '<Issue ID>'` で引く。Issue ファイルが片付いた後と `off` の後は exit 2 になる。sub の最新の report を根拠にし、Issue の状態は未確認と伝える
- `status` の Issue の表は GitHub の open の issue だけで、`ABC-12` の行は載らない。sub の表には載る
- 結んだ dir の Issue ファイルの起票と本文の直しは、`tracker_write` が `with_approval` でも hub はしない（issue-workflow の持ち物）。GitHub の issue の起票は今までどおり「トラッカーへの書き込み」に従う
- 同じ repo にほかの PJ か repo hub があれば、sub の最初の report に `--project '<PJ>'` が要る（結んだ PJ は Issue の範囲では選ばれない。付けないと、止まらずにほかの PJ か repo hub に登録されることがある）
- repo hub に結ぶ dir は、同じ repo の tracker local の PJ が使っていないものにする（その dir の `ABC-12` は local の PJ の Issue と扱われ、`--project` を付けても repo hub には置けない）
