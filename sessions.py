"""找這台電腦上已經有的AI對話：Claude Code、Codex、Antigravity。只看名稱，不把內容拿出來。
讀的是它們自己存的檔案，那不是公開的格式，改版後可能要跟著改。"""
import json, os, re, shutil, sqlite3, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from members import antigravity, claude, codex

CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
CODEX = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
APPS = {"claude": "Claude Code", "codex": "Codex", "antigravity": "Antigravity"}
TITLES, HELPER, AGY, HAVE, DESK = {}, {}, {"t": 0, "list": []}, {}, {"t": 0, "all": []}


def installed():
    """這台裝了哪幾家，問一次就記著。"""
    if not HAVE: HAVE.update(claude=bool(claude.find()), codex=bool(codex.find()), antigravity=bool(shutil.which("agy")))
    return [k for k in APPS if HAVE[k]]


def find(word="", skip=()):
    """三家放在一起找。名字越前面就對上的越前面，一樣的話新的在前。skip是群組自己開的分身。"""
    w = word.lower()
    got, one = [{**x, "name": short(x["name"])} for x in [*in_claude(skip), *in_codex(skip), *in_agy()]], {}
    for x in sorted(got, key=lambda x: -x["when"]): one.setdefault((x["app"], x["name"]), x)     # 同一家又同名，只留最近用的那個
    got = one.values()
    return sorted((x for x in got if w in x["name"].lower()), key=lambda x: (x["name"].lower().find(w), -x["when"]))


def desktop():
    """Claude桌面版側邊欄的清單，記30秒。沒裝桌面版就是空的。"""
    if time.time() - DESK["t"] > 30:
        a, b = Path(os.environ.get("APPDATA") or "."), Path(os.environ.get("LOCALAPPDATA") or ".")
        roots = [Path.home() / "Library/Application Support/Claude"] if os.name != "nt" else [a / "Claude", *b.glob("Packages/Claude_*/LocalCache/Roaming/Claude"), *b.glob("Claude-Data/claude_*")]
        got = [read_json(f, {}) for r in roots for f in (r / "claude-code-sessions").glob("*/*/local_*.json")]
        DESK.update(t=time.time(), all=[d for d in got if isinstance(d, dict) and d.get("cliSessionId")])
    return DESK["all"]


def folder(i, p):
    """這個對話現在的資料夾。搬過家的，桌面版記的才是新的。"""
    now = next((d.get("cwd") for d in desktop() if d["cliSessionId"] == i), None)
    return now if now and Path(now).is_dir() else title_of(p, p.stat())[1]


def claude_file(i): return next((CLAUDE / "projects").glob(f"*/{i}.jsonl"), None) if re.fullmatch(r"[0-9a-f-]{36}", i) else None


def read_json(p, other):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): return other


def open_sessions():
    """現在開在視窗裡的對話編號。"""
    got = set()
    for p in (CLAUDE / "sessions").glob("*.json"):
        d = read_json(p, {})
        try:
            if running(int(d["pid"])): got.add(d.get("sessionId"))
        except (KeyError, TypeError, ValueError): continue
    return got


def running(pid):
    if os.name == "nt":                          # Windows的os.kill會真的把程式關掉，不能拿來查
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)
        if not h: return k.GetLastError() == 5   # 5是沒有權限看，代表還在跑
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code)); k.CloseHandle(ctypes.c_void_p(h))
        return code.value == 259
    try: os.kill(pid, 0); return True
    except PermissionError: return True
    except OSError: return False


def by_itself(b):
    """排程自己跑出來的，不是你開的對話：第一句話是排程的指令。"""
    n = 0
    for l in b.splitlines():
        if b'"type":"user"' not in l.replace(b'": ', b'":'): continue
        try: d = json.loads(l)
        except ValueError: continue
        if not isinstance(d, dict) or d.get("type") != "user": continue
        c = (d.get("message") or {}).get("content")
        x = c if isinstance(c, str) else " ".join(str(y.get("text") or "") for y in c if isinstance(y, dict)) if isinstance(c, list) else ""
        if re.search(r"(^|</system-reminder>)\s*<scheduled-task name=", x): return True
        n += 1
        if n == 3: break
    return False


def title_of(p, st):
    k = (st.st_mtime_ns, st.st_size)
    if TITLES.get(p, (None,))[0] == k: return TITLES[p][1]
    with open(p, "rb") as f:                     # 檔案可能很大，只讀頭尾
        b = f.read(65536)
        if st.st_size > 65536: f.seek(max(65536, st.st_size - 524288)); b += b"\n" + f.read()
    mine = auto = cwd = ""
    if by_itself(b[:65536]): TITLES[p] = (k, ("", "")); return "", ""
    for l in b.splitlines():
        if b'"custom-title"' not in l and b'"ai-title"' not in l and (cwd or b'"cwd"' not in l): continue
        try: d = json.loads(l)
        except ValueError: continue
        if not isinstance(d, dict): continue
        if d.get("type") == "custom-title": mine = str(d.get("customTitle") or "")
        elif d.get("type") == "ai-title": auto = str(d.get("aiTitle") or "")
        cwd = cwd or str(d.get("cwd") or "")
    TITLES[p] = (k, (mine or auto, cwd))
    return TITLES[p][1]


def in_claude(skip=(), limit=600):
    """桌面版的照側邊欄列，封存的、排程跑的不列；其他的是終端機裡開的。
    同名又同資料夾的，多半是同一個對話留下的舊紀錄，只列最新的；其中一個開著就算開著。"""
    files, same, live, desk = [], {}, open_sessions(), desktop()
    side = {d["cliSessionId"]: d for d in desk if not d.get("isArchived") and not d.get("scheduledTaskId") and d.get("title") not in (None, "", "Side chat")}
    known = {i for d in desk for i in [d["cliSessionId"], *(d.get("priorCliSessionIds") or [])]}
    for p in (CLAUDE / "projects").glob("*/*.jsonl"):
        try: files.append((p.stat(), p))
        except OSError: pass
    for st, p in sorted(files, key=lambda x: -x[0].st_mtime)[:limit]:
        if p.stem in side:
            if p.stem not in skip: same[p.stem] = {"id": p.stem, "app": "claude", "name": side[p.stem]["title"], "when": st.st_mtime, "open": p.stem in live, "busy": False}
            continue
        if p.stem in known or desk and by_desktop(p): continue
        try: name, cwd = title_of(p, st)
        except OSError: continue
        if p.stem in skip or not name or name == "Side chat": continue
        if (name, cwd) in same: same[name, cwd]["open"] |= p.stem in live
        else: same[name, cwd] = {"id": p.stem, "app": "claude", "name": name, "when": st.st_mtime, "open": p.stem in live, "busy": False}
    return list(same.values())


def by_desktop(p):
    """桌面版開的，但側邊欄已經沒有了，就不列。"""
    try:
        with open(p, "rb") as f: return b'"entrypoint":"claude-desktop"' in f.read(262144)
    except OSError: return True


def put_away():
    """Codex裡封存掉的。讀不到就當作沒有。"""
    try:
        c = sqlite3.connect(f"{(CODEX / 'state_5.sqlite').as_uri()}?mode=ro", uri=True, timeout=2)
        try: return {str(x) for x, in c.execute("select id from threads where archived = 1")}
        finally: c.close()
    except (sqlite3.Error, ValueError): return set()


def helper(p):
    """Codex自己叫出來幫忙的小對話，不列。看紀錄檔第一行就知道。"""
    if p not in HELPER:
        try:
            with open(p, encoding="utf-8", errors="replace") as f: s = (json.loads(f.readline()).get("payload") or {}).get("source")
        except (OSError, ValueError, AttributeError): s = None
        HELPER[p] = isinstance(s, dict) and "subagent" in s
    return HELPER[p]


def in_codex(skip=()):
    """名稱在session_index.jsonl，同一個編號以最後一行為準。看不出是不是開著，所以一律當成開著。"""
    names, got, skip = {}, [], {*skip, *put_away()}
    try: lines = (CODEX / "session_index.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return []
    for l in lines:
        try: d = json.loads(l); names[str(d["id"])] = str(d["thread_name"])
        except (ValueError, KeyError, TypeError): continue
    for p in (CODEX / "sessions").glob("*/*/*/rollout-*.jsonl"):
        i = p.stem[-36:]
        if i not in skip and names.get(i) and not helper(p): got.append({"id": i, "app": "codex", "name": names[i], "when": p.stat().st_mtime, "open": True, "busy": False})
    return got


def in_agy():
    """問一次記30秒。"""
    if time.time() - AGY["t"] > 30:
        AGY["t"] = time.time()
        AGY["list"] = [{**x, "app": "antigravity", "open": False} for x in antigravity.everyone()]
    return AGY["list"]


def short(name):
    """有的對話拿整段話當名稱，只留開頭。"""
    name = " ".join(name.split())
    return name if len(name) <= 28 else name[:27] + "…"


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for x in find(" ".join(sys.argv[1:]))[:40]: print(x["id"], APPS[x["app"]], x["name"], sep="\t")
