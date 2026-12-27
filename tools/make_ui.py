#!/usr/bin/env python3
"""ui/ の部品から src/www/ の3つの画面を組み立てる（自販機、友達のログイン、最初の設定）"""
import pathlib
R = pathlib.Path(__file__).resolve().parent.parent
r = lambda n: (R / "ui" / n).read_text(encoding="utf-8")


def page(out, base, app, title=""):
    h = r(base).replace("/*TITLE*/", title).replace("/*STYLE*/", r("style.css")).replace("/*SCENE*/", r("scene.js")).replace("/*APP*/", app)
    (R / "src/www" / out).write_text(h, encoding="utf-8")


page("index.html", "page.html", r("app.js").replace("/*QR*/", r("qr.js")).replace("/*MAKE*/", r("make.js")).replace("/*FEEL*/", r("feel.js")).replace("/*AI*/", r("ai_model.js") + r("ai.js")).replace("/*MORE*/", r("more.js") + r("look.js") + r("plus.js") + r("pad.js")).replace("/*EVENT*/", r("event.js")))
page("login.html", "gate.html", r("login.js"), "Wi-Fiにログイン")
page("setup.html", "gate.html", r("qr.js") + r("setup.js"), "自販機の設定")
