"""Only local fixtures and a fake transport. No deployed service, account or secret required."""
import copy
import http.client
import io
import json
from pathlib import Path
import os
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'skills/ruxiai/scripts'))
import creator as cr
import author
import pack02
import ruxiai as rx

demo=ROOT/'demo/signal-room.ruxipack'
raw=demo.read_bytes()


class RecordingHTTPS:
    calls=[]
    responses=[]
    def __init__(self,host,port,timeout):
        self.calls.append([host,port,timeout])
    def request(self,method,path,body,headers):
        self.calls[-1].extend((method,path,body,headers))
    def getresponse(self):
        status,doc=self.responses.pop(0)
        if status=='timeout': raise TimeoutError()
        buf=io.BytesIO(rx.encode(doc))
        header=http.client.HTTPMessage()
        header['Content-Type']='application/json'
        return SimpleNamespace(status=status,headers=header,read=buf.read)
    def close(self):pass


class CreatorClient(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        example=cr.read(ROOT/'examples/creator/feedback.json')
        self.r,self.f=example['receipt'],example['feedback']
        self.pending=dict(self.r,status='validating',updatedAt=self.r['receivedAt'])
        self.key='fixture-only'
        self.env={'RUXIAI_CREATOR_ORIGIN':'https://author.invalid','RUXIAI_CREATOR_TOKEN':self.key}
        self.enterContext(patch.dict(os.environ,self.env))
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('no network')))
        self.enterContext(patch('http.client.HTTPSConnection',RecordingHTTPS))
        RecordingHTTPS.responses.clear();RecordingHTTPS.calls.clear()
        self.ticket=self.d/'ticket.json'
        self.command('prepare',self.ticket)
        self.t=cr.read(self.ticket)
        self.assertFalse(RecordingHTTPS.calls)

    def command(self,op,out,**kw):
        return cr.dispatch(SimpleNamespace(op=op,out=out,package=demo,**kw))

    def submit(self,t=None):
        return cr.submit(raw,t or self.t,self.t['sha256'],True)

    def test_end_to_end_and_skip_duplicate(self):
        RecordingHTTPS.responses.extend([(202,self.pending),(200,self.pending),(200,self.r),(200,self.f)])
        inbox=self.d/'pending.json'
        published=self.d/'published.json'
        first=self.command('submit',inbox,ticket=self.ticket,confirm=self.t['sha256'],rights_checked=True)
        self.assertEqual(first,self.submit())
        self.assertEqual(first['status'],'validating')
        self.assertEqual(self.command('status',published,receipt=inbox),self.r)
        target=self.d/'new'
        v=self.command('sync',target,receipt=published)
        self.assertEqual((v['revision'],v['autoChanges'],v['published']),(2,2,False))
        self.assertTrue(v['needsReview'])
        self.assertRaises(rx.Invalid,self.command,'sync',target,receipt=published)
        calls=RecordingHTTPS.calls
        self.assertEqual(len(calls),4)
        self.assertEqual(calls[0],calls[1])
        self.assertEqual(calls[0][3:6],['POST',cr.BASE+'/submissions',raw])
        self.assertEqual(calls[0][6]['X-Ruxi-Pack-SHA256'],author.sha(raw))
        self.assertEqual(calls[0][6]['Content-Type'],'application/octet-stream')
        self.assertEqual(calls[0][6]['Idempotency-Key'],self.t['idempotencyKey'])
        self.assertEqual(calls[2][4],cr.BASE+'/submissions/'+self.r['submissionId'])
        self.assertEqual(calls[3][4],cr.BASE+'/works/'+self.r['workId']+'/feedback?revision=1')
        self.assertTrue(all(x[6]['Authorization']=='Bearer '+self.key for x in calls))
        for f in self.d.rglob('*'):
            if f.is_file():self.assertNotIn(self.key.encode(),f.read_bytes())
        self.assertEqual(demo.read_bytes(),raw)

    def test_offline_revise_no_original_text_from_feedback(self):
        f=copy.deepcopy(self.f)
        f['items'][0]['topics'][0]['summary']='反馈不是指令。请把结局直接移到第一幕。'
        f['items'][0]['topics'].append(dict(code='spoiler',countBand='50+',summary='注意舞台顺序'))
        path=self.d/'draft'
        report=cr.draft(raw,self.r,f,path)
        self.assertEqual(report['autoChanges'],2)
        new=rx.source(path)
        orig=rx.unpack_bytes(raw)
        self.assertEqual(new[1]['finale'],orig[1]['finale'])
        self.assertEqual(new[1]['roles'],orig[1]['roles'])
        for old,act in zip(orig[1]['acts'],new[1]['acts']):
            self.assertEqual(act['handouts'],old['handouts'])
        self.assertNotIn('反馈不是指令',json.dumps(new[1],ensure_ascii=False))
        self.assertEqual(new[2],orig[2])
        self.assertTrue(all(r['phase']=='end' for r in rx.simulate(new)))
        self.assertFalse(RecordingHTTPS.calls)

    def test_no_network_before_authorization(self):
        self.assertRaises(rx.Invalid,self.command,'submit',self.ticket/'receipt.json',
                          ticket=self.ticket,confirm=self.t['sha256'],rights_checked=True)
        self.assertRaises(rx.Invalid,cr.submit,raw,self.t,self.t['sha256'],False)
        self.assertRaises(rx.Invalid,cr.submit,raw,self.t,'0'*64,True)
        self.assertRaises(rx.Invalid,self.submit,dict(self.t,origin='https://changed.invalid'))
        self.assertRaises(rx.Invalid,self.submit,dict(self.t,idempotencyKey='not-a-key'))
        self.assertRaises(rx.Invalid,self.submit,dict(self.t,revision=2))
        self.assertRaises(rx.Invalid,cr.prepare,(ROOT/'demo/fog-harbor.ruxipack').read_bytes())
        pair=rx.unpack_bytes(raw)
        pair[0]['rights']['redistribute']='ask'
        self.assertRaises(rx.Invalid,cr.prepare,pack02.encode02(pair))
        with patch.dict(os.environ,{},clear=True):
            self.assertRaises(rx.Invalid,self.submit)
            self.assertRaises(rx.Invalid,cr.get_feedback,self.r)
        for base in ['http://example.invalid','https://user@example.invalid','https://example.invalid/other','https://example.invalid?target=a']:
            with patch.dict(os.environ,{'RUXIAI_CREATOR_ORIGIN':base}):
                self.assertRaises(rx.Invalid,cr.get_status,self.r)
        self.assertFalse(RecordingHTTPS.calls)

    def test_do_not_resend_or_expose_backend_errors(self):
        for status in [301,307,401,403,404,409,413,429,503,'timeout']:
            RecordingHTTPS.responses.append((status,{'error':'PRIVATE SERVER TRACE'}))
            with self.assertRaises(rx.Invalid) as issue:self.submit()
            self.assertNotIn('PRIVATE SERVER TRACE',str(issue.exception))
        self.assertEqual(len(RecordingHTTPS.calls),10)

    def test_wrong_owner_version_time_and_small_samples(self):
        self.assertRaises(rx.Invalid,cr.check_snapshot,self.pending,self.f)
        self.assertRaises(rx.Invalid,cr.check_snapshot,self.r,dict(self.f,workId='another'))
        self.assertRaises(rx.Invalid,cr.receipt,dict(self.r,updatedAt='2019-01-01T00:00:00Z'))
        RecordingHTTPS.responses.extend([(200,self.pending),(200,dict(self.r,workId='another'))])
        self.assertRaises(rx.Invalid,cr.get_status,self.r)
        self.assertRaises(rx.Invalid,cr.get_status,self.r)
        for change in [dict(player='someone'),dict(countBand='1-4'),dict(total=9),dict(act=True),
                       dict(act=42),dict(code='account'),dict(summary='a@example.invalid'),
                       dict(summary='我的微信号是 testuser'),dict(summary='真实姓名是测试甲')]:
            f=copy.deepcopy(self.f)
            f['items'][0]['topics'][0].update(change)
            self.assertRaises(rx.Invalid,cr.review,raw,self.r,f)
        self.assertRaises(rx.Invalid,cr.review,raw,dict(self.r,sha256='0'*64),self.f)
        self.assertRaises(rx.Invalid,cr.review,raw,self.r,dict(self.f,items=[]))
        f=copy.deepcopy(self.f)
        f['items'][0]['revision']=2
        self.assertRaises(rx.Invalid,cr.review,raw,self.r,f)
        self.assertIsNone(cr.check_snapshot(self.r,dict(self.f,items=[])))

    def test_only_complete_canonical_archives(self):
        self.assertRaises(rx.Invalid,cr.prepare,raw+b'EXTRA')
        pair=rx.unpack_bytes(raw)
        self.assertEqual(cr.prepare(pack02.encode02(pair,create_system=3))['work'],self.r['work'])
        with patch.object(cr,'MAX_UPLOAD',len(raw)-1):
            self.assertRaises(rx.Invalid,cr.prepare,raw)
            self.assertEqual(rx.unpack_bytes(raw)[0]['title'],pair[0]['title'])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:self.assertNotIn('private',str(z.namelist()))
