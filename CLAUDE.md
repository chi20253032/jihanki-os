# 自販機OSを変えるときの決まり
- 画面は `ui/` を直し、`tools/make_ui.py` を実行する。画質を落とす自動調整は入れない。
- 変えたら `python3 tests/run.py` を全部通す。`VERSION` と `NOTES` も変える。
- 画面や再起動まわりを変えたら `python3 tests/ui.py` も通す（playwright が要る）。
- `data/` の項目は足すだけ。消したり意味を変えたりすると、前の版に戻れなくなる。
- `src/updater.py` と `tools/release.py` の署名の形は必ずそろえる。
- 鍵、Wi-Fiのパスワード、`secret/` はGitHubに置かない。
- 土台（MicroPython本体）を変えたら `sh firmware/build.sh 次の番号` で作り直す。`firmware/dist/` の一番大きい番号が配られる。番号は必ず増やす。
- 土台を変えたら `python3 tests/base.py`、`python3 tests/move.py`、`tests/chip/`（本物の起動プログラム）で試す。採用・戻るが動かない土台を配ると、USBが要る状態になる。
- 区画の並び（`firmware/base/partitions.json`、`src/base.py` の PARTS、`jihanki_fs.py`）は変えない。
