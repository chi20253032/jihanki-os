# 自販機OSを変えるときの決まり
- 画面は `ui/` を直し、`tools/make_ui.py` を実行する。画質を落とす自動調整は入れない。
- 変えたら `python3 tests/run.py` を全部通す。`VERSION` と `NOTES` も変える。
- `data/` の項目は足すだけ。消したり意味を変えたりすると、前の版に戻れなくなる。
- `src/updater.py` と `tools/release.py` の署名の形は必ずそろえる。
- 鍵、Wi-Fiのパスワード、`secret/` はGitHubに置かない。
