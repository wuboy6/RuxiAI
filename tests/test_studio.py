"""Studio acceptance: local editing, deliberate answer access, safe import/export."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote
import zipfile

from test_site03 import ROOT,request,scratch
from host import running,backup
from store import Problem
import author
import ruxiai as rx


class StudioChecks(unittest.TestCase):
    def setUp(self):
        ctx=scratch(False)
        self.h=ctx.__enter__()
        self.addCleanup(ctx.__exit__,None,None,None)
        self.api=self.h.studio.call
        self.key=self.api(dict(op='new',template='post'))['key']
        self.reload()

    def reload(self,review=False):
        self.item=self.api(dict(op='open',key=self.key,review=review))
        self.ver=self.item['etag']

    def do(self,op,raw=None,**kwargs):
        a=dict(key=self.key,review=self.item['review'],op=op,etag=self.ver)
        a.update(kwargs)
        result=self.api(a,raw)
        if isinstance(result,dict) and 'etag' in result:self.ver=result['etag']
        return result

    def save(self):
        return self.do('save',**{k:self.item[k] for k in ['story','meta','details']})

    def test_local_http_only_and_explicit_open(self):
        flags={'X-Ruxi-Studio':'1'}
        self.assertEqual(request(self.h,'/studio')[0],200)
        self.assertEqual(request(self.h,'/studio/api',{'op':'list'})[0],403)
        self.assertEqual(request(self.h,'/studio/api',{'op':'list'},headers=flags)[0],200)
        self.assertEqual(request(self.h,'/studio/api',{'op':'list'},headers={**flags,'Origin':'http://invalid.test'})[0],403)
        # Allow the test's loopback socket through the LAN address filter to exercise routing.
        with patch('host.private',return_value=True),patch.object(self.h,'local',False):
            for url in ('/studio','/studio.css','/studio.js','/studio/api'):
                self.assertEqual(request(self.h,url)[0],403)
            self.assertEqual(request(self.h,'/studio/api',{'op':'list'},headers=flags)[0],403)
        self.assertNotIn('endings',self.item['story'])
        self.assertNotIn('choices',self.item['story'])
        self.item['story']['finale']={}
        with self.assertRaises(Problem):self.save()
        self.reload(True)
        self.item['story']['endings']['east']['text']='REVIEW_ONLY'
        self.save()
        self.reload()
        self.item['meta']['title']='改了标题'
        self.save();self.reload()
        self.assertNotIn('REVIEW_ONLY',str(self.item))
        self.reload(True)
        self.assertEqual(self.item['story']['endings']['east']['text'],'REVIEW_ONLY')

    def test_partial_save_blocker_and_optimistic_concurrency(self):
        stale=self.ver
        self.item['story']['roles'][0]['brief']=''
        self.assertEqual(self.save()['issues'][0]['tab'],'roles')
        with self.assertRaises(Problem):self.do('verify',confirmed=True)
        with self.assertRaises(Problem) as collision:
            self.do('save',etag=stale,meta=self.item['meta'],story=self.item['story'],details=self.item['details'])
        self.assertEqual(collision.exception.status,409)
        self.reload()
        self.assertEqual(self.item['story']['roles'][0]['brief'],'')
        self.assertNotIn('ending',self.do('preview',act=1,players=4,role='post'))

    def test_role_time_hint_and_discovery(self):
        a=dict(players=4,act=1,role='post')
        v=self.do('preview',**a)
        self.assertNotIn('东礁退件戳',str(v))
        self.assertFalse(v['hints'])
        self.assertNotIn('灯务规程',str(v))
        picked=self.do('preview',**a,picks=['0'],hints=1)
        self.assertIn('东礁退件戳',str(picked))
        self.assertEqual(len(picked['hints']),1)
        with self.assertRaises(Problem):self.do('preview',**a,picks=['0','1'])
        self.assertIn('灯务规程',str(self.do('preview',**dict(a,act=2))))
        self.assertEqual(len(self.do('preview',**dict(a,players=2))['role']['name'].split('、')),2)
        self.assertNotIn('东礁退件戳',str(self.do('preview',**a)))
        self.assertNotIn('结局',str(self.do('preview',**a)))

    def test_source_classification_and_archive_boundary(self):
        raw='ORIGINAL_NOT_EXPORTED'.encode()
        origin=self.do('upload',raw,name='主持手册.txt')['doc']
        self.reload()
        self.assertEqual(self.item['issues'][0]['tab'],'source')
        with self.assertRaises(Problem):self.do('text',doc=origin)
        with self.assertRaises(Problem):self.do('verify',confirmed=True)
        self.assertEqual(self.do('text',doc=origin,review=True)['text'],raw.decode())
        self.item['details']['docs'][origin]['confirmed']=True
        self.save()
        result=self.do('verify',confirmed=True)
        self.assertEqual(sum(r['routes'] for r in result['routes']),30)
        with self.assertRaises(Problem):self.do('export',sha='0'*64,confirmed=True)
        with self.assertRaises(Problem):self.do('export',sha=result['sha'],confirmed=False)
        data=self.do('export',sha=result['sha'],confirmed=True)[0]
        self.assertNotIn(raw,data)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(set(z.namelist()),{'manifest.json','host/story.json','media/cover.webp'})
        copy=self.api({'op':'import','authorized':True},data)
        self.assertNotEqual(copy['key'],self.key)
        self.assertEqual(self.api(dict(op='open',**copy))['meta']['revision'],2)
        archive=self.do('editable',sha=result['sha'],confirmed=True)[0]
        with tempfile.TemporaryDirectory() as tmp,zipfile.ZipFile(io.BytesIO(archive)) as z:
            z.extractall(tmp)
            self.assertEqual(rx.source(Path(tmp)),rx.unpack_bytes(data))
        self.assertEqual(len(self.h.store.catalog()['items']),0)
        self.do('install',sha=result['sha'],confirmed=True)
        self.assertEqual(len(self.h.store.catalog()['items']),1)

    def test_import_paths_dedup_and_invalid_package(self):
        for name in ['../unsafe.txt','unsafe.exe','/abs.md','a:b.txt','..\\file.md','NUL.txt']:
            with self.assertRaises(Problem):self.do('upload',b'x',name=name)
        with self.assertRaises(Problem):self.do('open',key='../unsafe')
        with self.assertRaises(Problem):self.do('image',id='../../bad')
        with self.assertRaises(Problem):self.do('import',b'BAD',authorized=True)
        with self.assertRaises(Problem):self.do('import',(ROOT/'demo/post.ruxipack').read_bytes(),authorized=False)
        for n in ('角色资料.md','另一份.md'):
            resp=request(self.h,'/studio/api',b'original',headers={
                'X-Ruxi-Studio':'1','X-Ruxi-Upload':quote(json.dumps(dict(op='upload',key=self.key,etag=self.ver,name=n)))})
            self.assertEqual(resp[0],200)
            self.reload()
        self.assertEqual(len(self.item['files']),1)
        self.assertEqual(len(self.item['files'][0]['sources']),2)

    def test_document_and_approved_art(self):
        if not self.do('list')['images']:self.skipTest('Pillow not installed')
        src=(ROOT/'site03/signal.webp').read_bytes()
        origin=self.do('upload',src,name='图片线索.webp')['doc']
        self.reload()
        details=self.item['details']
        details['docs'][origin].update(kind='clues',confirmed=True)
        self.save()
        page=self.do('asset',doc=origin,page=1)['asset']
        with self.assertRaises(Problem):self.do('image',id=page)
        self.item['story']['acts'][0]['handouts'].append(dict(id='extra',title='凭据',text='',scope='post',pages=[page]))
        self.save()
        self.assertTrue(self.do('image',id=page)[0].startswith(b'RIFF'))
        self.assertIn('凭据',str(self.do('preview',act=1,role='post',players=4)))
        self.assertNotIn('凭据',str(self.do('preview',act=1,role='radio',players=4)))
        args=dict(label='新封面',use='cover',mode='host',act=0,scope='table',prompt='STUDIO_SECRET_PROMPT')
        with self.assertRaises(Problem):self.do('task',**dict(args,mode='api'))
        k=self.do('task',**args)['id']
        self.assertEqual(self.do('request',id=k)['provider'],'host')
        self.do('receive',(ROOT/'site03/fog.webp').read_bytes(),id=k)
        self.assertTrue(self.do('image',id=k,candidate=True)[0].startswith(b'RIFF'))
        with self.assertRaises(Problem):self.do('approve',id=k,reviewed=False)
        self.assertEqual(self.do('open')['story']['art'][0]['id'],'cover')
        self.do('approve',id=k,reviewed=True,replace='cover')
        digest=self.do('verify',confirmed=True)['sha']
        data=self.do('export',confirmed=True,sha=digest)[0]
        self.assertNotIn(b'STUDIO_SECRET_PROMPT',data)
        m,s,assets=rx.unpack_bytes(data)
        self.assertNotIn('cover',assets)
        self.assertIn(k,assets)
        self.assertIn(page,assets)

    def test_cli_edits_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            with running(folder/'a') as h:
                api=h.studio.call
                project=api(dict(op='new',template='signal-room'))
                old=api(dict(op='open',**project))
                root=h.studio.root(project['key'])
                self.assertEqual(author.project(root),root)
                m=old['meta'];m['title']='CLI change'
                author.put(root/'manifest.json',m,replace=True)
                new=api(dict(op='open',**project))
                self.assertNotEqual(old['etag'],new['etag'])
            backup(folder/'a',folder/'b')
            with running(folder/'b') as h:
                state=h.studio.call(dict(op='open',**project))
                self.assertEqual(state['meta']['title'],'CLI change')
                self.assertEqual(state['etag'],new['etag'])
