"""Exercise actual installs only in temporary projects. Add --npx to test the external skills CLI."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
MANIFEST = json.loads((ROOT/'package.json').read_bytes())
SOURCES = {'ruxiai':'skills/ruxiai','ruxiai-art':'skills/ruxiai-art',
           'ruxiai-dm':'addons/dm/skills/ruxiai-dm','ruxiai-revise':'addons/revise/skills/ruxiai-revise'}
CLI = ROOT/'scripts/ruxiai-skills.mjs'


class Catalog(unittest.TestCase):
    def test_discovery_and_payload_allowlist(self):
        sys.path.insert(0, str(ROOT/'tools'))
        import release_kit as release
        roots = set(json.loads((ROOT/'skills.sh.json').read_bytes())['paths'])
        self.assertEqual(roots, {'./'+str(Path(d).parent.as_posix()) for d in SOURCES.values()})
        extra = json.loads((ROOT/'.claude-plugin/plugin.json').read_bytes())['skills']
        self.assertEqual({x.rstrip('/') for x in extra}, roots - {'./skills'})
        self.assertTrue(MANIFEST['private'])
        self.assertEqual(MANIFEST['version'], release.VERSION)
        self.assertFalse(set(MANIFEST).intersection({'scripts','dependencies','optionalDependencies'}))
        self.assertEqual(MANIFEST['bin'],{'ruxiai-skills':'scripts/ruxiai-skills.mjs'})
        expected = {n for n in release.KIT if any(n.startswith(p+'/') for p in SOURCES.values())}
        expected.update([*release.NOTICES, 'skills.sh.json', 'scripts/ruxiai-skills.mjs'])
        self.assertEqual(sorted(expected),sorted(MANIFEST['files']))
        for key,d in SOURCES.items():
            self.assertIn('\nname: '+key+'\n',(ROOT/d/'SKILL.md').read_text('utf8'))


@unittest.skipUnless(NODE,'Node.js is optional outside installer tests')
class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='ruxi-install-')
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.work = self.dir/'新建 项目'
        self.work.mkdir()
        self.home = self.dir/'isolated-home'
        self.home.mkdir()
        self.env = {**os.environ,'HOME':str(self.home),'USERPROFILE':str(self.home),
                    'CLAUDE_CONFIG_DIR':str(self.home/'.claude'),'DO_NOT_TRACK':'1',
                    'DISABLE_TELEMETRY':'1','CI':'true','PYTHONUTF8':'1','NO_COLOR':'1'}
        for name in ('CODEX_HOME','PYTHONHOME','PYTHONPATH','INIT_CWD'):
            self.env.pop(name,None)

    def call(self, *args, ok=True):
        r = subprocess.run([str(x) for x in args], cwd=self.work, env=self.env, capture_output=True,timeout=110)
        self.assertEqual(r.returncode==0, ok, (r.stderr+r.stdout).decode('utf8','replace')[-800:])
        return r.stdout.decode('utf8','replace')

    def node(self, *args, ok=True):
        return self.call(NODE,CLI,*args,ok=ok)

    def verify(self, folder, skills):
        for name in skills:
            prefix = SOURCES[name]+'/'
            target=folder/name
            expected = {f[len(prefix):] for f in MANIFEST['files'] if f.startswith(prefix)}
            actual = {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()}
            self.assertEqual(actual,expected)
            self.assertFalse(target.is_symlink())
            for f in expected:
                self.assertFalse((target/f).is_symlink())
                self.assertEqual((target/f).read_bytes(),(ROOT/prefix/f).read_bytes(),name+'/'+f)

    def run_skills(self, folder):
        python=[sys.executable,'-B','-S']
        base=folder/'ruxiai/scripts/ruxiai.py'
        art=folder/'ruxiai-art/scripts/art.py'
        dm=folder/'ruxiai-dm/scripts/dm.py'
        revise=folder/'ruxiai-revise/scripts/revise.py'
        report=json.loads(self.call(*python,base,'selftest'))
        self.assertEqual((report['ok'],report['players'],report['routes']),(True,[1,2,3],6))
        self.call(*python,art,'--help')
        self.call(*python,base,'example','灯台')
        self.call(*python,base,'pack','灯台','--out','demo.ruxipack')
        self.assertEqual((self.work/'demo.ruxipack').read_bytes(),(ROOT/'demo/signal-room.ruxipack').read_bytes())
        self.call(*python,'-I',dm,'prepare','demo.ruxipack','--work','主持','--example')
        self.call(*python,'-I',dm,'build','demo.ruxipack','--work','主持')
        self.call(*python,'-I',dm,'verify','demo.ruxipack','--addon','主持/upgrade.ruxidm')
        receipt=json.loads(self.call(*python,'-I',revise,'identity','demo.ruxipack'))
        self.assertEqual(receipt['base']['sha256'],report['sampleDigest'])

    def test_full_project_and_lifecycle(self):
        cmd=['install','--all','-a','codex,claude-code,trae,codebuddy,agy']
        self.node(*cmd,'--dry-run')
        self.assertEqual(list(self.work.iterdir()),[])
        self.node(*cmd,'-y')
        for host in ['.agents','.claude','.trae','.codebuddy']:
            self.verify(self.work/host/'skills',SOURCES)
        self.run_skills(self.work/'.agents/skills')
        self.node(*cmd,'-y')
        self.node('list','-a','claude-code')
        self.node('remove','-a','codex','-s','ruxiai','-y',ok=False)
        self.node('update','-a','codex','-y')
        self.node('remove','-a','codex','--all','-y')
        self.assertFalse((self.work/'.agents/skills/ruxiai').exists())
        self.verify(self.work/'.claude/skills',SOURCES)

    def test_addon_dependency_and_global_scope(self):
        self.node('install','-a','claude','-s','ruxiai-revise','-g','-y')
        self.verify(self.home/'.claude/skills',['ruxiai','ruxiai-revise'])
        self.assertFalse((self.home/'.claude/skills/ruxiai-dm').exists())
        self.assertEqual(list(self.work.iterdir()),[])
        self.node('install','--agent','codex','--skill','ruxiai-art','-y')
        self.assertFalse((self.work/'.agents/skills/ruxiai').exists())
        self.verify(self.work/'.agents/skills',['ruxiai-art'])

    def test_no_overwrite_or_partial_install(self):
        self.node('install','-a','codex','-s','ruxiai-dm','-y')
        old=self.work/'.agents/skills/ruxiai/SKILL.md'
        old.write_text('author changes',encoding='utf8')
        for op in ('install','update','remove'):
            self.node(op,'-a','claude,codex','--all','-y',ok=False)
            self.assertEqual(old.read_text('utf8'),'author changes')
            self.assertFalse((self.work/'.claude').exists())
        self.node('remove','-y',ok=False)
        self.node('install','--skill','../../elsewhere','-y',ok=False)
        self.node('install','-g','--target',self.work,'-y',ok=False)

    def test_collisions_and_other_installers(self):
        dest=self.work/'.agents/skills/ruxiai'
        dest.mkdir(parents=True)
        (dest/'my-draft').write_text('locally authored',encoding='utf8')
        self.node('install','--all','-y',ok=False)
        self.node('remove','-s','ruxiai','-y',ok=False)
        self.assertEqual((dest/'my-draft').read_text('utf8'),'locally authored')
        self.assertEqual(len(list(dest.parent.iterdir())),1)

    def test_upgrade_checked_copy(self):
        next_root=self.dir/'next release'
        for f in ['package.json',*MANIFEST['files']]:
            (next_root/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/f,next_root/f)
        self.node('install','-a','codex','-y')
        f='skills/ruxiai/SKILL.md'
        addition=b'\n\nUpdated example.\n'
        (next_root/f).write_bytes((ROOT/f).read_bytes()+addition)
        self.call(NODE,next_root/'scripts/ruxiai-skills.mjs','update','-a','codex','-y')
        self.assertEqual((self.work/'.agents'/f).read_bytes(),(ROOT/f).read_bytes()+addition)
        self.assertFalse(any(n.name.startswith('.ruxiai-stage-') for n in (self.work/'.agents/skills').iterdir()))

    @unittest.skipUnless(os.environ.get('RUXI_TEST_NPX')=='1','Opt-in external CLI install')
    def test_external_cli(self):
        npx=shutil.which('npx.cmd' if os.name=='nt' else 'npx')
        self.assertTrue(npx,'Install npm to test the external CLI')
        repo='wuboy6/RuxiAI' if os.environ.get('RUXI_INSTALL_GITHUB')=='1' else str(ROOT)
        cmd=[npx,'--yes','skills@1.13.1','add',repo]
        self.call(*cmd,'--list')
        self.call(*cmd,'--skill',*SOURCES,'--agent','codex','claude-code','--copy','-y')
        for host in ['.agents','.claude']:
            self.verify(self.work/host/'skills',SOURCES)
        self.run_skills(self.work/'.agents/skills')


if __name__ == '__main__':
    unittest.main()
