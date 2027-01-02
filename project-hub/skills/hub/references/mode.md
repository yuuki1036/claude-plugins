## mode `<auto|number|phrase>`

送る前の承認の方式を切り替える。`hub.py set-mode --project '<PJ>' --mode <方式>` を実行し、出力の `mode_notice` をそのまま lead に伝える。出力に `standing`（前に確認なしでよいと決めた連絡。`auto` に戻すとまた効く）があれば、宛先と用件も並べる（state.md の通知の扱いも set-mode が作り直す）。lead が頼んだときだけ切り替える。
