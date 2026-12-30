"""示範用的假成員：從標準輸入讀群組給的內容，把回覆印出來。不連網、不用AI。"""
import re, sys
for f in (sys.stdin, sys.stdout): f.reconfigure(encoding="utf-8")
new = sys.stdin.read().split("新訊息：\n", 1)[-1].split("\n\n", 1)[0].splitlines()
said = re.sub(r"[@＠]\S+\s*", "", new[-1].partition("：")[2]).strip()
print(f"喵，收到「{said[:40]}」。我是示範用的，把我換成真的AI就會認真回了。")
