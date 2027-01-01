"""Acceptance checks for the local example. No production URLs or shared data."""
import copy
import http.client
import itertools
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlsplit
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/ruxiai/scripts"))
import ruxiai as rx

EXAMPLE = ROOT / "examples/fog-harbor"
DEMO = ROOT / "demo/fog-harbor.ruxipack"


class PackageTests(unittest.TestCase):
    def test_exact_artifact_and_source_allowlist(self):
        with tempfile.TemporaryDirectory() as td:
            loc = Path(td) / "我的测试 作品"
            loc.mkdir()
            for f in ("manifest.json", "story.json"):
                (loc / f).write_bytes((EXAMPLE / f).read_bytes())
            (loc / "draft.md").write_text("PRIVATE-NOTE", encoding="utf-8")
            target = loc / "sample.ruxipack"
            rx.pack(loc, target)
            self.assertEqual(target.read_bytes(), DEMO.read_bytes())
            self.assertNotIn(b"PRIVATE-NOTE", target.read_bytes())
            with self.assertRaises(FileExistsError):
                rx.pack(loc, target)
            self.assertEqual(rx.unpack(target), rx.source(EXAMPLE))

    def test_reject_missing_role_unknown_capability_and_unmapped_choice(self):
        pair = rx.source(EXAMPLE)
        for op in (lambda m,s:s["acts"][0]["private"].pop("pilot"),
                   lambda m,s:m["requires"].append("unknown/3"),
                   lambda m,s:s["endings"].pop("split"),
                   lambda m,s:s.update(script="ignored"),
                   lambda m,s:m.update(players=[True, 3])):
            m, s = copy.deepcopy(pair)
            op(m,s)
            with self.assertRaises(rx.Invalid):
                rx.validate(m,s)

    def test_invalid_containers_no_extraction(self):
        with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(DEMO) as original:
            target = Path(td) / "bad.ruxipack"
            for modification in ("unexpected", "damaged", "link", "duplicate_key", "unsupported"):
                with zipfile.ZipFile(target, "w") as z:
                    for n in rx.FILES:
                        data = original.read(n)
                        entry = zipfile.ZipInfo(n)
                        if n == rx.FILES[1] and modification == "damaged":
                            data += b" "
                        if modification == "link":
                            entry.external_attr = 0o120777 << 16
                        if modification == "duplicate_key" and n == rx.FILES[0]:
                            data = b'{"revision":1,' + data[1:]
                        if modification == "unsupported" and n == rx.FILES[0]:
                            data = data.replace(b"ruxi.pack/0.1", b"ruxi.pack/9.9")
                        z.writestr(entry, data)
                    if modification == "unexpected":
                        z.writestr("unexpected.txt", "dummy")
                with self.assertRaises(rx.Invalid):
                    rx.unpack(target)
                self.assertEqual(list(Path(td).iterdir()), [target])

    def test_seats_and_phases(self):
        m, s = rx.unpack(DEMO)
        for i, r in enumerate(s["roles"]):
            r["brief"] = f"SECRET_ROLE_{i}"
            for j, a in enumerate(s["acts"]):
                a["private"][r["id"]] = f"PRIVATE_{i}_{j}"
        s["acts"][1]["text"] = "UNRELEASED"
        for key, ending in s["endings"].items():
            ending["text"] = "END_" + key
        for n in m["players"]:
            r = rx.Room((m,s), n)
            for j in range(2):
                for i in range(n):
                    text = str(r.view(i))
                    self.assertIn(f"PRIVATE_{i}_{j}", text)
                    if not j:
                        self.assertNotIn("UNRELEASED", text)
                    for k in range(3):
                        if k != i:
                            self.assertNotIn(f"SECRET_ROLE_{k}", text)
                            self.assertNotIn(f"PRIVATE_{k}_", text)
                    self.assertNotIn("END_", text)
                    r.apply(i, {"action":"ready", "version":r.version})
            for i in range(n):
                self.assertNotIn("END_", str(r.view(i)))
                self.assertNotIn("answers", r.view(i))
                r.apply(i, {"action":"vote", "choice":"white", "version":r.version})
            for i in range(n):
                text = str(r.view(i))
                self.assertIn("END_white", text)
                self.assertNotIn("END_amber", text)
                self.assertNotIn("END_split", text)

    def test_all_possible_voting_paths_and_quorum(self):
        m,s = rx.unpack(DEMO)
        ids = [item["id"] for item in s["choices"]]
        total = 0
        for n in m["players"]:
            votes = list(itertools.product(ids, repeat=n))
            for first in votes:
                for second in ([None] if len(set(first)) == 1 else votes):
                    r = rx.Room((m,s), n)
                    for j in range(len(s["acts"])):
                        for i in range(n):
                            r.apply(i, {"action":"ready","version":r.version})
                    for ballot in [first,second]:
                        if ballot is None:
                            continue
                        for i,c in enumerate(ballot):
                            r.apply(i, {"action":"vote","choice":c,"version":r.version})
                    last = second or first
                    self.assertEqual(r.result, last[0] if len(set(last)) == 1 else "split")
                    self.assertEqual(r.phase, "end")
                    total += 1
        self.assertEqual(total, 60)  # 2+2*4 and 2+6*8

    def test_http_refresh_and_stale_action(self):
        ready = queue.Queue()
        thread = threading.Thread(target=rx.serve, args=(rx.unpack(DEMO),2,0,lambda *a:ready.put(a)), daemon=True)
        thread.start()
        server, links = ready.get(timeout=5)
        try:
            def request(path, i=None, action=None):
                headers = {}
                if i is not None:
                    headers["Authorization"] = "Bearer " + urlsplit(links[i]).fragment.split("=")[1]
                if action:
                    headers["Content-Type"] = "application/json"
                c = http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                c.request("POST" if action else "GET",path,json.dumps(action) if action else None,headers)
                res = c.getresponse()
                data = res.read()
                c.close()
                return res.status,json.loads(data)
            self.assertEqual(request("/state")[0],401)
            self.assertEqual(request("/host/story.json",0)[0],404)
            first = request("/state",0)[1]
            self.assertNotEqual(first["role"],request("/state",1)[1]["role"])
            a = {"version":first["version"], "action":"ready"}
            self.assertEqual(request("/action",0,a)[0],200)
            self.assertEqual(request("/action",0,a)[0],409)
            self.assertEqual(request("/action",1,a)[0],409)
            self.assertTrue(request("/state",0)[1]["committed"])
            self.assertFalse(request("/state",1)[1]["committed"])
            self.assertEqual(request("/action",1,{**a,"version":2})[1]["round"],2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
