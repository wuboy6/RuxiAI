"""Opt-in hosting: real room, SQLite, HTTP and deterministic provider doubles. No external calls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch

import test_site03
from test_site03 import ROOT, request, running, scratch, backup, act, room, Problem
import adviser
import hosting
import ruxiai as rx

SAMPLE = (ROOT / 'demo/signal-room.ruxidm').read_bytes()
PACK = (ROOT / 'demo/signal-room.ruxipack').read_bytes()


class Fake:
    name = 'test.invalid'
    def __init__(self):
        self.inputs = []

    def choose(self, brief, *, meter):
        self.inputs.append(brief)
        meter.update(input=211,output=9)
        return 'compare_clocks' if brief['audience'] == 'table' else 'followup'


def launch(s, n=3, mode='local'):
    book = next(x for x in s.catalog()['items'] if x['theme'] == 'signal')
    first = s.create(book['digest'], n, '房主', mode, book['companion'])
    players = [first['token']] + [s.join(first['code'], '客人'+str(i), secrets.token_hex(24))['token'] for i in range(1,n)]
    s.manage(players[0], 'start')
    if n > 1:
        for i, role in enumerate(['watch','dock','engineer']):
            act(s, players[i % n], 'claim', role)
    return players


def record(role, note, release=None, share=False):
    return dict(op='record', role=role, note=note, release=release, shareAI=share, node='interview', act=1)


def ask(role='watch', **kw):
    return dict(dict(op='ask', node='interview', act=1, role=role, consent=True, note='请核对我的说法'), **kw)


def table():
    return dict(op='table', node='compare', act=2, role='table', consent=True)


class HostingTest(unittest.TestCase):
    def test_import_pair_and_never_force(self):
        with scratch(False) as h:
            self.assertEqual(request(h,'/install-dm',SAMPLE)[0],409)
            self.assertEqual(request(h,'/install',PACK)[0],200)
            self.assertEqual(request(h,'/install-dm',SAMPLE)[0],200)
            self.assertTrue(request(h,'/install-dm',SAMPLE)[1]['existing'])
            item=request(h,'/library')[1]['items'][0]
            self.assertNotIn('targets',str(item))
            obj=dict(digest=item['digest'],players=1,name='甲')
            self.assertEqual(request(h,'/create',dict(obj,hosting='local',companion='0'*64))[0],409)
            self.assertEqual(request(h,'/create',dict(obj,hosting='ai',companion=item['companion']))[0],400)
            self.assertFalse(h.store.db.execute('SELECT * FROM rooms').fetchall())
            a=request(h,'/create',obj)[1]
            h.store.manage(a['token'],'start')
            self.assertEqual(request(h,'/companion',token=a['token'])[0],409)
            self.assertNotIn(b'room-dm.js',request(h,'/play/'+a['code'])[1])
            for _ in range(2):act(h.store,a['token'],'ready')
            self.assertEqual(h.store.state(a['token'])['phase'],'end')
            opt=request(h,'/create',dict(obj,hosting='local',companion=item['companion']))[1]
            self.assertIn(b'room-dm.js',request(h,'/play/'+opt['code'])[1])
            self.assertEqual(request(h,'/companion')[0],401)
            for url in ['/signal-room.ruxidm','/library/'+item['digest']+'.ruxidm','/addons/dm/skills/ruxiai-dm/scripts/flow.py']:
                self.assertEqual(request(h,url)[0],404)

    def test_malformed_untrusted_and_stale_plans_do_not_affect_base(self):
        with scratch(False) as h:
            s=h.store
            s.install(PACK)
            for mutation in ('mismatch','unknown','future'):
                obj=rx.decode(SAMPLE)
                if mutation=='mismatch':obj['base']['revision']+=1
                if mutation=='unknown':obj['nodes'][0]['jump']=3
                if mutation=='future':obj['nodes'][0]['recall']=['interview']
                self.assertEqual(request(h,'/install-dm',rx.encode(obj))[0],400)
            self.assertEqual(request(h,'/install-dm',b'{}')[0],400)
            self.assertEqual(request(h,'/install-dm',SAMPLE)[0],200)
            a=launch(s,1)[0]
            path=next(s.library.glob('*.ruxidm'))
            path.write_bytes(b'bad data')
            with self.assertRaises(Problem):launch(s,1)
            s.refresh()
            self.assertNotIn('companion',s.catalog()['items'][0])
            self.assertTrue(s.director.view(a)['table'])
            self.assertEqual(s.director.skipped,1)

    def test_projection_recovery_and_cascade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'live'
            clone=Path(tmp)/'backup'
            with running(root) as h:
                s=h.store
                s.install(PACK);s.director.install(SAMPLE)
                a,b,c=launch(s)
                opening=s.state(a)
                self.assertNotIn('revisit',str(s.director.view(a)))
                self.assertEqual(request(h,'/companion',record('watch','helper'),b)[0],403)
                self.assertEqual(request(h,'/companion',record('watch','n','wrong'),a)[0],400)
                self.assertEqual(request(h,'/companion',ask(),a)[0],403)
                sentence=s.director.view(a)['mine'][0]['release']
                v=s.director.post(a,record('watch','NOTE_A',sentence))
                self.assertFalse(v['public'])
                self.assertEqual(s.state(a),opening)
                self.assertNotIn('NOTE_A',str(s.director.view(b)))
                self.assertEqual(request(h,'/companion',record('watch','twice'),a)[0],400)
                s.director.post(b,record('dock','NOTE_B'))
                self.assertFalse(s.director.view(b)['public'])
                for t in (a,b,c):act(s,t,'ready')
                for t in (a,b,c):
                    v=s.director.view(t)
                    self.assertEqual([x['text'] for x in v['public']],[sentence])
                    self.assertNotIn('两只钟',v['table'][0]['line'])
                    if t!=a:self.assertNotIn('NOTE_A',str(v))
                self.assertEqual(request(h,'/companion',record('engineer','late'),c)[0],409)
            backup(root,clone)
            self.assertTrue(list((clone/'library').glob('*.ruxidm')))
            with running(clone) as h:
                s=h.store
                self.assertEqual(s.director.view(a)['mine'][-1]['prior'],[{'act':1,'note':'NOTE_A'}])
                self.assertNotIn('NOTE_B',str(s.director.view(a)))
                for t in (a,b,c):act(s,t,'ready')
                self.assertEqual(s.state(c)['phase'],'end')
                s.manage(a,'close')
                self.assertFalse(s.director.enabled(a[:10]))
                self.assertEqual(request(h,'/companion',token=b)[0],410)

    def test_compatible_cast_consent_and_request_budget(self):
        with scratch() as h:
            s=h.store
            s.adviser=fake=Fake()
            a,b=launch(s,2,'ai')
            self.assertEqual([x['role'] for x in s.director.view(a)['mine']],['engineer','watch'])
            self.assertEqual(request(h,'/companion',ask(consent=False),a)[0],403)
            self.assertFalse(fake.inputs)
            s.director.post(a,ask())
            self.assertEqual(request(h,'/companion',ask(),a)[0],409)
            self.assertEqual(len(fake.inputs),1)
            self.assertEqual(s.director.view(a)['meter']['input'],211)
            self.assertIsNone(s.director.view(b)['meter'])
            self.assertEqual(fake.inputs[0]['prior'],{})
            self.assertNotIn('finale',str(fake.inputs))
            for token in (a,b):
                for x in s.director.view(token)['mine']:
                    s.director.post(token,record(x['role'],'SECRET-'+x['role'],x['release'],True))
            act(s,a,'ready');act(s,b,'ready')
            v=s.director.view(a)
            self.assertEqual(v['mine'][-1]['prior'],[{'act':1,'note':'SECRET-watch'}])
            self.assertEqual(request(h,'/companion',table(),b)[0],403)
            self.assertTrue(s.director.post(a,table())['table'][0]['selected'])
            self.assertNotIn('SECRET',str(fake.inputs[-1]))
            self.assertEqual(len(fake.inputs[-1]['claims']),3)
            self.assertEqual(request(h,'/companion',table(),a)[0],409)

    def test_table_does_not_send_without_separate_approval(self):
        with scratch() as h:
            s=h.store
            s.adviser=fake=Fake()
            a=launch(s,1,'ai')[0]
            for x in s.director.view(a)['mine']:
                s.director.post(a,record(x['role'],'private',x['release'],x['role']!='watch'))
            act(s,a,'ready')
            self.assertFalse(s.director.view(a)['table'][0]['canAsk'])
            self.assertEqual(request(h,'/companion',table(),a)[0],400)
            self.assertFalse(fake.inputs)

    def test_inflight_never_blocks_and_late_reply_is_dropped(self):
        with scratch() as h, ThreadPoolExecutor(2) as pool:
            s=h.store
            s.adviser=fake=Fake()
            a=launch(s,1,'ai')[0]
            started,done=threading.Event(),threading.Event()
            def slow(brief,*,meter):
                started.set();done.wait(5);return 'followup'
            fake.choose=slow
            f=pool.submit(request,h,'/companion',ask(),a)
            self.assertTrue(started.wait(2))
            try:
                self.assertEqual(request(h,'/companion',ask(),a)[0],409)
                self.assertEqual(pool.submit(act,s,a,'ready').result(2)['round'],2)
            finally:done.set()
            self.assertEqual(f.result()[0],409)
            self.assertFalse(s.director.view(a)['mine'][0]['prior'])

    def test_no_free_text_or_repeat_after_failure(self):
        with scratch() as h:
            s=h.store
            s.adviser=fake=Fake()
            a=launch(s,1,'ai')[0]
            fake.choose=lambda _,**kw: 'RAW_SECRET'
            view=s.director.post(a,ask())
            self.assertNotIn('RAW_SECRET',str(view))
            with patch.object(hosting,'CALL_LIMIT',1):
                self.assertEqual(request(h,'/companion',ask('dock'),a)[0],409)
            fake.choose=lambda _,**kw: 1/0
            view=s.director.post(a,ask('dock'))
            self.assertEqual(view['budget'],hosting.CALL_LIMIT-2)
            self.assertEqual(request(h,'/companion',ask('dock'),a)[0],409)
            act(s,a,'ready');act(s,a,'ready')
            self.assertEqual(s.state(a)['phase'],'end')

    def test_provider_accepts_only_id_or_exact_unique_sentence(self):
        options=dict(choices={'followup':'请核对来源。','finish':'结束询问'})
        fake=adviser.Adviser.__new__(adviser.Adviser)
        fake.url='http://127.0.0.1:1';fake.model='fake'
        for reply,choice in [('followup','followup'),('请核对来源。','followup'),('请核对来源。附带内容',None),('其他',None)]:
            with patch.object(adviser.image_providers,'request',return_value={'choices':[{'message':{'content':reply}}],
                    'usage':{'prompt_tokens':44,'completion_tokens':5,'total_tokens':49}}):
                meter={}
                self.assertEqual(fake.choose(options,meter=meter),choice)
                self.assertEqual(meter,{'input':44,'output':5})
