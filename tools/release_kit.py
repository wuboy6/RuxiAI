"""Build and test the local distributions. No external publishing."""
import hashlib
import re
import runpy
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables'
sys.path.insert(0,str(ROOT/'skills/ruxiai/scripts'))
from author import BUNDLE,RUNTIME,VERSION
sys.path.insert(0,str(ROOT/'tools'))
import check_public
from sync_notices import sync
NOTICES=list(check_public.NOTICES)
SKILL=['skills/ruxiai/'+f for f in BUNDLE]
CORE=['skills/ruxiai/scripts/'+n for n in RUNTIME]
DEMO=['demo/fog-harbor.ruxipack','demo/signal-room.ruxipack','demo/post.ruxipack','demo/radio.ruxipack']
HOST=['site03/'+f for f in ['host.py','store.py','invite.py','index.html','site.css','site.js','post.webp','signal.webp','fog.webp']]+['启动剧本库.cmd','serve.sh','docs/09-自托管组局.md']
HOST+=['site03/studio.py','site03/studio.html','site03/studio.js','site03/studio.css','启动创作台.cmd','docs/10-创作台.md']
HOST+=['site03/automation.py','site03/studio-auto.js','docs/11-整本创作.md']
HOST+=['直接试玩电台.cmd','site03/adviser.py','site03/radio-title.webp','docs/12-桌面机制.md']
HOST+=['docs/13-实本与批量导入.md']
HOST+=['scripts/windows-python.cmd']
HOST+=['site03/hosting.py','site03/room-dm.js','site03/room-dm.css','docs/14-可选主持.md',
       'demo/signal-room.ruxidm','addons/dm/skills/ruxiai-dm/scripts/flow.py']
HOST+=['site03/novel_studio.py','site03/studio-novel.js','site03/studio-novel.css',
       'docs/15-小说改编.md','docs/16-投稿与反馈.md','docs/17-安全边界.md',
       'examples/novel/sample.txt','examples/novel/plan.json','examples/creator/feedback.json']
WEB=HOST+CORE+DEMO+['scripts/ruxiai.py','skills/ruxiai/scripts/art.py','skills/ruxiai/scripts/image_providers.py',
                   'skills/ruxiai/scripts/scanbook.py','skills/ruxiai/scripts/director.py']
WEB+=['skills/ruxiai/scripts/novel.py','skills/ruxiai/scripts/novel_guide.py','skills/ruxiai/scripts/creator.py','skills/ruxiai/scripts/cast.py']
WEB+=['skills/ruxiai/references/cast.md']
ART=['skills/ruxiai-art/'+n for n in ['SKILL.md','agents/openai.yaml','references/art.md','scripts/art.py','scripts/image_providers.py']+NOTICES]
KIT=ART+SKILL+DEMO+HOST+['tests/test_site03.py','examples/post/manifest.json','examples/post/story.json','examples/post/expect.json']+['tests/test_art.py','tools/sync_art.py','docs/08-生图模式.md']+['scripts/ruxiai.py','.claude-plugin/marketplace.json','.claude-plugin/plugin.json','.antigravity-plugin/plugin.json','.gitignore','.gitattributes','tests/test_standalone.py','docs/07-独立安装.md','README.md','双击试玩.cmd','tests/test_pack.py','tests/test_production.py','tools/release_kit.py',
     'examples/fog-harbor/manifest.json','examples/fog-harbor/story.json','examples/signal-room/manifest.json',
     'examples/signal-room/story.json','examples/signal-room/expect.json','examples/signal-room/media/clock.webp',
     'examples/signal-room/media/compare.webp']+['docs/'+n+'.md' for n in
     ['00-产品和架构','01-副本流通协议','02-工具与安卓','03-许可与社区','04-验证与发布','05-本地创作与沙盒','06-评审与验证']]


KIT+=['tests/test_studio.py']
KIT+=['tests/test_auto.py']


KIT+=['tests/test_mechanics.py','tests/test_cues.py','examples/radio/story.json','examples/radio/manifest.json','examples/radio/media/radio.webp']
KIT+=['output/playwright/table/'+n+'.png' for n in ('library','mobile','casting','board','studio')]
KIT+=['tests/test_hosting.py','addons/dm/README.md','addons/dm/release.py','addons/dm/test_dm.py']
KIT+=['tests/test_cast.py','tests/test_studio_cast.py','tests/test_portraits.py']
KIT+=['tools/check_public.py','tests/test_public_check.py','tests/test_creator.py',
      'tests/test_creator_studio.py','tests/test_novel.py','tests/test_novel_studio.py','tests/test_decision.py']
KIT+=['output/playwright/host/desk.png','output/playwright/host/mobile.png']
KIT+=['addons/dm/skills/ruxiai-dm/'+f for f in ('SKILL.md','agents/openai.yaml',
      'references/flow.md','scripts/dm.py','assets/signal-room.json')]
KIT+=['.github/workflows/skills-install.yml','skills.sh.json','package.json','scripts/ruxiai-skills.mjs','tests/test_skill_install.py']
KIT+=NOTICES+['CONTRIBUTING.md','tools/sync_notices.py','tests/test_release.py']
KIT+=['addons/dm/skills/ruxiai-dm/'+f for f in NOTICES]
WEB+=NOTICES
ADDON_VERSIONS={'addons/dm/skills/ruxiai-dm':'1.0.0',
                'addons/revise/skills/ruxiai-revise':'1.0.0'}
REVISE=['addons/revise/skills/ruxiai-revise/'+name for name in
        ['SKILL.md','agents/openai.yaml','references/workflow.md','scripts/revise.py','scripts/replay.py']+NOTICES]
KIT+=REVISE+['addons/revise/README.md','addons/revise/release.py','tests/test_revise.py']


def write(name,paths,transform):
    check_public.check_files(ROOT,paths)
    terms=check_public.private_terms(ROOT)
    dest=OUT/name
    if dest.is_symlink() or dest.resolve().parent!=OUT.resolve():
        raise ValueError('Unsafe archive destination')
    with zipfile.ZipFile(dest,'w',compression=zipfile.ZIP_DEFLATED) as out:
        for f in sorted(paths):
            b=check_public._read(ROOT,f)
            check_public._check_content(f,b,terms)
            if f.endswith('.cmd'):b=b.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            entry=zipfile.ZipInfo(transform(f),date_time=(2027,1,1,0,0,0))
            entry.create_system=0
            entry.compress_type=zipfile.ZIP_DEFLATED
            entry.external_attr=(0o100755 if f.endswith('.sh') or f=='scripts/ruxiai-skills.mjs' else 0o100644)<<16
            out.writestr(entry,b)
    with zipfile.ZipFile(dest) as z:
        if z.testzip() or len(z.namelist())!=len(paths):raise RuntimeError('archive check')
    print(name,len(paths),dest.stat().st_size)
    return dest


if __name__=='__main__':
    if set(KIT)!=check_public._ALLOWED or len(set(KIT))!=len(KIT):
        raise ValueError('Source archive and reviewed file inventory differ')
    sync(ROOT,check=True)
    check_public.check_files(ROOT,KIT)
    if OUT.resolve()!=ROOT/'deliverables':
        raise ValueError('Unsafe release directory')
    OUT.mkdir(exist_ok=True)
    subprocess.run([sys.executable,'-B',str(ROOT/'tools/sync_art.py'),'--check'],check=True)
    web=write(f'RuxiAI-site-{VERSION}.zip',WEB,lambda f:'RuxiAI-site/'+f)
    art=write(f'ruxiai-art-skill-{VERSION}.zip',ART,lambda f:f[len('skills/'):])
    kit=write(f'RuxiAI-{VERSION}.zip',KIT,lambda f:'RuxiAI/'+f)
    skill=write(f'ruxiai-skill-{VERSION}.zip',SKILL,lambda f:f[len('skills/'):])
    player=write(f'RuxiAI-player-{VERSION}.zip',CORE+DEMO+NOTICES+['scripts/windows-python.cmd','双击试玩.cmd','直接试玩电台.cmd'],lambda f:'RuxiAI-player/'+f.removeprefix('skills/ruxiai/'))
    addon=runpy.run_path(str(ROOT/'addons/dm/release.py'))
    subprocess.run([sys.executable,'-B','-S',str(ROOT/'addons/dm/release.py'),str(OUT)],check=True)
    dm=OUT/('ruxiai-dm-skill-'+addon['VERSION']+'.zip')
    revise=write('ruxiai-revise-skill-'+ADDON_VERSIONS['addons/revise/skills/ruxiai-revise']+'.zip',
                 REVISE,lambda f:f.removeprefix('addons/revise/skills/'))
    with tempfile.TemporaryDirectory(prefix='rx02-') as tmp:
        dest=Path(tmp)/'离线 测试'
        # Keep the source and the standalone skill apart on case-insensitive disks.
        for package,folder in [(kit,'source'),(player,'player'),(skill,'skill'),(art,'art'),(web,'site'),(dm,'dm'),(revise,'revise')]:
            with zipfile.ZipFile(package) as z:
                prefix=z.namelist()[0].split('/')[0]+'/'
                for n in NOTICES:
                    if z.read(prefix+n)!=(ROOT/n).read_bytes():
                        raise ValueError('Release notice mismatch')
                z.extractall(dest/folder)
        copy=dest/'source/RuxiAI'
        subprocess.run([sys.executable,'-B','-S','tools/check_public.py','--tree'],cwd=copy,check=True)
        subprocess.run([sys.executable,'-B','-S',str(dest/'skill/ruxiai/scripts/ruxiai.py'),'selftest'],cwd=dest,check=True,timeout=30,stdout=subprocess.PIPE)
        for md in dest.rglob('*.md'):
            for target in re.findall(r'\]\(([^)]+)\)',md.read_text('utf8')):
                if not target.startswith(('http:','https:','#')) and not (md.parent/target.split('#')[0]).is_file():
                    raise ValueError('Missing relative documentation link '+target)
        # Includes isolated interpreter launches and full before/after playthroughs.
        subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tests','-q'],cwd=copy,check=True,timeout=420)
        subprocess.run([sys.executable,'-B','-S','addons/dm/test_dm.py','-q'],cwd=copy,check=True,timeout=100)
        subprocess.run([sys.executable,'-B','-S','scripts/ruxiai.py','serve','--help'],cwd=dest/'site/RuxiAI-site',check=True,timeout=15,stdout=subprocess.PIPE)
        for f in DEMO:
            subprocess.run([sys.executable,'-B','-S','scripts/ruxiai.py','test',f],cwd=dest/'player/RuxiAI-player',check=True,timeout=20,stdout=subprocess.PIPE)
        print('Offline player, extracted kit, references and tests OK')
    checksums=OUT/f'SHA256SUMS-{VERSION}.txt'
    if checksums.is_symlink():raise ValueError('Unsafe checksum destination')
    checksums.write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in [kit,skill,player,art,web,dm,revise]),encoding='utf8',newline='\n')
