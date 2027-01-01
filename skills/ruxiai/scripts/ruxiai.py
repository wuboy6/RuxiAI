#!/usr/bin/env python3
"""RuxiAI 0.2. Offline authoring, portable packages and private local preview."""
from __future__ import annotations

import argparse
import hashlib
import io
import itertools
import json
from pathlib import Path
import re
import secrets
import stat
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if __name__ == "__main__":
    sys.modules["ruxiai"] = sys.modules[__name__]

FORMAT = "ruxi.pack/0.1"
CAPS = ["reading/1", "ready/1", "vote-unanimous/1"]
FILES = ("manifest.json", "host/story.json")
LIMIT = 256 * 1024


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def unique_object(pairs):
    answer = {}
    for k, v in pairs:
        require(k not in answer, "JSON 键重复")
        answer[k] = v
    return answer


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                          parse_constant=lambda _: require(False, "JSON 数值无效"))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as e:
        raise Invalid("需要 UTF-8 JSON，检查语法与嵌套深度") from e


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def keys(obj, required, name):
    require(type(obj) is dict and set(obj) == set(required), name + " 字段缺失或未受支持")


def string(text, name, size=2400):
    require(isinstance(text, str) and 0 < len(text.strip()) <= size and
            not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", text),
            name + " 需要可读的纯文本")


def identifier(s, name):
    require(isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", s),
            name + " ID 无效")


def metadata(m, fmt, expected):
    keys(m, "format kind id revision title summary players requires rights".split(), "manifest")
    require(m["format"] == fmt and m["kind"] == "host", "需要受支持的主持包")
    require(isinstance(m["id"], str) and re.fullmatch(r"[a-z][a-z0-9_.-]{2,63}", m["id"]),
            "作品 ID 无效")
    require(type(m["revision"]) is int and 0 < m["revision"] <= 2147483647, "revision 应为正整数")
    string(m["title"], "标题", 60)
    string(m["summary"], "简介", 300)
    counts = m["players"]
    require(type(counts) is list and counts and all(type(n) is int and 1 <= n <= 10 for n in counts)
            and counts == sorted(set(counts)), "人数须为 1 至 10 的递增整数列表")
    caps = m["requires"]
    require(type(caps) is list and all(type(x) is str for x in caps) and sorted(caps) == sorted(expected),
            "请核对必需能力列表")
    rights = m["rights"]
    keys(rights, "credit play redistribute adapt commercial".split(), "权利清单")
    string(rights["credit"], "署名", 180)
    require(rights["play"] == "personal" and all(rights[k] in ("yes", "no", "ask")
            for k in ("redistribute", "adapt", "commercial")), "权利声明无效")


def validate(m, story):
    metadata(m, FORMAT, CAPS)
    counts = m["players"]
    keys(story, ("roles", "acts", "choices", "endings"), "story")
    roles, acts, choices = (story[k] for k in ("roles", "acts", "choices"))
    require(type(roles) is list and len(roles) == counts[-1], "席位数须与最大人数相同")
    ids = set()
    names = set()
    for i, role in enumerate(roles, 1):
        keys(role, ("id", "name", "brief"), f"角色 {i}")
        identifier(role["id"], f"角色 {i}")
        string(role["name"], f"角色 {i} 名称", 50)
        string(role["brief"], f"角色 {i} 介绍")
        require(role["id"] not in ids and role["name"] not in names, "角色 ID 或名称重复")
        ids.add(role["id"])
        names.add(role["name"])
    require(type(acts) is list and 1 <= len(acts) <= 16, "需要 1 至 16 幕")
    for i, act in enumerate(acts, 1):
        keys(act, ("title", "text", "private"), f"第 {i} 幕")
        string(act["title"], f"第 {i} 幕标题", 80)
        string(act["text"], f"第 {i} 幕公共信息")
        keys(act["private"], ids, f"第 {i} 幕的角色信息")
        for text in act["private"].values():
            string(text, f"第 {i} 幕个人信息")
    require(type(choices) is list and 2 <= len(choices) <= 6, "投票须有 2 至 6 个选项")
    outcomes = {"split"}
    for i, opt in enumerate(choices, 1):
        keys(opt, ("id", "label"), f"选项 {i}")
        identifier(opt["id"], f"选项 {i}")
        require(opt["id"] not in outcomes, "选项 ID 重复或使用保留名 split")
        string(opt["label"], f"选项 {i}", 80)
        outcomes.add(opt["id"])
    keys(story["endings"], outcomes, "结局映射")
    for outcome in story["endings"].values():
        keys(outcome, ("title", "text"), "结局")
        string(outcome["title"], "结局标题", 80)
        string(outcome["text"], "结局内容")
    require(len(encode(story)) <= LIMIT, "剧情超过本样机的大小限制")
    return m, story


def read_small(path, maximum):
    require(path.is_file() and not path.is_symlink(), "输入文件不存在或是链接")
    with path.open("rb") as f:
        data = f.read(maximum + 1)
    require(len(data) <= maximum, "文件超出本样机的大小限制")
    return data


def source(folder):
    require(folder.is_dir() and not folder.is_symlink(), "请选择作品源目录")
    m = decode(read_small(folder/"manifest.json", LIMIT))
    if isinstance(m, dict) and m.get("format") == "ruxi.pack/0.2":
        from pack02 import source02
        return source02(folder, m)
    return validate(m,decode(read_small(folder/"story.json", LIMIT)))


def pack(folder, dest):
    require(dest.suffix == ".ruxipack", "RuxiPack 剧本包请使用 .ruxipack 后缀")
    pair = source(folder)
    if len(pair)==3:
        from pack02 import encode02
        from author import put, sha
        data=encode02(pair)
        put(dest,data)
        return sha(data)
    m, story = pair
    data = encode(story)
    manifest = encode(dict(m, files={FILES[1]: hashlib.sha256(data).hexdigest()}))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as z:
        for name, raw in zip(FILES, [manifest, data]):
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.create_system = 0
            item.external_attr = (stat.S_IFREG | 0o600) << 16
            z.writestr(item, raw)
    dest.parent.mkdir(exist_ok=True, parents=True)
    with dest.open("xb") as f:
        f.write(buf.getvalue())
    return hashlib.sha256(buf.getvalue()).hexdigest()


def unpack(path):
    require(path.suffix == ".ruxipack", "只读取 RuxiPack 剧本包（.ruxipack），不能导入备份或作者工程")
    raw = read_small(path, 160*1024*1024)
    return unpack_bytes(raw)


def unpack_bytes(raw):
    require(len(raw)<=160*1024*1024, "主持包超限")
    require(raw.startswith(b'PK\x03\x04'), "容器类型无效")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            info = z.infolist()
            require(2<=len(info)<=602 and FILES[0] in z.namelist(),"缺少清单或条目超限")
            head=z.getinfo(FILES[0])
            require(head.file_size<=LIMIT and head.compress_type==0 and head.compress_size==head.file_size,"清单不合规")
            meta=decode(z.read(head))
            if type(meta) is dict and meta.get("format")=="ruxi.pack/0.2":
                from pack02 import decode02
                return decode02(z,info,meta)
            require(len(raw)<=2*LIMIT+2048,"0.1 包过大")
            require(len(info) == 2 and {f.orig_filename for f in info} == set(FILES)
                    and not z.comment, "包内仅允许清单与剧情两个指定文件")
            for f in info:
                require(not f.is_dir() and f.compress_type == zipfile.ZIP_STORED
                        and f.flag_bits & 1 == 0 and not f.extra and not f.comment
                        and f.file_size == f.compress_size <= LIMIT
                        and stat.S_IFMT(f.external_attr >> 16) in (0, stat.S_IFREG),
                        "样机不接受压缩、链接、额外字段、超限或加密条目")
            m, payload = decode(z.read(FILES[0])), z.read(FILES[1])
    except Invalid:
        raise
    except (zipfile.BadZipFile, ValueError, NotImplementedError, RuntimeError) as e:
        raise Invalid("主持包无效或已损坏") from e
    require(type(m) is dict and m.pop("files", None) == {FILES[1]: hashlib.sha256(payload).hexdigest()},
            "内容清单不匹配，请重新取得原包")
    return validate(m, decode(payload))


class Room:
    def __init__(self, pair, n):
        self.meta, self.story = pair
        require(n in self.meta["players"], "该作品不支持此人数")
        self.roles = self.story["roles"][:n]
        self.phase, self.index, self.version = "read", 0, 1
        self.ballot, self.result, self.answers = 0, None, {}

    def view(self, i):
        require(type(i) is int and 0 <= i < len(self.roles), "席位无效")
        role, act = self.roles[i], self.story["acts"][self.index]
        return {
            "title": self.meta["title"], "summary": self.meta["summary"],
            "version": self.version, "phase": self.phase, "round": self.index + 1,
            "total": len(self.story["acts"]), "players": len(self.roles),
            "role": {"name": role["name"], "brief": role["brief"]},
            "scene": {"title": act["title"], "text": act["text"], "private": act["private"][role["id"]]},
            "count": len(self.answers), "committed": i in self.answers, "ballot": self.ballot,
            "options": self.story["choices"] if self.phase == "vote" else [],
            "ending": self.story["endings"][self.result] if self.phase == "end" else None,
        }

    def apply(self, i, action):
        require(type(i) is int and 0 <= i < len(self.roles), "席位无效")
        require(self.phase != "end" and i not in self.answers, "本轮已经提交")
        required = ["action", "version"] + (["choice"] if self.phase == "vote" else [])
        keys(action, required, "提交")
        require(type(action["version"]) is int and action["version"] == self.version, "请同步最新进度")
        if self.phase == "read":
            require(action["action"] == "ready", "请先确认阅读")
            self.answers[i] = True
        else:
            require(action["action"] == "vote" and action["choice"] in
                    [c["id"] for c in self.story["choices"]], "请选择有效选项")
            self.answers[i] = action["choice"]
        if len(self.answers) == len(self.roles):
            if self.phase == "read":
                if self.index + 1 == len(self.story["acts"]):
                    self.phase, self.ballot = "vote", 1
                else:
                    self.index += 1
            elif len(set(self.answers.values())) == 1:
                self.phase, self.result = "end", self.answers[0]
            elif self.ballot == 2:
                self.phase, self.result = "end", "split"
            else:
                self.ballot = 2
            self.answers.clear()
        self.version += 1
        return self.view(i)


def simulate(pair):
    if len(pair)==3:
        from pack02 import simulate02
        return simulate02(pair)
    m, s = pair
    outcomes = [x["id"] for x in s["choices"]]
    reports = []
    for n in m["players"]:
        routes = [[(c,) * n] for c in outcomes]
        if n > 1:
            split = (outcomes[0],) * (n-1) + (outcomes[1],)
            routes += [[split, (c,) * n] for c in outcomes] + [[split, split]]
        seen = set()
        for ballots in routes:
            room = Room(pair, n)
            for scene in s["acts"]:
                for i in reversed(range(n)):
                    v = room.view(i)
                    require(v["scene"]["private"] == scene["private"][room.roles[i]["id"]]
                            and not v["options"] and v["ending"] is None, "阅读投影异常")
                    room.apply(i, {"version": room.version, "action": "ready"})
            for vote in ballots:
                for i, choice in enumerate(vote):
                    require(room.view(i)["ending"] is None, "终局提前可见")
                    room.apply(i, {"version": room.version, "action": "vote", "choice": choice})
            expected = ballots[-1][0] if len(set(ballots[-1])) == 1 else "split"
            require(room.phase == "end" and room.result == expected, "终局异常")
            seen.add(expected)
        reports.append({"players": n, "routes": len(routes), "outcomes": len(seen)})
    return reports


def serve(pair, n, port=0, ready=None, launch=False, quiet=False):
    if len(pair)==3:
        from pack02 import Table
        room=Table(pair,n)
    else:
        room=Room(pair,n)
    lock = threading.Lock()
    tokens = {secrets.token_urlsafe(24): i for i in range(n)}
    page = Path(__file__).with_name("preview.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, data, mime=None):
            is_html = isinstance(data, bytes)
            body = data if is_html else encode(data)
            self.send_response(status)
            self.send_header("Content-Type", mime or ("text/html" if is_html else "application/json")+"; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def dispatch(self, write):
            if self.headers.get("Host") != host or self.headers.get("Origin", origin) != origin:
                return self.reply(403, {"error": "该试玩仅限当前电脑"})
            if not write and self.path in ('/table/felt.webp','/table/card.webp','/table/cast.webp','/table/desk.css','/table/desk.js'):
                f=Path(__file__).parent/self.path[1:]
                if not f.is_file():return self.reply(404,{'error':'资源不可用'})
                return self.reply(200,f.read_bytes(),{'.webp':'image/webp','.css':'text/css','.js':'text/javascript'}[f.suffix])
            if not write and self.path == "/":
                return self.reply(200, page)
            if not write and self.path == "/favicon.ico":
                return self.reply(204, b"", "image/x-icon")
            asset = not write and re.fullmatch(r"/media/([a-z][a-z0-9_-]{0,31})", self.path)
            if not asset and self.path != ("/action" if write else "/state"):
                return self.reply(404, {"error": "无此页面"})
            auth = self.headers.get("Authorization", "")
            i = tokens.get(auth[7:]) if auth.startswith("Bearer ") else None
            if i is None:
                return self.reply(401, {"error": "请通过终端中的本人席位链接进入"})
            if asset:
                try:
                    with lock:
                        require(hasattr(room,'media'),'无素材')
                        blob=room.media(i,asset[1])
                    return self.reply(200,blob,'image/webp')
                except Invalid:
                    return self.reply(403,{'error':'材料不可用'})
            with lock:
                try:
                    if write:
                        size = self.headers.get("Content-Length", "")
                        require(self.headers.get_content_type() == "application/json" and
                                re.fullmatch(r"[0-9]{1,4}", size) and 0 < int(size) <= 1024, "提交内容无效")
                        body = decode(self.rfile.read(int(size)))
                        snapshot = room.apply(i, body)
                    else:
                        snapshot = room.view(i)
                    status = 200
                except Invalid:
                    status, snapshot = 409, {"error": "进度已变化，请按最新状态重试"}
            return self.reply(status, snapshot)

        def do_GET(self):
            self.dispatch(False)

        def do_POST(self):
            self.dispatch(True)

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        origin = "http://" + host
        links = [origin + "/#seat=" + t for t in tokens]
        if ready:
            ready(server, links)
        else:
            print("本机预览 · 每个席位请用单独的标签页。不要转发链接。按 Ctrl+C 结束。")
            if not quiet:
                for i, url in enumerate(links, 1):
                    print(f"席位 {i}  {url}", flush=True)
            if launch:
                import webbrowser
                def open_tabs():
                    for link in links:
                        webbrowser.open_new_tab(link)
                threading.Thread(target=open_tabs, daemon=True).start()
        server.serve_forever()


def main():
    # Windows may default redirected text to GBK even when the harness reads UTF-8.
    for stream in (sys.stdout,sys.stderr):
        if not stream.isatty() and hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="backslashreplace")
    ap = argparse.ArgumentParser(description="RuxiAI 0.10 · 本地创作、打包与分席试玩")
    subs = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("check", "pack", "inspect", "test", "play"):
        descriptions = {
            "check": "校验作品源目录的清单与剧情",
            "pack": "生成 RuxiPack 剧本包（.ruxipack），只收录允许的文件，不覆盖已有文件",
            "inspect": "校验 RuxiPack 剧本包，只打印清单",
            "test": "在 RuxiPack 剧本包上模拟每种人数的代表性路线",
            "play": "持续运行本机 HTTP 预览。将各席链接分别粘贴到不同标签页，按 Ctrl+C 结束。"
        }
        sub = subs.add_parser(cmd, help=descriptions[cmd], description=descriptions[cmd])
        sub.add_argument("path", type=Path)
        if cmd == "pack":
            sub.add_argument("--out", type=Path, required=True)
        if cmd == "play":
            sub.add_argument("--players", type=int)
            sub.add_argument("--open", action="store_true", help="在默认浏览器打开全部测试席位")
            sub.add_argument("--quiet", action="store_true", help="配合 --open 使用，终端不输出席位凭据")
    from commands import extensions
    extensions(subs)
    args = ap.parse_args()
    if hasattr(args,'handler'):
        print(json.dumps(args.handler(args),ensure_ascii=False,indent=2))
        return
    if args.cmd == "pack":
        print("主持包已生成，SHA-256", pack(args.path, args.out))
        return
    pair = source(args.path) if args.cmd == "check" else unpack(args.path)
    m = pair[0]
    if args.cmd == "play":
        require(not args.quiet or args.open,'隐藏席位凭据时请同时指定 --open')
        serve(pair, args.players if args.players is not None else m["players"][0], launch=args.open,quiet=args.quiet)
    elif args.cmd == "test":
        print(json.dumps(simulate(pair), ensure_ascii=False))
    else:
        print(json.dumps(m, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, zipfile.BadZipFile, UnicodeError) as error:
        print("无法处理该作品。", error, file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        pass
