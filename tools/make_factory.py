#!/usr/bin/env python3
"""土台に入れるPythonのファイルを用意する: python3 tools/make_factory.py 出力先"""
import ast, gzip, io, pathlib, shutil, sys, tempfile, tokenize, zlib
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
def slim(b):
    """プログラムの動きはそのままに、注釈と空の行だけを取る"""
    src = b.decode()
    lines = src.splitlines(keepends=True)
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.COMMENT:
            r, c = t.start
            lines[r - 1] = lines[r - 1][:c].rstrip() + "\n"
    keep, multi = [], set()
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.STRING and t.end[0] > t.start[0]:
            multi |= set(range(t.start[0], t.end[0] + 1))       # 何行も続く文字は、空の行もそのまま
    out = "".join(l for n, l in enumerate(lines, 1) if l.strip() or n in multi)
    assert ast.dump(ast.parse(out)) == ast.dump(ast.parse(src))
    return out.encode()


# プログラムは全部つなげて1回で縮める（似た書き方が多いので、別々より2割小さい）
solid = [(n, slim(b)) for n, b in files if n.endswith(".py")]
body = b"".join(b for _, b in solid)
packed = [(n, page(b), -1) if n.endswith(".html.gz") else (n, b, 0) for n, b in files if not n.endswith(".py")]
text = "# 自動で作られるファイル\nBUILD = 0\nVERSION = %r\nMAIN = %r\nCHUNKS = (\n%s)\nFILES = (\n%s)\nPY = %r\nCODE = %r\n" % (
    version, (R / "main.py").read_bytes(), "".join("    (%r, %d),\n" % c for c in chunks), "".join("    (%r, %r, %d),\n" % f for f in packed), tuple((n, len(b)) for n, b in solid), zlib.compress(body, 9))
size = sum(len(b) for _, b, _ in packed if isinstance(b, bytes)) + sum(len(c) for c, _ in chunks) + len(zlib.compress(body, 9))
(out / "jihanki_factory.py").write_text(text)
print("OS一式 %.0fKB、縮めて %.0fKB" % (sum(len(b) for _, b in files) / 1024, size / 1024))
