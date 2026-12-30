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

## 配信用の通信速度を測る（7.4.1）
現在のOSを通常の署名付き更新で更新します。単体版の relay.uf2 や、以前のUSB用 measure.py は使いません。管理画面の「健康診断」をオンにしてください。

1. 自販機と同じ家庭内LANのPCで、Python 3.9以降を使って `py tools/measure.py`（Windows）または `python3 tools/measure.py` を実行します。自販機のIPv4アドレスを入力します。Wi-Fiパスワードと配信キーは不要です。
2. 待ち受け開始から2分以内に、同じPCのブラウザーで表示された自販機のアドレスに直接アクセスし、管理者として「健康診断」→「通信速度を測る」を押します。管理者パスワードの再確認が出ることがあります。Windowsの受信許可は信頼する家庭内のプライベートネットワークに限ります。TCP 39727を使います。ルーターで外部に公開しないでください。
3. 60秒ほどでPCに5秒ごとの往復データ量から計算した各方向の速度、最低値、平均値が出ます。混雑を避けて試してください。途中で止めるときは「測定を中止」を押します。「健康診断」をオフにしても止まります。再試行する場合はPCのプログラムから起動し直してください。

測るのは家庭内の1本のTCP接続でデータを受け取りながら送り返す速度です。12.128 Mbpsは映像12 Mbpsと音声128 kbpsを合わせた目安です。暗号化、外部からの映像取得、YouTubeへの配信、36時間の安定性は別途検証が必要です。テスト中は自販機に映像を保存しません。

開発用の試験は `python3 tests/lan.py`、60秒の往復を含める場合は `python3 tests/lan.py --full`。PC版MicroPythonを使います。
