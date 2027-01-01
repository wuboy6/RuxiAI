"""Rule invariants, two-phase exchange, private ballots and exact event replay."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import tempfile
import threading
import unittest

from test_site03 import ROOT, request, room, scratch, running, act, Problem
import ruxiai as rx
import pack02
import mechanics
from adviser import VERDICTS


def start(store,n=2):
    seats=room(store,n,'radio')
    store.manage(seats[0],'start')
    for j,role in enumerate(['ann','tech','press','archive']):
        act(store,seats[j%n],'claim',role)
    return seats


def move(store,who,name,**fields):
    return store.act(who,dict(version=store.state(who)['version'],action=name,**fields))


class Tabletop(unittest.TestCase):
    def test_demo_real_rules_and_reachability(self):
        pair=rx.unpack(ROOT/'demo/radio.ruxipack')
        self.assertEqual(pair,rx.source(ROOT/'examples/radio'))
        self.assertEqual(sum(row['routes'] for row in rx.simulate(pair)),46)
        for change in ({'minimum':3},{'points':0},{'deck':[]},{'die':None},
                       {'triggers':[{'title':'X','text':'Y','event':'unknown','at':1}]}):
            m,s,_=deepcopy(pair);s['acts'][0]['table'].update(change)
            with self.assertRaises(rx.Invalid):pack02.validate02(m,s)
        rule=pair[1]['acts'][0]['table']
        for sides in (4,6,8,10,12,20):
            rule['die']['sides']=sides
            pack02.validate02(*pair[:2])

    def test_concurrent_draw_one_event_and_no_forgery(self):
        with scratch() as h:
            a,b=start(h.store)
            version=h.store.state(a)['version']
            data={'version':version,'action':'draw','choice':0}
            self.assertEqual(request(h,'/action',dict(data,_random=0),a)[0],409)
            with ThreadPoolExecutor(2) as pool:
                results=list(pool.map(lambda x:request(h,'/action',data,x)[0],(a,b)))
            self.assertEqual(sorted(results),[200,409])
            x,y=(h.store.state(t)['board'] for t in (a,b))
            self.assertEqual(len(x['hand'])+len(y['hand']),1)
            self.assertEqual(x['points']+y['points'],5)
            self.assertEqual(x['remaining'],7)
            self.assertEqual(h.store.state(a)['version'],version+1)
            self.assertEqual(request(h,'/action',data,a)[0],409)

    def test_reservations_skills_and_triggers(self):
        with scratch() as h,patch('mechanics.secrets.randbelow',return_value=0):
            s=h.store
            a,b,c,d=start(s,4)
            with self.assertRaises(Problem):act(s,a,'ready')
            with self.assertRaises(Problem):act(s,a,'skill','press')
            with self.assertRaises(Problem):act(s,b,'skill','tech')
            for _ in range(3):act(s,a,'draw',0)
            with self.assertRaises(Problem):act(s,a,'draw',0)
            for _ in range(3):act(s,b,'draw',0)
            self.assertEqual(len(s.state(a)['board']['events']),1)
            self.assertEqual(act(s,c,'skill','press')['board']['points'],4)
            with self.assertRaises(Problem):act(s,c,'skill','press')
            self.assertFalse(act(s,c,'draw',0)['board']['canDraw'])
            with self.assertRaises(Problem):act(s,c,'draw',0)
            act(s,d,'draw',0)
            for t in (a,b,c,d):act(s,t,'roll')
            with self.assertRaises(Problem):act(s,a,'roll')
            self.assertEqual(len(s.state(d)['board']['events']),2)
            for t in (a,b,c,d):act(s,t,'ready')
            self.assertEqual(len(s.state(a)['archive'][0]['hand']),3)
            self.assertEqual(len(s.state(d)['archive'][0]['hand']),1)
            with self.assertRaises(Problem):act(s,d,'roll')

    def test_exchange_is_blind_and_bilateral(self):
        with scratch() as h,patch('mechanics.secrets.randbelow',return_value=0):
            s=h.store
            a,b,c=start(s,3)
            old=act(s,a,'draw',0)['board']['hand'][0]
            self.assertNotIn(old['title'],str(s.state(b)))
            self.assertNotIn('值班簿翻开了',str(s.state(c)))
            new=act(s,b,'draw',0)['board']['hand'][0]
            with self.assertRaises(Problem):act(s,c,'reveal',old['id'])
            with self.assertRaises(Problem):move(s,a,'offer',choice=old['id'],target=1)
            move(s,a,'offer',choice=old['id'],target=2)
            self.assertIsNone(s.state(c)['board']['offer'])
            self.assertNotIn(old['title'],str(s.state(b)))
            with self.assertRaises(Problem):act(s,a,'accept',old['id'])
            with self.assertRaises(Problem):act(s,b,'ready')
            act(s,a,'decline')
            with self.assertRaises(Problem):act(s,b,'accept',new['id'])
            move(s,a,'offer',choice=old['id'],target=2)
            act(s,b,'accept',new['id'])
            self.assertEqual(s.state(a)['board']['hand'],[new])
            self.assertEqual(s.state(b)['board']['hand'],[old])
            self.assertNotIn(old['title'],str(s.state(a)))
            act(s,b,'reveal',old['id'])
            self.assertIn(old['title'],str(s.state(c)))
            with self.assertRaises(Problem):act(s,b,'reveal',old['id'])

    def test_cold_start_preserves_randomness_and_sealed_vote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with running(root,demo=True) as h:
                s=h.store
                a,b,c=start(s,3)
                for t in (a,b,c):
                    act(s,t,'draw',0)
                    act(s,t,'roll')
                act(s,b,'skill','tech')
                before=[s.state(t) for t in (a,b,c)]
            with running(root) as h,patch('mechanics.secrets.randbelow',side_effect=AssertionError('unexpected roll')):
                s=h.store
                self.assertEqual([s.state(t) for t in (a,b,c)],before)
                for _ in (1,2):
                    for t in (a,b,c):act(s,t,'ready')
                act(s,a,'vote','disc')
                self.assertTrue(s.state(a)['committed'])
                self.assertIsNone(s.state(c)['ending'])
                self.assertNotIn('answers',s.state(b))
                self.assertEqual(s.state(b)['count'],1)
            with running(root) as h,patch('mechanics.secrets.randbelow',side_effect=AssertionError('unexpected roll')):
                s=h.store
                self.assertTrue(s.state(a)['committed'])
                act(s,b,'vote','live')
                result=act(s,c,'vote','disc')
                self.assertEqual(result['ending']['title'],'唱针落下时')
                self.assertNotIn('空房间',str(result))

    def test_studio_trial_and_template(self):
        with scratch() as h:
            api=h.studio.call
            info=api({'op':'new','template':'radio'})
            doc=api(dict(op='open',**info))
            self.assertNotIn('endings',doc['story'])
            trial=dict(op='preview',key=info['key'],etag=doc['etag'],act=1,players=4,role='tech')
            self.assertFalse(api(trial)['board']['hand'])
            moves=[dict(action='draw',choice=0,sample=1),dict(action='roll',sample=3),dict(action='skill',choice='tech',sample=0)]
            out=api(dict(trial,moves=moves))
            self.assertEqual(out['board']['rolls'][0],1)
            self.assertEqual(out['board']['points'],1)
            self.assertFalse(api(trial)['board']['hand'])
            self.assertFalse(api(dict(trial,act=2))['board'])
            self.assertEqual(api(dict(op='open',**info))['etag'],doc['etag'])

    def test_optional_dm_consent_and_minimal_request(self):
        messages=[]
        class Receiver(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                submitted=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                messages.append(json.loads(submitted['messages'][1]['content']))
                reply='specific' if len(messages)==1 else 'unexpected private response'
                self.send_response(200);self.end_headers()
                self.wfile.write(rx.encode({'choices':[{'message':{'content':reply}}]}))
        with HTTPServer(('127.0.0.1',0),Receiver) as local,tempfile.TemporaryDirectory() as tmp:
            thread=threading.Thread(target=local.serve_forever,daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ,{'RUXIAI_DM_BASE':'http://127.0.0.1:'+str(local.server_port)+'/v1','RUXIAI_DM_MODEL':'demo'}):
                    with running(Path(tmp),demo=True,dm=True) as h:
                        a,b=start(h.store)
                        before=act(h.store,a,'draw',0)
                        data=dict(statement='公开的观察支持了判断。',version=before['version'],consent=False)
                        self.assertEqual(request(h,'/advice',data,a)[0],403)
                        self.assertFalse(messages)
                        data['consent']=True
                        self.assertEqual(request(h,'/advice',data,a)[1]['advice'],VERDICTS['specific'])
                        self.assertEqual(set(messages[0]),{'question','scene','statement'})
                        self.assertNotIn(before['board']['hand'][0]['text'],str(messages))
                        self.assertEqual(request(h,'/advice',data,a)[0],429)
                        self.assertEqual(request(h,'/advice',data,b)[0],502)
                        self.assertEqual(h.store.state(a),before)
                        self.assertEqual(len(messages),2)
            finally:local.shutdown()
