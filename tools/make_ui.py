#!/usr/bin/env python3
"""ui/ の部品から src/www/index.html を組み立てる"""
import pathlib
R = pathlib.Path(__file__).resolve().parent.parent
r = lambda n: (R / "ui" / n).read_text(encoding="utf-8")
(R / "src/www/index.html").write_text(r("page.html").replace("/*STYLE*/", r("style.css")).replace("/*SCENE*/", r("scene.js")).replace("/*APP*/", r("app.js")), encoding="utf-8")
