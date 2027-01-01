"""Exercise the folder-to-project boundary without any external account."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from test_site03 import ROOT,scratch,request
from store import Problem
import author
import director
import pack02
import ruxiai as rx
import scanbook as scan


def done(api,batch):
    for _ in range(200):
        status=api(dict(op='autoStatus',batch=batch))
        if status['state']!='working':return status
        time.sleep(.04)
    raise AssertionError('worker did not finish')


class AutoChecks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.src=self.root/'原稿'
        author.init(self.src)
        for name,t in [('角色/阿南.txt','演员林雨是你的同学。'),('角色/林雨.md','你与阿南在车站等车。'),
                       ('手册.txt','HIDDEN_ANSWER'),('线索/第一轮线索.txt','一张车票')]:
            scan.add(self.src,name,t.encode('utf8'))
        self.task=director.prepare(self.src,'候车室')
        self.plan=deepcopy(self.task['sample'])
        self.plan.update(credit='小组原创',summary='末班车到站了。')
        self.plan['finale']['text']='对照车票核实。'

    def build(self,plan,name='new'):
        return director.build(self.src,self.root/name,self.task,plan,'host')

    def test_local_source_and_authoring(self):
        stats=scan.stats(self.task)
        self.assertEqual(stats['roles'],2)
        self.assertEqual(len(self.plan['relations']),1)
        self.assertEqual(len(self.plan['acts'][0]['papers']),3)
        out=self.build(self.plan)
        self.assertEqual(out['routes'][0]['phase'],'end')
        self.assertEqual(out['stage'],'simulated-needs-review')
        p=rx.source(self.root/'new')
        self.assertNotIn(b'HIDDEN_ANSWER',pack02.encode02(p))
        self.assertNotIn('林雨是你的同学',str(pack02.Table(p,2).view(1)))
        with self.assertRaises(rx.Invalid):self.build(self.plan)
        self.assertTrue((self.src/'private/auto/task.json').exists())
        draft=self.build(self.task['sample'],'local')
        self.assertEqual(draft['routes'],[])
        self.assertEqual(draft['stage'],'draft')

    def test_duplicate_names_and_aliases(self):
        self.assertTrue(scan.add(self.src,'人物/阿南.txt','演员林雨是你的同学。'.encode())['duplicate'])
        self.assertEqual(scan.stats(scan.inspect(self.src))['duplicates'],1)
        with self.assertRaises(rx.Invalid):scan.add(self.src,'角色/阿南.txt',b'other')
        with self.assertRaises(rx.Invalid):self.build(self.plan)
        for name in ['../secret.txt','/abc.txt','sub/.env','D:/book.txt','a/../b.txt','ab\\c.txt','foo.exe','CON.txt']:
            with self.assertRaises(rx.Invalid):scan.add(self.src,name,b'fixture')

    def test_model_cannot_release_manual_change_scope_or_run_code(self):
        for changes in ({'scope':'table'},{'pages':[0]},{'pages':[1,1]},
                        {'scope':'invalid'},{'doc':self.task['documents'][2]['id']},
                        {'command':'echo test'},{'pages':[2]},{'doc':'../../outside'}):
            plan=deepcopy(self.plan)
            plan['acts'][0]['papers'][0].update(changes)
            with self.assertRaises(rx.Invalid):self.build(plan)
            self.assertFalse((self.root/'new').exists())
        for k,v in [('source','wrong'),('program','not allowed'),('players',[5])]:
            with self.assertRaises(rx.Invalid):self.build(dict(self.plan,**{k:v}))
        plan=deepcopy(self.plan)
        plan['relations'][0]['refs'][0]['page']=100
        with self.assertRaises(rx.Invalid):self.build(plan)

    def test_source_stop_and_explicit_excerpt(self):
        if not __import__('importlib').util.find_spec('PIL'):self.skipTest('requires Pillow')
        pic=(ROOT/'site03/post.webp').read_bytes()
        key=scan.add(self.src,'主持手册.webp',pic)['id']
        self.task=director.prepare(self.src,'fixture')
        plan=deepcopy(self.plan);plan['source']=self.task['source']
        plan['acts'][0]['papers'].append(dict(title='示意图',doc=key,pages=[1],scope='table',crop=[0,0,.4,.6]))
        with self.assertRaises(rx.Invalid):self.build(plan)
        item=dict(doc=key,pages=[1],act=1,crop=[0,0,.4,.6])
        with self.assertRaises(rx.Invalid):director.build(self.src,self.root/'bad',self.task,plan,'host',excerpts=[dict(item,act=2)])
        report=director.build(self.src,self.root/'ok',self.task,plan,'host',excerpts=[item])
        self.assertEqual(report['routes'][0]['reachableImages'],1)
        self.task['documents'][0]['pages'][0]['flags'].append('stop')
        self.task['documents'][0]['pages'].append(dict(page=2,flags=[],text='later',method='text'))
        plan['acts'][0]['papers'][0]['pages']=[1,2]
        with self.assertRaisesRegex(rx.Invalid,'停读'):self.build(plan)

    def test_batch_approval_and_hidden_relationships(self):
        with scratch(False) as host:
            api=host.studio.call
            b=api(dict(op='autoNew',title='合演',authorized=True))['batch']
            for r in scan.read(self.src/scan.INDEX):
                api(dict(op='autoAdd',batch=b,name=r['sources'][0]),(self.src/'private/source'/(r['id']+r['ext'])).read_bytes())
            api(dict(op='autoRun',mode='prepare',batch=b,skipped=[]))
            self.assertEqual(done(api,b)['state'],'prepared')
            with self.assertRaises(Problem):api(dict(op='autoTask',batch=b))
            task=rx.decode(api(dict(op='autoTask',batch=b,allowText=True))[0])
            self.assertEqual(task['source'],self.task['source'])
            self.plan['relations'][0]['note']='ONLY_IN_REVIEW'
            api(dict(op='autoRun',batch=b,mode='host',plan=self.plan))
            r=done(api,b)
            self.assertEqual(r['state'],'done',r)
            key=r['project']
            visible=api(dict(op='open',key=key))
            self.assertNotIn('ONLY_IN_REVIEW',str(visible))
            self.assertNotIn('HIDDEN_ANSWER',str(visible))
            self.assertIn('ONLY_IN_REVIEW',str(api(dict(op='open',key=key,review=True))))
            self.assertTrue(any(x['tab']=='auto' for x in visible['issues']))
            with self.assertRaises(Problem):api(dict(op='verify',key=key,etag=visible['etag'],confirmed=True))
            api(dict(op='autoRun',batch=b,mode='local'))
            self.assertNotEqual(done(api,b)['project'],key)
            self.assertEqual(request(host,'/library')[1]['items'],[])

    def test_configured_chat_contract_is_opt_in(self):
        received=[]
        plan=self.plan
        class Fake(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                received.append((self.path,self.headers.get('Authorization'),rx.decode(self.rfile.read(int(self.headers['Content-Length'])))))
                self.send_response(200);self.end_headers()
                self.wfile.write(rx.encode(dict(choices=[dict(message=dict(content=json.dumps(plan,ensure_ascii=False)))])))
        with HTTPServer(('127.0.0.1',0),Fake) as service:
            threading.Thread(target=service.serve_forever,daemon=True).start()
            try:
                with patch.dict(os.environ,{'RUXIAI_TEXT_BASE':'http://127.0.0.1:'+str(service.server_port)+'/v1',
                                            'RUXIAI_TEXT_MODEL':'local-test','RUXIAI_TEXT_KEY':'fixture-only'}):
                    with self.assertRaises(rx.Invalid):director.ask(self.task,False)
                    self.assertFalse(received)
                    actual=director.ask(self.task,True)
                    self.assertEqual(actual,plan)
                    self.assertEqual(received[0][:2],('/v1/chat/completions','Bearer fixture-only'))
                    self.assertEqual(len(received),1)
                    self.assertNotIn(str(self.root),str(received))
                    self.assertNotIn('fixture-only',str(received[0][2]))
                    self.assertTrue(self.build(actual)['routes'])
            finally:service.shutdown()
        with patch.dict(os.environ,{'RUXIAI_TEXT_BASE':'http://example.test/v1','RUXIAI_TEXT_MODEL':'x'}):
            self.assertIsNone(director.config())
