"""Local Studio portrait import, approval, reuse and public seat projection."""
from pathlib import Path
import json
import tempfile
import unittest
from urllib.parse import quote
from unittest.mock import patch

from test_site03 import ROOT, request, scratch
import author
import cast
import ruxiai as rx
from studio import Studio
from store import Problem


class StudioPortraits(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.studio=Studio(Path(tmp.name),None)
        self.api=self.studio.call
        self.picture=(ROOT/'examples/signal-room/media/clock.webp').read_bytes()
        self.other=(ROOT/'examples/signal-room/media/compare.webp').read_bytes()
        self.new()

    def new(self,template='signal-room'):
        self.key=self.api(dict(op='new',template=template))['key']
        self.open()

    def open(self,review=True):
        self.doc=self.api(dict(op='open',key=self.key,review=review))
        self.etag=self.doc['etag']

    def call(self,op,raw=None,**kwargs):
        params=dict(key=self.key,op=op,review=self.doc['review'],etag=self.etag)
        params.update(kwargs)
        result=self.api(params,raw)
        if isinstance(result,dict) and 'etag' in result:self.etag=result['etag']
        return result

    def save(self):
        return self.call('save',meta=self.doc['meta'],story=self.doc['story'],details=self.doc['details'])

    def prepare(self,role='watch'):
        if not self.call('list')['images']:self.skipTest('Image import requires Pillow')
        return self.call('castPrepare',role=role)['character']

    def bind(self,role='watch',raw=None):
        self.prepare(role)
        c=self.call('castReceive',raw or self.picture,role=role,authorized=True)['character']
        return self.call('castApprove',role=role,reviewed=True,authorized=True,sha256=c['sha256'])

    def export(self):
        digest=self.call('verify',confirmed=True)['sha']
        return self.call('export',confirmed=True,sha=digest)[0]

    def test_plain_text_legacy_art_and_save_guard(self):
        original=self.export()
        self.assertNotIn('role-portraits/1',self.doc['meta']['requires'])
        self.assertNotIn('portrait',str(self.call('preview',role='watch',act=1,players=3)))
        self.assertEqual(original,self.export())
        name='legacy'
        author.put(self.studio.root(self.key)/'media/legacy.webp',self.picture)
        self.open()
        art=self.doc['story']['art']
        art.append(dict(use='portrait',act=2,scope='dock',label='旧人物插图',id=name))
        self.save()
        self.assertNotIn(name,str(self.call('preview',role='dock',act=1,players=3)))
        self.assertNotIn(name,str(self.call('preview',role='watch',act=2,players=3)))
        self.assertIn(name,str(self.call('preview',role='dock',act=2,players=3)))
        self.assertIn(name,rx.unpack_bytes(self.export())[2])
        art[-1].update(subject='watch',act=0,scope='table')
        with self.assertRaises(Problem):self.save()

    def test_private_candidates_consent_and_hash(self):
        with self.assertRaises(Problem):self.call('castPrepare',role='watch',review=False)
        prepared=self.prepare()
        self.assertEqual(prepared['status'],'planned')
        stale=self.etag
        self.call('castDescribe',role='watch',appearance='深蓝外套，私有定妆补充')
        with self.assertRaises(Problem):self.call('castStatus',role='watch',etag=stale)
        with self.assertRaises(Problem):self.call('castReceive',self.picture,role='watch',authorized=False)
        with self.assertRaises(Problem):self.call('castReceive',b'bad image',role='watch',authorized=True)
        pending=self.call('castReceive',self.picture,role='watch',authorized=True)['character']
        digest=pending['sha256']
        raw=self.call('castImage',role='watch',sha256=digest)[0]
        self.assertEqual(author.sha(raw),digest)
        with self.assertRaises(Problem):self.call('castImage',role='watch',review=False,sha256=digest)
        with self.assertRaises(Problem):self.call('castStatus',role='watch',review=False)
        with self.assertRaises(Problem):self.call('castPrepare',role='unknown')
        self.assertNotIn(pending['asset'],rx.unpack_bytes(self.export())[2])
        for authorized,reviewed,sha in ((False,True,digest),(True,False,digest),(True,True,'a'*64)):
            with self.assertRaises(Problem):
                self.call('castApprove',role='watch',authorized=authorized,reviewed=reviewed,sha256=sha)
        self.open(False)
        self.assertNotIn('私有定妆补充',str(self.doc))
        self.doc['story']['roles'][0]['name']='另一位守灯员'
        with self.assertRaises(Problem):self.save()
        self.open()
        self.call('castApprove',role='watch',authorized=True,reviewed=True,sha256=digest)
        data=self.export()
        self.assertNotIn('私有定妆补充'.encode(),data)
        self.assertEqual(rx.unpack_bytes(data)[2][pending['asset']],raw)
        self.assertEqual(self.call('image',id=pending['asset'])[0],raw)

    def test_roster_solo_and_doubled_role(self):
        first=self.bind()['character']
        second=self.bind('engineer',self.other)['character']
        self.open(False)
        self.assertIn('role-portraits/1',self.doc['meta']['requires'])
        self.assertEqual(self.doc['story']['art'][0]['id'],'cover')
        for players,owned in ((1,['watch','dock','engineer']),(2,['watch','engineer']),(3,['watch'])):
            v=self.call('preview',act=1,players=players,role='watch')
            self.assertEqual([r['id'] for r in v['roster'] if r['seat']==v['seatNumber']],owned)
            self.assertEqual([r.get('portrait') for r in v['roster']],[first['asset'],None,second['asset']])
        before=self.export()
        self.save()
        self.assertEqual(self.export(),before)
        for op in ('remove','reassign','rename','hide'):
            self.open()
            rows=self.doc['story']['art']
            if op=='remove':rows.pop()
            elif op=='reassign':rows[-1]['subject']='dock'
            elif op=='hide':rows[-1]['scope']='engineer'
            else:self.doc['story']['roles'][-1]['name']='另一个人'
            with self.assertRaises(Problem):self.save()
        self.assertEqual(self.export(),before)
        with self.assertRaises(Problem):self.call('castReceive',self.other,role='watch',authorized=True)
        with self.assertRaises(Problem):self.call('castReceive',self.picture,role='dock',authorized=True)
        task=self.call('task',label='新人物',scope='table',use='portrait',mode='manual',act=1,prompt='测试旧式图片')
        with self.assertRaises(Problem):self.call('approve',id=task['id'],reviewed=True,replace=first['asset'])
        self.assertEqual(self.export(),before)

    def test_reuse_and_edited_pack_keep_identical_pixels(self):
        old=self.bind()['character']
        source=self.key
        self.new()
        self.prepare()
        args=dict(role='watch',prior=source)
        digest=self.call('castSource',**args)['sha256']
        self.assertEqual(old['sha256'],digest)
        image=self.call('castImage',**args,sha256=digest)[0]
        with self.assertRaises(Problem):
            self.call('castReuse',**args,sha256=digest,authorized=True,reviewed=True)
        with self.assertRaises(Problem):
            self.call('castReuse',**args,sha256='0'*64,authorized=True,reviewed=True,samePerson=True)
        with self.assertRaises(Problem):self.call('castSource',prior=source,role='dock')
        with patch('art.normalize',side_effect=AssertionError('Reused portraits must not be re-encoded')):
            c=self.call('castReuse',**args,sha256=digest,authorized=True,reviewed=True,samePerson=True)['character']
        self.assertEqual(c['status'],'locked')
        raw=self.export()
        self.assertEqual(rx.unpack_bytes(raw)[2][c['asset']],image)
        self.key=self.api(dict(op='import',authorized=True),raw)['key']
        self.open()
        imported=self.prepare()
        self.assertEqual(imported['status'],'review')
        with self.assertRaises(Problem):self.call('castReceive',self.other,role='watch',authorized=True)
        self.call('castApprove',role='watch',sha256=digest,authorized=True,reviewed=True)
        self.assertEqual(rx.unpack_bytes(self.export())[2][c['asset']],image)

    def test_draft_can_lock_before_story_is_ready(self):
        self.new('blank')
        result=self.bind('r1')
        self.assertTrue(result['deferred'])
        self.assertEqual(result['character']['status'],'locked')
        self.open()
        self.assertFalse(self.doc['story'].get('art'))
        self.doc['meta']['summary']='开场'
        self.doc['meta']['rights']['credit']='示例'
        for r in self.doc['story']['roles']:r['brief']='先念自己的任务。'
        self.doc['story']['acts'][0]['text']='开始'
        self.doc['story']['finale']['text']='完成'
        self.save()
        locked=self.call('castApprove',role='r1',sha256=result['character']['sha256'],authorized=True,reviewed=True)
        self.assertEqual(locked['character']['bound']['subject'],'r1')

    def test_browser_upload_needs_review_and_loopback(self):
        if not self.call('list')['images']:self.skipTest('Image import requires Pillow')
        with scratch(False) as site:
            api=site.studio.call
            key=api(dict(op='new',template='signal-room'))['key']
            doc=api(dict(op='open',key=key))
            version=api(dict(op='castPrepare',review=True,key=key,role='watch',etag=doc['etag']))['etag']
            def upload(review):
                payload=dict(op='castReceive',authorized=True,review=review,role='watch',etag=version,key=key)
                return request(site,'/studio/api',self.picture,headers={
                    'X-Ruxi-Studio':'1','X-Ruxi-Upload':quote(json.dumps(payload))})
            self.assertEqual(upload(False)[0],403)
            with patch('host.private',return_value=True),patch.object(site,'local',False):
                self.assertEqual(upload(True)[0],403)
            status,result=upload(True)
            self.assertEqual(status,200)
            self.assertEqual(result['character']['status'],'review')
            self.assertEqual(cast.status(site.studio.root(key))['existing'],0)
