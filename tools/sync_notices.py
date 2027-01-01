"""Keep legal files in standalone skill folders identical to the root copies."""
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from check_public import NOTICES, SKILL_DIRS, ROOT, check_files


def sync(root, check=False):
    root = Path(root).resolve()
    check_files(root, NOTICES)
    for folder in SKILL_DIRS:
        directory = root / folder
        if directory.resolve() != directory or not directory.is_dir():
            raise ValueError('Unexpected skill directory')
        for filename in NOTICES:
            target = directory / filename
            if target.is_symlink() or target.resolve() != target:
                raise ValueError('Unexpected notice path')
            expected = (root / filename).read_bytes()
            if not expected.strip():
                raise ValueError('Empty notice')
            if target.is_file() and target.read_bytes() == expected:
                continue
            if check:
                raise ValueError(f'Missing or stale notice in {folder}/{filename}')
            target.write_bytes(expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    sync(ROOT, parser.parse_args().check)
    print('Standalone notices match.')
