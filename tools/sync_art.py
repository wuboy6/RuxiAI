"""Build the standalone art package from one authoritative implementation."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
paths=['scripts/image_providers.py','scripts/art.py','references/art.md']
for name in paths:
    src=root/'skills/ruxiai'/name
    dst=root/'skills/ruxiai-art'/name
    if '--check' in sys.argv:
        if not dst.exists() or dst.read_bytes()!=src.read_bytes():
            raise SystemExit('Standalone art payload differs: '+name)
    else:
        dst.parent.mkdir(exist_ok=True,parents=True)
        if dst.is_symlink() or not dst.resolve().is_relative_to(root/'skills/ruxiai-art'):
            raise SystemExit('Target outside art package')
        dst.write_bytes(src.read_bytes())
print('Standalone art sources match')
