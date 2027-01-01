"""Build only the optional feedback editor. No upload or model call."""
from pathlib import Path
import hashlib
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
import release_kit as release
from sync_notices import sync

if __name__=='__main__':
    sync(ROOT,check=True)
    out=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'deliverables'
    out.mkdir(parents=True,exist_ok=True)
    release.OUT=out
    version=release.ADDON_VERSIONS['addons/revise/skills/ruxiai-revise']
    name=f'ruxiai-revise-skill-{version}.zip'
    if (out/name).exists():
        raise SystemExit('请选择新目录或新版本，未替换原包')
    f=release.write(name,release.REVISE,lambda n:n.removeprefix('addons/revise/skills/'))
    print(hashlib.sha256(f.read_bytes()).hexdigest())
