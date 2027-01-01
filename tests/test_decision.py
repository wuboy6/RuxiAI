"""Sealed actions, delayed consequences and author-only previews on synthetic data."""
from copy import deepcopy
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from test_site03 import ROOT, request, act, running, backup
import author
import novel
import novel_guide
import pack02
import ruxiai as rx
from studio import Studio


def source():
    m,s,_=rx.unpack(ROOT/'demo/signal-room.ruxipack')
    m['requires'].append('scene-decision/1')
    s['acts'].append(dict(title='靠岸',text='核对来路',questions=[],hints=[],minutes=5,handouts=[]))
    s['acts'][0]['decision']=dict(question='要走哪条路？',options=[
        dict(id='road',label='走大路',text='ROAD_OUTCOME',echo={'act':3,'text':'ROAD_SECRET'}),
        dict(id='boat',label='坐船',text='BOAT_OUTCOME',echo={'act':3,'text':'BOAT_SECRET'}),
        dict(id='wait',label='等一会儿',text='WAIT_OUTCOME')],split='SPLIT_OUTCOME')
    return m,s,_


def seats(n):
    t=pack02.Table(source(),n)
    if n>1:
        for j,x in enumerate(t.roles):
            t.apply(j%n,dict(action='claim',choice=x['id'],version=t.version))
    return t


def vote(t,i,value):
    return t.apply(i,dict(action='decide',choice=value,version=t.version))


class Decisions(unittest.TestCase):
    def test_explicit_relation_identifiers_must_match_declared_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            job=folder/'chapters'
            task=novel.prepare(job,ROOT/'examples/novel/sample.txt')
            sample=rx.decode((ROOT/'examples/novel/plan.json').read_bytes())
            self.assertEqual(sample['source'],task['source'])
            for i,row in enumerate(sample['relations'],1):
                row['id']='relation'+str(i)
            self.assertEqual(novel.build(job,folder/'ok',sample)['stats']['changes'],1)
            sample['relations'][0]['id']='relation2'
            with self.assertRaises(rx.Invalid):novel.build(job,folder/'bad',sample)
            self.assertFalse((folder/'bad').exists())

    def test_only_selected_path_reaches_each_seat_after_settlement(self):
        for choices in [('road',),('road','boat'),('boat','wait','boat'),('wait','road','boat')]:
            t=seats(len(choices))
            for i,pick in enumerate(choices):
                first=t.view(i)
                self.assertEqual(first['decision']['mine'],None)
                self.assertTrue(all(set(item)=={'label','id'} for item in first['options']))
                self.assertNotIn('OUTCOME',str(first))
                self.assertNotIn('SECRET',str(first))
                self.assertRaises(rx.Invalid,t.apply,i,dict(action='ready',version=t.version))
                self.assertRaises(rx.Invalid,vote,t,i,'missing')
                vote(t,i,pick)
                if i+1<t.n:
                    self.assertEqual(t.view(i)['decision']['mine'],pick)
                    self.assertRaises(rx.Invalid,vote,t,i,pick)
                    self.assertNotIn('OUTCOME',str(t.view(i)))
            result={1:'ROAD',2:'SPLIT'}.get(t.n,'BOAT' if choices.count('boat')>1 else 'SPLIT')
            for i in range(t.n):
                self.assertEqual(t.view(i)['trail'][0]['text'],result+'_OUTCOME')
                self.assertFalse(t.view(i)['echo'])
                self.assertNotIn('SECRET',str(t.view(i)))
                t.apply(i,dict(action='ready',version=t.version))
            for i in range(t.n):
                self.assertEqual([a['text'] for a in t.view(i)['echo']],[] if result=='SPLIT' else [result+'_SECRET'])
                for other in {'ROAD','BOAT','WAIT','SPLIT'}-{result}:
                    self.assertNotIn(other+'_OUTCOME',str(t.view(i)))
                    self.assertNotIn(other+'_SECRET',str(t.view(i)))
                t.apply(i,dict(action='ready',version=t.version))
            self.assertEqual(t.phase,'end')
            self.assertEqual(t.view(0)['trail'][0]['text'],result+'_OUTCOME')

    def test_declarations_and_combinations(self):
        pair=source()
        loaded=rx.unpack_bytes(pack02.encode02(pair))
        reports=rx.simulate(loaded)
        self.assertEqual([x['decisionOutcomes'] for x in reports],[3,4,4])
        for change in [
            lambda m,s,d:m['requires'].remove('scene-decision/1'),
            lambda m,s,d:s['acts'][-1].update(decision=d),
            lambda m,s,d:d['options'][0].update(id='split'),
            lambda m,s,d:d['options'][0].update(id='wait'),
            lambda m,s,d:d['options'][0]['echo'].update(act=2),
            lambda m,s,d:d['options'][0]['echo'].update(act=True),
            lambda m,s,d:d['options'][0]['echo'].update(act=4),
            lambda m,s,d:d['options'][1].update(label='等一会儿'),
            lambda m,s,d:d.update(options=[]),
            lambda m,s,d:d.update(split=''),
            lambda m,s,d:d.update(unknown=True),
            lambda m,s,d:d['options'][0].update(echo=d['options'][1]['echo'],text='BOAT_OUTCOME')
        ]:
            m,s,_=deepcopy(pair)
            change(m,s,s['acts'][0]['decision'])
            with self.assertRaises(rx.Invalid):pack02.validate02(m,s)
        m,s,_=deepcopy(pair)
        m['requires'].append('stage-cues/1')
        m['players']=[2,3]
        s['acts'][0]['cue']=dict(turns=[],show=[],accuse=dict(question='指认',named=False))
        self.assertRaisesRegex(rx.Invalid,'指认',pack02.validate02,m,s)

    def test_http_restore_does_not_duplicate_or_reveal_ballots(self):
        with tempfile.TemporaryDirectory() as temp:
            data=Path(temp)/'data';saved=Path(temp)/'copy'
            with running(data) as h:
                s=h.store
                book=s.install(pack02.encode02(source()))
                start=s.create(book['digest'],2,'猫')
                a=start['token'];b=s.join(start['code'],'鹿',secrets.token_hex(24))['token']
                s.manage(a,'start')
                for token,role in [(a,'watch'),(b,'dock'),(a,'engineer')]:act(s,token,'claim',role)
                body={'action':'decide','choice':'boat','version':s.state(a)['version']}
                self.assertEqual(request(h,'/action',body,a)[0],200)
                self.assertEqual(request(h,'/action',body,a)[0],409)
                self.assertIsNone(s.state(b)['decision']['mine'])
                self.assertFalse(s.state(b)['trail'])
            backup(data,saved)
            with running(saved) as h:
                s=h.store
                self.assertEqual(s.state(a)['decision']['mine'],'boat')
                self.assertIsNone(s.state(b)['decision']['mine'])
                act(s,b,'decide','boat')
                self.assertEqual(s.state(a)['trail'][0]['text'],'BOAT_OUTCOME')
                self.assertNotIn('BOAT_SECRET',str(s.state(a)))
                act(s,b,'ready');act(s,a,'ready')
                s.tables.clear()
                self.assertEqual(s.state(b)['echo'],[dict(source=1,act=3,text='BOAT_SECRET')])
                self.assertNotIn('ROAD_SECRET',str(s.state(b)))

    def test_other_mechanics_gate_decision(self):
        t=seats(1)
        t.story['acts'][0]['search']=[dict(label='渡口',paper=dict(scope='table',id='q',title='见闻',text='纸',pages=[]))]
        self.assertRaisesRegex(rx.Invalid,'搜证',vote,t,0,'boat')
        self.assertFalse(t.answers)
        t.apply(0,dict(action='search',choice='0',version=t.version))
        vote(t,0,'boat')
        self.assertEqual(t.index,1)

    def test_unreviewed_studio_save_preserves_outcomes_and_rehearsal_is_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            with running(Path(tmp)) as h:
                api=h.studio.call
                key=api(dict(op='import',authorized=True),pack02.encode02(source()))['key']
                doc=api(dict(op='open',key=key))
                self.assertNotIn('_SECRET',str(doc))
                self.assertNotIn('_OUTCOME',str(doc))
                doc['story']['acts'][1]['title']='新的次幕'
                result=api(dict(op='save',key=key,**{k:doc[k] for k in ['meta','story','etag','details']}))
                self.assertEqual(result['issues'],[])
                doc=api(dict(op='open',key=key,review=True))
                self.assertIn('ROAD_SECRET',str(doc))
                for k in ('boat','road'):
                    data=dict(op='preview',key=key,etag=doc['etag'],role='watch',players=1,act=3,decisions={'1':k})
                    self.assertNotIn('_OUTCOME',str(api(data)))
                    preview=api(dict(data,review=True))
                    self.assertEqual(preview['echo'][0]['text'],k.upper()+'_SECRET')
                    self.assertEqual(preview['trail'][0]['text'],k.upper()+'_OUTCOME')
                self.assertNotIn('trial',str(api(dict(op='open',key=key))))

    def test_guide_finds_candidates_but_never_crosses_selected_range(self):
        lines=['第一章 雨夜','沈枝看见顾北。','顾北答应替沈枝找船。','沈枝记得那是几年前的事。',
               '顾北忽然又回到了码头。','第二章 后来','李雨认出沈枝。','李雨对顾北说不该说明的事。']
        g=novel_guide.guide([dict(number=1,start=1,end=5,title=lines[0])],lines,{'kind':'opening'})
        self.assertTrue({'沈枝','顾北'}<={i['name'] for i in g['people']})
        self.assertNotIn('李雨',str(g))
        self.assertTrue(any(b['kind']=='循环' for b in g['beats']))
        self.assertTrue(any(b['kind']=='回忆' for b in g['beats']))
        self.assertTrue(any(x['basis']=='答应' for x in g['relations']))
        self.assertFalse(any(r['p']==2 for x in g['relations'] for r in x['refs']))
        for person in g['people']:
            for ref in person['refs']:self.assertIn(ref['quote'],lines[ref['p']-1])
