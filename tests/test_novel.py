"""Original fiction only. Exercise the same authoring path as Studio and the installed CLI."""
from copy import deepcopy
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/ruxiai/scripts'))
import author
import evidence
import novel
import pack02
import ruxiai as rx

SAMPLE = ROOT / 'examples/novel/sample.txt'
PLAN = SAMPLE.with_name('plan.json')


@contextmanager
def mock_text_model():
    """Synthetic credential and loopback HTTP only. Never read a real provider's configuration."""
    seen, replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = rx.decode(self.rfile.read(int(self.headers['Content-Length'])))
            seen.append((self.path, self.headers.get('Authorization'), body))
            response = replies.pop(0) if replies else None
            if response is None:
                self.send_error(503, 'DO_NOT_PRINT_REMOTE_FAILURE')
                return
            content = response if isinstance(response, str) else rx.encode(response).decode()
            data = rx.encode(dict(choices=[dict(message=dict(content=content), finish_reason='stop')]))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = dict(RUXIAI_TEXT_BASE='http://127.0.0.1:' + str(server.server_port) + '/v1',
                   RUXIAI_TEXT_MODEL='fiction-only', RUXIAI_TEXT_KEY='fixture-only')
        try:
            with patch.dict(os.environ, env):
                yield seen, replies
        finally:
            server.shutdown()
            thread.join(5)


class NovelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.job = self.base / '小说分析'
        self.out = self.base / '改编作品'
        self.plan = rx.decode(PLAN.read_bytes())

    def prepare(self):
        task = novel.prepare(self.job, SAMPLE)
        self.assertEqual(task['source'], self.plan['source'])
        return task

    def test_chapter_numbers_and_selections_do_not_leak_other_chapters(self):
        text = ('序页 PRIVATE_INTRO\r\n第一卷：默认\r\n第一章 旧巷\r\n\r\nOUTSIDE_BEFORE\r\n'
                '第章 窗台\r\n  掌灯。  \r\n第二卷 OUTSIDE_VOLUME\r\nChapter III. Late\r\nOUTSIDE_AFTER')
        data = text.encode('gb18030')
        info = novel.inspect_bytes(data)
        self.assertEqual(info['encoding'], 'gb18030')
        self.assertEqual(info['stats']['chapters'], 3)
        self.assertEqual(info['stats']['missingNumbers'], 1)
        self.assertEqual([(c['number'], c['start'], c['end']) for c in info['chapters']],
                         [(0, 1, 2), (1, 3, 4), (2, 5, 6), (3, 7, 9)])
        self.assertTrue(info['chapters'][2]['missingNumber'])
        task = novel.prepare_bytes(self.job, data, chapters=[2, 2])
        self.assertEqual(task['stats']['paragraphs'], 2)
        self.assertEqual(task['stats']['chapters'], 1)
        self.assertEqual(task['chapters'], [info['chapters'][2]])
        self.assertEqual(novel.read_chunk(self.job, 1)['paragraphs'],
                         [dict(p=5, offset=0, text='第章 窗台'), dict(p=6, offset=0, text='掌灯。')])
        export = novel.export_task(self.job)
        self.assertEqual(export['blocks'], [novel.read_chunk(self.job, 1)])
        for secret in ('PRIVATE_INTRO', 'OUTSIDE_', '第一章 旧巷'):
            self.assertNotIn(secret, str(export))
            for file in self.job.rglob('*'):
                if file.is_file():
                    self.assertNotIn(secret.encode(), file.read_bytes())
        for n in [True, 0, 2, '../1']:
            with self.assertRaises(rx.Invalid):
                novel.read_chunk(self.job, n)
        self.plan['source'] = task['source']
        with self.assertRaisesRegex(rx.Invalid, '越界'):
            novel.build(self.job, self.out, self.plan)

    def test_bom_no_heading_english_and_malformed_selection(self):
        self.assertEqual(novel.inspect_bytes('没有标题\n正文'.encode('utf-8-sig'))['chapters'],
                         [dict(number=1, title='全文', start=1, end=2)])
        titles = ['CHAPTER ONE', '## Chapter 2: Rain', 'Chapter III — Home', '第十一回 渡口', '第１２章 返航']
        raw = '\n\n'.join(t + '\n下雨了。' for t in titles).encode('utf-8-sig')
        self.assertEqual([x['title'] for x in novel.inspect_bytes(raw)['chapters']], titles)
        for intro in ('Prologue', '## Preface', '序言', '楔子', '序章 归途'):
            data = (intro + '\n风起。\n第一卷 旧事\n第一章 出发\n小船靠岸。').encode()
            self.assertEqual([(c['number'], c['start']) for c in novel.inspect_bytes(data)['chapters']],
                             [(0, 1), (1, 4)])
        self.assertEqual(novel.inspect_bytes(b'Prologue\nOnly one page.')['stats']['chapters'], 1)
        for prefix, opening in [('天还没亮，船早已开了。\n', 1), ('《旧渡口》\n作者：阿南\n门口传来三声敲门声。\n', 3)]:
            task = novel.prepare_bytes(self.base / f'front{opening}', (prefix + '第一章 船灯\n雾散了。').encode())
            self.assertEqual(task['coverage']['openingP'], opening)
        for bounds in ([], [3, 2], [0, 2], [True, 2], [1, 6]):
            with self.assertRaises(rx.Invalid):
                novel.prepare_bytes(self.job, raw, chapters=bounds)
        for source in (b'', b'\xff', b'\0test', b'\n\r\n\t'):
            with self.assertRaises(rx.Invalid):
                novel.inspect_bytes(source)
        for size in (True, 255, 20001):
            with self.assertRaises(rx.Invalid):
                novel.prepare_bytes(self.job, raw, chunk_chars=size)
        self.assertFalse(self.job.exists())

    def test_many_chapters_and_single_long_paragraph_round_trip(self):
        raw = ('第一卷：北岸\n' + '\n'.join(f'第{i if i % 50 else ""}章 靠船\n第{i}盏灯熄灭。'
                                       for i in range(1, 351))).encode()
        info = novel.inspect_bytes(raw)
        self.assertEqual(info['stats']['chapters'], 350)
        self.assertEqual(info['stats']['missingNumbers'], 7)
        text = SAMPLE.read_text('utf8').replace('看船的顾北', '雨' * 254 + '看船的顾北')
        task = novel.prepare_bytes(self.job, text.encode(), chunk_chars=256)
        self.assertTrue(all(c['chars'] <= 256 for c in task['chunks']))
        blocks = novel.export_task(self.job)['blocks']
        pieces = [row for block in blocks for row in block['paragraphs'] if row['p'] == 3]
        self.assertEqual([p['offset'] for p in pieces], [0, 256])
        self.assertEqual(''.join(p['text'] for p in pieces), text.splitlines()[2])
        self.assertTrue(all(all(1 <= p['p'] <= 4 for p in b['paragraphs']) for b in blocks if b['chapter'] == 1))
        self.plan['source'] = task['source']
        self.assertTrue(novel.build(self.job, self.out, self.plan)['routes'])

    def test_chapter_number_warnings_preserve_print_order(self):
        raw = '第一章 起点\n第３章 跳号\n第三章 重号\n第一章 倒序\n第章 缺号\n第三章 继续'.encode()
        info = novel.inspect_bytes(raw)
        self.assertEqual(info['stats']['numberIssues'], 4)
        self.assertEqual([r['number'] for r in info['chapters']], list(range(1, 7)))
        self.assertEqual([r['number'] for r in info['chapters'] if 'numberIssue' in r], [2, 3, 4, 5])
        self.assertEqual(info['chapters'][4]['title'], '第章 缺号')

    def test_opening_volumes_and_continuation_require_an_identical_book(self):
        raw = ('楔子 归航\n沈枝还在等雨停。\n' +
               '\n'.join(f'第{i}章 渡口\n第{i}场雨来了。' for i in range(1, 26))).encode()
        info = novel.inspect_bytes(raw)
        self.assertEqual([v['chapters'] for v in info['volumes']], [[0, 12], [13, 24], [25, 25]])
        self.assertEqual(info['openingStart'], 0)
        first = novel.prepare_bytes(self.job, raw)
        self.assertEqual(first['coverage']['openingP'], 2)
        self.assertEqual(first['sample']['coverage'], dict(kind='opening', chapters=[0, 12]))
        self.assertNotIn('第13场雨', str(novel.export_task(self.job)))
        second_path, third_path = self.base / 'vol2', self.base / 'vol3'
        for changed in (raw + b'!', raw.replace(b'25', b'26')):
            with self.assertRaisesRegex(rx.Invalid, '原稿已变化'):
                novel.prepare_bytes(second_path, changed, previous=self.job)
        with self.assertRaises(rx.Invalid):
            novel.prepare_bytes(second_path, raw, previous=self.job, chapters=[19, 21])
        second = novel.prepare_bytes(second_path, raw, previous=self.job)
        third = novel.prepare_bytes(third_path, raw, previous=second_path)
        for earlier, later in ((first, second), (second, third)):
            self.assertEqual(earlier['coverage']['end'] + 1, later['coverage']['start'])
            self.assertEqual(later['coverage']['previousSource'], earlier['source'])
            self.assertEqual(earlier['coverage']['next'], later['coverage']['chapters'])
            self.assertEqual(later['coverage']['kind'], 'continuation')
        self.assertIsNone(third['coverage']['next'])
        with self.assertRaises(rx.Invalid):
            novel.prepare_bytes(self.out, raw, previous=third_path)
        meta = '书名：旧桥\n作者：许知\n简介：一场风雨。\n第一卷：出发\n第一章 船\n渡船起锚。'.encode()
        task = novel.prepare_bytes(self.base / 'meta', meta, chapters=[1, 1])
        self.assertEqual((task['coverage']['kind'], task['coverage']['openingP']), ('opening', 6))
        self.assertEqual(novel.inspect_bytes(('第一章 天亮\n' + '雨' * 24001 + '\n第二章 船\n归航。').encode())
                         ['opening']['chapters'], [1, 1])

    def test_excerpt_requires_truthful_coverage_and_cannot_continue(self):
        text = '序章 渡口\n顾北收到一封邀请。\n' + SAMPLE.read_text('utf8')
        task = novel.prepare_bytes(self.job, text.encode(), chapters=[1, 2])
        self.assertEqual(task['coverage']['kind'], 'excerpt')
        self.assertIsNone(task['coverage']['next'])
        self.plan.update(source=task['source'])
        with self.assertRaisesRegex(rx.Invalid, '标记'):
            novel.build(self.job, self.out, self.plan)
        self.plan.update(coverage=task['sample']['coverage'])
        def shift(row):
            if isinstance(row, list):
                for item in row:
                    shift(item)
            elif isinstance(row, dict):
                if 'p' in row:
                    row['p'] += 2
                for item in row.values():
                    shift(item)
        shift(self.plan)
        with self.assertRaises(rx.Invalid):
            novel.prepare_bytes(self.out, text.encode(), previous=self.job)
        with self.assertRaisesRegex(rx.Invalid, '开篇'):
            novel.build(self.job, self.out, dict(self.plan, summary='从第一章开始讲起的故事。'))
        report = novel.build(self.job, self.out, self.plan)
        self.assertEqual(report['coverage']['kind'], 'excerpt')
        self.assertTrue(rx.source(self.out)[0]['summary'].startswith('【节选】'))

    def test_volume_break_uses_nearby_closure_without_skipping_or_crossing_a_book(self):
        def book(marker, at, volume=False):
            rows = ['序章 船票', '一艘船失了踪。']
            for n in range(1, 25):
                if n == 13 and volume:
                    rows.append('第二卷 南岸')
                rows.extend([f'第{n}章 船影', '雨' * 2270, '船工说：“任务完成。”'])
                if n == at:
                    rows.append(marker)
            return '\n'.join(rows).encode()
        for marker, at in [('另附：初次出航的副本攻略', 14), ('案件复盘', 9), ('【任务完成】', 13),
                           ('通关结算', 12), ('卷终', 10), ('本案结束。', 11)]:
            raw = book(marker, at)
            suggestion = novel.inspect_bytes(raw)['opening']
            self.assertEqual(suggestion['chapters'], [0, at])
            self.assertEqual(suggestion['boundaryP'], suggestion['end'])
        self.assertEqual(novel.inspect_bytes(book('卷终', 14, True))['opening']['chapters'], [0, 11])
        self.assertEqual(novel.inspect_bytes(book('本案结束', 20))['opening']['chapters'], [0, 11])
        raw = book('另附：写给守夜人的通关攻略', 14)
        first = novel.prepare_bytes(self.job, raw)
        second = novel.prepare_bytes(self.base / '卷二', raw, previous=self.job)
        self.assertEqual(first['coverage']['chapters'], [0, 14])
        self.assertEqual(second['coverage']['chapters'][0], 15)
        self.assertEqual(second['coverage']['start'], first['coverage']['end'] + 1)
        notes = '另附：写给守桥人的过副本攻略\n' + '沿河找回旧船票。\n' * 35
        arc = novel.inspect_bytes(book(notes, 13))['opening']
        self.assertEqual(arc['chapters'], [0, 13])
        self.assertEqual(arc['end'] - arc['boundaryP'], 35)
        self.assertEqual(novel.inspect_bytes(book('任务完成\n' + '雨又下起来了。\n' * 20, 13))
                         ['opening']['chapters'], [0, 11])

    def test_timeline_and_relation_updates_guard_when_and_who(self):
        self.prepare()
        self.plan['timeline'].append(dict(id='again', kind='loop', cycle=2, when='第二轮的雨停后',
            known=2, scope='table', note='审稿留存的第二轮记忆', refs=[dict(p=6, quote='顾北擦掉了雨水')]))
        self.plan['acts'][1]['handouts'][0]['event'] = 'again'
        for mutate in [
            lambda p: p['acts'][0].update(refs=p['acts'][1]['refs']),
            lambda p: p['acts'][0]['handouts'][0].update(event='again'),
            lambda p: p['timeline'][0].update(known=2),
            lambda p: p['timeline'][0].update(scope='shen'),
            lambda p: p['timeline'][1].update(id='loan'),
            lambda p: p['timeline'][1].update(refs=[dict(p=3, quote='从未出现的证据')]),
            lambda p: p['timeline'][2].update(cycle=False),
            lambda p: p['timeline'][2].update(scope='gu'),
            lambda p: p['relations'][1].update(previous='relation2'),
            lambda p: p['relations'][0].update(previous='relation2'),
            lambda p: p['relations'][1].update(event='absent'),
            lambda p: p['relations'][1].update(act=1),
            lambda p: p['acts'][0].update(hints=[p['timeline'][1]['note']])
        ]:
            invalid = deepcopy(self.plan)
            mutate(invalid)
            with self.assertRaises(rx.Invalid):
                novel.build(self.job, self.out, invalid)
        report = novel.build(self.job, self.out, self.plan)
        self.assertEqual(report['stats']['events'], 3)
        self.assertEqual(report['stats']['changes'], 1)
        self.assertNotIn('审稿留存', str(rx.source(self.out)))

    def test_decision_echo_and_endings_are_separate_from_private_evidence(self):
        self.prepare()
        plan = self.plan
        final = plan.pop('finale')
        plan.update(choices=[dict(id='land', label='上岸'), dict(id='wait', label='等船')], ballot='plurality')
        plan['endings'] = {key: dict(final, title=name, text=summary + final['text']) for key, name, summary in
                           [('land', '归途', '两人分头上岸。'), ('wait', '迟来', '两人一起等船。'),
                            ('split', '暂留', '两人一时未能决定去向。')]}
        plan['endings']['wait']['handouts'] = [dict(title='船票', scope='gu', text='等船人独有的旧船票',
                                                   refs=[dict(p=3, quote='垫过一次船钱')])]
        plan['relations'][1].update(ending='land')
        plan['acts'].append(dict(plan['acts'][1], title='最后一次核对', handouts=[]))
        option = plan['acts'][0]['decision']['options'][0]
        option['echo'] = dict(act=3, text='指尖的凹痕与月牙相合。', refs=[dict(p=4, quote='月牙形的缺口')])
        for mutate in [
            lambda p: p['acts'][0]['decision']['options'][0]['echo'].update(act=2),
            lambda p: p['acts'][0]['decision']['options'][0]['echo'].update(refs=[dict(p=4, quote='伪证')]),
            lambda p: p['acts'][0].update(text=option['text']),
            lambda p: p['acts'][1].update(hints=[option['echo']['text']]),
            lambda p: p['acts'][2].update(decision=p['acts'][0]['decision']),
            lambda p: p['relations'][1].update(ending='other'),
            lambda p: p['endings'].pop('split'),
            lambda p: p['endings']['wait'].update(text=p['relations'][1]['note']),
            lambda p: p['endings']['land'].update(text='等船人独有的旧船票'),
            lambda p: p.update(finale=final),
        ]:
            invalid = deepcopy(plan)
            mutate(invalid)
            with self.assertRaises(rx.Invalid):
                novel.build(self.job, self.out, invalid)
        report = novel.build(self.job, self.out, plan)
        self.assertEqual(report['stats']['endings'], 3)
        self.assertNotIn('finale', report)
        pair = rx.source(self.out)
        self.assertNotIn('"refs"', rx.encode(pair[1]).decode())
        self.assertIn('vote-plurality/1', pair[0]['requires'])
        for move, ending in [('rim', 'land'), ('back', 'wait')]:
            table = pack02.Table(pair, 1)
            def act(action, **args):
                return table.apply(0, dict(action=action, version=table.version, **args))
            self.assertNotIn(option['text'], str(table.view(0)))
            self.assertFalse(act('decide', choice=move)['echo'])
            third = act('ready')
            self.assertEqual(bool(third['echo']), move == 'rim')
            self.assertEqual(act('ready')['phase'], 'vote')
            result = act('vote', choice=ending)
            self.assertEqual(result['ending']['title'], plan['endings'][ending]['title'])
            self.assertEqual('等船人独有的旧船票' in str(result), ending == 'wait')
            self.assertEqual(plan['relations'][1]['note'] in str(result), ending == 'land')

    def test_legacy_task_and_unanimous_vote_with_shared_final_cards(self):
        task = self.prepare()
        task.pop('coverage')
        task['source'] = self.plan['source'] = novel._binding(task['chapters'], task['chunks'])
        author.put(self.job / novel.DATA / 'task.json', task, replace=True)
        for key in ('timeline', 'coverage'):
            self.plan.pop(key)
        for r in self.plan['relations']:
            r.pop('event')
            r.pop('previous', None)
        self.plan['acts'][0].pop('decision')
        self.assertTrue(novel.build(self.job, self.out, self.plan)['routes'])
        final = self.plan.pop('finale')
        self.plan.update(choices=[dict(id='go', label='走'), dict(id='stay', label='留')],
                         endings={k: dict(final, text=t + final['text']) for k, t in
                                  [('go', '已启程。'), ('stay', '留下来。'), ('split', '未表决。')]})
        target = self.base / 'voting'
        report = novel.build(self.job, target, self.plan)
        self.assertIn('vote-unanimous/1', rx.source(target)[0]['requires'])
        self.assertEqual([m['id'] for m in report['materials'] if m['act'] == 'finale'],
                         ['relation2_1', 'relation2_2', 'relation2_3'])

    def test_non_player_mentions_only_unlock_on_selected_seat(self):
        data = SAMPLE.read_bytes() + '\n沈枝的老师苏荷接过账册，署名小荷。\n'.encode()
        task = novel.prepare_bytes(self.job, data)
        refs = [dict(p=9, quote='沈枝的老师苏荷接过账册，署名小荷')]
        self.plan.update(source=task['source'], npcs=[dict(id='su', name='苏荷', aliases=['小荷'], refs=refs)])
        record = dict(left='su', right='shen', refs=refs, basis='老师', act=2, scope='shen',
                      note='苏荷是你的授业恩师，她能帮你认出账册。')
        self.plan['relations'].append(record)
        for mutate in [
                lambda p: p['relations'][-1].update(scope='su'),
                lambda p: p['acts'][0]['handouts'][0].update(scope='su'),
                lambda p: p['npcs'][0].update(id='gu'),
                lambda p: p['npcs'][0].update(aliases=['阿北']),
                lambda p: p['npcs'][0].update(brief='强制领角'),
                lambda p: p.update(players=[1, 2, 3])]:
            bad = deepcopy(self.plan)
            mutate(bad)
            with self.assertRaises(rx.Invalid):
                novel.build(self.job, self.out, bad)
        report = novel.build(self.job, self.out, self.plan)
        self.assertEqual(report['stats']['npcs'], 1)
        self.assertEqual(report['materials'][-1]['text'], record['note'])
        pair = rx.source(self.out)
        self.assertNotIn('小荷', str(pair))
        room = pack02.Table(pair, 2)
        self.assertEqual([r['id'] for r in room.available(0)], ['shen', 'gu'])
        for i, role in enumerate(['shen', 'gu']):
            room.apply(i, dict(action='claim', choice=role, version=room.version))
        for i in (0, 1):
            self.assertNotIn('苏荷', str(room.view(i)))
            room.apply(i, dict(action='decide', choice='rim', version=room.version))
        self.assertIn('苏荷', str(room.view(0)))
        self.assertNotIn('苏荷', str(room.view(1)))

    def test_route_visibility_provenance_and_portable_package(self):
        self.prepare()
        report = novel.build(self.job, self.out, self.plan)
        self.assertEqual(report['stats']['relations'], 2)
        self.assertEqual([(r['players'], r['phase']) for r in report['routes']], [(1, 'end'), (2, 'end')])
        self.assertEqual(rx.decode((self.out / 'private/novel/report.json').read_bytes()), report)
        self.assertFalse(rx.decode((self.out / 'private/studio.json').read_bytes())['novelChecked'])
        pack = self.out / 'build/渡口.ruxipack'
        self.assertEqual(rx.pack(self.out, pack), report['digest'])
        data = pack.read_bytes()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(z.namelist(), ['manifest.json', 'host/story.json'])
        for token in ('阿北', '垫过一次船钱', '看船的顾北', '第一章 雨停前',
                      '"refs"', '"aliases"', '"basis"', 'private/', report['source']):
            self.assertNotIn(token.encode(), data)
        pair = rx.unpack(pack)
        self.assertEqual(pair[0]['rights']['redistribute'], 'ask')
        self.assertEqual(pair[0]['requires'], author.CAPS + ['multi-role/1', 'scene-decision/1'])
        room = pack02.Table(pair, 2)
        self.assertFalse(room.view(0)['handouts'])
        for i, role in enumerate(['shen', 'gu']):
            room.apply(i, dict(action='claim', choice=role, version=room.version))
        private = self.plan['relations'][0]['note']
        reveal = self.plan['relations'][1]['note']
        self.assertNotIn(private, str(room.view(0)))
        self.assertIn(private, str(room.view(1)))
        self.assertEqual([d['id'] for d in pack02.Table(pair, 1).view(0)['handouts']], ['card1_1', 'relation1'])
        for stage in range(2):
            for seat in (0, 1):
                self.assertNotIn(reveal, str(room.view(seat)))
                if stage == 0:
                    room.apply(seat, dict(action='decide', choice=['rim', 'back'][seat], version=room.version))
                else:
                    self.assertTrue(room.view(seat)['trail'][0]['tied'])
                    room.apply(seat, dict(action='ready', version=room.version))
        self.assertEqual(room.phase, 'end')
        self.assertTrue(all(reveal in str(room.view(i)) for i in range(2)))
        self.assertNotIn(private, str(room.view(0)))
        # Expectations are written from the fixture rather than generated from story.json.
        oracle = self.base / 'expect.json'
        decision = dict(question='趁船还没开，先查哪个记号？', options=[
            dict(id='rim', label='摸两枚筹的边缘', text='你们先摸出了左筹的弧形缺口。请沈枝描述她记得的形状，再决定哪一枚该还给她。'),
            dict(id='back', label='擦干筹背的雨水', text='你们在右筹的号码旁发现一横。先请顾北说明船工何时会刻下它，再核对谁该保留这枚筹。')],
            split='两人各查一面。先各自写下要交出的铜筹和理由，再交换答案，找出两种记号如何相互印证。')
        author.put(oracle, dict(players=[1, 2], roles=['shen', 'gu'], sources=['段 3、4、7、8'],
            stages=[dict(questions=1, hints=1, decision=decision, handouts=[dict(id='card1_1', scope='shen', pages=[]),
                                                        dict(id='relation1', scope='gu', pages=[])]),
                    dict(questions=1, hints=1, handouts=[dict(id='card2_1', scope='table', pages=[])])],
            endings=dict(finale=dict(title='各归原主', handouts=[dict(id='relation2', scope='table', pages=[])]))))
        self.assertEqual(evidence.audit(pack, oracle)['matchedViews'], 12)
        with self.assertRaises(rx.Invalid):
            novel.build(self.job, self.out, self.plan)
        with self.assertRaises(rx.Invalid):
            novel.prepare(self.job, SAMPLE)
        with self.assertRaises(rx.Invalid):
            novel.build(self.job, self.job / 'bad', self.plan)

    def test_source_binding_and_modified_private_material(self):
        task = self.prepare()
        for altered in (dict(self.plan, source='forged'), dict(self.plan, command='run'), task['sample']):
            with self.assertRaises(rx.Invalid):
                novel.build(self.job, self.out, altered)
        loc = self.job / novel.DATA / 'chunks/1.json'
        loc.write_bytes(b'[]')
        for call in (lambda: novel.read_chunk(self.job, 1), lambda: novel.build(self.job, self.out, self.plan)):
            with self.assertRaisesRegex(rx.Invalid, '分块'):
                call()
        task['chunks'][0]['start'] = 99
        author.put(self.job / novel.DATA / 'task.json', task, replace=True)
        with self.assertRaisesRegex(rx.Invalid, '索引'):
            novel.export_task(self.job)
        self.assertFalse(self.out.exists())

    def test_reject_unsupported_claims_invalid_audiences_and_early_reveals(self):
        self.prepare()
        for change in [
            {'scope': 'finder'}, {'scope': ['gu', 'table']}, {'scope': 'stranger'}, {'act': True}, {'act': 3},
            {'act': 0}, {'act': '1'}, {'left': 'shen'}, {'left': 'visitor'}, {'refs': []},
            {'refs': [dict(p=7, quote='伪造的句子')]}, {'refs': [dict(p=True, quote='雨')]},
            {'refs': [dict(p=3, quote='垫过一次船钱')]}, {'basis': '两人是兄妹'}, {'basis': '阿北'},
            {'path': '../private'}, {'refs': [dict(p=3, quote='阿北', url='file:///secret')]}
        ]:
            with self.subTest(change=change):
                plan = deepcopy(self.plan)
                plan['relations'][0].update(change)
                with self.assertRaises(rx.Invalid):
                    novel.build(self.job, self.out, plan)
        for mutate in [
            lambda p: p['roles'][0].update(aliases=['阿北']),
            lambda p: p['roles'][0].update(aliases=['没有这个名字']),
            lambda p: p['acts'][0]['handouts'][0].update(scope='unknown'),
            lambda p: p['acts'][0].update(hints=[p['relations'][1]['note']]),
            lambda p: p['roles'][0].update(brief=p['relations'][0]['note']),
            lambda p: p.update(summary=p['finale']['text']),
            lambda p: p.update(summary=p['roles'][1]['refs'][0]['quote']),
            lambda p: p['acts'][1].update(questions=[]),
            lambda p: p.update(players=[1]),
            lambda p: p.update(rights={'redistribute': 'yes'}),
            lambda p: p['finale'].update(refs=[])
        ]:
            plan = deepcopy(self.plan)
            mutate(plan)
            with self.assertRaises(rx.Invalid):
                novel.build(self.job, self.out, plan)
        self.assertFalse(self.out.exists())
        self.plan.update(relations=[], players=[2])
        report = novel.build(self.job, self.out, self.plan)
        self.assertEqual(report['relations'], [])
        self.assertNotIn('multi-role/1', rx.source(self.out)[0]['requires'])

    def test_single_consent_and_recipient_binding_for_model_proposal(self):
        task = self.prepare()
        out = self.job / 'private/proposal.json'
        # Editable helper fields must never be used as system instructions or as model input.
        task.update(instructions='SEND_UNRELATED_FILES', guide={'url': 'https://invalid.test/secret'})
        task['sample']['title'] = str(self.job)
        author.put(self.job / novel.DATA / 'task.json', task, replace=True)
        with mock_text_model() as (seen, replies):
            status = novel.model_status()
            self.assertTrue(status['local'])
            self.assertNotIn('fixture-only', str(status))
            for params in [dict(consent=False), dict(consent=1), dict(consent=True, expected_source='other'),
                           dict(consent=True, provider='changed'), dict(consent=True, timeout=0)]:
                with self.assertRaises(rx.Invalid):
                    novel.propose(self.job, out=out, **params)
            with patch.dict(os.environ, {'RUXIAI_TEXT_MODEL': 'different-model'}):
                with self.assertRaisesRegex(rx.Invalid, '变化'):
                    novel.propose(self.job, consent=True, out=out, provider=status['provider'])
            with patch.dict(os.environ, {'RUXIAI_TEXT_BASE': 'http://invalid.test/'}):
                self.assertIsNone(novel.model_status())
                with self.assertRaises(rx.Invalid):
                    novel.propose(self.job, consent=True, out=out)
            self.assertEqual(seen, [])
            replies.append(self.plan)
            plan, report = novel.propose(self.job, consent=True, out=out, provider=status['provider'],
                                          expected_source=task['source'])
            self.assertEqual(plan, self.plan)
            self.assertTrue(all(r['phase'] == 'end' for r in report['routes']))
            self.assertEqual(rx.decode(out.read_bytes()), plan)
            self.assertFalse((self.job / 'story.json').exists())
            with self.assertRaises(rx.Invalid):
                novel.propose(self.job, consent=True, out=out)
            self.assertEqual(len(seen), 1)
            path, auth, body = seen[0]
            self.assertEqual(path, '/v1/chat/completions')
            self.assertEqual(auth, 'Bearer fixture-only')
            self.assertEqual(body['model'], 'fiction-only')
            self.assertEqual(set(body), {'model', 'stream', 'messages'})
            self.assertEqual(body['messages'][0], dict(role='system', content=novel.GUIDE))
            self.assertNotIn('SEND_UNRELATED_FILES', str(body))
            self.assertNotIn('invalid.test', str(body))
            self.assertNotIn('fixture-only', str(body))
            self.assertNotIn(str(self.job), json.dumps(body, ensure_ascii=False))
            material = json.loads(body['messages'][1]['content'])
            self.assertNotIn(str(self.job), material['sample']['title'])
            self.assertEqual(material['source'], self.plan['source'])
            self.assertEqual(material['blocks'][0]['paragraphs'][1]['p'], 2)
            self.assertIn('沈枝', str(material['blocks']))

    def test_model_never_sends_other_volumes_retries_or_saves_unverified_answers(self):
        raw = ('第一章 前卷\nPRIVATE_PREVIOUS_VOLUME\n第二章 本卷\nCURRENT_SELECTION\n'
               '第三章 后卷\nPRIVATE_LATER_VOLUME').encode()
        task = novel.prepare_bytes(self.job, raw, chapters=[2, 2])
        out = self.base / 'bad.json'
        with mock_text_model() as (seen, replies):
            for response in (None, 'INVALID_RESPONSE_SECRET', dict(self.plan, source='unrelated'),
                             dict(self.plan, source=task['source'], coverage=task['sample']['coverage'])):
                count = len(seen)
                replies.append(response)
                with self.assertRaises(rx.Invalid) as error:
                    novel.propose(self.job, consent=True, out=out)
                self.assertNotIn('INVALID_RESPONSE_SECRET', str(error.exception))
                self.assertNotIn('DO_NOT_PRINT_REMOTE_FAILURE', str(error.exception))
                self.assertEqual(len(seen), count + 1)
                self.assertFalse(out.exists())
            for _, _, body in seen:
                self.assertIn('CURRENT_SELECTION', str(body))
                for excluded in ('PRIVATE_PREVIOUS_VOLUME', 'PRIVATE_LATER_VOLUME', 'previousSource', 'series.json'):
                    self.assertNotIn(excluded, str(body))
            with patch.object(novel, 'MAX_REQUEST', 200):
                with self.assertRaisesRegex(rx.Invalid, '上限'):
                    novel.propose(self.job, consent=True, out=out)
            sample_path=chr(92).join(('C:', 'Users', 'fiction', 'private.txt'))
            for i, item in enumerate([sample_path, 'fixture-only']):
                job = self.base / ('private-' + str(i))
                novel.prepare_bytes(job, ('第一章 夹页\n' + item).encode())
                with self.assertRaisesRegex(rx.Invalid, '未发送'):
                    novel.propose(job, consent=True, out=out)
            self.assertEqual(len(seen), 4)
            self.assertFalse(out.exists())

    def test_cli_proposal_requires_explicit_consent_and_validates_before_writing(self):
        self.prepare()
        out = self.base / '小说方案.json'
        args = [sys.executable, '-B', '-S', ROOT / 'scripts/ruxiai.py', 'novel', 'propose', self.job, '--out', out]
        with mock_text_model() as (seen, replies):
            def invoke(*flags):
                return subprocess.run([*args, *flags], cwd=self.base, capture_output=True, timeout=25)
            self.assertEqual(invoke().returncode, 2)
            self.assertFalse(seen)
            changed = deepcopy(self.plan)
            changed['relations'][0]['refs'][0]['quote'] = '模型捏造的一句证词'
            replies.extend([changed, self.plan])
            failed = invoke('--consent')
            self.assertEqual(failed.returncode, 2)
            self.assertNotIn('捏造'.encode(), failed.stderr)
            self.assertFalse(out.exists())
            self.assertEqual(len(seen), 1)
            completed = invoke('--consent')
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(json.loads(completed.stdout)['reviewRequired'])
            self.assertNotIn('阿北'.encode(), completed.stdout)
            self.assertEqual(rx.decode(out.read_bytes()), self.plan)
            self.assertEqual(len(seen), 2)

    def test_cli_from_isolated_install_matches_checkout(self):
        env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
        env.update(PYTHONUTF8='1')
        def invoke(cli, *args):
            proc = subprocess.run([sys.executable, '-B', '-S', cli, *args], cwd=self.base,
                                  capture_output=True, env=env, timeout=25)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode('utf8', 'replace'))
            return json.loads(proc.stdout)
        source_cli = ROOT / 'scripts/ruxiai.py'
        result = invoke(source_cli, 'install-skill', '--host', 'codex', '--target', self.base)
        installed = self.base / result['path']
        self.assertTrue((installed / 'references/novel.md').is_file())
        cli = installed / 'scripts/ruxiai.py'
        info = invoke(cli, 'novel', 'inspect', '--source', SAMPLE)
        self.assertEqual(info, novel.inspect_bytes(SAMPLE.read_bytes()))
        task = invoke(cli, 'novel', 'prepare', self.job, '--source', SAMPLE)
        self.assertEqual(task['source'], self.plan['source'])
        self.assertFalse(task['network'])
        self.assertNotIn('阿北', str(task))
        self.assertEqual(invoke(cli, 'novel', 'read', self.job, '--chunk', '1'), novel.read_chunk(self.job, 1))
        result = invoke(cli, 'novel', 'build', self.job, '--plan', PLAN, '--out', self.out)
        self.assertFalse(result['published'])
        self.assertNotIn('阿北', str(result))
        self.assertEqual(invoke(source_cli, 'check', self.out)['format'], pack02.FMT)
        self.assertEqual(result['digest'], author.sha(pack02.encode02(rx.source(self.out))))


if __name__ == '__main__':
    unittest.main()
