"""把Antigravity接進群組：agy指令要寫在參數裡，不能從標準輸入讀，所以多這一層。"""
import json, shutil, subprocess, sys
for f in (sys.stdin, sys.stdout, sys.stderr): f.reconfigure(encoding="utf-8", errors="replace")
agy = shutil.which("agy") or sys.exit("找不到agy指令")
r = subprocess.run([agy, "--sandbox", "--disable-slash-commands", "--output-format", "json", "-p", sys.stdin.read()], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
try: d = json.loads(r.stdout)
except ValueError: d = {}
if r.returncode or d.get("status") != "SUCCESS" or not str(d.get("response") or "").strip(): sys.exit((r.stderr + r.stdout)[-1000:] or "agy沒有回")
print(d["response"].strip())
