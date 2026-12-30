"""把Antigravity接進群組。
python3 members/antigravity.py            每次開新的
python3 members/antigravity.py 對話編號    接上原本那個對話：桌面版開著就直接送進去，沒開就用agy指令
桌面版那一段用的是它本機的內部連線，它改版後可能要跟著改。"""
import json, os, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

HOME = Path.home() / ".gemini/antigravity"
SENDER = Path("/Applications/Antigravity.app/Contents/Resources/bin/language_server")


def app():
    """正開著的桌面版：回傳（位址, 通行碼）。沒開就是None。"""
    if not SENDER.is_file(): return None                       # 目前只有Mac版知道怎麼接
    for p in sorted((HOME / "daemon").glob("hub_*.json"), key=lambda p: -p.stat().st_mtime):
        try:
            d = json.loads(p.read_text(encoding="utf-8")); os.kill(int(d["pid"]), 0)
            return f"127.0.0.1:{int(d['httpPort'])}", str(d["csrfToken"])
        except (OSError, ValueError, KeyError, TypeError): continue


def ask_app(hub, what, body):
    q = urllib.request.Request(f"http://{hub[0]}/product.v1.ConversationService/{what}", json.dumps(body).encode(),
                               {"Content-Type": "application/json", "Connect-Protocol-Version": "1", "x-antigravity-csrf-token": hub[1]})
    with urllib.request.urlopen(q, timeout=10) as r: return json.loads(r.read())


def in_app(hub):
    got = []
    for c in ask_app(hub, "ListConversations", {"pageSize": 50, "includeArchived": False}).get("conversations", []):
        st = c.get("state") or {}
        try: when = time.mktime(time.strptime(st.get("updateTime", "")[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
        except ValueError: when = 0
        got.append({"id": c["id"], "name": (c.get("annotations") or {}).get("title") or st.get("summary") or "（沒有名稱）", "when": when, "busy": st.get("runState") != "RUN_STATE_IDLE"})
    return got


def in_cli():
    exe, got = shutil.which("agy"), []
    if not exe: return got
    out = subprocess.run([exe, "conversations", "list", "--limit", "0", "--sort", "age"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20).stdout
    for l in out.splitlines():
        m = re.match(r"([0-9a-f-]{36})\s+[\d.]+ \w+\s+(\d{4}-\d\d-\d\d \d\d:\d\d)\s+(\S+)\s+(.+)", l)
        if m: got.append({"id": m[1], "name": m[4].strip(" #"), "when": time.mktime(time.strptime(m[2], "%Y-%m-%d %H:%M")), "busy": m[3] != "idle"})
    return got


def everyone():
    """桌面版開著就只列它裡面的對話，那些才有名稱；指令跑過的一次性對話很多，混在一起會找不到人。"""
    try: got = in_app(app()) if app() else []
    except (OSError, ValueError, KeyError): got = []
    try: return got or in_cli()
    except (OSError, ValueError, subprocess.TimeoutExpired): return []


def said(log, start):
    """紀錄檔從第start行以後，它說的話。太長的在另一份完整的檔裡。"""
    try: lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: return []
    full, got = None, []
    for i, l in enumerate(lines[start:], start):
        try: d = json.loads(l)
        except ValueError: continue
        if d.get("type") != "PLANNER_RESPONSE": continue
        if "content" in (d.get("truncated_fields") or []):
            try:
                full = full or log.with_name("transcript_full.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
                d = json.loads(full[i])
            except (OSError, ValueError, IndexError): pass
        if str(d.get("content") or "").strip(): got.append(d["content"].strip())
    return got


def through_app(hub, who, text):
    log = HOME / "brain" / who / ".system_generated/logs/transcript.jsonl"
    start = len(log.read_text(encoding="utf-8", errors="replace").splitlines()) if log.exists() else 0
    r = subprocess.run([str(SENDER), "agentapi", "send-message", who, text], capture_output=True, text=True, timeout=30,
                       env={**os.environ, "ANTIGRAVITY_LS_ADDRESS": hub[0], "ANTIGRAVITY_CSRF_TOKEN": hub[1]})
    if r.returncode: sys.exit((r.stderr or r.stdout)[-1000:] or "送不進去")
    t0, ran = time.time(), False
    while True:                                                # 等多久由聊天室決定，太久它會把這支停掉
        time.sleep(1)
        state = (ask_app(hub, "GetConversation", {"conversationId": who}).get("state") or {}).get("runState")
        ran = ran or state == "RUN_STATE_RUNNING"
        got = said(log, start)
        if state == "RUN_STATE_IDLE" and got: return got[-1]
        if state == "RUN_STATE_IDLE" and (ran or time.time() - t0 > 60): sys.exit("它停下來了，但沒有留下回答")


def through_cli(who, text):
    agy = shutil.which("agy") or sys.exit("找不到agy指令")
    r = subprocess.run([agy, *(["--conversation", who] if who else []), "--sandbox", "--disable-slash-commands", "--output-format", "json", "-p", text],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try: d = json.loads(r.stdout)
    except ValueError: d = {}
    if r.returncode or d.get("status") != "SUCCESS" or not str(d.get("response") or "").strip(): sys.exit((r.stderr + r.stdout)[-1000:] or "agy沒有回")
    return d["response"].strip()


if __name__ == "__main__":
    for f in (sys.stdin, sys.stdout, sys.stderr): f.reconfigure(encoding="utf-8", errors="replace")
    who, text = (sys.argv[1:] + [""])[0], sys.stdin.read()
    hub = app() if who else None
    print(through_app(hub, who, text) if hub and who in {x["id"] for x in in_app(hub)} else through_cli(who, text))
