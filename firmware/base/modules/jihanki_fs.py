# データ置き場の用意と、前の並びからの引っ越し。土台に入っているので、OSが壊れていても動く
#  0x000000 区画の表 / 0x002000 土台A / 0x100000 土台B / 0x200000 データ(2MB)
#  前の並びでは、データは 0x180000 から 2.5MB だった
import binascii
import os
import struct
import vfs
import rp2

BLOCK = 4096
NEW = (0x200000, 0x200000)
OLD = (0x180000, 0x280000)
STAGE = (0x100000, 0x080000)        # 引っ越しの一時置き場（土台Bの前半。前のデータとは重ならない）
MAGIC = b"JHMOVE01"
SKIP = ("main.py", "boot.py")


def dev(a):
    return rp2.Flash(start=a[0], len=a[1])


def mount(a):
    try:
        return vfs.VfsLfs2(dev(a), progsize=256)
    except OSError:
        return None


def walk(fs, path=""):
    for it in list(fs.ilistdir(path or "/")):
        p = path + "/" + it[0]
        if it[1] & 0x4000:
            for x in walk(fs, p):
                yield x
        elif p[1:] not in SKIP and not p.endswith(".tmp"):
            yield p, it[3]


class Writer:
    """一時置き場へ順に書く"""

    def __init__(self):
        self.d = dev(STAGE)
        self.buf = bytearray(BLOCK)
        self.n = 0
        self.block = 1
        self.crc = 0
        self.total = 0

    def write(self, b):
        self.crc = binascii.crc32(b, self.crc)
        self.total += len(b)
        i = 0
        while i < len(b):
            k = min(BLOCK - self.n, len(b) - i)
            self.buf[self.n:self.n + k] = b[i:i + k]
            self.n += k
            i += k
            if self.n == BLOCK:
                self.flush()

    def flush(self):
        if self.block >= STAGE[1] // BLOCK:
            raise OSError(28)
        self.d.writeblocks(self.block, self.buf)
        self.block += 1
        self.n = 0

    def close(self):
        if self.n:
            self.flush()
        h = bytearray(BLOCK)
        h[:16] = MAGIC + struct.pack("<II", self.total, self.crc & 0xFFFFFFFF)
        self.d.writeblocks(0, h)        # 見出しは最後。途中で電源が切れたら、無かったことになる


class Reader:
    def __init__(self, total):
        self.d = dev(STAGE)
        self.buf = bytearray(BLOCK)
        self.block = 0
        self.pos = BLOCK
        self.left = total

    def read(self, n):
        n = min(n, self.left)
        out = bytearray(n)
        i = 0
        while i < n:
            if self.pos == BLOCK:
                self.block += 1
                self.d.readblocks(self.block, self.buf)
                self.pos = 0
            k = min(BLOCK - self.pos, n - i)
            out[i:i + k] = self.buf[self.pos:self.pos + k]
            self.pos += k
            i += k
        self.left -= n
        return out


def staged():
    """使える一時置き場があれば、その大きさ"""
    h = bytearray(16)
    dev(STAGE).readblocks(0, h, 0)
    if bytes(h[:8]) != MAGIC:
        return 0
    total, crc = struct.unpack("<II", h[8:])
    if not 0 < total <= STAGE[1] - BLOCK:
        return 0
    r = Reader(total)
    c = 0
    while r.left:
        c = binascii.crc32(r.read(BLOCK), c)
    return total if c & 0xFFFFFFFF == crc else 0


def stage(fs):
    w = Writer()
    for p, size in walk(fs):
        name = p.encode()
        w.write(struct.pack("<HI", len(name), size) + name)
        with fs.open(p, "rb") as f:
            left = size
            while left:
                b = f.read(min(1024, left))
                if not b:
                    raise OSError(5)
                w.write(b)
                left -= len(b)
    w.close()


def restore(total):
    vfs.VfsLfs2.mkfs(dev(NEW), progsize=256)
    fs = mount(NEW)
    r = Reader(total)
    while r.left:
        nl, size = struct.unpack("<HI", r.read(6))
        p = bytes(r.read(nl)).decode()
        d = ""
        for part in p.split("/")[1:-1]:
            d += "/" + part
            try:
                fs.mkdir(d)
            except OSError:
                pass
        with fs.open(p, "wb") as f:
            while size:
                b = r.read(min(1024, size))
                f.write(b)
                size -= len(b)
    return fs


def blank(a, blocks):
    d = dev(a)
    e = b"\xff" * BLOCK
    for i in range(blocks):
        d.writeblocks(i, e)


def prepare():
    """データ置き場を開く。(置き場, 何をしたか)"""
    n = staged()
    if not n:
        fs = mount(NEW)
        if fs:
            return fs, ""
        old = mount(OLD)
        if not old:
            vfs.VfsLfs2.mkfs(dev(NEW), progsize=256)
            return mount(NEW), "new"
        stage(old)
        n = staged()
        if not n:
            raise OSError(5)            # 前のデータには手を付けずに止まる
    fs = restore(n)
    blank(STAGE, 1)
    blank(OLD, 2)                       # 前の置き場の目印を消す
    return fs, "moved"


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


class Gz:
    """縮めずにgzipの形にして書く（ブラウザーにそのまま渡せる）"""

    def __init__(self, f):
        self.f = f
        self.crc = self.n = 0
        f.write(b"\x1f\x8b\x08\0\0\0\0\0\0\xff")

    def write(self, b):
        self.crc = binascii.crc32(b, self.crc)
        self.n += len(b)
        self.f.write(struct.pack("<BHH", 0, len(b), 0xFFFF ^ len(b)))
        self.f.write(b)

    def close(self):
        self.f.write(struct.pack("<BHHII", 1, 0, 0xFFFF, self.crc & 0xFFFFFFFF, self.n))


def unpack(data, size, out):
    """縮めたものを、少しずつ戻して書く"""
    import deflate
    import io
    z = deflate.DeflateIO(io.BytesIO(data), deflate.ZLIB)
    while True:
        b = z.read(1024)
        if not b:
            break
        out.write(b)
        size -= len(b)
    if size:
        raise OSError("土台の中のOSが壊れています")


def install(slot, F):
    for d in ("/data", slot, slot + "/www"):
        if not exists(d):
            os.mkdir(d)
    if exists(slot + "/ok"):
        os.remove(slot + "/ok")
    for name, data, size in F.FILES:        # sizeがあるものは縮めてある。少しずつ戻して書く
        with open(slot + "/" + name, "wb") as f:
            if not size:
                f.write(data)
            else:                           # 画面。共通の部品をつなぐ
                g = Gz(f)
                for i in data:
                    unpack(F.CHUNKS[i][0], F.CHUNKS[i][1], g)
                g.close()
    import deflate
    import io
    z = deflate.DeflateIO(io.BytesIO(F.CODE), deflate.ZLIB)     # プログラムは全部つながっているので、順に切り分ける
    for name, size in F.PY:
        with open(slot + "/" + name, "wb") as f:
            while size:
                b = z.read(min(1024, size))
                if not b:
                    raise OSError("土台の中のOSが壊れています")
                f.write(b)
                size -= len(b)
    with open(slot + "/ok", "w") as f:
        f.write(str(F.BUILD))


def number(v):
    return [int(x) for x in v.split(".")]


def version(slot):
    import json
    if not exists("/slot_" + slot + "/ok"):
        return [0]
    try:
        with open("/slot_" + slot + "/version.json") as f:
            return number(json.load(f)["version"])
    except (OSError, ValueError, KeyError):
        return [0]


def upgrade():
    """入っているOSが土台の中のOSより古ければ、使っていない側に入れて試す。だめなら今の版に戻る（同じ版は1回だけ）"""
    import json
    import jihanki_factory as F
    s = {"active": "a"}
    if exists("/data/boot.json"):
        try:
            with open("/data/boot.json") as f:
                s.update(json.load(f))
        except ValueError:
            pass
    if s.get("factory") == F.VERSION or max(version("a"), version("b")) >= number(F.VERSION):
        return False
    to = "b" if s["active"] == "a" else "a"
    install("/slot_" + to, F)
    s.update({"trial": to, "tries": 0, "fails": 0, "note": "", "factory": F.VERSION})
    with open("/data/boot.tmp", "w") as f:
        json.dump(s, f)
    os.rename("/data/boot.tmp", "/data/boot.json")
    return True


def factory(force=False):
    """OSが無い、または壊れたとき、土台に入っているOSを入れ直す"""
    import jihanki_factory as F
    same = False
    if exists("/main.py"):
        with open("/main.py", "rb") as f:
            same = f.read() == F.MAIN
    if not same:
        with open("/main.tmp", "wb") as f:
            f.write(F.MAIN)
        os.rename("/main.tmp", "/main.py")
    if not force and (exists("/slot_a/ok") or exists("/slot_b/ok")):
        return False
    install("/slot_a", F)
    if exists("/data/boot.json"):
        os.remove("/data/boot.json")
    return True


def feed():
    try:
        import basectl
        basectl.feed()
    except ImportError:
        pass


def boot():
    feed()
    for n in range(4):
        try:
            fs, did = prepare()
            break
        except Exception as e:
            print("データ置き場:", repr(e))
            if n == 3:              # どうしても開けないなら、作り直して動くほうを選ぶ
                vfs.VfsLfs2.mkfs(dev(NEW), progsize=256)
                fs, did = mount(NEW), "new"
    vfs.mount(fs, "/")
    if did == "moved":
        print("データを新しい場所へ移しました")
    try:
        if factory():
            print("OSを入れ直しました")
        elif upgrade():
            print("新しいOSも入れました")
    except (ImportError, OSError, ValueError, KeyError) as e:
        print("factory:", repr(e))
    feed()
