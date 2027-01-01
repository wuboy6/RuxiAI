"""Disposable local databases, real HTTP and game rules. No external services."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'site03'),str(ROOT/'skills/ruxiai/scripts')]
from host import running,backup,private
from store import Store,Problem,check_archive
import invite
import ruxiai as rx
import pack02
from evidence import audit


def request(site,route,body=None,token=None,headers=None):
    conn=HTTPConnection(site.host,timeout=9)
    h={'Authorization':'Bearer '+token} if token else {}
    if isinstance(body,bytes):h['Content-Type']='application/octet-stream'
    elif body is not None:
        body=rx.encode(body)
        h['Content-Type']='application/json'
    h.update(headers or {})
    conn.request('GET' if body is None else 'POST',route,body,h)
    res=conn.getresponse()
    data=res.read()
    if data and res.getheader('Content-Type').startswith('application/json'):data=rx.decode(data)
    status=res.status
    conn.close()
    return status,data


@contextmanager
def scratch(demo=True):
    with tempfile.TemporaryDirectory() as d:
        with running(Path(d),demo=demo) as host:yield host


def room(s,n=2,theme='post'):
    book=next(d for d in s.catalog()['items'] if d['theme']==theme)
    start=s.create(book['digest'],n,'房主')
    return [start['token']]+[s.join(start['code'],'客人'+str(i),secrets.token_hex(24))['token'] for i in range(1,n)]


def act(s,token,command,choice=None):
    a={'action':command,'version':s.state(token)['version']}
    if choice is not None:a['choice']=choice
    return s.act(token,a)


class SiteTest(unittest.TestCase):
    def test_empty_import_reopen_private_routes(self):
        with scratch(False) as host:
            self.assertEqual(request(host,'/library')[1]['items'],[])
            contents=(ROOT/'demo/post.ruxipack').read_bytes()
            self.assertEqual(request(host,'/install',b'broken')[0],400)
            for _ in range(2):self.assertEqual(request(host,'/install',contents)[0],200)
            library=request(host,'/library')[1]
            self.assertEqual(len(library['items']),1)
            self.assertNotIn('东礁退件戳',str(library))
            self.assertEqual(request(host,'/state')[0],401)
            self.assertEqual(request(host,'/create',{},headers={'Origin':'http://invalid.test'})[0],403)
            self.assertEqual(request(host,'/library',headers={'Host':'invalid.test'})[0],403)
            for url in ['/rooms.sqlite3','/demo/post.ruxipack','/host/story.json','/../rooms.sqlite3','/site03/store.py']:
                self.assertEqual(request(host,url)[0],404)
            m=library['items'][0]
            code=request(host,'/create',{'digest':m['digest'],'players':2,'name':'主持'})[1]
            a=code['token']
            self.assertEqual(request(host,'/state',token=a)[0],425)
            self.assertEqual(request(host,'/manage',{'command':'start'},a)[0],409)
            data={'name':'客人','nonce':secrets.token_hex(24),'code':code['code']}
            b=request(host,'/join',data)[1]['token']
            self.assertEqual(request(host,'/join',data)[1]['token'],b)
            self.assertEqual(request(host,'/manage',{'command':'close'},b)[0],403)
            self.assertEqual(request(host,'/manage',{'command':'leave'},b)[0],200)
            self.assertEqual(request(host,'/lobby',token=b)[0],401)
            b=request(host,'/join',{**data,'nonce':secrets.token_hex(24)})[1]['token']
            self.assertEqual(request(host,'/manage',{'command':'start'},a)[0],200)
            self.assertEqual(request(host,'/state',token=b)[1]['seatNumber'],2)
            self.assertEqual(request(host,'/manage',{'command':'leave'},b)[0],409)
            self.assertEqual(request(host,'/manage',{'command':'close'},a)[0],200)
            self.assertEqual(request(host,'/state',token=b)[0],410)

    def test_simultaneous_claims_and_search(self):
        with scratch() as h,ThreadPoolExecutor(4) as pool:
            s=h.store
            tokens=room(s)
            s.manage(tokens[0],'start')
            def race(command,choice):
                v=s.state(tokens[0])['version']
                data=dict(action=command,version=v,choice=choice)
                watcher=pool.submit(request,h,'/state?since='+str(v),None,tokens[0])
                results=list(pool.map(lambda t:request(h,'/action',data,t)[0],tokens))
                self.assertEqual(sorted(results),[200,409])
                self.assertEqual(watcher.result()[1]['version'],v+1)
            race('claim','post')
            for k in ('radio','keeper','sailor'):
                t=next(t for t in tokens if s.state(t)['available'])
                act(s,t,'claim',k)
            race('search','0')
            finder=next(t for t in tokens if '东礁退件戳' in str(s.state(t)))
            other=next(t for t in tokens if t!=finder)
            self.assertNotIn('东礁退件戳',str(s.state(other)))
            for cmd,choice in [('share','seal'),('search','0'),('ready',None)]:
                with self.assertRaises(Problem):act(s,other,cmd,choice)
            act(s,finder,'share','seal')
            self.assertIn('东礁退件戳',str(s.state(other)))
            act(s,finder,'search','1')
            with self.assertRaises(Problem):act(s,finder,'search','2')
            act(s,other,'search','2');act(s,other,'search','3')
            self.assertFalse(s.state(other)['search']['remaining'])
            s.tables.clear()
            self.assertIn('东礁退件戳',str(s.state(other)))

    def test_restart_snapshot_and_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'游戏 数据'
            copy=Path(folder)/'回放'
            with running(p) as h:
                s=h.store
                s.install((ROOT/'demo/fog-harbor.ruxipack').read_bytes())
                a,b=room(s,theme='fog')
                s.manage(a,'start')
                for _ in range(2):
                    act(s,b,'ready');act(s,a,'ready')
                choices=s.state(a)['options']
                act(s,b,'vote',choices[0]['id'])
                secret=s.state(b)
                self.assertFalse(s.state(a)['committed'])
                self.assertIsNone(s.state(a)['ending'])
                with self.assertRaises(Problem):
                    with running(p):pass
                next(s.library.glob('*.ruxipack')).unlink()
            backup(p,copy)
            with self.assertRaises(Problem):backup(p,copy)
            for data in (p,copy):
                with running(data) as h:
                    s=h.store
                    self.assertFalse(s.catalog()['items'])
                    self.assertEqual(s.state(b),secret)
                    self.assertEqual(act(s,a,'vote',choices[1]['id'])['ballot'],2)
                    act(s,b,'vote',choices[0]['id'])
                    self.assertEqual(act(s,a,'vote',choices[1]['id'])['phase'],'end')
                    s.manage(a,'close')
                    for table in ('rooms','seats','packs','events'):
                        self.assertEqual(s.db.execute('SELECT count(*) FROM '+table).fetchone()[0],0)

    def test_original_secrecy_and_reconnect(self):
        with scratch() as h:
            s=h.store
            a,b,c=room(s,3,'signal')
            s.manage(a,'start')
            for i,key in enumerate(('watch','dock','engineer')):act(s,(a,b,c)[i],'claim',key)
            for k in ('clock','compare'):
                self.assertEqual(request(h,'/media/'+k,token=b)[0],403)
            self.assertEqual(request(h,'/media/clock',token=a)[0],200)
            for seat in a,b,c:act(s,seat,'ready')
            self.assertEqual(request(h,'/media/compare',token=b)[0],200)
            other=room(s,1,'signal')[0]
            s.manage(other,'start')
            self.assertEqual(request(h,'/media/compare',token=other)[0],403)
            self.assertEqual(request(h,'/media/compare',token=a[:10]+other[10:])[0],401)
            self.assertEqual(request(h,'/media/compare',token=b)[0],200)

    def test_failed_commit_rolls_back(self):
        with scratch() as h:
            s=h.store
            a,b=room(s)
            s.manage(a,'start')
            s.db.execute("CREATE TRIGGER reject BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'test'); END")
            before=s.state(a)
            with self.assertRaises(sqlite3.Error):act(s,a,'claim','post')
            self.assertEqual(s.state(a),before)

    def test_sample_and_audit(self):
        pkg=ROOT/'demo/post.ruxipack'
        self.assertEqual(pack02.encode02(rx.source(ROOT/'examples/post')),pkg.read_bytes())
        results=audit(pkg,ROOT/'examples/post/expect.json')
        self.assertEqual(results['matchedViews'],36)
        self.assertEqual(sum(item['routes'] for item in results['routes']),30)
        m,s,assets=rx.unpack(pkg)
        m['requires'].remove('search/1')
        with self.assertRaises(rx.Invalid):pack02.validate02(m,s)

    def test_qr_and_lan(self):
        self.assertTrue(private('192.168.0.123'))
        for x in ['127.0.0.1','0.0.0.0','::1','172.32.1.1','203.0.113.1','hostname']:
            self.assertFalse(private(x))
        addr='http://192.168.254.254:65535/#join=ABCDEFGHJK'
        data=invite.matrix(addr)
        self.assertEqual(len(data),33)
        self.assertTrue(all(x in (0,1) for row in data for x in row))
        self.assertNotIn(addr.encode(),invite.svg(addr))
        with self.assertRaises(ValueError):invite.matrix('x'*79)
