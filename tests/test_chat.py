"""python3 tests/test_chat.py　不連網、不用任何AI帳號。"""
import io, json, os, sys, tempfile, threading, time, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chat

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def bot(code): return ["python3", "-c", "import sys;sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');t=sys.stdin.read();" + code]


class Base(unittest.TestCase):
    def room(self, *members, **more):
        self.dir = Path(tempfile.mkdtemp()); p = self.dir / "config.json"
        p.write_text(json.dumps({"members": list(members), **more}, ensure_ascii=False), encoding="utf-8")
        self.s = chat.make_server(chat.load_config(p), self.dir / "data", 0); self.conf = p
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
        r = self.room(A); threading.Thread(target=r.watch, args=(self.conf,), daemon=True).start(); time.sleep(0.2)
        self.conf.write_text(json.dumps({"members": [B]}, ensure_ascii=False), encoding="utf-8"); time.sleep(1.6)
        self.assertEqual(r.names, ["乙"]); self.assertEqual([m["text"] for m in r.msgs], ["乙加入群組。", "甲離開群組。"])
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

    def test_bad_config(self):
        for m in ([{"name": "有 空白"}], [{"name": "甲"}, {"name": "甲"}], [{"name": "甲", "command": "python3 x"}], [{"name": "甲", "face": "沒有.png"}]):
            with self.assertRaises(ValueError): self.room(*m)


if __name__ == "__main__": unittest.main()
