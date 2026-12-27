# おうち自販機OS
Raspberry Pi Pico 2 W / WH で動く、ペットボトル自販機のOS。

- `src/` … Picoで動くプログラム（Wi-Fi更新で届く）
- `ui/` … 画面の部品。`python3 tools/make_ui.py` で `src/www/` の3つの画面（自販機、友達のログイン、最初の設定）になる
- `main.py` … 起動と切り戻し（更新では変わらない）
- `firmware/` … ネット中継つきMicroPython。`sh firmware/build.sh`
- `body/` … 本体に貼る「顔シート」（A4、100%で印刷）と、その絵を作るプログラム
- `tests/run.py` … MicroPythonのPC版でOS全体を試す。`firmware/relay/` … 中継（`test_engine.c` と `test_glue.sh` が試験）
- `relay/` … Claudeからコントローラーを操作するための中継所（Cloudflareの無料の範囲）。[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/chi20253032/jihanki-os/tree/main/relay)
- `firmware/base/modjpad.c` … Switchのコントローラーになる部品。無線はBTstack（Raspberry Pi Pico W向けの許諾）を使う。`tests/pad.sh`、`tests/seven.py`、`tests/new4.py` が試験
- `tests/ui.py`、`tests/gate.py` … 本物のブラウザで画面を操作する（要 playwright）

`main` に置くとGitHub Actionsが試験し、署名して `release` ブランチに公開します。鍵は `UPDATE_KEY` に登録します。

## アプリを足す
機能は1つずつ `src/app_○○.py` に分けてあります。`class Main` に `title`、`about`、`routes()` を書き、`src/apps.py` の `LIST` に名前を足すと、管理画面の「アプリ」でオンとオフができます。1つがエラーで止まっても、商品を出す部分とほかのアプリは動き続けます。3回続けて異常停止すると、アプリを全部休ませたセーフモードで起動します。

## 土台（MicroPython本体）もWi-Fiで更新する
- `tools/make_last_usb.py` … 最後の1回だけUSBで入れるファイルを作る。データは自動で引っ越す
- `src/base.py` と `firmware/base/` … 土台を2つ持ち、使っていない側に書いてお試し起動し、だめなら自動で戻る
- `firmware/build.sh 番号` … 土台を作る。`firmware/dist/` に置いたものが署名付きで配られる
