"""Offline portrait lifecycle using only original example text and repository test images."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/ruxiai/scripts'))
import author
import cast
import novel
import pack02
import ruxiai as rx

SAMPLE = ROOT / 'examples/novel'
HAS_PIL = importlib.util.find_spec('PIL') is not None


class CastTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / '前卷'
        author.example(self.project)
        self.first = (ROOT / 'site03/fog.webp').read_bytes()
        self.second = (ROOT / 'site03/signal.webp').read_bytes()

    @staticmethod
    def person(state, key):
        return next(r for r in state['characters'] if r['id'] == key)

    def approve(self, who='watch', raw=None):
        state = cast.receive(self.project, who, raw or self.first)
        digest = self.person(state, who)['sha256']
        return self.person(cast.approve(self.project, who, reviewed=True, sha256=digest), who)

    def npc(self):
        author.put(self.project / 'private/novel/report.json', dict(npcs=[
            dict(id='su', name='苏荷', aliases=['小荷'], refs=[dict(p=1, quote='小荷留着齐肩短发，穿深蓝外套。')]),
            dict(id='lu', name='陆舟', aliases=[], refs=[dict(p=2, quote='高大的陆舟戴着银框眼镜。')])]))
        cast.prepare(self.project)

    def test_novel_job_and_approval_tasks_exclude_original_sentences(self):
        job = self.home / '私有任务'
        raw = (SAMPLE / 'sample.txt').read_bytes() + (
            '\n沈枝有一头花白的头发，戴银框眼镜，脸色苍白。\n阿北身材高大，宽肩，穿运动背心。'
            '\n苏荷留着长卷发，另一手藏着未公开的借据。\n苏荷和沈枝并肩走过，黑框眼镜反光。\n').encode()
        task = novel.prepare_bytes(job, raw)
        plan = rx.decode((SAMPLE / 'plan.json').read_bytes())
        plan.update(source=task['source'], npcs=[dict(id='su', name='苏荷', aliases=[],
                                                   refs=[dict(p=11, quote='苏荷留着长卷发')])])
        draft = self.home / '渡口'
        novel.build(job, draft, plan)
        status = cast.prepare(draft, job=job)
        self.assertEqual(status['missing'], ['shen', 'gu'])
        self.assertEqual(self.person(status, 'su')['kind'], 'npc')
        self.assertIn('银框眼镜', self.person(status, 'shen')['traits'])
        self.assertIn('花白的头发', self.person(status, 'shen')['traits'])
        self.assertIn('脸色苍白', self.person(status, 'shen')['traits'])
        self.assertEqual(self.person(status, 'gu')['traits'], ['身材高大', '宽肩', '运动背心'])
        self.assertNotIn('黑框眼镜', self.person(status, 'su')['traits'])
        self.assertEqual(self.person(status, 'gu')['refs'][0]['p'], 10)
        again = cast.prepare(draft)
        self.assertEqual(self.person(again, 'gu')['appearance'], self.person(status, 'gu')['appearance'])
        request = rx.decode((draft / 'private/cast/requests/su.json').read_bytes())
        self.assertEqual(request['size'], '1024x1536')
        self.assertFalse(request['network'])
        self.assertIn('长卷发', request['prompt'])
        for hidden in ('苏荷', '借据', 'refs', '阿北', '沈枝'):
            self.assertNotIn(hidden, str(request))
        other = self.home / '无关任务'
        novel.prepare_bytes(other, b'Unrelated manuscript')
        with self.assertRaises(rx.Invalid):
            cast.prepare(draft, job=other)
        self.assertNotIn('花白的头发'.encode(), pack02.encode02(rx.source(draft)))

    def test_cli_file_profiles_and_duplicate_name_safety_without_image_decoder(self):
        profiles = self.home / '设定.json'
        author.put(profiles, [dict(id='watch', appearance='浅灰外套，短发，银框眼镜')])
        result = subprocess.run([sys.executable, '-B', '-S', ROOT / 'scripts/ruxiai.py',
                                 'cast', 'prepare', self.project, '--profiles', profiles],
                                cwd=self.home, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        status = json.loads(result.stdout)
        self.assertEqual(self.person(status, 'watch')['origin'], 'manual')
        self.assertEqual(self.person(cast.prepare(self.project), 'watch')['appearance'], '浅灰外套，短发，银框眼镜')
        for appearance in ('', 'file:///not-a-reference', 'https://invalid.test', 'API_KEY=not-a-key'):
            with self.assertRaises(rx.Invalid):
                cast.describe(self.project, 'watch', appearance)
        with self.assertRaises(rx.Invalid):
            cast.prepare(self.project, profiles=[dict(id='unknown', appearance='短发')])
        with self.assertRaises(rx.Invalid):
            cast.image(self.project, '../watch')
        self.assertFalse(cast.status(self.project)['complete'])

    @unittest.skipUnless(HAS_PIL, 'normalizing newly supplied art needs Pillow')
    def test_lock_and_exact_reuse_without_redraw_or_privacy_leaks(self):
        cast.prepare(self.project)
        cast.describe(self.project, 'watch', '蓝灰色粗布外套，左侧分发，窄肩')
        with self.assertRaises(rx.Invalid):
            cast.receive(self.project, 'watch', b'not an image')
        cast.receive(self.project, 'watch', self.first)
        for args in [dict(reviewed=False), dict(reviewed=True, sha256='0' * 64)]:
            with self.assertRaises(rx.Invalid):
                cast.approve(self.project, 'watch', **args)
        locked = self.person(cast.approve(self.project, 'watch', reviewed=True), 'watch')
        self.assertEqual(locked['status'], 'locked')
        raw = cast.image(self.project, 'watch')
        self.assertEqual(author.sha(raw), locked['sha256'])
        request = rx.decode((self.project / 'private/cast/requests/watch.json').read_bytes())
        self.assertNotIn('prompt', request)
        for attempt in (lambda: cast.describe(self.project, 'watch', '换一个造型'),
                        lambda: cast.receive(self.project, 'watch', self.second),
                        lambda: cast.receive(self.project, 'dock', self.first),
                        lambda: cast.prepare(self.project, profiles=[dict(id='watch', appearance='改动人物')])):
            with self.assertRaises(rx.Invalid):
                attempt()
        self.assertEqual(cast.apply(self.project)['missing'], ['dock', 'engineer'])
        pair = rx.source(self.project)
        ref = pair[1]['art'][0]
        self.assertEqual(ref, dict(id=locked['asset'], subject='watch', act=0, scope='table', label='守灯员', use='portrait'))
        self.assertEqual(pack02.Table(pair, 3).media(1, ref['id']), raw)
        self.assertNotIn('蓝灰色粗布外套'.encode(), pack02.encode02(pair))
        target = self.home / '续卷'
        author.example(target)
        cast.prepare(target, style='另一卷的场景色调')
        with self.assertRaises(rx.Invalid):
            cast.reuse(target, self.project, 'watch')
        with patch('art.normalize', side_effect=AssertionError('must copy bytes')):
            reused = self.person(cast.reuse(target, self.project, 'watch', confirmed=True), 'watch')
            self.assertEqual(reused['prompt'], locked['prompt'])
            self.assertEqual(reused['sha256'], locked['sha256'])
            cast.apply(target, 'watch')
            cast.apply(target, 'watch')
        self.assertEqual(rx.source(target)[2][ref['id']], raw)
        self.assertEqual(len(rx.source(target)[1]['art']), 1)
        self.assertTrue(all(r['phase'] == 'end' for r in rx.simulate(rx.source(target))))
        with self.assertRaises(rx.Invalid):
            cast.reuse(target, self.project, 'dock', confirmed=True, source_role='watch')
        same_name = self.home / '改编号'
        author.example(same_name)
        story = rx.source(same_name)[1]
        story['roles'][0]['id'] = 'keeper'
        story['acts'][0]['handouts'][0]['scope'] = 'keeper'
        author.put(same_name / 'story.json', story, replace=True)
        cast.prepare(same_name)
        cast.reuse(same_name, self.project, 'keeper', confirmed=True, source_role='watch')
        self.assertEqual(cast.image(same_name, 'keeper'), raw)

    @unittest.skipUnless(HAS_PIL, 'normalizing newly supplied art needs Pillow')
    def test_npc_default_private_and_explicit_act_and_seat(self):
        self.npc()
        row = self.approve('su')
        self.assertNotIn(row['asset'], rx.source(self.project)[2])
        for act, scope in [(None, 'watch'), (0, 'watch'), (3, 'watch'), (2, None), (1, 'lu')]:
            with self.assertRaises(rx.Invalid):
                cast.apply(self.project, 'su', act=act, scope=scope)
        cast.apply(self.project, 'su', act=2, scope='watch')
        pair = rx.source(self.project)
        self.assertNotIn('subject', pair[1]['art'][0])
        self.assertNotIn(cast.CAP, pair[0]['requires'])
        room = pack02.Table(pair, 3)
        for seat, role in enumerate(('watch', 'dock', 'engineer')):
            room.apply(seat, dict(action='claim', choice=role, version=room.version))
        with self.assertRaises(rx.Invalid):
            room.media(0, row['asset'])
        for seat in range(3):
            room.apply(seat, dict(action='ready', version=room.version))
        self.assertEqual(room.media(0, row['asset']), cast.image(self.project, 'su'))
        with self.assertRaises(rx.Invalid):
            room.media(1, row['asset'])
        with self.assertRaises(rx.Invalid):
            cast.bind_card(self.project, 'su', 'log')

    @unittest.skipUnless(HAS_PIL, 'normalizing newly supplied art needs Pillow')
    def test_search_and_distinct_ending_card_images_never_become_global_portraits(self):
        self.npc()
        a, b = self.approve('su'), self.approve('lu', self.second)
        meta, story, _ = rx.source(self.project)
        meta['requires'].extend(['vote-unanimous/1', 'search/1'])
        story['acts'][0]['search'] = [dict(label='灯下', paper=dict(id='find', title='旧照', scope='finder',
                                                                 text='模糊的旧照', pages=[]))]
        final = story.pop('finale')
        story.update(choices=[dict(id='east', label='东岸'), dict(id='west', label='西岸')],
                     endings={k: deepcopy(final) for k in ('east', 'west', 'split')})
        story['endings']['east']['handouts'] = [dict(id='last', scope='table', title='合照', text='最后一张照片', pages=[])]
        author.put(self.project / 'manifest.json', meta, replace=True)
        author.put(self.project / 'story.json', story, replace=True)
        cast.bind_card(self.project, 'su', 'find')
        cast.bind_card(self.project, 'lu', 'last')
        state = cast.bind_card(self.project, 'lu', 'last')
        self.assertEqual(self.person(state, 'lu')['boundToCard']['ending'], 'east')
        pair = rx.source(self.project)
        self.assertFalse(pair[1].get('art'))
        self.assertEqual(pair[1]['endings']['east']['handouts'][0]['pages'], [b['asset']])
        self.assertEqual(pair[1]['acts'][0]['search'][0]['paper']['pages'], [a['asset']])
        for end in ['east', 'west']:
            room = pack02.Table(pair, 3)
            for seat, role in enumerate(('watch', 'dock', 'engineer')):
                room.apply(seat, dict(action='claim', choice=role, version=room.version))
            with self.assertRaises(rx.Invalid):
                room.media(0, a['asset'])
            room.apply(0, dict(action='search', choice='0', version=room.version))
            self.assertEqual(room.media(0, a['asset']), cast.image(self.project, 'su'))
            with self.assertRaises(rx.Invalid):
                room.media(1, a['asset'])
            for _ in range(2):
                for seat in range(3):
                    room.apply(seat, dict(action='ready', version=room.version))
            with self.assertRaises(rx.Invalid):
                room.media(1, b['asset'])
            for seat in range(3):
                room.apply(seat, dict(action='vote', choice=end, version=room.version))
            if end == 'east':
                self.assertEqual(room.media(1, b['asset']), cast.image(self.project, 'lu'))
            else:
                with self.assertRaises(rx.Invalid):
                    room.media(1, b['asset'])
        for attempt in (lambda: cast.apply(self.project, 'su', act=1, scope='table'),
                        lambda: cast.bind_card(self.project, 'su', 'log')):
            with self.assertRaises(rx.Invalid):
                attempt()
        def move_ending(s):
            east, west = s['endings']['east'], s['endings']['west']
            west['handouts'], east['handouts'] = east['handouts'], []

        (self.project / 'media/disguised.webp').write_bytes(cast.image(self.project, 'lu'))
        for mutate in [
            lambda s: s['acts'][0]['search'][0]['paper'].update(scope='table'),
            lambda s: s['acts'][0]['handouts'][0]['pages'].append(b['asset']),
            lambda s: s['acts'][0]['handouts'][0]['pages'].append('disguised'), move_ending]:
            bad = deepcopy(pair[1])
            mutate(bad)
            with self.assertRaises(rx.Invalid):
                cast.verify_bound(self.project, bad)

    @unittest.skipUnless(HAS_PIL, 'normalizing newly supplied art needs Pillow')
    def test_binding_preflight_rolls_back_new_files_and_detects_tampering(self):
        cast.prepare(self.project)
        row = self.approve()
        initial = {p: (self.project / p).read_bytes() for p in ('story.json', 'manifest.json', cast.ALBUM)}
        put = author.put
        def fail_once(path, value, **kwargs):
            if path.name == 'manifest.json' and isinstance(value, dict):
                raise OSError('simulated write failure')
            return put(path, value, **kwargs)
        with patch.object(author, 'put', side_effect=fail_once), self.assertRaises(OSError):
            cast.apply(self.project)
        for p, raw in initial.items():
            self.assertEqual((self.project / p).read_bytes(), raw)
        path = self.project / 'media' / (row['asset'] + '.webp')
        self.assertFalse(path.exists())
        self.assertFalse((self.project / 'private/provenance' / (row['asset'] + '.json')).exists())
        cast.apply(self.project)
        pair = rx.source(self.project)
        for mutate in [lambda s: s['art'].clear(), lambda s: s['art'][0].update(subject='dock'),
                       lambda s: s['roles'][0].update(name='换了一人')]:
            bad = deepcopy(pair[1])
            mutate(bad)
            with self.assertRaises(rx.Invalid):
                cast.verify_bound(self.project, bad)
        path.write_bytes(self.second)
        with self.assertRaises(rx.Invalid):
            rx.source(self.project)
        path.write_bytes(cast.image(self.project, 'watch'))
        album = rx.decode((self.project / cast.ALBUM).read_bytes())
        album['characters'][0]['appearance'] = '未经批准的新造型'
        author.put(self.project / cast.ALBUM, album, replace=True)
        with self.assertRaises(rx.Invalid):
            rx.source(self.project)


if __name__ == '__main__':
    unittest.main()
