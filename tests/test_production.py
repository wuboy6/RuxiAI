"""Integration invariants for 0.2. All fixtures and submissions use local temporary directories."""
import argparse
import hashlib
from http.client import HTTPConnection
import json
import queue
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'skills/ruxiai/scripts'))
import ruxiai as rx
import author, commands, evidence
from pack02 import Table

SRC=ROOT/'examples/signal-room'
PKG=ROOT/'demo/signal-room.ruxipack'


def two_page_pdf():
    """A text page and a blank page, independent of the reader under test."""
    stream=b'BT /F1 14 Tf 18 155 Td (Text for the author and visual checks.) Tj ET'
    objects=[
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 /MediaBox [0 0 450 600] >>',
        b'<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>',
        b'<< /Type /Page /Parent 2 0 R /Resources << >> >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length %d >>\nstream\n%s\nendstream' % (len(stream),stream)]
    raw=b'%PDF-1.4\n'
    index=b'xref\n0 7\n0000000000 65535 f \n'
    for number,obj in enumerate(objects,1):
        index+=b'%010d 00000 n \n' % len(raw)
        raw+=b'%d 0 obj\n%s\nendobj\n' % (number,obj)
    return raw+index+b'trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n%d\n' % len(raw)+b'%%EOF\n'


class Test02(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)/'中文 author'
        self.folder.mkdir()

    def test_fixed_default_and_compatibility(self):
        author.init(self.folder)
        names=['甲','乙','丙']
        with self.assertRaises(rx.Invalid):
            author.template(self.folder,'t.fixed','题',names,1)
        author.template(self.folder,'t.fixed','题',names)
        self.assertEqual(rx.decode((self.folder/'manifest.json').read_bytes())['players'],[3])
        with self.assertRaises(rx.Invalid):
            rx.source(self.folder)
        pair=rx.unpack(PKG)
        with self.assertRaises(rx.Invalid):
            Table(pair,4)
        self.assertEqual(len(rx.simulate(rx.unpack(ROOT/'demo/fog-harbor.ruxipack'))),2)

    def test_data_projection(self):
        for n in [1,2,3]:
            t=Table(rx.unpack(PKG),n)
            do=lambda i,cmd,**extra:t.apply(i,dict(version=t.version,action=cmd,**extra))
            if n>1:
                self.assertEqual(t.view(0)['handouts'],[])
                with self.assertRaises(rx.Invalid):do(0,'ready')
                do(0,'claim',choice='watch')
                with self.assertRaises(rx.Invalid):do(0,'claim',choice='dock')
                with self.assertRaises(rx.Invalid):do(1,'claim',choice='watch')
                do(1,'claim',choice='dock')
                do(2%n,'claim',choice='engineer')
                with self.assertRaises(rx.Invalid):t.media(1,'clock')
            self.assertEqual(t.media(0,'clock')[:4],b'RIFF')
            with self.assertRaises(rx.Invalid):t.media(0,'compare')
            self.assertEqual(t.view(0)['hints'],[])
            do(0,'hint')
            self.assertTrue(all(len(t.view(i)['hints'])==1 for i in range(n)))
            with self.assertRaises(rx.Invalid):do(0,'hint')
            for i in range(n):do(i,'ready')
            for i in range(n):
                self.assertEqual(t.media(i,'compare')[:4],b'RIFF')
                self.assertIsNone(t.view(i)['ending'])
                self.assertEqual(t.view(i)['hints'],[])
                self.assertEqual(len(t.view(i)['history']),1)
            for i in range(n):do(i,'ready')
            self.assertEqual(t.phase,'end')
            with self.assertRaises(rx.Invalid):do(0,'ready')

    def test_only_referenced_files_and_independent_oracle(self):
        work=self.folder/'new'
        shutil.copytree(SRC,work)
        (work/'private').mkdir()
        (work/'private'/'secret.txt').write_text('NO-SHIP',encoding='utf8')
        (work/'media'/'other.webp').write_bytes(b'NO-SHIP')
        p=work/'new.ruxipack'
        rx.pack(work,p)
        self.assertEqual(PKG.read_bytes(),p.read_bytes())
        self.assertNotIn(b'NO-SHIP',p.read_bytes())
        self.assertEqual(evidence.audit(p,SRC/'expect.json')['matchedViews'],24)
        s=rx.decode((work/'story.json').read_bytes())
        s['acts'][0]['handouts'][0]['scope']='table'
        author.put(work/'story.json',s,replace=True)
        b=work/'wrong.ruxipack'
        rx.pack(work,b)
        self.assertTrue(rx.simulate(rx.unpack(b)))
        with self.assertRaises(rx.Invalid):
            evidence.audit(b,SRC/'expect.json')
        s['acts'][0]['handouts'][0]['pages']=['missing']
        author.put(work/'story.json',s,replace=True)
        with self.assertRaises(rx.Invalid):rx.source(work)

    def test_corrupt_or_extra(self):
        for what in ['extra','image','story']:
            path=self.folder/(what+'.ruxipack')
            with ZipFile(PKG) as z,ZipFile(path,'w') as out:
                for name in z.namelist():
                    data=z.read(name)
                    if what=='image' and name.endswith('clock.webp') or what=='story' and name.endswith('story.json'):
                        data=data[:-1]+bytes([data[-1]^1])
                    out.writestr(name,data)
                if what=='extra':out.writestr('extra.js','')
            with self.assertRaises(rx.Invalid):rx.unpack(path)

    def test_sandbox_lifecycle(self):
        db=self.folder/'sandbox'
        def invoke(op,**kwargs):
            return commands.official(argparse.Namespace(op=op,sandbox=db,**kwargs))
        with patch('socket.create_connection',side_effect=AssertionError('no external requests')):
            invoke('init')
            a=invoke('submit',file=PKG)
            self.assertTrue(invoke('submit',file=PKG)['duplicate'])
            self.assertFalse(invoke('catalog')['items'])
            rec=a['receipt']
            self.assertEqual(invoke('status',receipt=rec)['status'],'pending-review')
            with self.assertRaises(rx.Invalid):invoke('review',receipt=rec,decision='approve',rights_checked=False)
            invoke('review',receipt=rec,decision='approve',rights_checked=True)
            item=invoke('catalog')['items'][0]
            self.assertEqual(set(item),{'id','title','revision','summary','mode','receipt','players'})
            self.assertNotIn('handouts',str(item))
            invoke('review',receipt=rec,decision='withdraw',rights_checked=False)
            self.assertFalse(invoke('catalog')['items'])
            b=invoke('submit',file=ROOT/'demo/fog-harbor.ruxipack')
            with self.assertRaises(rx.Invalid):
                invoke('review',receipt=b['receipt'],decision='approve',rights_checked=True)
            self.assertEqual(invoke('review',receipt=b['receipt'],decision='reject',rights_checked=False)['status'],'rejected')
            with self.assertRaises(rx.Invalid):
                invoke('status',receipt='invalid')
            (db/'inbox'/(rec+'.ruxipack')).write_bytes(b'damaged')
            with self.assertRaises(rx.Invalid):
                invoke('status',receipt=rec)

    def test_install_scoped_skill(self):
        for name in ['codex','qwen','trae','claude','qoder','codebuddy','agy','shared']:
            p=self.folder/name
            expected=author.skills(p,name,True)
            self.assertFalse(p.exists())
            actual=author.skills(p,name)
            self.assertEqual(expected['path'],actual['path'])
            self.assertTrue((p/actual['path']/'references'/'production.md').is_file())
            with self.assertRaises(rx.Invalid):author.skills(p,name)

    def test_local_import(self):
        root=self.folder
        raw=root/'raw'
        raw.mkdir()
        img=SRC/'media/clock.webp'
        shutil.copyfile(img,raw/'原件.webp')
        shutil.copyfile(img,raw/'副本.webp')
        (raw/'test.txt').write_text('Timesheet',encoding='utf8')
        (raw/'skipped.exe').write_bytes(b'ignored')
        with ZipFile(raw/'手册.docx','w') as doc:
            doc.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>intro</w:t></w:r></w:p></w:body></w:document>')
        (raw/'人物.pdf').write_bytes(two_page_pdf())
        p=root/'work'
        author.init(p)
        info=author.ingest(raw,p)
        self.assertEqual((info['total'],info['skipped']),(4,1))
        self.assertEqual(author.ingest(raw,p)['imported'],0)
        self.assertEqual(author.analyze(p)['pages'],3)
        self.assertEqual(evidence.sheets(p)['pages'],3)
        pdf=next(x for x in rx.decode((p/'private/inventory.json').read_bytes()) if x['ext']=='.pdf')
        self.assertEqual(pdf['scanPages'],[2])
        extracted=rx.decode((p/'private/text'/(pdf['id']+'.json')).read_bytes())
        self.assertIn('Text for the author', extracted['pageText'][0])
        face,_=author.render(p,pdf['id'],1,None,0,600)
        self.assertEqual(face.size,(450,600))
        self.assertLess(face.getextrema()[0][0],200)
        cut,_=author.render(p,pdf['id'],2,(0,0,0.5,1),90,900)
        self.assertEqual(cut.size,(600,900))
        with self.assertRaises(rx.Invalid):author.render(p,pdf['id'],3,None,0,900)
        with self.assertRaises(rx.Invalid):author.scan(b'not a PDF','.pdf')
        name=next(x['id'] for x in rx.decode((p/'private/inventory.json').read_bytes()) if x['ext']=='.webp')
        opts=argparse.Namespace(project=p,id='snippet',doc=name,page=1,crop=(0,0,0.5,1),rotate=90,edge=1200)
        data=author.asset(opts)
        self.assertEqual(data['pixels'],[215,1000])
        self.assertEqual(author.asset(opts),data)
        opts.page=3
        with self.assertRaises(rx.Invalid):author.asset(opts)

    def test_socket_permissions(self):
        q=queue.Queue()
        thread=threading.Thread(target=rx.serve,args=(rx.unpack(PKG),2,0,lambda *a:q.put(a)),daemon=True)
        thread.start()
        server,links=q.get(timeout=4)
        try:
            def http(i,path,act=None):
                c=HTTPConnection('127.0.0.1',server.server_port,timeout=4)
                headers={'Content-Type':'application/json'}
                if i is not None:headers['Authorization']='Bearer '+urlsplit(links[i]).fragment.split('=')[1]
                c.request('POST' if act else 'GET',path,body=json.dumps(act) if act else None,headers=headers)
                r=c.getresponse();body=r.read();c.close()
                return r.status,body
            self.assertEqual(http(None,'/media/clock')[0],401)
            self.assertEqual(http(0,'/media/clock')[0],403)
            for j,k in enumerate(['watch','dock','engineer']):
                self.assertEqual(http(j%2,'/action',{'version':j+1,'action':'claim','choice':k})[0],200)
            self.assertEqual(http(0,'/media/clock')[0],200)
            self.assertEqual(http(1,'/media/clock')[0],403)
            self.assertEqual(http(0,'/media/compare')[0],403)
            self.assertEqual(http(1,'/action',{'version':4,'action':'ready'})[0],200)
            self.assertEqual(http(1,'/action',{'version':4,'action':'ready'})[0],409)
            self.assertEqual(http(0,'/action',{'version':5,'action':'ready'})[0],200)
            self.assertEqual(http(1,'/media/compare')[0],200)
        finally:
            server.shutdown();server.server_close();thread.join(timeout=3)
