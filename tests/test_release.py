"""No real environment markers, endpoints or credentials in these fixtures."""
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import check_public as public
import release_kit as release
from sync_notices import sync


class ReleaseTests(unittest.TestCase):
    def test_review_inventory_and_license_copies(self):
        self.assertEqual(set(release.KIT),public._ALLOWED)
        self.assertEqual(len(release.KIT),len(set(release.KIT)))
        sync(ROOT,check=True)
        for n in public.NOTICES:
            self.assertIn(n,release.WEB)
            self.assertIn('skills/ruxiai/'+n,release.SKILL)
            self.assertIn('skills/ruxiai-art/'+n,release.ART)
        addon=runpy.run_path(str(ROOT/'addons/dm/release.py'))
        with ZipFile(io.BytesIO(addon['archive']())) as z:
            for n in public.NOTICES:
                self.assertEqual(z.read('ruxiai-dm/'+n),(ROOT/n).read_bytes())
        for f in ['.claude-plugin/plugin.json','.antigravity-plugin/plugin.json']:
            self.assertEqual(json.loads((ROOT/f).read_bytes())['version'],release.VERSION)
        for folder in public.SKILL_DIRS:
            version=release.ADDON_VERSIONS.get(folder,release.VERSION)
            self.assertIn('version: "'+version+'"',(ROOT/folder/'SKILL.md').read_text('utf8'))

    def test_install_includes_license(self):
        from author import skills
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            install=skills(d,'codex')
            for filename in public.NOTICES:
                self.assertEqual((d/install['path']/filename).read_bytes(),(ROOT/filename).read_bytes())

    def test_missing_or_changed_notice_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            for filename in public.NOTICES:
                (root/filename).write_bytes((ROOT/filename).read_bytes())
            for name in public.SKILL_DIRS:
                (root/name).mkdir(parents=True)
            with self.assertRaises(ValueError):sync(root,check=True)
            sync(root)
            sync(root,check=True)
            (root/public.SKILL_DIRS[0]/'LICENSE').write_bytes(b'incomplete')
            with self.assertRaises(ValueError):sync(root,check=True)

    def test_external_private_terms_redacted_in_source_and_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy=Path(tmp).resolve()/'private.txt'
            marker='synthetic'+'-hidden'
            policy.write_text('# local only\n'+marker+'\n',encoding='utf8')
            root=policy.parent/'copy'
            (root/'demo').mkdir(parents=True)
            (root/'examples/novel').mkdir(parents=True)
            with patch.dict(os.environ,{'RUXIAI_RELEASE_DENYLIST':str(policy)}):
                for value in (marker.upper(),"'synthetic' + '-hidden'", "r'synthetic' r'-hidden'"):
                    (root/'README.md').write_text(value,'utf8')
                    with self.assertRaisesRegex(ValueError,'private release marker') as error:
                        public.check_files(root,['README.md'])
                    self.assertNotIn(marker,str(error.exception))
                plan='examples/novel/plan.json'
                (root/plan).write_text(json.dumps({'text':marker}).replace('synthetic',r'\u0073ynthetic'),'utf8')
                with self.assertRaisesRegex(ValueError,'private release marker'):
                    public.check_files(root,[plan])
                demo='demo/fog-harbor.ruxipack'
                with ZipFile(root/demo,'w') as z:
                    z.writestr('manifest.json','{"id":"example.fog-harbor"}')
                    z.writestr('host/story.json',json.dumps({'note':marker}))
                with self.assertRaisesRegex(ValueError,'private release marker'):
                    public.check_files(root,[demo])
                with self.assertRaisesRegex(ValueError,'external release policy'):
                    public.private_terms(policy.parent)
                policy.write_text('',encoding='utf8')
                with self.assertRaisesRegex(ValueError,'external release policy'):
                    public.check_files(root,['README.md'])

    def test_unapproved_contacts_and_origins(self):
        fixture='unreviewed.org'
        for value in ('hidden@'+fixture,'https://'+fixture+'/path'):
            with self.assertRaisesRegex(ValueError,'unreviewed') as err:public._scan(value)
            self.assertNotIn(value,str(err.exception))
        public._scan('anonymous@example.invalid https://example.test')

    def test_sample_paths_do_not_allow_substituting_an_unreviewed_story(self):
        fixtures = [n for n in release.KIT if n.startswith((
            'examples/', 'skills/ruxiai/assets/', 'addons/dm/skills/ruxiai-dm/assets/', 'demo/'))]
        self.assertTrue(all(n in public._PINNED for n in fixtures))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ['examples/novel/sample.txt','examples/signal-room/story.json',
                         'skills/ruxiai/assets/quickstart/story.json','examples/creator/feedback.json']:
                path=root/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text('{"story":"unreviewed sample"}',encoding='utf8')
                with self.assertRaisesRegex(ValueError,'unreviewed'):
                    public.check_files(root,[name])


if __name__=='__main__':
    unittest.main()
