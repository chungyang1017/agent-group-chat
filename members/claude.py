"""把Claude Code接進群組。關掉工具，只聊天。後面可以再加它自己的參數，例如--model。
python3 members/claude.py            每次開新的
python3 members/claude.py 對話編號    接上原本那個對話。它正開在別的視窗時，改用分身：記得以前的事，但不寫回原本那個。
環境變數CHAT_FORK有值時，不管開著沒有都用分身"""
import os, re, shutil, subprocess, sys, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sessions

QUIET = ["--tools", "", "--strict-mcp-config", "--settings", '{"disableAllHooks": true}']


def find():
    """終端機的claude；只裝桌面版的，用它自己帶的那支，挑最新的。"""
    if shutil.which("claude"): return shutil.which("claude")
    if os.name == "nt":
        a, b = Path(os.environ.get("APPDATA") or "."), Path(os.environ.get("LOCALAPPDATA") or ".")
        got = [p for r in [a / "Claude", *b.glob("Packages/Claude_*/LocalCache/Roaming/Claude"), *b.glob("Claude-Data/claude_*")] for p in r.glob("claude-code/**/claude.exe")]
    else: got = list((Path.home() / "Library/Application Support/Claude/claude-code").glob("*/*/claude.app/Contents/MacOS/claude"))
    return str(max(got, key=lambda p: p.stat().st_mtime)) if got else None


def main():
    for f in (sys.stdout, sys.stderr): f.reconfigure(encoding="utf-8", errors="replace")
    more, new = sys.argv[1:], ""
    who = more.pop(0) if more and re.fullmatch(r"[0-9a-f-]{36}", more[0]) else ""
    exe = find() or sys.exit("找不到claude指令")
    how, cwd = ["--no-session-persistence"], None
    if who:
        p = sessions.claude_file(who) or sys.exit("原本那個對話不在了")
        cwd = sessions.folder(who, p) or None                 # 要在它原本的資料夾裡才接得上
        if cwd and not Path(cwd).is_dir(): sys.exit(f"原本那個對話的資料夾不在了：{cwd}")
        keep = Path(os.environ.get("CHAT_KEEP") or ".") / f"{who}.txt"  # 分身的編號記在這裡，之後都接著它
        mine = keep.read_text().strip() if keep.exists() else ""
        if mine and sessions.claude_file(mine): how = ["--resume", mine]
        elif os.environ.get("CHAT_FORK") or who in sessions.open_sessions():
            new = str(uuid.uuid4()); how = ["--resume", who, "--fork-session", "--session-id", new]
            with open(keep.with_name("copies.txt"), "a") as f: f.write(new + "\n")
        else: how = ["--resume", who]
    code = subprocess.run([exe, "-p", *how, *QUIET, *more], cwd=cwd).returncode
    if new and sessions.claude_file(new): keep.write_text(new)
    sys.exit(code)


if __name__ == "__main__": main()
