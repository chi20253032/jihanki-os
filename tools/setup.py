#!/usr/bin/env python3
"""はじめての書き込み（USB）。
  python3 tools/setup.py            質問に答えて設定を作り、Picoへ書き込む
  python3 tools/setup.py --code     プログラムだけ入れ直す（設定・在庫・アカウントは残る）
"""
import argparse, getpass, json, os, pathlib, re, secrets, subprocess, sys, tempfile
import release

ROOT = pathlib.Path(__file__).resolve().parent.parent
SECRET = ROOT / "secret"


def mp(*args, check=True):
    return subprocess.run([sys.executable, "-m", "mpremote", *args], check=check, capture_output=not check)


def make_config():
    print("Wi-Fiは2.4GHzのものを入れてください。")
    ssid = input("Wi-Fi名: ").strip()
    pw = getpass.getpass("Wi-Fiパスワード（表示されません）: ")
    repo = input("GitHubの ユーザー名/リポジトリ名（あとで決めるなら空のままEnter）: ").strip()
    if repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        sys.exit("ユーザー名/リポジトリ名 の形で入れてください")
    SECRET.mkdir(exist_ok=True)
    keyfile = SECRET / "update_key.txt"
    if not keyfile.exists():
        keyfile.write_text(secrets.token_hex(32))
    cfg = {
        "wifi_ssid": ssid, "wifi_pass": pw,
        "update_url": "https://raw.githubusercontent.com/%s/release/" % repo if repo else "",
        "update_key": keyfile.read_text().strip(),
        "setup_code": "%06d" % secrets.randbelow(10**6),
    }
    path = SECRET / "config.json"
    path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    for p in (path, keyfile):
        os.chmod(p, 0o600)
    return cfg


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--code", action="store_true", help="プログラムだけ入れ直す")
    a.add_argument("--build", type=int, default=0, help="入れる版の番号")
    a = a.parse_args()
    if mp("version", check=False).returncode:
        sys.exit("先に pip install mpremote を実行してください")
    cfg = None if a.code else make_config()
    with tempfile.TemporaryDirectory() as t:
        slot = pathlib.Path(t) / "slot_a"
        release.make_slot(slot, a.build)
        (slot / "ok").write_text(str(a.build))
        # 起動の途中だと書き込めないので、先に main.py を外して止める
        mp("exec", "import os\ntry:\n os.remove('main.py')\nexcept OSError: pass")
        mp("reset")
        import time
        time.sleep(4)
        mp("exec", "import os\nfor d in ('data','slot_a','slot_a/www'):\n try: os.mkdir(d)\n except OSError: pass\ntry: os.remove('data/boot.json')\nexcept OSError: pass")
        for p in sorted(x for x in slot.rglob("*") if x.is_file()):
            mp("cp", str(p), ":slot_a/" + p.relative_to(slot).as_posix())
        if cfg:
            mp("cp", str(SECRET / "config.json"), ":data/config.json")
        mp("cp", str(ROOT / "main.py"), ":main.py")
        mp("reset")
    print("\n書き込みました！ 起動のようすを見る: python3 -m mpremote")
    if cfg:
        print("初期設定コード: %s（最初の管理者登録で1回だけ使います）" % cfg["setup_code"])
        print("GitHubに鍵を登録: gh secret set UPDATE_KEY < secret/update_key.txt")


if __name__ == "__main__":
    main()
