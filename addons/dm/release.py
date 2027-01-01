"""Package the add-on alone. Leaves every existing release artifact untouched."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import io
import re
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]/'tools'))
import check_public
SKILL = ROOT / 'skills' / 'ruxiai-dm'
FILES = ('SKILL.md', 'agents/openai.yaml', 'scripts/dm.py', 'scripts/flow.py',
         'references/flow.md', 'assets/signal-room.json')
FILES += check_public.NOTICES
VERSION = '1.0.0'


def archive():
    root=ROOT.parents[1]
    check_public.check_files(root, ['addons/dm/skills/ruxiai-dm/'+n for n in FILES])
    check_public.check_files(root,check_public.NOTICES)
    data = io.BytesIO()
    with ZipFile(data, 'w') as z:
        for name in FILES:
            f = SKILL / name
            if not f.is_file() or f.is_symlink() or not f.resolve().is_relative_to(SKILL):
                raise ValueError(name)
            if name in check_public.NOTICES and f.read_bytes()!=(root/name).read_bytes():
                raise ValueError('Root and standalone notices differ')
            raw=f.read_bytes()
            check_public._check_content(name,raw,check_public.private_terms(root))
            text = raw.decode('utf-8')
            if re.search(r'(?<![\w])[A-Za-z]:[\\/]|/Users/|BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY|\.env\b', text):
                raise ValueError('Review unexpected local reference in ' + name)
            if name == 'SKILL.md' and f'version: "{VERSION}"' not in text:
                raise ValueError('Version mismatch')
            for link in re.findall(r'\]\(([^)]+)\)', text) if name.endswith('.md') else ():
                if link.startswith(('https://','#')):continue
                if (f.parent / link).resolve().relative_to(SKILL).as_posix() not in FILES:
                    raise ValueError('Missing reference: ' + link)
            item = ZipInfo('ruxiai-dm/' + name, date_time=(2026, 12, 29, 0, 0, 0))
            item.compress_type = ZIP_DEFLATED
            item.external_attr = 0o100644 << 16
            z.writestr(item, text.encode('utf-8'))
    return data.getvalue()


if __name__ == '__main__':
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parents[1] / 'deliverables'
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / f'ruxiai-dm-skill-{VERSION}.zip'
    if dest.is_symlink():raise ValueError('Unsafe archive destination')
    content = archive()
    with ZipFile(io.BytesIO(content)) as z:
        if z.testzip() or len(z.infolist()) != len(FILES):
            raise ValueError('Bad archive')
    if not dest.is_file():
        with dest.open('xb') as f:
            f.write(content)
    if dest.read_bytes() != content:
        raise ValueError('Existing archive differs, choose a new folder or version')
    print(dest.name, sha256(content).hexdigest())
