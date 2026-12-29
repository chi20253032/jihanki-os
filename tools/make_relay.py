#!/usr/bin/env python3
"""中継所の道選びの部品をそろえる。relay/src/vision.txt（画面のページ用）から、relay/src/vision.js（中継所の中用）を作る。--check は、そろっているかを見るだけ"""
import pathlib, sys
R = pathlib.Path(__file__).resolve().parent.parent / "relay/src"
t = "// tools/make_relay.py が vision.txt から作る。直すのは vision.txt のほう\n" + (R / "vision.txt").read_text(encoding="utf-8").rstrip() + "\nexport default VISION;\n"
if "--check" in sys.argv: sys.exit(0 if (R / "vision.js").read_text(encoding="utf-8") == t else "vision.js が古いです。python3 tools/make_relay.py を実行してください")
(R / "vision.js").write_text(t, encoding="utf-8")
