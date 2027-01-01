"""Loopback-only Studio adaptation with original, disposable fiction."""
from copy import deepcopy
import io
import json
import os
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import quote
import zipfile

from test_site03 import ROOT, request, scratch
from test_novel import mock_text_model
from studio import Studio
import novel
from store import Problem
import ruxiai as rx


SAMPLE = ROOT / 'examples/novel'
HEADERS = {'X-Ruxi-Studio': '1'}


class NovelStudioChecks(unittest.TestCase):
    def setUp(self):
        ctx = scratch(False)
        self.site = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.api = self.site.studio.call
        self.original = self.api(dict(op='new', title='另一个故事'))['key']
        self.previous = self.api(dict(op='open', key=self.original))

    def upload(self, op, raw, **fields):
        params = dict(op=op, key=self.original, etag=self.previous['etag'], **fields)
        headers = {**HEADERS, 'X-Ruxi-Upload': quote(json.dumps(params))}
        return request(self.site, '/studio/api', raw, headers=headers)

    def test_chapter_selection_and_local_http_boundary(self):
        txt = '第一章 送别\n他仍在等上次的回信。\n第二章 新雨\n胡同里响起卖花声。'.encode('gb18030')
        code, data = self.upload('novelInspect', txt)
        self.assertEqual(code, 200)
        self.assertEqual(data['encoding'], 'gb18030')
        self.assertEqual([i['number'] for i in data['chapters']], [1, 2])
        self.assertNotIn('卖花声', str(data))
        self.assertEqual(self.api(dict(op='novelList'))['jobs'], [])
        self.assertEqual(self.upload('novelPrepare', txt, chapters=[2, 2], title='小巷', authorized=True)[0], 400)
        code, info = self.upload('novelPrepare', txt, chapters=[2, 2], title='小巷', authorized=True, excerpt=True)
        self.assertEqual(code, 200)
        self.assertEqual(info['stats']['chapters'], 1)
        self.assertEqual(info['coverage']['kind'], 'excerpt')
        self.assertNotIn('卖花声', str(self.api(dict(op='novelList'))))
        job = info['job']
        task = dict(op='novelTask', job=job)
        self.assertEqual(request(self.site, '/studio/api', task, headers=HEADERS)[0], 403)
        code, body = request(self.site, '/studio/api', dict(task, allowText=True), headers=HEADERS)
        self.assertEqual(code, 200)
        exported = rx.decode(body)
        self.assertEqual(exported['blocks'][0]['chapter'], 2)
        self.assertIn('卖花声', str(exported))
        self.assertNotIn('送别', str(exported))
        self.assertNotIn('回信', str(exported))
        for url in ('/studio-novel.css', '/studio-novel.js'):
            self.assertEqual(request(self.site, url)[0], 200)
        self.assertEqual(request(self.site, '/studio/api', dict(task, allowText=True))[0], 403)
        self.assertEqual(request(self.site, '/studio/api', dict(task, allowText=True),
                                 headers={**HEADERS, 'Origin': 'http://invalid.test'})[0], 403)
        with patch('host.private', return_value=True), patch.object(self.site, 'local', False):
            for url in ('/studio-novel.css', '/studio-novel.js'):
                self.assertEqual(request(self.site, url)[0], 403)
            self.assertEqual(self.upload('novelInspect', txt)[0], 403)
            self.assertEqual(request(self.site, '/studio/api', dict(task, allowText=True), headers=HEADERS)[0], 403)

    def test_failed_import_keeps_previous_plan_and_rejects_stale_confirmation(self):
        raw = (SAMPLE / 'sample.txt').read_bytes()
        code, item = self.upload('novelPrepare', raw, chapters=[1, 2], title='渡船', authorized=True)
        self.assertEqual(code, 200)
        job = item['job']
        source = rx.decode(self.api(dict(op='novelTask', job=job, allowText=True))[0])
        plan = rx.decode((SAMPLE / 'plan.json').read_bytes())
        plan['source'] = source['source']
        args = dict(job=job, review=True)
        self.assertEqual(self.upload('novelPreview', rx.encode(plan), job=job)[0], 403)
        self.assertEqual(self.upload('novelPreview', rx.encode(source), **args)[0], 400)
        code, good = self.upload('novelPreview', rx.encode(plan), **args)
        self.assertEqual(code, 200)
        self.assertTrue(self.api(dict(op='novelList'))['jobs'][0]['hasPlan'])
        self.assertEqual(good['report']['roles'][1]['aliases'], ['阿北'])
        self.assertEqual(good['report']['relations'][0]['refs'][0]['p'], 3)
        wrong = deepcopy(plan)
        wrong['relations'][0]['refs'][0]['quote'] = '原文中没有这一句。'
        self.assertEqual(self.upload('novelPreview', rx.encode(wrong), **args)[0], 400)
        self.assertEqual(self.api(dict(op='novelReview', **args)), good)
        with self.assertRaises(Problem):
            self.api(dict(op='novelReview', job=job))
        code, newer = self.upload('novelPreview', rx.encode(dict(plan, title='新版本')), **args)
        self.assertEqual(code, 200)
        self.assertNotEqual(good['ticket'], newer['ticket'])
        with self.assertRaises(Problem) as stale:
            self.api(dict(op='novelBuild', ticket=good['ticket'], confirmed=True, **args))
        self.assertEqual(stale.exception.status, 409)
        self.assertEqual(len(self.api(dict(op='list'))['projects']), 1)
        self.assertEqual(self.api(dict(op='open', key=self.original)), self.previous)

    def test_example_creates_independent_reviewable_playable_copy(self):
        with self.assertRaises(Problem):
            self.api(dict(op='novelExample'))
        example = self.api(dict(op='novelExample', review=True))
        commit = dict(op='novelBuild', key=self.original, job=example['info']['job'], ticket=example['ticket'],
                      review=True, confirmed=True)
        with self.assertRaises(Problem):
            self.api(dict(commit, confirmed=False))
        key = self.api(commit)['project']
        self.assertNotEqual(key, self.original)
        self.assertEqual(self.api(dict(op='open', key=self.original)), self.previous)
        data = self.api(dict(op='open', key=key))
        self.assertEqual(set(data['novel']), {'stats', 'routes'})
        self.assertEqual(data['issues'][0]['tab'], 'novel')
        self.assertNotIn('阿北', str(data))
        save = dict(op='save', key=key, etag=data['etag'], story=data['story'], meta=data['meta'],
                    details=dict(data['details'], novelChecked=True))
        with self.assertRaises(Problem) as blocked:
            self.api(save)
        self.assertEqual(blocked.exception.status, 403)
        with self.assertRaises(Problem):
            self.api(dict(op='verify', key=key, etag=data['etag'], confirmed=True))
        review = self.api(dict(op='open', key=key, review=True))
        self.assertEqual(review['novel'], example['report'])
        version = self.api(dict(save, story=review['story'], review=True))['etag']
        preview = dict(op='preview', key=key, etag=version, act=1, players=2)
        self.assertNotIn('渡资', str(self.api(dict(preview, role='shen'))))
        gu = self.api(dict(preview, role='gu'))
        self.assertIn('渡资', str(gu))
        self.assertNotIn('欠款已经结清', str(gu))
        self.assertNotIn('阿北', str(gu))
        verify = dict(op='verify', key=key, etag=version, confirmed=True)
        passed = self.api(verify)
        self.assertEqual({r['players'] for r in passed['routes']}, {1, 2})
        package = self.api(dict(verify, op='export', sha=passed['sha']))[0]
        with zipfile.ZipFile(io.BytesIO(package)) as z:
            self.assertEqual(set(z.namelist()), {'manifest.json', 'host/story.json'})
            self.assertNotIn('阿北', z.read('host/story.json').decode())
        self.assertEqual(self.site.store.catalog()['items'], [])
        self.api(dict(verify, op='install', sha=passed['sha']))
        self.assertEqual(len(self.site.store.catalog()['items']), 1)

    def test_front_matter_and_non_player_evidence(self):
        raw = (SAMPLE / 'sample.txt').read_bytes() + '\n顾北的姐姐张芸也住在渡口。'.encode()
        code, info = self.upload('novelPrepare', raw, title='渡口　续篇', chapters=[1, 2], authorized=True)
        self.assertEqual(code, 200)
        job = info['job']
        task = rx.decode(self.api(dict(op='novelTask', job=job, allowText=True))[0])
        plan = rx.decode((SAMPLE / 'plan.json').read_bytes())
        refs = [dict(p=9, quote='顾北的姐姐张芸')]
        plan.update(source=task['source'], npcs=[dict(id='zhang', name='张芸', aliases=[], refs=refs)])
        plan['relations'].append(dict(left='gu', right='zhang', basis='姐姐', note='张芸是你的姐姐。',
                                      refs=refs, act=2, scope='gu'))
        code, result = self.upload('novelPreview', rx.encode(plan), job=job, review=True)
        self.assertEqual(code, 200)
        report = result['report']
        self.assertEqual(report['stats']['npcs'], 1)
        self.assertEqual(report['stats']['players'], [1, 2])
        self.assertEqual(report['npcs'][0]['refs'], refs)
        self.assertIn('张芸是你的姐姐。', [item['text'] for item in report['materials']])
        plan['relations'][-1]['scope'] = 'zhang'
        self.assertEqual(self.upload('novelPreview', rx.encode(plan), job=job, review=True)[0], 400)
        txt = '书前说明\n第一章 灯火\n有人走近。\n第章 归来\n后来者是张芸。'.encode()
        code, data = self.upload('novelInspect', txt)
        self.assertEqual(code, 200)
        self.assertEqual([c['number'] for c in data['chapters']], [0, 1, 2])
        self.assertTrue(data['chapters'][-1]['missingNumber'])
        self.assertEqual(data['stats']['chapters'], 2)

    def test_opening_continuation_and_private_reading_notes(self):
        raw = ('序章 船影\n沈枝说，今日守桥的人是顾北。\n' +
               '\n'.join(f'第{i}章 第{i}座桥\n沈枝问顾北是否认出桥上的第{i}盏灯。\n顾北看向沈枝。'
                         for i in range(1, 26))).encode()
        code, book = self.upload('novelInspect', raw)
        self.assertEqual(code, 200)
        self.assertEqual(book['opening']['chapters'], [0, 12])
        self.assertEqual(book['openingStart'], 0)
        self.assertEqual(len(book['volumes']), 3)
        params = dict(title='桥上', authorized=True)
        self.assertEqual(self.upload('novelPrepare', raw, chapters=[1, 12], **params)[0], 400)
        code, first = self.upload('novelPrepare', raw, **params)
        self.assertEqual(code, 200)
        self.assertEqual(first['coverage']['kind'], 'opening')
        self.assertEqual(first['coverage']['openingP'], 2)
        self.assertEqual(first['chapters'], [0, 12])
        first_job = first['job']
        task = rx.decode(self.api(dict(op='novelTask', job=first_job, allowText=True))[0])
        self.assertIn('今日守桥', str(task))
        self.assertNotIn('第13座桥', str(task))
        self.assertNotIn('沈枝', str(self.api(dict(op='novelList'))))
        with self.assertRaises(Problem) as hidden:
            self.api(dict(op='novelGuide', job=first_job))
        self.assertEqual(hidden.exception.status, 403)
        notes = self.api(dict(op='novelGuide', job=first_job, review=True))
        self.assertGreater(notes['counts']['outline'], 6)
        self.assertEqual(len(notes['outline']), 6)
        self.assertNotIn('第13座桥', str(notes))
        self.assertEqual(self.upload('novelPrepare', raw + b'!', previous=first_job, **params)[0], 400)
        self.assertEqual(self.upload('novelPrepare', raw, previous=first_job, chapters=[21, 25], **params)[0], 400)
        code, second = self.upload('novelPrepare', raw, previous=first_job, **params)
        self.assertEqual(code, 200)
        self.assertEqual(second['coverage']['kind'], 'continuation')
        self.assertEqual(second['coverage']['start'], first['coverage']['end'] + 1)
        self.assertEqual(second['chapters'], first['coverage']['next'])
        self.assertEqual(second['chapters'], [13, 24])
        code, third = self.upload('novelPrepare', raw, previous=second['job'], **params)
        self.assertEqual(code, 200)
        self.assertEqual(third['chapters'], [25, 25])
        self.assertIsNone(third['coverage']['next'])
        self.assertEqual(self.upload('novelPrepare', raw, previous=third['job'], **params)[0], 400)
        self.assertEqual(len(self.api(dict(op='novelList'))['jobs']), 3)

    def test_review_timeline_and_final_branch_isolation(self):
        raw = (SAMPLE / 'sample.txt').read_bytes() + '\n第三章 再次渡河\n第二次醒来，沈枝又回到了渡口。顾北仍在等她。'.encode()
        code, job = self.upload('novelPrepare', raw, title='分叉的渡口', authorized=True)
        self.assertEqual(code, 200)
        args = dict(job=job['job'], review=True)
        plan = rx.decode((SAMPLE / 'plan.json').read_bytes())
        task = rx.decode(self.api(dict(op='novelTask', job=job['job'], allowText=True))[0])
        plan.update(source=task['source'], coverage=task['sample']['coverage'])
        refs = [dict(p=10, quote='第二次醒来，沈枝又回到了渡口')]
        plan['timeline'].append(dict(id='again', kind='loop', cycle=2, known=3, scope='table', when='再次醒来',
                                     note='渡船重新靠岸，两人回到上次交接的地点。', refs=refs))
        plan['acts'].append(dict(title='回到窗前', text='说说上一趟船的记号。', minutes=3, questions=['还记得谁的筹？'],
                                 hints=[], refs=refs, handouts=[]))
        echo = '边缘的触感还在，旧缺口仍是辨认左筹的关键。'
        options = plan['acts'][0]['decision']['options']
        options[0]['echo'] = dict(act=3, text=echo, refs=refs)
        skipped = deepcopy(plan)
        skipped['acts'][0]['refs'] = skipped['acts'][1]['refs']
        self.assertEqual(self.upload('novelPreview', rx.encode(skipped), **args)[0], 400)
        final = plan.pop('finale')
        plan.update(choices=[dict(id='east', label='走东岸'), dict(id='west', label='走西岸')], ballot='plurality')
        plan['endings'] = {key: dict(final, title=label, text=label + '。' + final['text'])
                           for key, label in [('east', '东岸重逢'), ('west', '西岸分别'), ('split', '仍在码头')]}
        change = plan['relations'][1]
        change['ending'] = 'east'
        code, preview = self.upload('novelPreview', rx.encode(plan), **args)
        self.assertEqual(code, 200, preview)
        report = preview['report']
        self.assertEqual(report['coverage']['openingP'], 2)
        self.assertEqual(report['timeline'][0]['kind'], 'flashback')
        self.assertEqual(report['timeline'][-1]['cycle'], 2)
        self.assertEqual(report['relations'][1]['previous'], 'relation1')
        self.assertEqual(report['acts'][0]['decision']['options'][0]['label'],
                         plan['acts'][0]['decision']['options'][0]['label'])
        self.assertEqual({x['ending'] for x in report['materials'] if x['text'] == change['note']}, {'east'})
        self.assertEqual(report['ballot'], 'plurality')
        created = self.api(dict(op='novelBuild', ticket=preview['ticket'], confirmed=True, **args))
        view = self.api(dict(op='open', key=created['project']))
        self.assertNotIn('西岸分别', str(view))
        self.assertNotIn('timeline', view['novel'])
        self.assertNotIn('text', view['story']['acts'][0]['decision']['options'][0])
        self.assertNotIn(echo, str(view))
        trial = dict(op='preview', key=view['key'], etag=view['etag'], review=True, players=2, role='shen')
        def play(stage, option):
            return self.api(dict(trial, act=stage, decisions={'1': options[option]['id']}))
        self.assertNotIn(echo, str(play(2, 0)))
        self.assertIn(echo, str(play(3, 0)))
        self.assertNotIn(echo, str(play(3, 1)))
        self.assertNotIn(options[0]['text'], str(play(3, 1)))
        full = self.api(dict(op='open', key=created['project'], review=True))
        self.assertEqual(full['novel'], report)
        saved = self.api(dict(op='save', key=full['key'], review=True, etag=full['etag'], story=full['story'],
                              meta=full['meta'], details=dict(full['details'], novelChecked=True)))
        self.assertEqual(saved['issues'], [])
        passed = self.api(dict(op='verify', key=full['key'], etag=saved['etag'], confirmed=True))
        self.assertTrue(all(r['phase'] == 'end' for r in passed['routes']))

    def model_job(self):
        raw = (SAMPLE / 'sample.txt').read_bytes() + '\n第三章 次日\nUNSELECTED_SOURCE'.encode()
        job = self.api(dict(op='novelPrepare', authorized=True, title='PRIVATE_FILENAME', chapters=[1, 2]), raw)
        task = rx.decode(self.api(dict(op='novelTask', job=job['job'], allowText=True))[0])
        plan = rx.decode((SAMPLE / 'plan.json').read_bytes())
        plan.update(source=task['source'], coverage=task['sample']['coverage'])
        return job['job'], plan

    def model_done(self, job):
        for _ in range(250):
            data = self.api(dict(op='novelModelStatus', job=job))
            if data['state'] != 'working':
                return data
            time.sleep(.02)
        self.fail('本机模拟模型未结束')

    def test_model_requires_scoped_consent_and_only_returns_a_draft_for_review(self):
        job, plan = self.model_job()
        state = dict(op='novelModelStatus', job=job)
        with patch.dict(os.environ, dict(RUXIAI_TEXT_BASE='', RUXIAI_TEXT_MODEL='', RUXIAI_TEXT_KEY='')):
            self.assertEqual(self.api(state), dict(state='disabled'))
            with self.assertRaises(Problem):
                self.api(dict(op='novelPropose', job=job, consent=True))
        with mock_text_model() as (seen, replies):
            info = self.api(state)
            self.assertEqual(info['state'], 'available')
            self.assertEqual(info['chapters'], [1, 2])
            self.assertEqual(info['model'], 'fiction-only')
            self.assertTrue(info['origin'].startswith('http://127.0.0.1:'))
            self.assertNotIn('fixture-only', str(info))
            send = dict(op='novelPropose', job=job, ticket=info['ticket'], consent=True)
            for wrong in (False, 1, None, 'true'):
                with self.assertRaises(Problem):
                    self.api(dict(send, consent=wrong))
            with patch.dict(os.environ, {'RUXIAI_TEXT_MODEL': 'different-recipient'}):
                with self.assertRaises(Problem):
                    self.api(send)
            with patch.dict(os.environ, {'RUXIAI_TEXT_BASE': info['origin'] + '/other'}):
                with self.assertRaises(Problem):
                    self.api(send)
            with self.assertRaises(Problem):
                self.api(dict(send, ticket='wrong'))
            self.assertFalse(seen)
            replies.append(plan)
            self.assertEqual(self.api(send)['state'], 'working')
            self.api(send)
            self.assertEqual(self.model_done(job), dict(state='ready'))
            self.assertEqual(Studio(self.site.studio.folder.parent, self.site.store).call(send), dict(state='ready'))
            self.assertEqual(len(seen), 1)
            self.assertIn('两枚铜筹', str(seen[0][2]))
            for secret in ('UNSELECTED_SOURCE', 'PRIVATE_FILENAME', 'fixture-only'):
                self.assertNotIn(secret, str(seen[0][2]))
            self.assertEqual(len(self.api(dict(op='list'))['projects']), 1)
            self.assertEqual(self.site.store.catalog()['items'], [])
            with self.assertRaises(Problem):
                self.api(dict(op='novelReview', job=job, modelPlan=True))
            item = self.api(dict(op='novelReview', job=job, review=True, modelPlan=True))
            self.assertEqual(item['title'], plan['title'])
            self.assertTrue(item['modelPlan'])
            self.assertEqual(len(self.api(dict(op='list'))['projects']), 1)
            approved = self.api(dict(op='novelBuild', job=job, review=True, modelPlan=True,
                                     ticket=item['ticket'], confirmed=True))
            self.assertNotEqual(self.original, approved['project'])
            self.assertEqual(self.api(dict(op='open', key=self.original)), self.previous)
            self.assertEqual(len(seen), 1)

    def test_model_does_not_block_manual_import_or_overwrite_it(self):
        job, plan = self.model_job()
        waiting, release = threading.Event(), threading.Event()
        propose = novel.propose

        def delayed(*args, **kwargs):
            answer = propose(*args, **kwargs)
            waiting.set()
            if not release.wait(8):
                raise TimeoutError('Studio blocked')
            return answer

        with mock_text_model() as (seen, replies), patch.object(novel, 'propose', delayed):
            replies.append(plan)
            info = self.api(dict(op='novelModelStatus', job=job))
            send = dict(op='novelPropose', job=job, ticket=info['ticket'], consent=True)
            try:
                self.assertEqual(self.api(send)['state'], 'working')
                self.assertTrue(waiting.wait(5))
                self.assertEqual(self.api(dict(op='open', key=self.original)), self.previous)
                self.assertEqual(self.api(send)['state'], 'working')
                restarted = Studio(self.site.studio.folder.parent, self.site.store)
                self.assertEqual(restarted.call(send), dict(state='interrupted'))
                newer = dict(plan, title='作者的手工版本')
                self.assertEqual(self.upload('novelPreview', rx.encode(newer), job=job, review=True)[0], 200)
            finally:
                release.set()
            self.assertEqual(self.model_done(job), dict(state='changed'))
            self.assertEqual(self.api(dict(op='novelReview', job=job, review=True))['title'], newer['title'])
            self.assertEqual(len(seen), 1)

    def test_model_failure_never_retries_or_echoes_the_provider(self):
        job, _ = self.model_job()
        with mock_text_model() as (seen, replies):
            replies.append('INVALID_PROVIDER_BODY')
            info = self.api(dict(op='novelModelStatus', job=job))
            send = dict(op='novelPropose', job=job, ticket=info['ticket'], consent=True)
            self.api(send)
            self.assertEqual(self.model_done(job), dict(state='failed'))
            self.assertEqual(self.api(send), dict(state='failed'))
            self.assertEqual(Studio(self.site.studio.folder.parent, self.site.store).call(send), dict(state='failed'))
            self.assertEqual(len(seen), 1)
            self.assertFalse(self.api(dict(op='novelList'))['jobs'][0]['hasPlan'])

    def test_model_timeout_and_damaged_reservation_fail_closed(self):
        job, _ = self.model_job()
        with mock_text_model() as (seen, _), patch.object(novel, 'propose', side_effect=TimeoutError) as blocked:
            info = self.api(dict(op='novelModelStatus', job=job))
            send = dict(op='novelPropose', job=job, ticket=info['ticket'], consent=True)
            self.api(send)
            self.assertEqual(self.model_done(job), dict(state='failed'))
            self.assertEqual(self.api(send), dict(state='failed'))
            marker = self.site.studio.folder / '.novels' / job / 'private/novel/studio-model.json'
            marker.write_bytes(b'{"request":')
            self.assertEqual(self.api(send), dict(state='interrupted'))
            self.assertEqual(blocked.call_count, 1)
            self.assertEqual(seen, [])

    def test_invalid_job_and_range_leave_no_draft(self):
        for invalid in ('../' + self.original, self.original, [], None):
            with self.assertRaises(Problem):
                self.api(dict(op='novelTask', job=invalid, allowText=True))
        raw = '第一章 山行\n竹影过窗。'.encode()
        for value in ([1, 2], [2, 1], [True, 1], [1], [-1, 1]):
            self.assertEqual(self.upload('novelPrepare', raw, title='近山', chapters=value, authorized=True)[0], 400)
        self.assertEqual(self.upload('novelPrepare', raw, title='近山', chapters=[1, 1])[0], 400)
        self.assertEqual(self.api(dict(op='novelList'))['jobs'], [])
        self.assertEqual(self.api(dict(op='open', key=self.original)), self.previous)


if __name__ == '__main__':
    unittest.main()
