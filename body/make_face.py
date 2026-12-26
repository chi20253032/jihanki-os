#!/usr/bin/env python3
"""自販機の「顔」。1つの絵から、A4の印刷シート(PDF)と3D設計図の色ごとのSVGを作る。単位mm、原点は面の左上"""
import pathlib, sys
from fontTools.ttLib import TTCollection
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
OUT = pathlib.Path(__file__).parent
F = [f for f in TTCollection("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc").fonts if "JP" in f["name"].getDebugName(1)][0]
GS, CM = F.getGlyphSet(), F.getBestCmap()
NAVY, WHITE, GLOW, BLUE, RED, INK, LAMP, GREY = "#14234f", "#f4f6f8", "#dff0ff", "#1769d2", "#d8263a", "#10182e", "#ffd23c", "#9aa6bd"
SET = [("1", "コーン茶", "#d79a2b", "#f2c230", "#3a2a1c", "2", "お茶", "#a9b83e", "#1f7a45", "#f4f6f2"),
       ("3", "むぎ茶", "#9a4f1c", "#c8372d", "#f4f6f2", "4", "りんご", "#f0dc8c", "#d9343f", "#2f6fd0"),
       ("5", "カフェオレ", "#b98a5e", "#e9d9bd", "#1d3f86", "6", "レモネード", "#f4e58a", "#ffd91f", "#eef0ee")]


def glyphs(s, x, y, h, anchor="m", vert=False):
    """文字を線にする。yは下の線、hは文字の大きさ"""
    k = h / 1000; out = []; w = 0
    if vert:
        for c in s:
            g = CM[ord(c)]; p = SVGPathPen(GS, ntos=lambda v: "%.2f" % v)
            if c in "ー～〜": t = TransformPen(p, (0, k, k, 0, x - .38 * h, y + .06 * h))
            else: t = TransformPen(p, (k, 0, 0, -k, x - GS[g].width * k / 2, y + .88 * h))
            GS[g].draw(t); out.append(p.getCommands()); y += h * 1.04
        return "".join(out)
    W = sum(GS[CM[ord(c)]].width for c in s) * k
    x -= {"m": W / 2, "l": 0, "r": W}[anchor]
    for c in s:
        g = CM[ord(c)]; p = SVGPathPen(GS, ntos=lambda v: "%.2f" % v)
        GS[g].draw(TransformPen(p, (k, 0, 0, -k, x + w, y))); out.append(p.getCommands()); w += GS[g].width * k
    return "".join(out)


def rr(x, y, w, h, r=0):
    if r <= 0: return "M%.2f %.2fh%.2fv%.2fh%.2fz" % (x, y, w, h, -w)
    r = min(r, w / 2, h / 2)
    return "M%.2f %.2fh%.2fa%.2f %.2f 0 0 1 %.2f %.2fv%.2fa%.2f %.2f 0 0 1 %.2f %.2fh%.2fa%.2f %.2f 0 0 1 %.2f %.2fv%.2fa%.2f %.2f 0 0 1 %.2f %.2fz" % (x + r, y, w - 2 * r, r, r, r, r, h - 2 * r, r, r, -r, r, -(w - 2 * r), r, r, -r, -r, -(h - 2 * r), r, r, r, -r)


class Art:
    def __init__(s): s.v = []; s.fx = []
    def add(s, color, d, level=1): s.v.append((level, color, d))
    def shine(s, d, fill, op=1): s.fx.append((d, fill, op, len(s.v)))


def bottle(a, cx, top, liquid, label, cap, name):
    x = cx - 17
    body = "M%.2f %.2fh11v6l4 7c4 6 6 9 6 17v55q0 4-4 4h-23q-4 0-4-4v-55c0-8 2-11 6-17l4-7z" % (cx - 5.5, top + 8.02)
    a.add(liquid, body, 3); a.shine(body, "url(#bt)", 1)
    a.add(cap, rr(cx - 6.5, top, 13, 8, 1.6), 3); a.shine(rr(cx - 6.5, top, 13, 8, 1.6), "url(#bt)", .7)
    a.add(label, rr(x - .2, top + 41, 34.4, 42, .6), 4); a.shine(rr(x - .2, top + 41, 34.4, 42, .6), "url(#bt)", .85)
    lum = sum(int(label[i:i + 2], 16) * k for i, k in ((1, .3), (3, .59), (5, .11)))
    n = len(name); h = min(11, 38 / n / 1.04)
    a.add(INK if lum > 140 else "#ffffff", glyphs(name, cx, top + 41 + (42 - n * h * 1.04) / 2, h, vert=True), 5)


def front(n):
    """前の顔 510x170"""
    a = Art(); A = SET[n]
    a.add(WHITE, rr(0, 0, 510, 170), 0)
    a.add(NAVY, rr(9, 7, 344, 156, 7), 1)
    a.add(GLOW, rr(14, 12, 334, 113, 4), 2); a.shine(rr(14, 12, 334, 113, 4), "url(#gl)")
    a.add("#ffffff", rr(20, 14.5, 322, 5, 2.5), 3)
    a.add(GREY, rr(14, 121, 334, 4), 3)
    for i in range(6):
        k = 0 if i < 3 else 5; cx = 14 + 334 / 6 * (i + .5); cx += -3 if i < 3 else 3
        bottle(a, cx, 21.8, A[k + 2], A[k + 3], A[k + 4], A[k + 1])
        w = 47
        a.add(BLUE, rr(cx - w / 2, 128, w, 10, 1.5), 2); a.add("#ffffff", glyphs("つめた～い", cx, 135.6, 7), 3)
        a.add("#ffffff", rr(cx - w / 2, 140.5, w, 17, 3), 2)
        a.add(INK, glyphs(A[k], cx - 15.5, 153.6, 11), 3); a.add("#2fbf62", rr(cx - 7, 143.5, 27, 11, 5.5), 3); a.shine(rr(cx - 7, 143.5, 27, 11, 5.5), "url(#bn)")
        a.add("#ffffff", glyphs("0円", cx + 6.5, 151.8, 7.6), 4)
    # 右の操作盤
    a.add(NAVY, rr(361, 7, 141, 156, 7), 1)
    a.add(LAMP, rr(368, 13, 127, 21, 4), 2); a.add(INK, glyphs("スマホで選んで1本", 431.5, 27, 12.5), 3)
    for x, t in ((368, "1 自販機を開く"), (433.5, "2 友達Wi-Fi")):
        a.add("#ffffff", rr(x, 38, 61.5, 74, 4), 2); a.add(INK, glyphs(t, x + 30.75, 107.5, 7.2), 3)
    a.add(INK, QR(370.75, 41, 56), 3)
    d = "".join(rr(436.25 + i * 8, y, 5, .6) for i in range(7) for y in (41, 96.4)) + "".join(rr(x, 41 + i * 8, .6, 5) for i in range(7) for x in (436.25, 491.6))
    a.add(GREY, d, 3); a.add(GREY, glyphs("ここに管理画面で", 464.25, 67, 5.6) + glyphs("印刷したQRを貼る", 464.25, 75, 5.6), 3)
    a.add("#0b1533", rr(368, 117, 127, 40, 4), 2)
    a.add("#5dffb0", glyphs("ありがとうございます", 431.5, 131, 9.2), 3)
    for i, c in enumerate(("#5dffb0", LAMP, RED)): a.add(c, rr(373 + i * 9, 141, 6, 6, 3), 3)
    a.add("#ffffff", glyphs("商品は下から出ます", 488, 147, 6.6, "r"), 3)
    a.add(LAMP, "M424 150.5h15l-7.500 5z", 3)
    return a


def header():
    a = Art(); a.add(NAVY, rr(0, 0, 510, 40), 0); a.add("#ffffff", glyphs("取り出し口", 255, 27.5, 19), 1)
    for s in (-1, 1): a.add(LAMP, "".join("M%.1f 12h16l-8 14z" % (255 + s * (92 + i * 30) - 8) for i in range(3)), 1)
    a.add("#0b1533", rr(0, 36.5, 510, 3.5), 1); return a


def lip():
    a = Art(); a.add(NAVY, rr(0, 0, 510, 55), 0); a.add("#0b1533", rr(0, 0, 510, 4), 1)
    a.add("#ffffff", glyphs("手前に転がってきたら、取り出してください", 255, 27, 12.5), 1); a.add(LAMP, glyphs("出ている間は、手を入れないでください", 255, 43, 9.5), 1); return a


def sign():
    a = Art(); a.add(RED, rr(0, 0, 510, 45), 0); a.add("#ffffff", rr(0, 0, 510, 3) + rr(0, 42, 510, 3), 1)
    a.add("#ffffff", glyphs("おうち自販機", 255, 33, 29), 1); a.add(LAMP, glyphs("スマホで1本", 70, 28, 14) + glyphs("ずっと無料", 442, 28, 14), 1); return a


def QR(x, y, size):
    import segno
    m = [list(r) for r in segno.make("http://jihanki.local/", error="m", micro=False).matrix]; n = len(m); u = size / (n + 4)      # まわりの白いふちは紙の余白と合わせて4マス以上
    d = ""
    for r in range(n):
        c = 0
        while c < n:
            if m[r][c]:
                e = c
                while e < n and m[r][e]: e += 1
                d += rr(x + (c + 2) * u, y + (r + 2) * u, (e - c) * u, u); c = e
            else: c += 1
    return d


DEFS = """<defs><linearGradient id="bt"><stop offset="0" stop-color="#000" stop-opacity=".34"/><stop offset=".16" stop-color="#fff" stop-opacity=".55"/><stop offset=".34" stop-color="#fff" stop-opacity="0"/><stop offset=".72" stop-color="#000" stop-opacity=".04"/><stop offset="1" stop-color="#000" stop-opacity=".4"/></linearGradient>
<linearGradient id="gl" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset=".55" stop-color="#e6f4ff" stop-opacity=".6"/><stop offset="1" stop-color="#8fc2ee" stop-opacity=".75"/></linearGradient>
<linearGradient id="bn" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".45"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".22"/></linearGradient></defs>"""


def body(a):
    out = []; fx = list(a.fx)
    for i, (_, c, d) in enumerate(a.v):
        out.append('<path fill="%s" fill-rule="evenodd" d="%s"/>' % (c, d) if False else '<path fill="%s" d="%s"/>' % (c, d))
        while fx and fx[0][3] == i + 1: q = fx.pop(0); out.append('<path fill="%s" opacity="%s" d="%s"/>' % (q[1], q[2], q[0]))
    return "".join(out)


def svg(a, w, h, x=0, vw=None): vw = vw or w; return '<svg xmlns="http://www.w3.org/2000/svg" width="%smm" height="%smm" viewBox="%s 0 %s %s">%s%s</svg>' % (vw, h, x, vw, h, DEFS, body(a))


def pages():
    P = []; mark = '<p class="n">%s　<b>100%%（実際のサイズ）で印刷</b>。この線が10cmなら正しい大きさです <i></i></p>'
    names = ["1・2列", "3・4列", "5・6列"]
    for n in range(3):
        for k, t in ((0, "左"), (255, "右")): P.append((mark % ("前の顔 %s用 %s半分" % (names[n], t))) + svg(front(n), 510, 170, k, 255))
    P.append(mark % "看板と、取り出し口の上（左右をつなげて貼る）" + "".join(svg(x(), 510, h, k, 255) for x, h in ((sign, 45), (header, 40)) for k in (0, 255)))
    P.append(mark % "取り出し口の下（左右をつなげて貼る）" + "".join(svg(lip(), 510, 55, k, 255) for k in (0, 255)))
    return P


def html():
    return """<!DOCTYPE html><meta charset="utf-8"><style>@page{size:A4 landscape;margin:0}*{margin:0;box-sizing:border-box}body{font-family:"Noto Sans CJK JP"}section{width:297mm;height:209.5mm;padding:7mm 21mm 0;break-after:page;overflow:hidden}svg{display:block;outline:.2mm dashed #aab}section svg+svg{margin-top:1.5mm}.n{font-size:9pt;height:9mm;color:#333}.n i{display:inline-block;width:100mm;height:2.5mm;border:solid #333;border-width:0 .3mm .3mm;vertical-align:middle}</style>""" + "".join("<section>%s</section>" % p for p in pages())


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright
    (OUT / "sheet.html").write_text(html(), encoding="utf-8")
    with sync_playwright() as pw:
        b = pw.chromium.launch(); g = b.new_page(); g.goto("file://%s/sheet.html" % OUT); g.pdf(path=str(OUT / "jihanki-face-sheet.pdf"), prefer_css_page_size=True, print_background=True)
        for n, (a, h) in {"front": (front(0), 170), "header": (header(), 40), "lip": (lip(), 55), "sign": (sign(), 45)}.items():
            pass
        full = '<body style="margin:0;background:#888">' + "".join("<div>%s</div>" % svg(a, 510, h) for a, h in ((sign(), 45), (front(0), 170), (header(), 40), (lip(), 55)))
        g.set_viewport_size({"width": 1930, "height": 1180}); g.set_content(full); g.screenshot(path=str(OUT / "face.png"))
