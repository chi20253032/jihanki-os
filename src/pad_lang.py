# マクロの言葉。人が読める文を、C言語の芯が動かす形（1手順9バイト）に変える
#   A 0.1          Aを0.1秒押して、はなす        L+A 0.2        同時に押す
#   wait 1         1秒待つ                       l(100,0) 2     左スティックを右へ2秒（r( ) は右スティック）
#   hold L         Lを押したままにする           free L / free  はなす
#   repeat 5 ... end  くり返す                   # から後ろは、メモ
BTN = {"Y": 0, "X": 1, "B": 2, "A": 3, "R": 6, "ZR": 7, "MINUS": 8, "PLUS": 9, "RS": 10, "LS": 11, "HOME": 12, "CAPTURE": 13, "DOWN": 16, "UP": 17, "RIGHT": 18, "LEFT": 19, "L": 22, "ZL": 23}
SYSTEM = 1 << 12 | 1 << 13      # HOMEと撮影。許したときだけ使える
STEPS = 2000
TOTAL = 7_200_000               # 1回の実行の上限。2時間
GAP = 50                        # 押したあと、はなしておく時間（ミリ秒）。続けて押しても1回ずつ伝わる


class Bad(ValueError):
    pass


def ms(v, n):
    try:
        t = round(float(v) * 1000)
    except ValueError:
        raise Bad("%d行目: 秒の書き方がおかしいです（%s）" % (n, v[:10]))
    if not 20 <= t <= 60000:
        raise Bad("%d行目: 時間は0.02〜60秒にしてください" % n)
    return t


def stick(v, n):
    try:
        x, y = (int(k) for k in v.split(","))
    except ValueError:
        raise Bad("%d行目: スティックは l(横,たて) の形で書きます" % n)
    if not -100 <= x <= 100 or not -100 <= y <= 100:
        raise Bad("%d行目: スティックは-100〜100です" % n)
    return x, y


def keys(v, n):
    """L+A や l(100,0)+B を、(ボタン, 左, 右) に"""
    b, l, r = 0, None, None
    for k in v.split("+"):
        if k[:2] in ("l(", "r(") and k[-1:] == ")":
            if k[0] == "l":
                l = stick(k[2:-1], n)
            else:
                r = stick(k[2:-1], n)
        elif k.upper() in BTN:
            b |= 1 << BTN[k.upper()]
        else:
            raise Bad("%d行目: 「%s」というボタンはありません" % (n, k[:12]))
    return b, l, r


def pack(t, b, s):
    return bytes((t & 255, t >> 8, b & 255, b >> 8 & 255, b >> 16, s[0] & 255, s[1] & 255, s[2] & 255, s[3] & 255))


def build(text, home=False):
    """(手順のバイト列, かかる時間ミリ秒)。まちがいは、何行目かを付けて知らせる"""
    if len(text) > 4000:
        raise Bad("長すぎます。4000文字までです")
    held = 0
    hs = [0, 0, 0, 0]
    stack = [[1, bytearray(), 0, 0]]        # [回数, 手順, 時間, 何行目]

    def add(t, b, s):
        x = stack[-1]
        if len(x[1]) >= STEPS * 9:
            raise Bad("手順が多すぎます。%dまでです" % STEPS)
        x[1].extend(pack(t, b, s))
        x[2] += t
    for n, line in enumerate(text.replace(";", "\n").split("\n"), 1):
        w = line.split("#")[0].replace(", ", ",").split()
        if not w:
            continue
        c = w[0].lower()
        if c == "wait" and len(w) == 2:
            add(ms(w[1], n), held, hs)
        elif c == "repeat" and len(w) == 2:
            if not w[1].isdigit() or not 1 <= int(w[1]) <= 1000:
                raise Bad("%d行目: くり返しは1〜1000回です" % n)
            if len(stack) > 4:
                raise Bad("%d行目: くり返しの中のくり返しは4つまでです" % n)
            stack.append([int(w[1]), bytearray(), 0, n])
        elif c == "end" and len(w) == 1:
            if len(stack) < 2:
                raise Bad("%d行目: 対になるrepeatがありません" % n)
            k, body, t, _ = stack.pop()
            x = stack[-1]
            if (len(x[1]) + len(body) * k) > STEPS * 9:
                raise Bad("%d行目: くり返すと手順が多すぎます。%dまでです" % (n, STEPS))
            x[1].extend(bytes(body) * k)
            x[2] += t * k
        elif c == "hold" and len(w) == 2:
            b, l, r = keys(w[1], n)
            held |= b
            hs = list(l or hs[:2]) + list(r or hs[2:])
        elif c == "free" and len(w) < 3:
            if len(w) == 1:
                held, hs = 0, [0, 0, 0, 0]
            else:
                b, l, r = keys(w[1], n)
                held &= ~b
                hs = ([0, 0] if l else hs[:2]) + ([0, 0] if r else hs[2:])
        elif len(w) < 3:
            b, l, r = keys(w[0], n)
            t = ms(w[1], n) if len(w) == 2 else 100
            add(t, held | b, list(l or hs[:2]) + list(r or hs[2:]))
            if b & ~held:
                add(GAP, held, hs)
        else:
            raise Bad("%d行目: 書き方がわかりません" % n)
    if len(stack) > 1:
        raise Bad("%d行目のrepeatに、endがありません" % stack[-1][3])
    _, body, t, _ = stack[0]
    if not body:
        raise Bad("手順がありません")
    if not home:
        for i in range(3, len(body), 9):
            if body[i] & (SYSTEM >> 8):
                raise Bad("HOMEと撮影ボタンは、止めてあります。設定で許すと使えます")
    if t > TOTAL:
        raise Bad("長すぎます。1回は2時間までです")
    return bytes(body), t


def tell(body, most=12):
    """手順を、読める文に戻す（試し運転で見せる）"""
    names = {v: k for k, v in BTN.items()}
    out = []
    for i in range(0, min(len(body), most * 9), 9):
        s = body[i:i + 9]
        t, b = s[0] | s[1] << 8, s[2] | s[3] << 8 | s[4] << 16
        v = [x - 256 if x > 127 else x for x in s[5:]]
        k = [names[n] for n in range(24) if b >> n & 1]
        if v[0] or v[1]:
            k.append("左スティック(%d,%d)" % (v[0], v[1]))
        if v[2] or v[3]:
            k.append("右スティック(%d,%d)" % (v[2], v[3]))
        out.append("%s %.2f秒" % ("＋".join(k) or "待つ", t / 1000))
    if len(body) > most * 9:
        out.append("ほか%d手順" % (len(body) // 9 - most))
    return out
