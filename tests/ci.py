#!/usr/bin/env python3
"""試験をまとめて動かす。GitHub でも手元でも同じ。

  python3 tests/ci.py 名前 名前 ...       同時に動かす（名前は下の TESTS）
  python3 tests/ci.py --update 名前 ...   合格したら、合格した項目の数を tests/counts.json に書く（項目を増やしたとき）
  python3 tests/ci.py --check             名前の書き忘れ、つなぎ忘れがないかを見る
合格した項目（OK で始まる行）が tests/counts.json より少なければ、不合格にする。"""
import json, os, pathlib, re, signal, subprocess, sys, threading, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
COUNTS = ROOT / "tests/counts.json"
CUSTOM = {"MICROPYTHON": os.environ.get("MP_CUSTOM", "/tmp/mp/micropython")}      # 送信とコントローラーの芯が入ったMicroPython（tests/mp_unix.sh）
RELAY = {"RELAY": os.environ.get("RELAY", "/tmp/rl")}                             # miniflare@4 と ws の入ったフォルダ
PY = sys.executable
# 名前: (命令, 環境変数)。同時に動かせるように、ポートは全部ちがう。apt のMicroPythonと、自分で作ったMicroPythonの両方で試すものは、名前を分ける
TESTS = {
    "engine": ("gcc -w -O1 -fsanitize=address,undefined firmware/relay/test_engine.c -o /tmp/nt && /tmp/nt", {}),
    "pages": (PY + " tools/make_ui.py && git diff --exit-code src/www && echo 'OK src/www は ui/ から作ったものと同じ' && python3 tools/make_relay.py --check && echo 'OK 中継所の道選びは、画面のページと同じ'", {}),
    "https": (PY + " tests/https.py", {}),
    "move": (PY + " tests/move.py", {"CUTS": "60"}),
    "run-main": (PY + " tests/run.py main", {}),
    "run-deep": (PY + " tests/run.py deep", {"PORT": "8315"}),
    "run-update": (PY + " tests/run.py setup update", {"PORT": "8320"}),
    "six": (PY + " tests/six.py", {}),
    "base": (PY + " tests/base.py", {}),
    "mem": (PY + " tests/mem.py", {"HEAP": "450k"}),                              # 限界は442k
    "six-custom": (PY + " tests/six.py", CUSTOM),
    "mem-custom": (PY + " tests/mem.py", {**CUSTOM, "HEAP": "430k"}),              # 限界は420k。Picoと同じ版のMicroPython
    "seven-custom": (PY + " tests/seven.py", {**CUSTOM, **RELAY}),
    "firmware": ("sh firmware/build.sh 899 > /tmp/fw.log 2>&1 || { tail -40 /tmp/fw.log; exit 1; }; s=$(stat -c %s firmware/dist/base-899.bin); echo \"大きさ $s\"; test \"$s\" -lt 1040384 && echo 'OK 土台を作れて、区画に入る大きさ' && "
                 + PY + " tests/https.py --only firmware/dist/base-899.bin", {}),
    "pad": ("sh tests/pad.sh", {"BT": os.environ.get("BT", "/tmp/jihanki-mp/lib/btstack")}),
    "screen": (PY + " tests/screen.py", RELAY),
    "walk": (PY + " tests/walk.py", RELAY),
    "work-a": (PY + " tests/work.py", {**RELAY, "ONLY": "walk,day"}),
    "work-c": (PY + " tests/work.py", {**RELAY, "ONLY": "pave", "PORT": "8495"}),
    "work-b": (PY + " tests/work.py", {**RELAY, "ONLY": "lap", "PORT": "8493"}),
    **{"ui-1%s" % k: (PY + " tests/ui.py", {"UI_PART": "1", "UI_HALF": k, "NOTICE": "15"}) for k in "ab"},      # GitHubの機械は3Dの描画が遅いので、細かく手分けする
    **{"ui-%d" % i: (PY + " tests/ui.py", {"UI_PART": str(i), "NOTICE": "15"}) for i in (2, 4)},
    **{"ui-3%s" % k: (PY + " tests/ui.py", {"UI_PART": "3", "UI_PAGES": "%d/9" % i}) for i, k in enumerate("abcdefghi")},      # 管理のページ
    "new4": (PY + " tests/new4.py", CUSTOM),
}
LIMIT = int(os.environ.get("LIMIT", 420))         # これより長くかかったら止めて、不合格にする（秒）
lock = threading.Lock()


def say(s):
    with lock: print(s, flush=True)


def run(name, many):
    """1つ動かす。(秒, 出力の行, 終わりの番号, 時間切れか)"""
    cmd, env = TESTS[name]; t = time.time(); out = []
    p = subprocess.Popen(["bash", "-o", "pipefail", "-c", cmd], cwd=ROOT, env={**os.environ, "PYTHONUNBUFFERED": "1", **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
    late = []
    def stop():
        late.append(1)
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    w = threading.Timer(LIMIT, stop); w.start()
    for l in p.stdout:
        out.append(l.rstrip("\n")); say("%s%5.0f秒 %s" % ("[%s] " % name if many else "", time.time() - t, out[-1]))
    p.wait(); w.cancel()
    return time.time() - t, out, p.returncode, bool(late)


def judge(name, r, want):
    """だめだった理由。合格なら空"""
    sec, out, code, late = r; n = sum(l.startswith("OK") for l in out); why = []
    if late: why.append("%d秒たっても終わりません" % LIMIT)
    why += [l for l in out if re.match(r"NG\b|NG ", l)][:5]
    if code and not why:
        e = [l for l in out if re.match(r"\w*(Error|Exception|Exit)\b.*|FAIL|起動しません", l)]
        why.append(e[-1] if e else "途中で止まりました（番号 %d）" % code)
    if not why and name not in want: why.append("tests/counts.json に %s がありません。python3 tests/ci.py --update %s で書けます" % (name, name))
    if not why and n < want[name]: why.append("合格した項目が %d に減りました（前は %d）。とばされた項目があります" % (n, want[name]))
    return n, why


def esc(s): return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def summary(s):
    f = os.environ.get("GITHUB_STEP_SUMMARY")
    if f:
        with open(f, "a", encoding="utf-8") as h: h.write(s + "\n")


def report(name, r, n, why):
    sec, out, _, _ = r
    if not why:
        say("合格 %s: %d項目、%.0f秒" % (name, n, sec)); summary("- ✅ **%s** %d項目、%.0f秒" % (name, n, sec)); return
    last = next((l[3:] for l in reversed(out) if l.startswith("OK")), "（まだ1つも合格していません）")
    tail = "\n".join(out[-40:])
    say("\n===== 不合格 %s =====\n%s\n最後に合格した項目: %s\n----- 記録の終わり -----\n%s\n=====" % (name, "\n".join(why), last, tail))
    if os.environ.get("GITHUB_ACTIONS"): say("::error title=不合格 %s::%s" % (name, esc("%s\n最後に合格した項目: %s" % ("\n".join(why), last))))
    summary("### ❌ 不合格: %s（%.0f秒、%d項目まで合格）\n\n%s\n\n最後に合格した項目: %s\n\n<details open><summary>記録の終わり</summary>\n\n````\n%s\n````\n</details>\n" % (name, sec, n, "\n".join("- **%s**" % x.replace("*", "＊") for x in why), last, tail))


def check():
    """試験を足したのに、つなぎ忘れて動いていない、ということを防ぐ"""
    bad = []; want = json.loads(COUNTS.read_text(encoding="utf-8"))
    text = {p.name: re.sub(r"(?m)(^|\s)#.*$", "", p.read_text(encoding="utf-8")) for p in (ROOT / ".github/workflows").glob("*.yml")}
    names = [n for t in text.values() for a, b in re.findall(r"\btests: ([^},\n]*)|ci\.py ([^\n|&;]*)", t) for n in (a + " " + b).split()]
    for k in TESTS:
        if k not in want: bad.append("tests/counts.json に %s がありません" % k)
        c = names.count(k)
        if c != 1: bad.append("%s は、GitHubで1回だけ動くはずが %d回です" % (k, c))
    bad += ["tests/counts.json の %s は、どの試験でもありません" % k for k in want if k not in TESTS]
    rel = text["release.yml"]; jobs = re.findall(r"(?m)^  ([\w-]+):\s*$", rel[rel.index("\njobs:"):])
    need = re.search(r"(?ms)^  sign:\s*$.*?^    needs: \[(.*?)\]", rel); need = {x.strip() for x in need[1].split(",")} if need else set()
    bad += ["署名（sign）が %s を待っていません" % j for j in jobs if j not in need | {"sign", "end"}]
    if len(re.findall(r"secrets\.UPDATE_KEY", rel)) != 1 or any("UPDATE_KEY" in t for k, t in text.items() if k != "release.yml"): bad.append("UPDATE_KEY を使ってよいのは、sign の1か所だけです")
    return bad


def main():
    a = sys.argv[1:]
    if a == ["--check"]:
        bad = check()
        for b in bad: say("NG " + b); os.environ.get("GITHUB_ACTIONS") and say("::error title=試験のつなぎ忘れ::" + esc(b)); summary("- ❌ " + b)
        if not bad: say("OK 全部の試験が1回ずつ動き、署名は全部を待つ")
        return bool(bad)
    up = "--update" in a; names = [x for x in a if x != "--update"]
    if not names or [x for x in names if x not in TESTS]: sys.exit("名前は %s です" % "、".join(TESTS))
    want = json.loads(COUNTS.read_text(encoding="utf-8")) if COUNTS.exists() else {}
    got = {}
    th = [threading.Thread(target=lambda k=k: got.__setitem__(k, run(k, len(names) > 1))) for k in names]
    [x.start() for x in th]; [x.join() for x in th]
    bad = False
    for k in names:
        n, why = judge(k, got[k], {**want, k: 0} if up else want); report(k, got[k], n, why); bad |= bool(why)
        if up and not why: want[k] = n
    if up: COUNTS.write_text(json.dumps(dict(sorted(want.items())), indent=1) + "\n", encoding="utf-8")
    return bad


if __name__ == "__main__":
    sys.exit(main())
