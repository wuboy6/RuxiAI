"""Offline release checks. Synthetic markers are assembled only in memory."""
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import check_public as public


class PublicFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.marker = 'synthetic-' + 'x' * 24

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())

    def reject(self, name, reason=None):
        with self.assertRaises(ValueError) as error:
            public.check_files(self.root, [name])
        self.assertNotIn(self.marker, str(error.exception))
        if reason:
            self.assertIn(reason, str(error.exception))

    def test_current_public_examples_and_checker(self):
        names = ['README.md', '.gitignore', 'tools/check_public.py', 'tests/test_public_check.py',
                 'skills/ruxiai/scripts/image_providers.py', 'site03/host.py',
                 'docs/01-副本流通协议.md', 'docs/09-自托管组局.md', *public._PINNED]
        self.assertEqual(public.check_files(ROOT, iter(names)), len(names))

    def test_local_play_and_optional_provider_are_allowed(self):
        self.write('README.md', 'http://localhost:8080 http://192.168.1.42:9000 '
                   'http://127.0.0.1:8188 https://api.example.org/v1 '
                   'Authorization: Bearer <token> 个人局域网、公网平台、计费范围说明')
        self.write('site03/adviser.py', "api_key = os.environ['RUXIAI_DM_KEY']\n"
                   "token = session_token\nheaders = {'Authorization': 'Bearer ' + token}")
        self.assertEqual(public.check_files(self.root, ['README.md', 'site03/adviser.py']), 2)

    def test_paths_are_exact_and_unapproved_names_are_redacted(self):
        self.write('README.md', 'open')
        for name in ('.env', '.git/config', 'private/notes.md', 'records/db.sqlite', 'inbox/book.pdf',
                     'site03/billing.py', 'site03/ops/deploy.sh', 'tools/' + self.marker + '.py',
                     'demo/my-book.ruxipack', 'examples/post/private/story.json', 'output/notes.png',
                     'docs/../README.md', '/README.md', r'docs\..\README.md', 'README.md:copy',
                     str(self.root / 'README.md'), './README.md', 'readme.md'):
            self.reject(name, 'Unapproved path')
        for paths in ([], ['README.md', 'README.md']):
            with self.assertRaises(ValueError):
                public.check_files(self.root, paths)

    def test_missing_malformed_and_oversized_files_fail_closed(self):
        self.reject('README.md', 'unreadable')
        for data in (b'\xff', b'binary\x00file'):
            self.write('README.md', data)
            self.reject('README.md')
        self.write('README.md', 'large')
        with patch.object(public, 'MAX_FILE', 4):
            self.reject('README.md', 'limit')
        for data in ('{', '{"name":1,"name":2}'):
            self.write('examples/post/story.json', data)
            self.reject('examples/post/story.json')

    def test_link_in_parent_or_final_component(self):
        target = self.root / 'scratch'
        target.mkdir()
        (target / 'host.py').write_bytes(b'public')
        try:
            (self.root / 'site03').symlink_to(target, target_is_directory=True)
            (self.root / 'README.md').symlink_to(target / 'host.py')
        except OSError:
            self.skipTest('The host does not permit creation of symlinks')
        self.reject('site03/host.py', 'link')
        self.reject('README.md', 'link')

    def test_windows_directory_reparse_point(self):
        self.write('site03/host.py', 'safe')
        original = Path.lstat

        def reparse(path):
            if path == self.root / 'site03':
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return original(path)

        with patch.object(Path, 'lstat', reparse):
            self.reject('site03/host.py', 'reparse')

    def test_sensitive_text_never_echoes_values(self):
        for text in ('sk-' + self.marker, 'ghp_' + 'x' * 24, 'Bearer ' + self.marker,
                     'api_key' + ' = ' + repr(self.marker), 'RUXIAI_TEXT_KEY' + '=' + self.marker,
                     'postgresql://' + 'user:' + self.marker + '@localhost',
                     '-----BEGIN ' + 'OPENSSH PRIVATE KEY-----',
                     'https://' + self.marker + '.org', 'C:' + '/Users/' + self.marker + '/note',
                     '/home' + '/' + self.marker + '/note', 'E:' + '\\Projects\\' + self.marker,
                     'import ' + 'stripe', '/api/' + 'billing/jobs'):
            self.write('README.md', text)
            self.reject('README.md')

    def test_json_checks_decoded_strings_and_companion(self):
        escaped = json.dumps({'note': 'sk-' + self.marker}).replace('sk-', r'\u0073k-')
        for name in ('examples/post/story.json', 'demo/signal-room.ruxidm'):
            self.write(name, escaped)
            self.reject(name, 'credential')
        self.write('demo/signal-room.ruxidm', '{"base":{"id":"example.other"}}')
        self.reject('demo/signal-room.ruxidm', 'companion')

    def test_unreviewed_image_replacement(self):
        name = 'examples/signal-room/media/clock.webp'
        self.write(name, (ROOT / 'examples/signal-room/media/compare.webp').read_bytes())
        self.reject(name, 'unreviewed')

    def test_demo_contents_checked_before_digest(self):
        name = 'demo/fog-harbor.ruxipack'

        def check(changes, reason):
            members = {'manifest.json': '{"id":"example.fog-harbor"}', 'host/story.json': '{}'}
            members.update(changes)
            output = io.BytesIO()
            with zipfile.ZipFile(output, 'w') as archive:
                for member, value in members.items():
                    archive.writestr(member, value)
            self.write(name, output.getvalue())
            self.reject(name, reason)

        check({'../' + self.marker: 'private'}, 'members')
        check({'host/story.json': json.dumps({'password': self.marker})}, 'literal secret')
        check({'manifest.json': json.dumps({'id': 'example.fog-harbor', 'note': 'sk-' + self.marker})},
              'credential')
        check({'manifest.json': '{"id":"example.other"}'}, 'incorrect')
        check({}, 'unreviewed')
        self.write(name, b'not an archive')
        self.reject(name, 'malformed')

    def test_cli_without_git_checks_whole_unpacked_tree(self):
        def run(*args):
            return subprocess.run([sys.executable, '-B', '-S', str(ROOT / 'tools/check_public.py'),
                                   '--root', str(self.root), *args], capture_output=True, timeout=10)

        self.write('README.md', 'hello')
        self.assertEqual(run('--tree').returncode, 0)
        self.write('private/' + self.marker, 'private')
        self.assertEqual(run('README.md').returncode, 0)
        result = run('--tree')
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(self.marker.encode(), result.stderr + result.stdout)


if __name__ == '__main__':
    unittest.main()
