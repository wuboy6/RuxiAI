"""RuxiAI LAN host. Only local browsers manage the library and create rooms."""
import argparse
import contextlib
import ipaddress
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import invite
import studio
import shutil
import ruxiai as rx
from store import Store, Problem, check, CODE, MAX

ROOT=Path(__file__).resolve().parent
LOOP='127.0.0.1'
PRIVATE=[ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]


def private(host):
    try:return any(ipaddress.IPv4Address(host) in network for network in PRIVATE)
    except ValueError:return False


class Site(ThreadingHTTPServer):
    request_queue_size=48
    allow_reuse_address=os.name!='nt'
    daemon_threads=True

    def __init__(self,host,port,store):
        self.store=store
        self.local=host==LOOP
        self.limit=threading.BoundedSemaphore(72)
        self.buckets={}
        self.guard=threading.Lock()
        super().__init__((host,port),Handler)
        self.host=host+':'+str(self.server_port)
        self.invite=''

    def process_request(self,request,address):
        if (not self.local and not private(address[0])) or not self.limit.acquire(False):
            self.shutdown_request(request)
            return
        try:super().process_request(request,address)
        except BaseException:
            self.limit.release()
            raise

    def process_request_thread(self,request,client_address):
        try:super().process_request_thread(request,client_address)
        finally:self.limit.release()

    def throttle(self,ip):
        with self.guard:
            now=time.monotonic()
            if len(self.buckets)>1024:self.buckets={k:v for k,v in self.buckets.items() if v[0]>now}
            end,n=self.buckets.get(ip,(0,0))
            if end<=now:end,n=now+60,0
            check(n<30,'加入过于频繁，请稍候再试',429)
            self.buckets[ip]=(end,n+1)

    def handle_error(self,*args):
        print('有一条连接未能完成',file=sys.stderr)


class Handler(BaseHTTPRequestHandler):
    server_version='RuxiAI'
    sys_version=''
    def log_message(self,*args):pass

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def send_data(self,status,data,mime='application/json; charset=utf-8'):
        # On Windows a close with a small unread POST body may discard the 403
        # response. Ignore bounded, already-sent bytes without parsing rejected data.
        if status>=400 and self.command=='POST' and not getattr(self,'body_read',False):
            sizes=self.headers.get_all('Content-Length',[])
            if (len(sizes)==1 and re.fullmatch('[0-9]{1,4}',sizes[0]) and int(sizes[0])<=8192
                    and not self.headers.get('Transfer-Encoding') and not self.headers.get('Expect')):
                self.connection.settimeout(.25)
                try:self.rfile.read(int(sizes[0]))
                except OSError:pass
                finally:self.connection.settimeout(12)
        body=rx.encode(data) if not isinstance(data,bytes) else data
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        if body:self.wfile.write(body)

    def read_body(self,binary=False,limit=None):
        lengths=self.headers.get_all('Content-Length',[])
        check(len(lengths)==1 and re.fullmatch('[0-9]{1,9}',lengths[0]) and not self.headers.get('Transfer-Encoding'))
        size=int(lengths[0])
        check(0<size<=(limit if limit is not None else MAX if binary else 2048),'请求超过大小限制',413)
        check(self.headers.get_content_type()==('application/octet-stream' if binary else 'application/json'),'提交类型无效',415)
        self.body_read=True
        data=self.rfile.read(size)
        check(len(data)==size)
        if binary:return data
        obj=rx.decode(data)
        check(type(obj) is dict)
        return obj

    def route(self,post):
        server=self.server
        store=server.store
        path=self.path
        origin='http://'+server.host
        check(self.headers.get_all('Host')==[server.host] and self.headers.get_all('Origin',[origin])==[origin]
              and (not post or self.headers.get('Sec-Fetch-Site','same-origin') in ('none','same-origin')),
              '请通过正确的本机或局域网地址访问',403)
        if path.startswith('/studio'):return studio.handle(self,post)
        auth=self.headers.get('Authorization','')
        token=auth[7:] if auth.startswith('Bearer ') else ''
        if not post:
            if path in ('/table/felt.webp','/table/card.webp','/table/cast.webp','/table/desk.css','/table/desk.js'):
                mime={'css':'text/css','js':'text/javascript','webp':'image/webp'}[path.rsplit('.',1)[1]]
                return self.send_data(200,(Path(rx.__file__).parent/path[1:]).read_bytes(),mime)
            if path=='/favicon.ico':return self.send_data(204,b'')
            if path=='/':return self.send_data(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
            if path in ('/site.js','/site.css','/post.webp','/signal.webp','/fog.webp','/radio-title.webp','/room-dm.js','/room-dm.css'):
                mime={'js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8','webp':'image/webp'}
                return self.send_data(200,(ROOT/path[1:]).read_bytes(),mime[path.split('.')[-1]])
            if re.fullmatch('/play/'+CODE,path):
                page=Path(rx.__file__).with_name('preview.html').read_bytes()
                if store.director.enabled(path[6:]):
                    page=page.replace(b'</head>',b'<link rel="stylesheet" href="/room-dm.css"><script defer src="/room-dm.js"></script></head>',1)
                return self.send_data(200,page,'text/html; charset=utf-8')
            if path=='/companion':
                return store.director.view(token)
            if path=='/library':
                return dict(host=server.local,network=bool(server.invite),**(store.catalog() if server.local else {'items':[]}))
            if path.startswith('/cover/') and server.local:
                return self.send_data(200,store.cover(path[7:]),'image/webp')
            if path=='/lobby':
                data=store.lobby(token)
                if not data['started'] and not data['me']:
                    data['url']=(server.invite or origin)+'/#join='+data['code']
                return data
            if path=='/invite':
                data=store.lobby(token)
                check(not data['started'] and data['me']==0 and server.invite,'请在局域网组局时使用二维码',403)
                return self.send_data(200,invite.svg(server.invite+'/#join='+data['code']),'image/svg+xml')
            match=re.fullmatch(r'/state(?:\?since=([0-9]{1,9}))?',path)
            if match:
                data=store.state(token,int(match[1]) if match[1] else None)
                if data is None:return self.send_data(204,b'')
                return data
            if re.fullmatch('/media/[a-z][a-z0-9_-]{0,31}',path):
                return self.send_data(200,store.media(token,path[7:]),'image/webp')
        else:
            if path in ('/create','/install','/rescan','/install-dm'):
                check(server.local,'仅主持电脑可管理剧本和开房',403)
            if path=='/install':return store.install(self.read_body(True))
            if path=='/install-dm':return store.director.install(self.read_body(True,limit=1024*1024))
            if path=='/companion':return store.director.post(token,self.read_body(limit=8192))
            if path=='/advice':
                check(store.adviser,'主持人未启用 AI 核对',403)
                return store.adviser.evaluate(store,token,self.read_body(limit=8192))
            if path=='/join':server.throttle(self.client_address[0])
            data=self.read_body()
            if path=='/rescan':
                store.refresh()
                return store.catalog()
            if path=='/create':return store.create(data.get('digest'),data.get('players'),data.get('name'),
                                                    data.get('hosting','off'),data.get('companion'))
            if path=='/join':return store.join(data.get('code'),data.get('name'),data.get('nonce'))
            if path=='/manage':return store.manage(token,data.get('command'))
            if path=='/action':return store.act(token,data)
        raise Problem(404,'没有这个页面')

    def respond(self,post):
        try:
            try:
                data=self.route(post)
                if data is not None:self.send_data(200,data)
            except Problem as e:self.send_data(e.status,{'error':e.message})
            except (ValueError,TypeError,OverflowError,RecursionError):self.send_data(400,{'error':'输入内容无效，请检查后重试'})
            except (sqlite3.Error,OSError) as e:
                if isinstance(e,(ConnectionError,TimeoutError)):return
                self.send_data(503,{'error':'存储暂不可用，请检查磁盘和文件权限'})
        except (OSError,TimeoutError):pass

    def do_GET(self):self.respond(False)
    def do_POST(self):self.respond(True)


@contextlib.contextmanager
def instance(folder):
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/'host.lock').open('a+b') as f:
        try:
            if os.name=='nt':
                import msvcrt
                if not f.tell():f.write(b'1');f.flush()
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise Problem(409,'该存档目录已有主持进程在运行') from None
        yield


@contextlib.contextmanager
def running(directory,port=0,lan=None,demo=False,dm=False):
    check(not lan or private(lan),'请选择本机的局域网 IPv4 地址')
    with instance(directory),contextlib.ExitStack() as stack:
        store=Store(directory/'rooms.sqlite3',directory/'library',ROOT.parent/'demo' if demo else None)
        stack.callback(store.close)
        if dm:
            from adviser import Adviser
            store.adviser=Adviser()
        local=stack.enter_context(Site(LOOP,port,store))
        local.studio=studio.Studio(directory,store)
        servers=[local]
        if lan:
            net=stack.enter_context(Site(lan,local.server_port,store))
            local.invite=net.invite='http://'+net.host
            servers.append(net)
        for server in servers:
            thread=threading.Thread(target=server.serve_forever,args=(.15,),daemon=True)
            thread.start()
            stack.callback(server.shutdown)
        yield local


def backup(directory,target):
    db=directory/'rooms.sqlite3'
    check(db.is_file() and not target.exists() and not target.is_relative_to(directory),'需要现有的存档和独立的新备份目录')
    with instance(directory):
        target.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(db)) as src,contextlib.closing(sqlite3.connect(target/db.name)) as dest:
            check(src.execute('PRAGMA user_version').fetchone()[0]==3,'存档版本不匹配')
            src.backup(dest)
            check(dest.execute('PRAGMA integrity_check').fetchone()[0]=='ok','备份校验未通过')
        library=target/'library'
        library.mkdir()
        for suffix,limit in (('*.ruxipack',MAX),('*.ruxidm',1024*1024)):
            for f in (directory/'library').glob(suffix):
                (library/f.name).write_bytes(rx.read_small(f,limit))
        projects=directory/'studio'
        if projects.is_dir():
            check(not projects.is_symlink(),'请勿使用链接目录备份')
            studio.safe_tree(projects.resolve())
            shutil.copytree(projects,target/'studio')
    print('备份完成。恢复时请先复制备份目录，再用 serve --data 指定复制后的目录。')


def main(argv):
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure') and not stream.isatty():stream.reconfigure(encoding='utf8')
    parser=argparse.ArgumentParser(description='RuxiAI 0.10 · 小说改编、本机创作和局域网组局')
    sub=parser.add_subparsers(dest='op',required=True)
    for op in ('serve','backup'):
        p=sub.add_parser(op)
        p.add_argument('--data',type=Path,default=Path.home()/'.ruxiai'/'site03')
        if op=='backup':p.add_argument('--out',type=Path,required=True)
        else:
            p.add_argument('--port',type=int,default=8765)
            p.add_argument('--demo',action='store_true')
            p.add_argument('--open',action='store_true')
            p.add_argument('--dm',action='store_true',help='允许 AI 追问和核对陈述。每次发送前都要确认，可能产生费用')
            p.add_argument('--studio',action='store_true',help='启动后打开本机创作台')
            p.add_argument('--lan',metavar='IP',help='仅启用指定的私网 IPv4，例如 192.168.1.10')
            p.add_argument('--choose',action='store_true')
    args=parser.parse_args(argv)
    if os.name!='nt':os.umask(0o077)
    try:
        if args.op=='backup':return backup(args.data.resolve(),args.out.resolve())
        check(0<=args.port<=65535,'端口超出范围')
        if args.choose:
            hosts=list(dict.fromkeys(h[4][0] for h in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET) if private(h[4][0])))
            print('仅在可信的私人网络启用联机，局域网 HTTP 未加密。')
            print('0   仅本机')
            for i,h in enumerate(hosts):print(i+1,' ',h)
            pick=input('和朋友玩，输入同一局域网的序号或私网 IPv4 地址。自己玩，直接按回车  ').strip()
            args.lan=(hosts[int(pick)-1] if pick.isdigit() and 1<=int(pick)<=len(hosts) else pick) if pick not in ('','0') else None
        with running(args.data.resolve(),args.port,args.lan,args.demo,args.dm) as site:
            url='http://'+site.host+'/'
            print('本机剧本库  '+url)
            print('朋友入口  '+site.invite if site.invite else '现在只有这台设备能打开剧本库。要和朋友玩，重启时用 --choose 选网络，或用 --lan 指定私网 IPv4 地址。')
            print('每步自动保存，按 Ctrl+C 停止。',flush=True)
            if args.open or args.studio:webbrowser.open_new_tab(url+('studio' if args.studio else ''))
            while True:time.sleep(2)
    except KeyboardInterrupt:return 0
    except (OSError,sqlite3.Error,Problem,ValueError,EOFError) as e:
        print(e.message if isinstance(e,Problem) else '无法启动或备份，请检查端口、地址和存档权限。',file=sys.stderr)
        return 1
