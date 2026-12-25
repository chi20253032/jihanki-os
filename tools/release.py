#!/usr/bin/env python3
"""配布用の版を作る。
  python3 tools/release.py --build 12 --out release     （鍵は環境変数 UPDATE_KEY）
"""
import argparse, gzip, hashlib, hmac, json, os, pathlib, shutil, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def make_slot(out, build):
    """src/ からPicoの1スロット分を作る"""
    out = pathlib.Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "www").mkdir(parents=True)
    for p in sorted((ROOT / "src").glob("*.py")):
        compile(p.read_text(encoding="utf-8"), str(p), "exec")   # 文法チェック
        shutil.copy(p, out / p.name)
    for p in sorted((ROOT / "src").glob("*.mpy")):
        shutil.copy(p, out / p.name)
    for p in sorted((ROOT / "src/www").glob("*.html")):
        (out / "www" / (p.name + ".gz")).write_bytes(gzip.compress(p.read_bytes(), 9, mtime=0))
    version = (ROOT / "VERSION").read_text().strip()
    (out / "version.json").write_text(json.dumps({"version": version, "build": build}))
    return version


def signed_text(m):
    """src/updater.py と同じ形にすること"""
    lines = ["jihanki-1", str(m["build"]), m["version"], m["notes"]]
    lines += ["%s\t%d\t%s" % (f["path"], f["size"], f["sha256"]) for f in m["files"]]
    return "\n".join(lines).encode()


def release(out, build, key):
    out = pathlib.Path(out)
    slot = out / str(build)
    version = make_slot(slot, build)
    notes = (ROOT / "NOTES").read_text(encoding="utf-8").strip()[:400]
    files = []
    for p in sorted(x for x in slot.rglob("*") if x.is_file()):
        b = p.read_bytes()
        files.append({"path": p.relative_to(slot).as_posix(), "size": len(b), "sha256": hashlib.sha256(b).hexdigest()})
    m = {"version": version, "build": build, "notes": notes, "files": files}
    m["sign"] = hmac.new(key.encode(), signed_text(m), hashlib.sha256).hexdigest()
    (out / "manifest.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    return m


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--build", type=int, required=True)
    a.add_argument("--out", default=str(ROOT / "release"))
    a = a.parse_args()
    key = os.environ.get("UPDATE_KEY", "").strip()
    if len(key) < 32:
        sys.exit("UPDATE_KEY が設定されていません")
    m = release(a.out, a.build, key)
    print("版 %s（build %d）を作りました: %dファイル" % (m["version"], m["build"], len(m["files"])))
