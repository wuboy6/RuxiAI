"""Offline integration. Real loopback HTTP using fixed fixture images, no provider accounts."""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'skills/ruxiai/scripts'))
import art,author,commands,evidence,pack02,ruxiai
from image_providers import ArtError,endpoint

class Service(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def finish_reply(self,value,status=200,extra=None):
        raw=value if isinstance(value,bytes) else json.dumps(value).encode()
        self.send_response(status)
        if extra:self.send_header(*extra)
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        self.server.paths.append(self.path.split('?')[0])
        if self.path=='/history/job-01':
            self.finish_reply({'job-01':{'outputs':{'9':{'images':[{'filename':'made 1.png','subfolder':'batch','type':'output'}]}}}})
        elif self.path.startswith('/view?') and parse_qs(urlsplit(self.path).query).get('filename')==['made 1.png']:
            self.finish_reply(self.server.example)
        else:self.finish_reply({},404)
    def do_POST(self):
        incoming=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.paths.append(self.path)
        self.server.requests.append((self.path,incoming,self.headers.get('Authorization')))
        if self.path=='/prompt':self.finish_reply({'prompt_id':'job-01'})
        elif self.path.startswith('/fail'):self.finish_reply({'error':'secret in body'},429)
        elif self.path.startswith('/redirect'):self.finish_reply({},307,('Location','/prompt'))
        else:self.finish_reply({'data':[{'b64_json':base64.b64encode(self.server.example).decode()}]})


class ArtChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.work=self.root/'作品 a'
        author.example(self.work)
        self.image=ROOT/'examples/signal-room/media/clock.webp'
        self.runart('init','--style','设计稿统一风格')
        self.addtask('poster','cover')
        self.env=patch.dict(os.environ,{'RUXIAI_IMAGE_HOST':'0','RX_MOCK_IMAGE_KEY':'fixture-key-not-real'})
        self.env.start();self.addCleanup(self.env.stop)
    def loopback(self):
        self.http=ThreadingHTTPServer(('127.0.0.1',0),Service)
        self.http.paths=[];self.http.requests=[];self.http.example=self.image.read_bytes()
        worker=threading.Thread(target=self.http.serve_forever,daemon=True);worker.start()
        self.addCleanup(self.http.server_close);self.addCleanup(self.http.shutdown)
        server='http://127.0.0.1:'+str(self.http.server_port)
        author.put(self.root/'flow.json',{'6':{'inputs':{'text':'{{prompt}}','width':'{{width}}','height':'{{height}}','seed':'{{seed}}'},'class_type':'Example'}})
        self.config=self.root/'cfg.json'
        self.cfg={'api':{'base_url':server+'/v1','key_env':'RX_MOCK_IMAGE_KEY','model':'example'},
                  'comfyui':{'endpoint':server,'workflow':'flow.json','output_node':'9'},'concurrency':2}
        author.put(self.config,self.cfg)
    def runart(self,k,*args):
        parser=argparse.ArgumentParser()
        art.attach(parser)
        return art.handle(parser.parse_args([k,str(self.work),*map(str,args)]))
    def addtask(self,name,use,*args):
        self.runart('add','--id',name,'--use',use,'--prompt','受控画面描述',*args)
    def approve(self,name):
        self.runart('approve','--id',name,'--reviewed')
    def test_host_first_no_request_no_automatic_approval(self):
        self.loopback()
        r=self.runart('run','--host-available','--allow-paid','--allow-local','--config',self.config)
        self.assertEqual(r['mode'],'host')
        self.assertEqual(self.http.paths,[])
        self.assertEqual(r['tasks'][0]['status'],'awaiting_host')
        self.assertEqual(self.runart('run','--host-available')['reused'],1)
        with self.assertRaises(ValueError):self.runart('apply')
        self.runart('receive','--id','poster','--file',self.image)
        with self.assertRaises(ValueError):self.runart('approve','--id','poster')
        self.approve('poster');self.runart('apply')
        self.assertEqual(self.runart('apply')['artworks'],1)
        prov=art.local_json(self.work/'private/provenance/poster.json')
        self.assertEqual(prov['provider'],'host')
        self.assertNotIn('prompt',prov)
    def test_manual_batch_reuse_permissions_and_audit(self):
        self.addtask('new_scene','scene','--act',2)
        self.addtask('face','portrait','--scope','watch')
        self.addtask('decor','back','--act',2)
        r=self.runart('run')
        self.assertEqual(r['mode'],'manual')
        inbox=self.work/'private/art/inbox'
        for name in ['poster','new_scene','face','decor']:
            (inbox/(name+'.webp')).write_bytes(self.image.read_bytes())
        self.assertEqual(len(self.runart('receive')['received']),4)
        for name in ['poster','new_scene','face','decor']:self.approve(name)
        self.runart('apply')
        p=self.root/'book.ruxipack'
        ruxiai.pack(self.work,p)
        with ZipFile(p) as z:
            self.assertTrue(all('private/' not in f and 'prompt' not in f for f in z.namelist()))
            self.assertNotIn('受控画面描述'.encode(),z.read('host/story.json'))
        pair=ruxiai.unpack(p);r=pack02.Table(pair,2)
        self.assertTrue(r.media(0,'poster'))
        with self.assertRaises(ValueError):r.media(0,'face')
        for i,c in [(0,'watch'),(1,'dock'),(0,'engineer')]:r.apply(i,{'action':'claim','choice':c,'version':r.version})
        self.assertTrue(r.media(0,'face'))
        with self.assertRaises(ValueError):r.media(1,'face')
        for i in [0,1]:
            with self.assertRaises(ValueError):r.media(i,'new_scene')
            r.apply(i,{'action':'ready','version':r.version})
        self.assertTrue(r.media(1,'new_scene'))
        ex=self.work/'private/expect.json'
        with self.assertRaises(ValueError):evidence.audit(p,ex)
        oracle=art.local_json(ex)
        oracle['art']=[dict(id=k,use=u,act=a,scope=scope) for k,u,a,scope in
             [('poster','cover',0,'table'),('new_scene','scene',2,'table'),('face','portrait',1,'watch'),('decor','back',2,'table')]]
        author.put(ex,oracle,replace=True)
        self.assertEqual(evidence.audit(p,ex)['illustrations'],4)
        self.assertEqual(self.runart('run')['reused'],4)
    def test_real_http_openai_contract(self):
        self.loopback()
        with self.assertRaises(ValueError):self.runart('run','--mode','api','--config',self.config)
        self.assertEqual(self.http.paths,[])
        self.addtask('portrait','portrait')
        opts=['--mode','api','--allow-paid','--config',self.config]
        r=self.runart('run',*opts)
        self.assertEqual(r['submitted'],2)
        for path,body,auth in self.http.requests:
            self.assertEqual(path,'/v1/images/generations')
            self.assertEqual(auth,'Bearer fixture-key-not-real')
            self.assertEqual(set(body),{'model','prompt','size','n'})
            self.assertEqual(body['n'],1)
            self.assertIn('设计稿统一风格',body['prompt'])
        self.assertEqual(self.runart('run',*opts)['submitted'],0)
        self.assertEqual(len(self.http.requests),2)
        for f in (self.work/'private').rglob('*.json'):self.assertNotIn(b'fixture-key-not-real',f.read_bytes())
    def test_comfy_queue_and_typed_inputs(self):
        self.loopback()
        r=self.runart('run','--mode','comfyui','--allow-local','--config',self.config)
        self.assertEqual(self.http.paths,['/prompt','/history/job-01','/view'])
        self.assertEqual(r['tasks'][0]['status'],'review')
        _,cmd,key=self.http.requests[0]
        self.assertIsNone(key)
        x=cmd['prompt']['6']['inputs']
        self.assertEqual(x['width'],1536);self.assertEqual(x['height'],1024)
        self.assertIsInstance(x['seed'],int);self.assertIn('受控画面',x['text'])
    def test_errors_are_not_repeated_or_downgraded(self):
        self.loopback()
        self.cfg['api']['base_url']=self.cfg['api']['base_url'].replace('/v1','/fail')
        author.put(self.config,self.cfg,replace=True)
        args=['--mode','api','--allow-paid','--config',self.config]
        with self.assertRaisesRegex(ValueError,'429'):self.runart('run',*args)
        with self.assertRaises(ValueError):self.runart('run',*args)
        self.assertEqual(len(self.http.requests),1)
        self.assertEqual(self.runart('status')['tasks'][0]['status'],'uncertain')
        self.cfg['api']['base_url']=self.cfg['api']['base_url'].replace('/fail','/redirect')
        author.put(self.config,self.cfg,replace=True)
        with self.assertRaisesRegex(ValueError,'转发'):self.runart('run',*args,'--id','poster','--retry')
        self.assertEqual(len(self.http.requests),2)
    def test_guardrails(self):
        for value,local in [('http://example.invalid',False),('https://example.invalid',True),('https://user@localhost',False)]:
            with self.assertRaises(ArtError):endpoint(value,local)
        self.loopback()
        self.addtask('other','illustration')
        self.cfg['max_images']=1
        author.put(self.config,self.cfg,replace=True)
        with self.assertRaises(ValueError):self.runart('run','--config',self.config,'--allow-paid')
        self.assertFalse(self.http.paths)
        with self.assertRaises(ValueError):self.addtask('nonsense','scene','--scope','dock')
        with self.assertRaises(ValueError):self.addtask('clock','cover')
        self.runart('run','--id','poster','--mode','manual')
        bad=self.root/'bad.jpg';bad.write_bytes(b'invalid')
        with self.assertRaises(ValueError):self.runart('receive','--id','poster','--file',bad)
        self.assertEqual(self.runart('status')['tasks'][0]['status'],'awaiting_manual')
