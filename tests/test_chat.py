"""python3 tests/test_chat.py　不連網、不用任何AI帳號。"""
import io, json, os, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chat

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def bot(code): return ["python3", "-c", "import sys;sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');t=sys.stdin.read();" + code]


class Base(unittest.TestCase):
    def room(self, *members, **more):
        self.dir = Path(tempfile.mkdtemp()); p = self.dir / "config.json"
        p.write_text(json.dumps({"members": list(members), **more}, ensure_ascii=False), encoding="utf-8")
        self.s = chat.make_server(chat.load_config(p), self.dir / "data", 0, p); self.conf = p
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)
        self.port = self.s.server_address[1]
        return self.s.room

    def post(self, path, body=None, raw=None, **h):
        h = {"X-Key": self.s.room.key, "Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in h.items()}}
        q = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", raw if raw is not None else json.dumps(body or {}).encode(), h)
        try: return 200, json.loads(urllib.request.urlopen(q, timeout=20).read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

    def quiet(self, r, n=1, secs=20):
        end = time.time() + secs
        while time.time() < end:
            with r.lock:
                if not r.busy and sum(m["kind"] == "talk" and m["who"] != r.me for m in r.msgs) >= n: break
            time.sleep(0.05)
        time.sleep(0.3)
        return [(m["who"], m["text"]) for m in r.msgs if m["who"] != r.me]


A, B = {"name": "甲", "command": bot("print('我是甲')")}, {"name": "乙", "command": bot("print('我是乙')")}


class Talk(Base):
    def test_everyone_or_named(self):
        r = self.room(A, B)
        self.post("/send", {"text": "大家好"}); self.assertEqual(sorted(x[0] for x in self.quiet(r, 2)), sorted(["甲", "乙"]))
        self.post("/send", {"text": "@乙 你呢"}); self.assertEqual([x[0] for x in self.quiet(r, 3)][2:], ["乙"])

    def test_reply_wakes_that_one_and_quotes(self):
        r = self.room(A, {"name": "乙", "command": bot("print('看到引用' if '回覆乙說的「我說過的話」' in t and '在問你' in t else '沒看到')")})
        r.add("乙", "我說過的話"); self.post("/send", {"text": "什麼意思", "re": 1})
        self.assertEqual(self.quiet(r, 2)[1:], [("乙", "看到引用")]); self.assertEqual(r.msgs[1]["re"]["who"], "乙")

    def test_chain_stops(self):
        r = self.room({"name": "甲", "command": bot("print('@乙 換你')")}, {"name": "乙", "command": bot("print('@甲 換你')")}, chain=4)
        self.post("/send", {"text": "@甲 開始"}); self.assertEqual(len(self.quiet(r, 5)), 5)

    def test_skip_and_auto_ends(self):
        r = self.room({"name": "甲", "command": bot("print('（跳過）')")})
        self.post("/auto", {"text": "聊聊", "rounds": 5}); time.sleep(1.5)
        self.assertFalse(r.auto["on"]); self.assertEqual([m["kind"] for m in r.msgs], ["talk", "skip"])

    def test_stop_kills(self):
        r = self.room({"name": "甲", "command": bot("import time;time.sleep(30);print('晚了')")})
        self.post("/auto", {"text": "聊", "rounds": 3}); time.sleep(0.8); self.post("/stop"); time.sleep(1)
        self.assertFalse(r.auto["on"]); self.assertFalse(r.busy); self.assertEqual(len(r.msgs), 1)

    def test_quota_rests_quietly_and_survives_restart(self):
        r = self.room({"name": "甲", "command": bot("sys.exit('usage limit reached, resets 3:15pm')")})
        self.post("/send", {"text": "嗨"}); time.sleep(1)
        self.assertEqual(r.status("甲"), "rest"); self.assertEqual(len(r.msgs), 1)
        self.assertEqual(time.strftime("%H:%M", time.localtime(r.rest["甲"])), "15:15")
        self.assertEqual(chat.Room(r.c, r.data).status("甲"), "rest")

    def test_error_detail_not_in_chat(self):
        r = self.room({"name": "甲", "command": bot("sys.exit('秘密路徑')")})
        self.post("/send", {"text": "嗨"}); time.sleep(1)
        self.assertNotIn("秘密路徑", json.dumps(r.msgs, ensure_ascii=False)); self.assertEqual(r.msgs[-1]["kind"], "sys")

    def test_manual_member(self):
        r = self.room({"name": "丙"}); self.assertEqual(r.status("丙"), "off"); got = []
        threading.Thread(target=lambda: got.append(r.listen("丙", 5)), daemon=True).start(); time.sleep(0.3)
        self.assertEqual(r.status("丙"), "on"); self.post("/send", {"text": "在嗎"}); time.sleep(0.8)
        self.assertIn("在嗎", got[0]); self.assertEqual(self.post("/say", {"who": "丙", "text": "在"})[0], 200)
        self.assertEqual(r.msgs[-1]["text"], "在")

    def test_config_change_joins_and_leaves(self):
        r = self.room(A); threading.Thread(target=r.watch, daemon=True).start(); time.sleep(0.2)
        self.conf.write_text(json.dumps({"members": [B]}, ensure_ascii=False), encoding="utf-8"); time.sleep(1.6)
        self.assertEqual(r.names, ["乙"]); self.assertEqual([m["text"] for m in r.msgs], ["乙加入群組，甲離開群組。"])
        self.conf.write_text("{壞掉", encoding="utf-8"); time.sleep(1.4); self.assertEqual(r.names, ["乙"])
        self.post("/send", {"text": "嗨"}); self.assertIn(("乙", "我是乙"), self.quiet(r))

    def test_read_files(self):
        f = Path(tempfile.mkdtemp()) / "進度.md"; f.write_text("暗號是橘子", encoding="utf-8")
        r = self.room({"name": "甲", "read": [str(f)], "command": bot("print('有' if '暗號是橘子' in t else '沒有')")})
        self.post("/send", {"text": "嗨"}); self.assertEqual(self.quiet(r)[0][1], "有")

    def test_history_survives(self):
        r = self.room(A); self.post("/send", {"text": "嗨"}); self.quiet(r)
        self.assertEqual(len(chat.Room(r.c, r.data).msgs), 2)


class Files(Base):
    def up(self, name, blob): return self.post("/upload", raw=blob, X_Name=urllib.parse.quote(name))

    def test_words(self):
        r = self.room({"name": "甲", "command": bot("print('讀到了' if '暗號七七' in t else '沒有')")})
        def z(n, x):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as f: f.writestr(n, x)
            return b.getvalue()
        xs = {"a.txt": "暗號七七".encode(), "big5.txt": "暗號七七".encode("cp950"), "a.docx": z("word/document.xml", "<w:p><w:t>暗號</w:t><w:t>七七</w:t></w:p>"),
              "a.xlsx": z("xl/worksheets/sheet1.xml", "<c t='inlineStr'><is><t>&#26263;&#34399;七七</t></is></c>")}
        for k, (n, b) in enumerate(xs.items(), 1):
            code, f = self.up(n, b); self.assertEqual(code, 200)
            self.post("/send", {"text": "看", "files": [f["id"]]}); self.assertEqual(self.quiet(r, k)[-1][1], "讀到了", n)

    def test_picture(self):
        r = self.room({"name": "甲", "command": bot("print('有路徑' if '要看就打開這個檔' in t else '沒有')")})
        f = self.up("貓.png", PNG)[1]; self.assertTrue(f["pic"])
        self.post("/send", {"files": [f["id"]]}); self.assertEqual(self.quiet(r)[0][1], "有路徑")
        self.assertEqual(self.up("假的.jpg", b"not a picture")[0], 400)

    def test_doors(self):
        self.room(A)
        self.assertEqual(self.post("/send", {"text": "x"}, X_Key="錯".encode().decode("latin-1"))[0], 403)
        self.assertEqual(self.post("/send", {"text": "x"}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.post("/send", {"text": "x"}, Host="evil.example")[0], 403)
        self.assertEqual(self.post("/send", {"text": "x", "files": ["../key"]})[0], 400)
        self.assertEqual(self.up("大.bin", b"0" * (chat.BIG + 1))[0], 413)

    def test_second_copy_refused(self):
        r = self.room(A)
        with self.assertRaises(OSError): chat.make_server(r.c, r.data, self.port)

    def test_busy_port_moves_on(self):
        """別的群組佔著同一個號碼時，要換一個開，不能打開別人的。"""
        self.room(A); d = Path(tempfile.mkdtemp())
        (d / "config.json").write_text(json.dumps({"port": self.port, "members": [B]}, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "CHAT_CONFIG": str(d / "config.json"), "CHAT_DATA": str(d / "data"), "BROWSER": "true", "PYTHONIOENCODING": "utf-8"}
        run = lambda *a: subprocess.run([sys.executable, str(Path(chat.__file__)), *a], env=env, capture_output=True, text=True, encoding="utf-8", timeout=20).stdout
        p = subprocess.Popen([sys.executable, str(Path(chat.__file__)), "open"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); self.addCleanup(p.wait); self.addCleanup(p.kill)
        end = time.time() + 10
        while not (d / "data/port").exists() and time.time() < end: time.sleep(0.1)
        port = int((d / "data/port").read_text()); self.assertNotEqual(port, self.port); time.sleep(0.5)
        self.assertIn(f"已經開著了：http://localhost:{port}/", run("open"))

    def test_bad_config(self):
        for m in ([{"name": "有 空白"}], [{"name": "甲"}, {"name": "甲"}], [{"name": "甲", "command": "python3 x"}], [{"name": "甲", "face": "沒有.png"}]):
            with self.assertRaises(ValueError): self.room(*m)


OLD, SHUT = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


class Group(Base):
    """在畫面上組群組。對話名單用假的，不碰這台電腦真的對話。"""
    def setUp(self):
        self.old = chat.sessions.find, chat.sessions.installed
        self.list = [{"id": OLD, "app": "claude", "name": "論文 討論", "when": 2, "open": True, "busy": False}, {"id": SHUT, "app": "codex", "name": "論文 討論", "when": 1, "open": True, "busy": False}]
        chat.sessions.find = lambda word="", skip=(): [dict(x) for x in self.list if word in x["name"] and x["id"] not in skip]
        chat.sessions.installed = lambda: ["claude", "codex"]
        self.addCleanup(lambda: (setattr(chat.sessions, "find", self.old[0]), setattr(chat.sessions, "installed", self.old[1])))

    def saved(self): return json.loads(self.conf.read_text(encoding="utf-8"))
    def get(self, path):
        q = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers={"X-Key": self.s.room.key})
        return json.loads(urllib.request.urlopen(q, timeout=20).read())

    def test_join_two_kick_and_back(self):
        r = self.room(A, rules="留著")
        self.assertEqual(len(self.get("/choices")["sessions"]), 2)
        self.assertEqual(self.post("/join", {"ids": [OLD, SHUT]})[0], 200)
        self.assertEqual(r.names, ["甲", "論文討論", "論文討論2"]); self.assertEqual([m["text"] for m in r.msgs], ["論文討論、論文討論2加入群組。"])
        self.assertEqual(self.saved()["rules"], "留著"); self.assertEqual(self.saved()["members"][1]["command"], ["python3", "members/claude.py", OLD])
        self.assertEqual(self.get("/choices")["sessions"], []); self.assertEqual(self.post("/join", {"ids": [OLD]})[0], 400)
        self.assertEqual([m["kind"] for m in r.state(0)["members"]], ["", "本人", "分身"])
        self.assertEqual(self.post("/edit", {"who": "論文討論", "name": "小論", "about": "細心"})[0], 200)
        self.assertEqual(self.post("/kick", {"who": "小論"})[0], 200); self.assertNotIn("小論", r.names)
        got = self.get("/choices"); self.assertEqual((got["out"], [x["id"] for x in got["sessions"]]), ([], [OLD]))     # 踢掉的對話回到名單裡，不列兩次
        (r.keep / f"{OLD}.txt").write_text("舊的分身")
        self.assertEqual(self.post("/join", {"ids": [OLD]})[0], 200); self.assertEqual(r.names[-1], "小論")
        self.assertEqual(self.saved()["members"][-1]["about"], "細心"); self.assertFalse((r.keep / f"{OLD}.txt").exists())

    def test_list_follows_the_sidebar(self):
        """桌面版的對話照側邊欄列：封存的、排程的、側邊欄沒有的都不列；終端機開的照列；同名只留新的。"""
        s, d = chat.sessions, Path(tempfile.mkdtemp()); (d / "projects/x").mkdir(parents=True); ids = [f"{n}1111111-1111-4111-8111-111111111111" for n in "123456"]
        for n, i in enumerate(ids):
            f = d / f"projects/x/{i}.jsonl"; how = "cli" if n > 3 else "claude-desktop"
            f.write_text(json.dumps({"type": "user", "entrypoint": how, "cwd": str(d), "customTitle": f"檔{n}"}, ensure_ascii=False, separators=(",", ":")) + "\n" + json.dumps({"type": "custom-title", "customTitle": "終端機" if n > 3 else f"檔{n}"}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"); os.utime(f, (n + 1, n + 1))
        side = [{"cliSessionId": ids[0], "title": "用著的", "cwd": str(d)}, {"cliSessionId": ids[1], "title": "封存的", "isArchived": True}, {"cliSessionId": ids[2], "title": "排程的", "scheduledTaskId": "a"}]
        old = s.CLAUDE, s.DESK["t"], s.DESK["all"], dict(s.TITLES)
        try:
            s.CLAUDE = d; s.DESK.update(t=time.time() + 99, all=side)
            self.assertEqual([(x["id"], x["name"]) for x in s.in_claude(())], [(ids[5], "終端機"), (ids[0], "用著的")])
        finally: s.CLAUDE = old[0]; s.DESK.update(t=old[1], all=old[2])

    def test_kind_can_be_written_down(self):
        self.room({**A, "kind": "背景分身"}, {"name": "丙"}); r = self.s.room
        self.assertEqual([m["kind"] for m in r.state(0)["members"]], ["背景分身", ""])
        for n in ("甲", "丙"): self.post("/kick", {"who": n})
        self.assertEqual([(m["name"], m["kind"], m["own"]) for m in self.get("/choices")["out"]], [("甲", "背景分身", False), ("丙", "", True)])

    def test_old_talk_not_given_to_newcomer(self):
        r = self.room(A, B); self.post("/kick", {"who": "乙"}); r.add("我", "背著你說的"); self.post("/join", {"back": ["乙"]})
        self.assertEqual(r.seen["乙"], 2); self.assertEqual(r.since["乙"], 2)

    def test_hire_and_bad_names(self):
        r = self.room(A)
        self.assertEqual(self.post("/hire", {"app": "codex", "name": "小灰", "about": "會挑錯", "color": "#8d949c"})[0], 200)
        self.assertEqual(self.saved()["members"][1], {"name": "小灰", "command": ["python3", "members/codex.py"], "about": "會挑錯", "color": "#8d949c"})
        for bad in ("甲", "有 空白", "", "@我", "系統", "我", "字" * 17): self.assertEqual(self.post("/hire", {"app": "codex", "name": bad})[0], 400, bad)
        self.assertEqual(self.post("/hire", {"app": "antigravity", "name": "小花"})[0], 400)
        self.assertEqual(self.post("/hire", {"app": "codex", "name": "小紅", "color": "red;x"})[0], 400); self.assertEqual(r.names, ["甲", "小灰"])

    def test_rename_keeps_place(self):
        r = self.room(A, B); r.add("我", "嗨"); r.rest["甲"] = time.time() + 99
        self.assertEqual(self.post("/edit", {"who": "甲", "name": "乙"})[0], 400); self.assertEqual(self.post("/edit", {"who": "甲", "name": "丁"})[0], 200)
        self.assertEqual(r.names, ["丁", "乙"]); self.assertEqual(r.seen["丁"], 0); self.assertEqual(r.status("丁"), "rest"); self.assertNotIn("甲", r.seen)

    def test_face(self):
        r = self.room(A); f = self.post("/upload", raw=PNG, X_Name="a.png")[1]; t = self.post("/upload", raw=b"abc", X_Name="a.txt")[1]
        self.assertEqual(self.post("/edit", {"who": "甲", "name": "甲", "file": t["id"]})[0], 400)
        self.assertEqual(self.post("/edit", {"who": "甲", "name": "甲", "file": f["id"]})[0], 200); self.assertTrue(r.state(0)["members"][0]["face"])

    def test_kick_stops_the_one_talking(self):
        r = self.room({"name": "甲", "command": bot("import subprocess;subprocess.run([sys.executable,'-c','import time;time.sleep(20)']);print('晚了')")}, B)
        self.post("/send", {"text": "@甲 嗨"}); time.sleep(0.8); t = time.time(); self.post("/kick", {"who": "甲"})
        while r.busy and time.time() - t < 8: time.sleep(0.05)
        self.assertLess(time.time() - t, 5); self.assertEqual([m["text"] for m in r.msgs], ["@甲 嗨", "甲離開群組。"])

    def test_broken_file_is_left_alone(self):
        r = self.room(A); self.conf.write_text("{壞掉", encoding="utf-8")
        self.assertEqual(self.post("/kick", {"who": "甲"})[0], 400); self.assertEqual(self.conf.read_text(encoding="utf-8"), "{壞掉"); self.assertEqual(r.names, ["甲"])

    def test_button_does_not_announce_twice(self):
        r = self.room(A, B); threading.Thread(target=r.watch, daemon=True).start()
        self.post("/kick", {"who": "乙"}); self.post("/title", {"text": "新名字"}); time.sleep(1.4)
        self.assertEqual([m["text"] for m in r.msgs], ["乙離開群組。"]); self.assertEqual(r.state(0)["title"], "新名字")


if __name__ == "__main__": unittest.main()
