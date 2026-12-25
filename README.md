# おうち自販機OS
Raspberry Pi Pico 2 W / WH で動く、ペットボトル自販機のOS。

- `src/` … Picoで動くプログラム（Wi-Fi更新で届く）
- `ui/` … 画面の部品。`python3 tools/make_ui.py` で `src/www/index.html` になる
- `main.py` … 起動と切り戻し（更新では変わらない）
- `firmware/` … ネット中継つきMicroPython。`sh firmware/build.sh`
- `tests/run.py` … MicroPythonのPC版でOS全体を試す。`firmware/relay/` … 中継（`test_engine.c` と `test_glue.sh` が試験）

`main` に置くとGitHub Actionsが試験し、署名して `release` ブランチに公開します。鍵は `UPDATE_KEY` に登録します。
