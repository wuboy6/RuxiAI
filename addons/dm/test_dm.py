"""Run with python -B addons/dm/test_dm.py. Independent of the original release test list."""
import io
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'skills/ruxiai'
DM = HERE / 'skills/ruxiai-dm'
sys.path[:0] = [str(HERE), str(DM / 'scripts'), str(BASE / 'scripts')]
import release
import dm
import flow
import ruxiai as rx

SAMPLE = ROOT / 'demo/signal-room.ruxipack'


def read(path):
    return json.loads(path.read_bytes())


class Core(unittest.TestCase):
    def setUp(self):
        self.pair = rx.unpack(SAMPLE)
        example = read(DM / 'assets/signal-room.json')
        self.nodes = example['nodes']
        self.binding = example['base']
        self.assertEqual(dm.sha(SAMPLE.read_bytes()), self.binding['sha256'])

    def test_every_consent_combination(self):
        roles = ('watch', 'dock', 'engineer')
        for n in (1, 2, 3):
            seats = {r: i % n for i, r in enumerate(roles)}
            for states in itertools.product(('yes', 'no', 'silent', 'timeout'), repeat=3):
                s = flow.Session(self.nodes, seats)
                s.enter(1)
                with self.assertRaises(ValueError):
                    s.table('compare')
                for role, state in zip(roles, states):
                    i = seats[role]
                    with self.assertRaises(ValueError):
                        s.interview('interview', i + 1, role)
                    if state == 'timeout':
                        continue
                    text = s.disclosure('interview', i, role)
                    with self.assertRaises(ValueError):
                        s.confirm('interview', i, role, 'x', 'a different disclosure')
                    with self.assertRaises(ValueError):
                        s.confirm('interview', i, role, '', text)
                    note = '' if state == 'silent' else 'PRIVATE-' + role
                    s.confirm('interview', i, role, note, text if state == 'yes' else None)
                    with self.assertRaises(ValueError):
                        s.confirm('interview', i, role, 'duplicate')
                if 'timeout' in states:
                    self.assertEqual(s.released, {})
                s.enter(2)
                brief = s.table('compare')
                self.assertNotIn('PRIVATE-', str(brief))
                self.assertEqual(set(brief['claims']), {'interview.' + role for role, status in
                                 zip(roles, states) if status == 'yes'})
                self.assertEqual('compare_clocks' in brief['choices'], states[:2] == ('yes', 'yes'))
                self.assertEqual('compare_events' in brief['choices'], states[::2] == ('yes', 'yes'))
                watch = s.interview('revisit', seats['watch'], 'watch')
                self.assertNotIn('PRIVATE-engineer', str(watch))
                self.assertNotIn('PRIVATE-dock', str(watch))
                self.assertEqual('PRIVATE-watch' in str(watch), states[0] in ('yes', 'no'))
                with self.assertRaises(ValueError):
                    s.confirm('interview', 0, 'watch', 'late')
            fresh = flow.Session(self.nodes, seats)
            fresh.enter(2)
            self.assertEqual(fresh.table('compare')['claims'], {})

    def test_off_rejected_and_single_followup(self):
        s = flow.Session(self.nodes, {'watch': 0})
        s.enter(1)
        calls = []
        def provider(brief):
            calls.append(brief)
            return 'followup'
        args = ('interview', 0, 'watch', 'abc', provider)
        self.assertIsNone(s.followup(*args))
        self.assertFalse(calls)
        self.assertTrue(s.followup(*args, consent=True))
        self.assertIsNone(s.followup(*args, consent=True))
        self.assertEqual(len(calls), 1)
        brief = s.table('opening')
        self.assertIsNone(flow.choose(brief, lambda _: 'advance', consent=True))
        self.assertIsNone(flow.choose(brief, lambda _: 1 / 0, consent=True))
        self.assertEqual(flow.choose(brief, lambda _: 'default', consent=True), brief['choices']['default'])

    def test_bad_addon_always_optional(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'test.ruxidm'
            good = dm.companion(self.binding, self.nodes)
            for data in (None, b'junk', dm.encode(dict(good, base={})),
                         dm.encode(dict(good, policy=dict(flow.POLICY, optional=1))),
                         dm.encode(dict(good, nodes=[{'channel': 'table'}]))):
                if data:
                    file.write_bytes(data)
                self.assertEqual(dm.optional(rx, file, self.pair, self.binding, enabled=True), [])
            file.write_bytes(dm.encode(good))
            self.assertEqual(dm.optional(rx, file, self.pair, self.binding), [])
            self.assertEqual(dm.optional(rx, file, self.pair, self.binding, enabled=True), self.nodes)

    def test_declarations_cannot_drive_base_or_read_future(self):
        for change in ({'act': 0}, {'act': 3}, {'act': True}, {'channel': 'raw'},
                       {'recall': ['interview']}, {'modelUrl': 'bad'}, {'task': ''},
                       {'required': True}, {'unlock': 'truth'}, {'trigger': 'vote'}):
            with self.assertRaises(ValueError):
                flow.validate([dict(self.nodes[0], **change)], self.pair)
        n = self.nodes[2]
        n['options']['default']['needs'] = ['interview.watch']
        with self.assertRaises(ValueError):
            flow.validate(self.nodes, self.pair)


class Installed(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name) / '独立 安装'
        self.cwd.mkdir()
        self.installed = self.cwd / '.agents/skills'
        self.original = self.installed / 'ruxiai/scripts/ruxiai.py'
        self.cli = self.installed / 'ruxiai-dm/scripts/dm.py'
        self.work = self.cwd / '单独的增强'
        self.pack = self.cwd / '作品.ruxipack'
        self.addon = self.work / 'upgrade.ruxidm'
        with zipfile.ZipFile(io.BytesIO(release.archive())) as archive:
            archive.extractall(self.installed)
        self.cmd(self.cli, 'prepare', self.pack, '--work', self.work, fail=True)
        self.assertFalse(self.work.exists())
        self.cmd(BASE / 'scripts/ruxiai.py', 'install-skill', '--host', 'codex', '--target', self.cwd)
        self.cmd(self.original, 'example', '原工程')
        self.cmd(self.original, 'pack', '原工程', '--out', self.pack)
        self.assertEqual(self.pack.read_bytes(), SAMPLE.read_bytes())

    def cmd(self, *args, fail=False):
        p = subprocess.run([sys.executable, '-B', '-S', *args], cwd=self.cwd,
                           timeout=40, capture_output=True)
        self.assertEqual(p.returncode == 0, not fail, p.stderr.decode('utf8', 'replace')[:300])
        return p.stdout

    def test_separate_cli_roundtrip(self):
        before = self.cmd(self.original, 'test', self.pack)
        self.cmd(self.cli, 'prepare', self.pack, '--work', self.work, '--example')
        self.cmd(self.cli, 'build', self.pack, '--work', self.work)
        contents = self.addon.read_bytes()
        self.cmd(self.cli, 'build', self.pack, '--work', self.work, fail=True)
        self.assertEqual(contents, self.addon.read_bytes())
        self.cmd(self.cli, 'verify', self.pack, '--addon', self.addon)
        preview = (self.cli, 'brief', self.pack, '--addon', self.addon, '--node', 'compare')
        self.assertEqual(set(json.loads(self.cmd(*preview))['choices']), {'default'})
        both = self.cmd(*preview, '--simulate-release', 'interview.watch', '--simulate-release', 'interview.dock')
        self.assertEqual(set(json.loads(both)['choices']), {'default', 'compare_clocks'})
        self.cmd(*preview, '--simulate-release', 'other.role', fail=True)
        self.assertEqual(before, self.cmd(self.original, 'test', self.pack))
        self.assertEqual(self.pack.read_bytes(), SAMPLE.read_bytes())

    def test_gate_and_same_id_changed_package(self):
        opts = ('--work', self.work)
        self.cmd(self.cli, 'build', self.pack, *opts, fail=True)
        self.cmd(self.cli, 'prepare', self.pack, '--work', self.cwd/'原工程'/'dm', fail=True)
        bad = self.cwd / 'bad.ruxipack'
        bad.write_bytes(b'PK\x03\x04')
        self.cmd(self.cli, 'prepare', bad, *opts, fail=True)
        self.assertFalse(self.work.exists())
        self.cmd(self.cli, 'prepare', self.pack, *opts, '--example')
        story = self.cwd / '原工程/story.json'
        s = read(story)
        s['acts'][0]['title'] += ' · 改'
        story.write_bytes(dm.encode(s))
        changed = self.cwd / '同一作品另一个包.ruxipack'
        self.cmd(self.original, 'pack', '原工程', '--out', changed)
        self.cmd(self.cli, 'build', changed, *opts, fail=True)
        self.assertFalse(self.addon.exists())
        self.cmd(self.cli, 'build', self.pack, *opts)
        self.cmd(self.cli, 'verify', changed, '--addon', self.addon, fail=True)


if __name__ == '__main__':
    unittest.main()
