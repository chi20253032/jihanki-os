#!/usr/bin/env python3
"""土台に入れるPythonのファイルを用意する: python3 tools/make_factory.py 出力先"""
import gzip, pathlib, shutil, sys, tempfile, zlib
import release
R = pathlib.Path(__file__).resolve().parent.parent
out = pathlib.Path(sys.argv[1])
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
shutil.copy(R / "firmware/base/modules/jihanki_fs.py", out)
with tempfile.TemporaryDirectory() as t:
    s = pathlib.Path(t) / "s"
    version = release.make_slot(s, 0)
    files = [(p.relative_to(s).as_posix(), p.read_bytes()) for p in sorted(s.rglob("*")) if p.is_file()]
# 3つの画面に共通の部品（見た目と3D）は1回だけ入れ、書き出すときにつなぐ
SHARED = [(R / "ui" / n).read_bytes() for n in ("style.css", "scene.js")]
chunks, index = [], {}
def chunk(b):
    if b not in index:
        index[b] = len(chunks)
        chunks.append((zlib.compress(b, 9), len(b)))
    return index[b]
def page(b):
    """画面を部品の番号の並びにする"""
    out = [gzip.decompress(b)]
    for s in SHARED:
        out = [x for p in out for x in ([p] if s not in p else [p[:p.index(s)], s, p[p.index(s) + len(s):]])]
    return [chunk(x) for x in out if x]
def pack(name, b):
    """プログラムは縮めて入れる（.mpyは、もう縮んでいるのでそのまま）"""
    if name.endswith(".html.gz"):
        return name, page(b), -1
    if not name.endswith(".py"):
        return name, b, 0
    z = zlib.compressobj(9, zlib.DEFLATED, 12)      # 戻すときのメモリは4KBで済む
    return name, z.compress(b) + z.flush(), len(b)
packed = [pack(*f) for f in files]
(out / "jihanki_factory.py").write_text("# 自動で作られるファイル\nBUILD = 0\nVERSION = %r\nMAIN = %r\nCHUNKS = (\n%s)\nFILES = (\n%s)\n" % (version, (R / "main.py").read_bytes(), "".join("    (%r, %d),\n" % c for c in chunks), "".join("    (%r, %r, %d),\n" % f for f in packed)))
print("OS一式 %.0fKB、縮めて %.0fKB" % (sum(len(b) for _, b in files) / 1024, (sum(len(b) for _, b, _ in packed if isinstance(b, bytes)) + sum(len(c) for c, _ in chunks)) / 1024))
