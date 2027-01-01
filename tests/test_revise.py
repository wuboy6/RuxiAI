"""Independent editorial add-on. No HTTP, external scripts, real comments or customer stories."""
import argparse
import copy
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
ADDON=ROOT/'addons/revise/skills/ruxiai-revise'
BASE=ROOT/'skills/ruxiai'
sys.path.insert(0,str(ADDON/'scripts'))
import revise as rev
rev.load_engine(BASE)


class ReviseTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.raw=(ROOT/'demo/signal-room.ruxipack').read_bytes()
        self.pack=self.root/'original.ruxipack'
        self.pack.write_bytes(self.raw)
        self.original,self.base=rev.inputs(self.pack)
        self.args=argparse.Namespace(base_skill=BASE,pack=self.pack,work=self.root/'review',out=self.root/'result',
                                     local=self.root/'notes.json',receipt=None,feedback=None,expect=None,history=None)
        self.notes=dict(source='simulation',base=self.base,
                        items=[dict(code='flow',act=1,profile='newcomer',summary='看到记录后，不知道第一步怎么比较。')])
        self.write(self.args.local,self.notes)

    @staticmethod
    def write(path,obj):
        path.write_bytes(rev.rx.encode(obj))

    def prepare(self):
        rev.prepare(self.args)
        file=self.args.work/'plan.json'
        plan=rev.js(file)
        plan['decisions'][0].update(action='edit',reason='让第一步更明确。',acceptance='遮住下一幕也能复述任务。',
            edits=[dict(path='/acts/0/text',before='各位先看自己的记录，再向同伴复述。',
                        after='各人先说自己的记录来自哪只钟，再按时间顺序把它们排一遍。')])
        for decision in plan['decisions'][1:]:
            decision.update(reason='缺少依据。',acceptance='请作者确认是否需要更改。')
        self.write(file,plan)
        return file,plan

    def test_temp_alias_does_not_allow_linked_inputs(self):
        self.prepare()
        real=self.root/'temporary'
        real.mkdir()
        alias=self.root/'temp-alias'
        try:
            alias.symlink_to(real,target_is_directory=True)
        except (NotImplementedError,OSError) as exc:
            self.skipTest(f'Directory symlinks unavailable: {exc}')
        with patch.object(tempfile,'tempdir',str(alias)):
            report,raw,pair=rev.compare(self.args)
            self.assertEqual(report['before'],report['after'])
            self.assertEqual(list(real.iterdir()),[])
            (real/'input.ruxipack').write_bytes(self.raw)
            self.assertRaises(ValueError,rev.inputs,alias/'input.ruxipack')

    def test_published_snapshot_and_final_archive(self):
        fixture=rev.js(ROOT/'examples/creator/feedback.json')
        a=self.args
        a.local=None
        a.receipt=self.root/'receipt.json'
        a.feedback=self.root/'feedback.json'
        self.write(a.receipt,fixture['receipt'])
        self.write(a.feedback,fixture['feedback'])
        self.prepare()
        report,raw,pair=result=rev.compare(a)
        self.assertEqual(report['source'],'snapshot')
        self.assertEqual(report['before'],report['after'])
        self.assertEqual(report['before']['sessions'],9)
        self.assertFalse(report['published'])
        self.assertEqual(pair[0],dict(self.original[0],revision=2))
        self.assertEqual(pair[2],self.original[2])
        a.confirm=rev.digest(report)
        rev.build(a,*result)
        rev.verify(a,report,raw)
        self.assertEqual(self.pack.read_bytes(),self.raw)
        self.assertRaises(ValueError,rev.build,a,*result)
        with zipfile.ZipFile(a.out/'candidate.ruxipack') as z:
            self.assertFalse(any('private' in n for n in z.namelist()))
            self.assertNotIn(fixture['feedback']['items'][0]['snapshotId'].encode(),z.read('host/story.json'))
        (a.out/'candidate.ruxipack').write_bytes(self.raw)
        self.assertRaises(ValueError,rev.verify,a,report,raw)

    def test_receipt_revision_digest_and_privacy(self):
        data=rev.js(ROOT/'examples/creator/feedback.json')
        self.args.local=None
        self.args.feedback=self.root/'snapshot.json'
        self.args.receipt=self.root/'receipt.json'
        for attr,bad in [('status','pending-review'),('workId','another'),('revision',2),('sha256','a'*64)]:
            self.write(self.args.receipt,dict(data['receipt'],**{attr:bad}))
            self.write(self.args.feedback,data['feedback'])
            self.assertRaises(ValueError,rev.prepare,self.args)
        self.write(self.args.receipt,data['receipt'])
        for items in [[],[dict(data['feedback']['items'][0],topics=[])]]:
            self.write(self.args.feedback,dict(data['feedback'],items=items))
            self.assertRaises(ValueError,rev.prepare,self.args)
        self.assertFalse(self.args.work.exists())

    def test_local_comments_cannot_pose_as_platform_data(self):
        for change in [dict(act=3),dict(act=True),dict(summary='邮箱不能放进改稿记录'),
                       dict(countBand='50+'),dict(code='not-a-topic'),dict(profile='unknown')]:
            self.write(self.args.local,dict(self.notes,items=[dict(self.notes['items'][0],**change)]))
            self.assertRaises(ValueError,rev.prepare,self.args)
        for patch in [dict(source='snapshot'),dict(base=dict(self.base,revision=2)),dict(items=[])]:
            self.write(self.args.local,dict(self.notes,**patch))
            self.assertRaises(ValueError,rev.prepare,self.args)
        self.assertFalse(self.args.work.exists())

    def test_unsafe_fields_and_stale_content(self):
        _,plan=self.prepare()
        context=rev.js(self.args.work/'case.json')
        for change in [dict(path='/roles/0/brief'),dict(path='/acts/0/handouts/0/scope'),
                       dict(path='/acts/1/text'),dict(path='/finale/text'),dict(path='/acts/0/../../private'),
                       dict(before='不存在的原文'),dict(after=''),dict(after=self.original[1]['finale']['text']),
                       dict(after=self.notes['items'][0]['summary']),dict(after='邮箱地址'),
                       dict(unexpected=True)]:
            altered=copy.deepcopy(plan)
            altered['decisions'][0]['edits'][0].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                rev.edit(self.original,context,altered)
        row=plan['decisions'][0]
        row['edits']*=2
        self.assertRaises(ValueError,rev.edit,self.original,context,plan)
        row.update(edits=[],action='decline')
        self.assertRaises(ValueError,rev.edit,self.original,context,plan)

    def test_review_digest_and_prior_revision(self):
        f,plan=self.prepare()
        a=self.args
        prev=rev.compare(a)
        a.confirm=rev.digest(prev[0])
        plan['decisions'][0]['edits'][0]['after']+='留心他们提到的钟。'
        self.write(f,plan)
        result=rev.compare(a)
        self.assertRaises(ValueError,rev.build,a,*result)
        self.assertFalse(a.out.exists())
        a.confirm=rev.digest(result[0])
        rev.build(a,*result)
        self.assertRaises(ValueError,rev.history,a.out/'report.json',self.base)
        h=rev.history(a.out/'report.json',result[0]['candidate'])
        self.assertEqual(h['issues'][0]['code'],'flow')
        self.write(a.work/'story.json',dict(roles=[]))
        self.assertRaises(ValueError,rev.compare,a)

    def test_play_styles_and_fixed_action_replay(self):
        from test_cues import story
        for pair in [story(),rev.rx.unpack(ROOT/'demo/radio.ruxipack'),rev.rx.unpack(ROOT/'demo/post.ruxipack')]:
            a=rev.rehearse(pair,rev.engine,rev.rx)
            b=rev.rehearse(pair,rev.engine,rev.rx)
            self.assertEqual(a,b)
            self.assertTrue(all(p['phase']=='end' for p in a['profiles']))
            if 'stage-cues/1' in pair[0]['requires']:
                self.assertEqual([p['accusations'][0]['tally'] for p in a['profiles']],[[3],[2,1],[1,1,1]])
                self.assertTrue(all(p['counts']['inspect']==3 for p in a['profiles']))

    def test_seat_preview_does_not_read_ahead(self):
        a=self.args
        a.players,a.seat,a.act,a.point,a.style=3,1,1,'entry','newcomer'
        v=rev.perspective(a)['view']
        self.assertEqual([p['id'] for p in v['handouts']],['log'])
        self.assertFalse(v['hints'])
        self.assertIsNone(v['ending'])
        a.point='discussion'
        self.assertEqual(len(rev.perspective(a)['view']['hints']),1)
        a.point='end'
        self.assertRaises(ValueError,rev.perspective,a)
        a.act=2
        self.assertTrue(rev.perspective(a)['view']['ending'])
        a.seat=4
        self.assertRaises(ValueError,rev.perspective,a)

    def test_clean_install_and_command_line(self):
        dest=self.root/'独立 安装'
        dest.mkdir()
        addon=dest/'ruxiai-revise'
        shutil.copytree(ADDON,addon)
        cli=addon/'scripts/revise.py'
        def run(*args,ok=True):
            p=subprocess.run([sys.executable,'-I','-B','-S',str(cli),*map(str,args)],cwd=dest,
                             capture_output=True,timeout=25)
            self.assertEqual(p.returncode==0,ok,p.stderr.decode('utf8','replace'))
            return json.loads(p.stdout) if ok else None
        run('identity',self.pack,ok=False)
        shutil.copytree(BASE,dest/'ruxiai')
        self.assertEqual(run('identity',self.pack)['base'],self.base)
        run('prepare',self.pack,'--local',self.args.local,'--work','work')
        f=dest/'work/plan.json'
        plan=rev.js(f)
        plan['decisions'][0].update(action='edit',reason='提示读法',acceptance='每个人能说出时间依据',
            edits=[dict(path='/acts/0/text',before='各位先看自己的记录，再向同伴复述。',after='各自先读记录，报时之前先说是哪只钟。')])
        self.write(f,plan)
        data=run('compare',self.pack,'--work','work')
        run('build',self.pack,'--work','work','--confirm',data['reviewId'],'--out','candidate')
        self.assertTrue(run('verify',self.pack,'--work','work','--out','candidate')['verified'])
        self.assertEqual(self.raw,self.pack.read_bytes())


if __name__=='__main__':
    unittest.main()
