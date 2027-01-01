"""Test the installed files only, from an unrelated directory without site packages."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]


class InstalledSkill(unittest.TestCase):
    def test_documented_playback_files_need_no_image_provider(self):
        base=ROOT/'skills/ruxiai'
        files=('ruxiai.py','commands.py','pack02.py','author.py','evidence.py','preview.html')
        instructions=(base/'references/production.md').read_text(encoding='utf8')
        self.assertIn('、'.join(files),instructions)
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'纯播放器'
            dest.mkdir()
            for name in files:
                shutil.copyfile(base/'scripts'/name,dest/name)
            shutil.copyfile(base/'scripts/mechanics.py',dest/'mechanics.py')
            shutil.copytree(base/'scripts/table',dest/'table')
            shutil.copyfile(ROOT/'demo/signal-room.ruxipack',dest/'demo.ruxipack')
            env={k:v for k,v in os.environ.items() if k not in ('PYTHONHOME','PYTHONPATH')}
            result=subprocess.run([sys.executable,'-B','-S','ruxiai.py','test','demo.ruxipack'],
                                  cwd=dest,env=env,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr.decode('utf8','replace')[:240])
            self.assertEqual([x['players'] for x in json.loads(result.stdout)],[1,2,3])

    def test_assignment_text_matches_room_size(self):
        sys.path.insert(0,str(ROOT/'skills/ruxiai/scripts'))
        import ruxiai
        from pack02 import Table
        pair=ruxiai.unpack(ROOT/'demo/signal-room.ruxipack')
        full=Table(pair,3)
        self.assertIn('只领一个',full.view(0)['role']['brief'])
        self.assertNotIn('兼角',full.view(0)['role']['brief'])
        self.assertIn('兼角',Table(pair,2).view(0)['role']['brief'])
        self.assertEqual(Table(pair,1).phase,'read')

    def test_help_in_utf8_even_when_windows_pipes_default_to_gbk(self):
        env={**os.environ,'PYTHONIOENCODING':'gbk','PYTHONUTF8':'0'}
        for cli in [ROOT/'scripts/ruxiai.py',ROOT/'skills/ruxiai/scripts/ruxiai.py']:
            r=subprocess.run([sys.executable,'-B','-S',str(cli),'--help'],env=env,
                             capture_output=True,check=True,timeout=15)
            self.assertIn('本地创作',r.stdout.decode('utf8'))

    def test_offline_install(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'空 白项目'
            root.mkdir()
            env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME')}
            env.update(PYTHONUTF8='1')
            def run(*args,ok=True):
                x=subprocess.run([sys.executable,'-B','-S',*args],cwd=root,env=env,capture_output=True,timeout=25)
                self.assertEqual(x.returncode==0,ok,x.stderr.decode('utf8','replace')[:240])
                return x.stdout.decode('utf8')
            setup=(ROOT/'scripts/ruxiai.py','install-skill','--target',root,'--host','codex')
            run(*setup,'--dry-run')
            self.assertFalse(list(root.iterdir()))
            result=json.loads(run(*setup))
            installed=root/result['path']
            self.assertTrue(all(not f.is_symlink() for f in installed.rglob('*')))
            skill=installed/'scripts/ruxiai.py'
            self.assertTrue(json.loads(run(skill,'selftest'))['ok'])
            run(skill,'example','首个作品')
            run(skill,'check','首个作品')
            run(skill,'pack','首个作品','--out','作品.ruxipack')
            out=json.loads(run(skill,'test','作品.ruxipack'))
            self.assertEqual([x['players'] for x in out],[1,2,3])
            deliberately_local=installed/'SKILL.md'
            deliberately_local.write_text('local changes',encoding='utf8')
            run(*setup,ok=False)
            self.assertEqual(deliberately_local.read_text(encoding='utf8'),'local changes')
            self.assertFalse((root/'scripts').exists())

    def test_example_does_not_drift(self):
        path=ROOT/'skills/ruxiai/assets/quickstart'
        for p in path.rglob('*'):
            if p.is_file():
                self.assertEqual(p.read_bytes(),(ROOT/'examples/signal-room'/p.relative_to(path)).read_bytes())
