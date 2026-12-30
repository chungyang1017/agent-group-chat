"""把Codex接進群組。只裝桌面版的，會用它自己帶的那支codex；照片也一起附上。只能讀，不能改檔案。
python3 members/codex.py            每次開新的
python3 members/codex.py 對話編號    接上原本那個對話的分身：記得以前的事，但不寫回原本那個"""
import glob, json, os, shutil, subprocess, sys
from pathlib import Path


def find():
    if shutil.which("codex"): return shutil.which("codex")
    if os.name == "nt":
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-AppxPackage OpenAI.Codex).InstallLocation"], capture_output=True, text=True)
        p = Path(r.stdout.strip() or ".") / "app/resources/codex.exe"
        return str(p) if p.is_file() else None
    return next((p for w in ("codex-cli/CodexCLI.app/Contents/MacOS/codex", "codex") for p in glob.glob("/Applications/C*.app/Contents/Resources/" + w)), None)


def main():
    for f in (sys.stdin, sys.stdout, sys.stderr): f.reconfigure(encoding="utf-8", errors="replace")
    who = (sys.argv[1:] + [""])[0]
    pics = [f"--image={x['path']}" for x in json.loads(os.environ.get("CHAT_FILES") or "[]") if x["pic"]]
    if who:
        keep = Path(os.environ.get("CHAT_KEEP") or ".") / f"{who}.txt"       # 分身的編號記在這裡，之後都接著它
        mine = keep.read_text().strip() if keep.exists() else ""
        how = ["resume", *pics, mine] if mine else ["fork", *pics, who]
    else: how = ["--ephemeral", *pics]
    p = subprocess.Popen([find() or sys.exit("找不到codex指令"), "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--json", *how, "-"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    p.stdin.write(sys.stdin.read()); p.stdin.close()
    said, why, rest = "", [], []
    for line in p.stdout:
        try: d = json.loads(line)
        except ValueError: rest.append(line); continue
        if not isinstance(d, dict): continue
        if who and not mine and d.get("type") == "thread.started" and d.get("thread_id") not in (None, who):
            keep.write_text(d["thread_id"])
            with open(keep.with_name("copies.txt"), "a") as f: f.write(d["thread_id"] + "\n")
        i = d.get("item") or {}
        if d.get("type") == "item.completed" and i.get("type") == "agent_message": said = i.get("text") or said
        if d.get("type") in ("error", "turn.failed"): why.append(str(d.get("message") or d.get("error")))
    if p.wait() or not said.strip(): sys.exit(("\n".join(why) or "".join(rest))[-1000:] or "codex沒有回")
    print(said.strip())


if __name__ == "__main__": main()
