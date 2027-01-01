"""Independent minimal books exercising acting rules. Contains no private script excerpts."""
import copy
import tempfile
import unittest
from pathlib import Path
from test_site03 import ROOT,act,room,running,Problem
import ruxiai as rx
import pack02
import author
import director
import scanbook


def story():
    m,s,art=rx.source(ROOT/'examples/signal-room')
    m['players']=[3]
    m['requires'].remove('multi-role/1')
    m['requires'].append('stage-cues/1')
    s['acts'][0]['cue']={'turns':[dict(label=k['name'],exclude=k['id'],text='spot-'+k['id']) for k in s['roles']],
                         'show':['log'],'accuse':None}
    s['acts'][1]['cue']={'turns':[],'show':[],'accuse':dict(named=True,question='谁先到场？')}
    return m,s,art


def deal(pair):
    g=pack02.Table(pair,3)
    for i,k in enumerate(['watch','dock','engineer']):
        command(g,i,'claim',k)
    return g


def command(g,i,cmd,value=None):
    a={'action':cmd,'version':g.version}
    if value is not None:a['choice']=value
    return g.apply(i,a)


class CueTests(unittest.TestCase):
    def test_rotation_eligibility_and_skip(self):
        pair=story()
        g=deal(pair)
        self.assertEqual(g.view(0)['cue']['turn'],1)
        self.assertNotIn('spot-dock',str(g.view(0)))
        with self.assertRaises(rx.Invalid):command(g,0,'inspect','0')
        with self.assertRaises(rx.Invalid):command(g,2,'inspect','0')
        command(g,0,'inspect','1')
        with self.assertRaises(rx.Invalid):command(g,1,'inspect','1')
        command(g,1,'inspect','0')
        self.assertEqual(g.view(2)['cue']['turn'],1)
        command(g,0,'inspect','2')
        self.assertEqual(len(g.view(2)['cue']['evidence']),3)
        self.assertEqual(g.view(0)['cue']['turn'],None)
        with self.assertRaises(rx.Invalid):command(g,2,'ready')

    def test_required_reveal_and_archive_visibility(self):
        pair=story()
        g=deal(pair)
        with self.assertRaises(rx.Invalid):g.media(2,'clock')
        with self.assertRaises(rx.Invalid):command(g,2,'present','log')
        with self.assertRaises(rx.Invalid):command(g,0,'present','message')
        command(g,0,'present','log')
        self.assertEqual(g.media(2,'clock'),pair[2]['clock'])
        with self.assertRaises(rx.Invalid):command(g,0,'present','log')
        with self.assertRaises(rx.Invalid):command(g,0,'ready')

    def test_sealed_vote_is_single_round_and_named_only_if_enabled(self):
        for named in (True,False):
            pair=story()
            pair[1]['acts'][1]['cue']['accuse']['named']=named
            g=deal(pair)
            import cues
            cues.exercise(g)
            for i in range(3):command(g,i,'ready')
            with self.assertRaises(rx.Invalid):command(g,0,'ready')
            with self.assertRaises(rx.Invalid):command(g,0,'accuse','not-a-role')
            command(g,0,'accuse','watch')
            with self.assertRaises(rx.Invalid):command(g,0,'accuse','engineer')
            self.assertFalse(g.view(2)['cue']['records'])
            command(g,1,'accuse','engineer')
            self.assertIsNone(g.view(1)['ending'])
            v=command(g,2,'accuse','dock')
            self.assertEqual(v['phase'],'end')
            r=v['cue']['records'][0]
            self.assertEqual([x['count'] for x in r['totals']],[1,1,1])
            self.assertEqual(len(r['statements']),3 if named else 0)

    def test_pack_constraints_and_simulation(self):
        m,s,images=story()
        self.assertEqual(rx.simulate(rx.unpack_bytes(pack02.encode02((m,s,images))))[0]['phase'],'end')
        for field,value in [('show',['unknown']),('turns',[{'label':'a','exclude':'absent','text':'x'}]),
                            ('show',['log','log']),('accuse',{'named':'true','question':'?'} )]:
            changed=copy.deepcopy(s)
            changed['acts'][0]['cue'][field]=value
            with self.assertRaises(rx.Invalid):pack02.validate02(m,changed)
        m['requires'].remove('stage-cues/1')
        with self.assertRaises(rx.Invalid):pack02.validate02(m,s)

    def test_restart_replays_present_turn_and_vote(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            with running(p) as host:
                s=host.store;meta=s.install(pack02.encode02(story()))
                seats=room(s,3,'signal')
                s.manage(seats[0],'start')
                for i,k in enumerate(['watch','dock','engineer']):act(s,seats[i],'claim',k)
                act(s,seats[0],'present','log');act(s,seats[0],'inspect','1')
                expected=s.state(seats[1])
            with running(p) as host:
                s=host.store
                self.assertEqual(s.state(seats[1]),expected)
                act(s,seats[1],'inspect','2');act(s,seats[2],'inspect','0')
                for t in seats:act(s,t,'ready')
                act(s,seats[0],'accuse','dock')
            with running(p) as host:
                s=host.store
                self.assertTrue(s.state(seats[0])['committed'])
                self.assertFalse(s.state(seats[2])['cue']['records'])
                act(s,seats[1],'accuse','dock')
                self.assertEqual(act(s,seats[2],'accuse','engineer')['phase'],'end')

    def test_line_boundary_and_automatic_safety(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'src'
            author.init(p)
            scanbook.add(p,'角色/甲.txt','自述\n\n第一回合对话\n台词\n认罪声明：\n[FINAL]'.encode())
            scanbook.add(p,'角色/乙.txt','测试内容'.encode())
            scanbook.add(p,'秘密线索1.txt','仅限本席'.encode())
            task=director.prepare(p,'试演')
            source=task['documents'][0]['id']
            self.assertEqual(task['documents'][0]['sections'],[2,4])
            plan=task['sample']
            self.assertFalse(any(item['doc']==source for a in plan['acts'] for item in a['papers']))
            paper={'doc':source,'scope':'r1','pages':[1],'title':'自述'}
            plan['acts'][0]['papers'].append(paper)
            for lines in (None,[0,1],[1,3],[3,5],[2,9]):
                if lines:paper['lines']=lines
                with self.assertRaises(rx.Invalid):director.build(p,Path(d)/'bad',task,plan,'host')
            paper['lines']=[2,3]
            director.build(p,Path(d)/'good',task,plan,'host')
            s=scanbook.read(Path(d)/'good/story.json')
            self.assertEqual(s['acts'][0]['handouts'][-1]['text'],'第一回合对话\n台词')
            self.assertNotIn('[FINAL]',str(s))
            self.assertNotIn('仅限本席',str(s))
