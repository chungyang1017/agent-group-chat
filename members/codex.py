"""把Codex接進群組。只裝桌面版的，會用它自己帶的那支codex；照片也一起附上。只能讀，不能改檔案。"""
import glob, json, os, shutil, subprocess, sys
from pathlib import Path
for f in (sys.stdin, sys.stdout, sys.stderr): f.reconfigure(encoding="utf-8", errors="replace")


def codex():
    if shutil.which("codex"): return shutil.which("codex")
    if os.name == "nt":
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-AppxPackage OpenAI.Codex).InstallLocation"], capture_output=True, text=True)
        p = Path(r.stdout.strip() or ".") / "app/resources/codex.exe"
        if p.is_file(): return str(p)
    for w in ("codex-cli/CodexCLI.app/Contents/MacOS/codex", "codex"):
        for p in glob.glob("/Applications/C*.app/Contents/Resources/" + w): return p
    sys.exit("找不到codex指令")


pics = [f"--image={x['path']}" for x in json.loads(os.environ.get("CHAT_FILES") or "[]") if x["pic"]]
r = subprocess.run([codex(), "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", *pics, "-"], input=sys.stdin.read(), capture_output=True, text=True, encoding="utf-8", errors="replace")
if r.returncode or not r.stdout.strip(): sys.exit((r.stderr + r.stdout)[-1000:] or "codex沒有回")
print(r.stdout.strip())
