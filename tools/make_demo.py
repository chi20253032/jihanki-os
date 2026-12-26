#!/usr/bin/env python3
"""Picoなしで触れるデモを demo/index.html に作る"""
import pathlib
R = pathlib.Path(__file__).resolve().parent.parent
h = (R / "src/www/index.html").read_text(encoding="utf-8").replace("<title>おうち自販機</title>", '<title>おうち自販機</title><meta name="claude:search" content="スマホで操作する家庭用ペットボトル自販機の画面デモ。暗いステージに光る3Dのボトルを指で回し、長押しでもらうと飛び出して着地する。管理画面で補充、商品、友達Wi-Fi、健康診断、季節のテーマを試せる。実機にはつながらない。">')
h = h.replace("<!--DEMO-->", "<script>\n" + (R / "tools/demo.js").read_text(encoding="utf-8") + "</script>")
(R / "demo").mkdir(exist_ok=True)
(R / "demo/index.html").write_text(h, encoding="utf-8")
