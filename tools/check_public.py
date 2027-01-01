"""Offline preflight for files selected for public release.

The reviewed list is independent of Git and the build script. Add a path only
after checking its origin and rights. Inspect images and demos before pinning
new SHA-256 values. This checks selected working-tree bytes only. It cannot
prove safety, review history, verify rights, or recognize all private content.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import unicodedata
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE = 8 * 1024 * 1024
NOTICES = ('LICENSE','NOTICE.md','THIRD_PARTY_NOTICES.md','SECURITY.md')
SKILL_DIRS = ('skills/ruxiai', 'skills/ruxiai-art', 'addons/dm/skills/ruxiai-dm', 'addons/revise/skills/ruxiai-revise')

# No directory wildcards. Local drafts, exports, player data and deployments
# must stay outside this list, even when copied under a public directory.
_TEXT = {
    '': '.gitignore .gitattributes README.md skills.sh.json package.json 双击试玩.cmd 启动创作台.cmd 启动剧本库.cmd 直接试玩电台.cmd serve.sh',
    '.github/workflows/': 'skills-install.yml',
    '.claude-plugin/': 'plugin.json marketplace.json',
    '.antigravity-plugin/': 'plugin.json',
    'addons/dm/': 'README.md release.py test_dm.py',
    'addons/revise/': 'README.md release.py',
    'addons/revise/skills/ruxiai-revise/': ('SKILL.md agents/openai.yaml references/workflow.md '
                                           'scripts/revise.py scripts/replay.py'),
    'addons/dm/skills/ruxiai-dm/': ('SKILL.md agents/openai.yaml assets/signal-room.json '
                                    'references/flow.md scripts/dm.py scripts/flow.py'),
    'docs/': ('00-产品和架构.md 01-副本流通协议.md 02-工具与安卓.md 03-许可与社区.md '
              '04-验证与发布.md 05-本地创作与沙盒.md 06-评审与验证.md 07-独立安装.md '
              '08-生图模式.md 09-自托管组局.md 10-创作台.md 11-整本创作.md 12-桌面机制.md '
              '13-实本与批量导入.md 14-可选主持.md 15-小说改编.md 16-投稿与反馈.md 17-安全边界.md'),
    'examples/fog-harbor/': 'manifest.json story.json',
    'examples/post/': 'manifest.json story.json expect.json',
    'examples/radio/': 'manifest.json story.json',
    'examples/signal-room/': 'manifest.json story.json expect.json',
    'examples/creator/': 'feedback.json',
    'examples/novel/': 'sample.txt plan.json',
    'scripts/': 'ruxiai.py windows-python.cmd ruxiai-skills.mjs',
    'site03/': ('adviser.py automation.py host.py hosting.py invite.py store.py studio.py novel_studio.py '
                'index.html room-dm.css room-dm.js site.css site.js studio-auto.js studio.css studio.html '
                'studio.js studio-novel.js studio-novel.css'),
    'skills/ruxiai-art/': 'SKILL.md agents/openai.yaml references/art.md scripts/art.py scripts/image_providers.py',
    'skills/ruxiai/': 'SKILL.md agents/openai.yaml',
    'skills/ruxiai/assets/quickstart/': 'manifest.json story.json expect.json',
    'skills/ruxiai/references/': 'art.md auto.md production.md profile.md novel.md creator.md cast.md',
    'skills/ruxiai/scripts/': ('art.py author.py commands.py cues.py director.py evidence.py image_providers.py '
                               'mechanics.py pack02.py preview.html ruxiai.py scanbook.py table/desk.css '
                               'table/desk.js novel.py novel_guide.py creator.py cast.py'),
    'tests/': ('test_art.py test_auto.py test_cues.py test_hosting.py test_mechanics.py test_pack.py '
               'test_production.py test_site03.py test_standalone.py test_studio.py test_novel.py '
               'test_novel_studio.py test_creator.py test_creator_studio.py test_decision.py test_public_check.py '
               'test_cast.py test_studio_cast.py test_portraits.py'),
    'tools/': 'release_kit.py sync_art.py sync_notices.py check_public.py',
}
_TEXT[''] += ' CONTRIBUTING.md'
_TEXT['tests/'] += ' test_release.py test_revise.py test_skill_install.py'
for prefix in ('', *(folder + '/' for folder in SKILL_DIRS)):
    _TEXT[prefix] = (_TEXT.get(prefix, '') + ' ' + ' '.join(NOTICES)).strip()

# Exact bytes also cover image metadata, ZIP comments and other opaque data.
_PINNED = {
    'addons/dm/skills/ruxiai-dm/assets/signal-room.json': 'e3c9cac007feec0e16c0f37b700441fc959843f98e538d38ceabbb4e6163c5da',
    'examples/creator/feedback.json': 'c68185fc00062638693a4e16476822cc9fceeb4e0dd8208d7c4bc218c0a4962e',
    'examples/fog-harbor/manifest.json': 'd569113a3550f3429898bfeb0b53342bad7bfb4ee516758348e7ac1a2217a71d',
    'examples/fog-harbor/story.json': 'ffdf24c84c9a847bc0fe66c3c3b0aaa846ec365e6096c651df68a5e28522227e',
    'examples/novel/plan.json': 'ce62d306fb6bf5d6ec74290ad797bd5b114218cd5d317563cbaa42fb3d28b363',
    'examples/novel/sample.txt': '5595dd6d9018224844ea67dade54073dc09b3b5f0d5bba6a77cead0bb70df29f',
    'examples/post/expect.json': 'a137c0882fe3a554e3a638d6dc29beaddf4885c7287411a0b71c13b3563ab840',
    'examples/post/manifest.json': 'f30dfd888dc56ab37535ec2bb8e2e5327207cdff4727aae9c49fd7655ceb104b',
    'examples/post/story.json': 'd6465dec68de4e91df64af26ded2649e3d8916e04bca4e2830e33aed1009141e',
    'examples/radio/manifest.json': '38e9284c39d491ae90e6569a409b225c9e976deb63eacdc3f0294d12fba27b42',
    'examples/radio/story.json': '664af5b571d67e01be3feaa5c91386c8e3a963bd61a4ec84166421aa48fad06c',
    'examples/signal-room/expect.json': '1e5321149824e104a25b952fd4a78dac9b70e550ecb91239f3722cf4cd13e518',
    'examples/signal-room/manifest.json': '6a2971fb13903b4fa1e49d22667c43b3df8745f2f8b5c8b21680fe85ab273a90',
    'examples/signal-room/story.json': '26ec080e4814bdcf917e9cfba5b2067fd945c9a3d3c513d61ea97b4fb074ba4d',
    'skills/ruxiai/assets/quickstart/expect.json': '1e5321149824e104a25b952fd4a78dac9b70e550ecb91239f3722cf4cd13e518',
    'skills/ruxiai/assets/quickstart/manifest.json': '6a2971fb13903b4fa1e49d22667c43b3df8745f2f8b5c8b21680fe85ab273a90',
    'skills/ruxiai/assets/quickstart/story.json': '26ec080e4814bdcf917e9cfba5b2067fd945c9a3d3c513d61ea97b4fb074ba4d',
    'demo/fog-harbor.ruxipack': 'dc4b5592ceebbb4aed89659f0c1d09f250a49b2a52d5276833ca11ea826afefc',
    'demo/post.ruxipack': '5a0bfecc741d70708e33c2f298e093170f2c90ccecc0160b02c037392d26cbee',
    'demo/radio.ruxipack': '68b7adf991f567570875b03e752ddf0b5eeb9878e222151b0a209d589a23824d',
    'demo/signal-room.ruxidm': '9a2dfe4aac72c671d0764493407c2fe04a6415363188beb8688b7180c9cb89d6',
    'demo/signal-room.ruxipack': '9ccf19829e2b28e608b1345df1027275b1dc9bcba221b76278430ddc3e3d4942',
    'examples/radio/media/radio.webp': '8f58e31c0535a0b04dfd6c669a1e70094254c359775417004180aa0ba20aa279',
    'examples/signal-room/media/clock.webp': '9ef26471cc08ef9cf530fedfc8eb9b24b8db522f68fdc92882ec580da14e2b51',
    'examples/signal-room/media/compare.webp': '733e5fd48d685c28b051d8e600beeada8eb403cafbf593d5f69d54183d5c344e',
    'output/playwright/table/board.png': '846a4391d96c2383071fcd6ee1a704a6df795ec3e38cb6cd0a8e36c598a7e254',
    'output/playwright/table/casting.png': 'dbe9ed55158b096cab0b2267106189698d99734451175f69d31c64965dce8fd2',
    'output/playwright/table/library.png': '81b9556588de61f928b6c93de79529c3ea78f47f08823a320049746e50c50347',
    'output/playwright/table/mobile.png': '972489ca19b256a6f1b332196081c6c946c605f8ff9c3bd7473009a9aa13e520',
    'output/playwright/table/studio.png': '26f1d391e6d29f7e1075fcae0e2830ce17bbe5193291b6c93e54dd4043a5af5b',
    'output/playwright/host/desk.png': '887d0747d70cdee1c4d0305d7035f52b8c82537c6e32014c9105c32459cf7d0e',
    'output/playwright/host/mobile.png': '10f5f3ed1542ac31b1194d2cb62c2ef70a822a88b73280e5cff888fe0992567c',
    'site03/fog.webp': '44952fbf67d1337cffedcd3d10691d045fd0a3e3d8ba981768cf306a964fe1d8',
    'site03/post.webp': 'b8a8ce5e4346398926f1ba08d5ee7b7ae4641e637e4774bf0bef8158fc454dd8',
    'site03/radio-title.webp': '5653c1d2d9568e1e2ad7ab08f0ae41a183871fded6bf1a3b302c1033d87c68d8',
    'site03/signal.webp': '40e7a5608f8b12b651093aeb832f3eeb16706bd2b5cab6c81a39cd8cd2df20aa',
    'skills/ruxiai/assets/quickstart/media/clock.webp': '9ef26471cc08ef9cf530fedfc8eb9b24b8db522f68fdc92882ec580da14e2b51',
    'skills/ruxiai/assets/quickstart/media/compare.webp': '733e5fd48d685c28b051d8e600beeada8eb403cafbf593d5f69d54183d5c344e',
    'skills/ruxiai/scripts/table/card.webp': '71f2c1194f941650f0d3f5e89d290af6e913354270dbcdb3c6628150b24e7d27',
    'skills/ruxiai/scripts/table/cast.webp': '59154edbfbc539fbeb5df193fd8838e92bf4ac2d1706a3fd7adab3840ad5dff4',
    'skills/ruxiai/scripts/table/felt.webp': '330586a274e7f9bdbd54e474d2a580c59cba7e29e7b325aa49955a687583d1ec',
}
_ALLOWED = {prefix + name for prefix, group in _TEXT.items() for name in group.split()} | _PINNED.keys()
_DIRS = {p.as_posix() for name in _ALLOWED for p in Path(name).parents}
_ASSIGNMENT = r"""(?imx)(?<![\w-])(?:[\w-]{1,40}[_-])?
    (?:api[_-]?key|access[_-]?key|secret[_-]?key|ruxiai_(?:dm|text|image)_key|token|secret|password|passwd)
    ['"]?[ \t]*[:=][ \t]*(?!['"]?fixture-(?:only|key-not-real)(?![\w.-]))"""
_BARE_SECRET = re.compile(_ASSIGNMENT + r'[a-z0-9][a-z0-9_/+=.-]{7,}(?=[ \t]*(?:$|[,#;]))')
_RULES = {
    'local user or project path': re.compile(
        r'(?i)[a-z]:[\\/]+(?:users|projects|documents and settings)[\\/]+|(?<![\w/])/(?:home|users)/[\w.-]+/'),
    'payment or operations integration': re.compile(
        r"""(?ix)\b(?:from|import|require\s*\()\s*['"]?(?:stripe|alipay|wechatpay|paypalrestsdk)\b
            |https?://(?:api\.stripe\.com|api\.mch\.weixin\.qq\.com|openapi\.alipay\.com)\b
            |/(?:internal|api(?:/v\d+)?)/(?:billing|payments?|recharge|settlement|ops|admin)(?:[/?"'\s]|$)"""),
    'private key': re.compile(r'BEGIN (?:[A-Z0-9-]+ )*PRIVATE KEY', re.I),
    'credential': re.compile(
        r"""(?x)(?<![\w-])(?:sk-[\w-]{16,}|(?:sk|rk)_live_[\w-]{12,}|gh[pousr]_\w{20,}
            |github_pat_\w{20,}|A[KS]IA[A-Z0-9]{16}|AIza[\w-]{30,}|xox[baprs]-[\w-]{12,})
            |(?i:\bBearer[ \t]+(?!fixture-(?:only|key-not-real)(?![\w.-]))[a-z0-9_./+=-]{8,})
            |\b[a-zA-Z][\w+.-]{0,30}://[^/:\s'"]+:[^/@\s'"]+@"""),
    'literal secret': re.compile(_ASSIGNMENT + r"""["'][^"'<>\r\n$]{6,}["']"""),
}


class _Rejected(ValueError):
    """Only constant, non-sensitive diagnostics are allowed here."""


def _fold(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    # Include ordinary split literals, adjacent raw strings and bracketed dots.
    value = re.sub(r"""['"]\s*\+?\s*[ru]?['"]""", '', value)
    return value.replace('[.]', '.')


def private_terms(root):
    """Read local literal markers only. A configured but invalid list fails closed."""
    name = os.environ.get('RUXIAI_RELEASE_DENYLIST')
    if name is None:
        return ()
    try:
        path = Path(name)
        if (not path.is_absolute() or path.is_symlink() or not path.is_file()
                or path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 65536):
            raise OSError()
        terms = tuple(_fold(x.strip()) for x in path.read_text('utf-8-sig').splitlines()
                      if x.strip() and not x.strip().startswith('#'))
        if not terms or any(len(term)<2 for term in terms):
            raise OSError()
        return terms
    except (OSError, ValueError, RuntimeError):
        raise ValueError('Missing or invalid external release policy') from None


_EMAIL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[a-z0-9.-]+\.[a-z]{2,}\b", re.ASCII)
_URL = re.compile(r"""(?i)\bhttps?://(?:[^/\s"']+@)?([a-z0-9.-]+)""")
_PUBLIC_LINKS = frozenset("""
    localhost 127.0.0.1 192.168.1.42 192.168.254.254 api.example.org ruxiai.online
    antigravity.google api.openai.com code.claude.com developer.android.com developers.openai.com
    developercertificate.org docs.comfy.org docs.github.com docs.python.org docs.qoder.com
    docs.qoder.cn docs.trae.cn github.com learn.chatgpt.com numpy.org opensource.org
    pillow.readthedocs.io pypi.org qwenlm.github.io schemas.openxmlformats.org
    sqlite.org termux.dev www.codebuddy.cn www.w3.org
""".split())


def _scan(text, *, bare=False, terms=()):
    if '\x00' in text:
        raise _Rejected('unexpected binary data')
    for reason, pattern in _RULES.items():
        if pattern.search(text):
            raise _Rejected(reason)
    if bare and _BARE_SECRET.search(text):
        raise _Rejected('literal secret')
    folded = _fold(text)
    if any(term in folded for term in terms):
        raise _Rejected('private release marker')
    for match in _EMAIL.finditer(text):
        addr = match[0].casefold()
        if addr != 'wuboyonly@outlook.com' and not addr.endswith(('.invalid','.test','@example.org')):
            raise _Rejected('unreviewed email')
    for match in _URL.finditer(folded):
        host = match[1].rstrip('.')
        if host not in _PUBLIC_LINKS and not host.endswith(('.invalid', '.test')):
            raise _Rejected('unreviewed network address')


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise _Rejected('duplicate JSON field')
    return obj


def _read_json(data, terms):
    obj = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_object)
    # Inspect decoded keys and strings too, including escaped Unicode.
    _scan(json.dumps(obj, ensure_ascii=False), terms=terms)
    return obj


def _check_pack(name, data, terms):
    stem = Path(name).stem
    prefix = 'examples/' + stem + '/'
    expected = {'manifest.json', 'host/story.json'}
    expected.update(n[len(prefix):] for n in _PINNED if n.startswith(prefix + 'media/'))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if set(z.namelist()) != expected or len(z.infolist()) != len(expected):
            raise _Rejected('unexpected demo members')
        for entry in z.infolist():
            if (entry.file_size > MAX_FILE or entry.flag_bits & 1 or
                    entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or
                    stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise _Rejected('invalid demo member')
            raw = z.read(entry)
            if entry.filename.endswith('.json'):
                obj = _read_json(raw, terms)
                if not isinstance(obj, dict) or (
                        entry.filename == 'manifest.json' and obj.get('id') != 'example.' + stem):
                    raise _Rejected('incorrect demonstration package')
            elif hashlib.sha256(raw).hexdigest() != _PINNED[prefix + entry.filename]:
                raise _Rejected('unreviewed demo media')


def _check_content(name, data, terms):
    if name.endswith('.ruxipack'):
        _check_pack(name, data, terms)
    elif name.endswith('.ruxidm'):
        obj = _read_json(data, terms)
        base = obj.get('base') if isinstance(obj, dict) else None
        if not isinstance(base, dict) or base.get('id') != 'example.signal-room':
            raise _Rejected('incorrect demo companion')
    elif name.endswith('.json'):
        _read_json(data, terms)
    elif not name.endswith(('.png', '.webp')):
        # Unquoted values in Python and JavaScript can be variable references.
        _scan(data.decode('utf-8-sig'), bare=not name.endswith(('.py', '.js', '.html')), terms=terms)
    if name in _PINNED and hashlib.sha256(data).hexdigest() != _PINNED[name]:
        raise _Rejected('unreviewed image, sample or demo bytes')


def _mode(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise _Rejected('symbolic link or reparse point')
    return info.st_mode


def _read(root, name):
    path = root
    for part in name.split('/'):
        path = path / part
        mode = _mode(path)
    if not stat.S_ISREG(mode):
        raise _Rejected('not a regular file')
    with path.open('rb') as f:
        data = f.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise _Rejected('file exceeds review limit')
    return data


def check_files(root, paths):
    """Return the number of selected files, or raise ValueError without quoting input data."""
    root = Path(root)
    terms = private_terms(root)
    seen = set()
    try:
        if not stat.S_ISDIR(_mode(root)):
            raise _Rejected('invalid source root')
    except OSError:
        raise ValueError('Cannot read source root') from None
    for index, name in enumerate(paths, 1):
        if not isinstance(name, str) or name not in _ALLOWED:
            raise ValueError(f'Unapproved path at input {index}')
        if name in seen:
            raise ValueError(f'Duplicate path at input {index}')
        seen.add(name)
        try:
            _check_content(name, _read(root, name), terms)
        except _Rejected as exc:
            raise ValueError(f'{name} - {exc}') from None
        except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, struct.error, zlib.error):
            raise ValueError(f'{name} - unreadable or malformed data') from None
    if not seen:
        raise ValueError('Empty file list')
    return len(seen)


def _tree(root, prefix=''):
    for path in sorted((root / prefix).iterdir()):
        name = prefix + path.name
        if stat.S_ISDIR(_mode(path)):
            if name not in _DIRS:
                raise _Rejected('unapproved directory in unpacked tree')
            yield from _tree(root, name + '/')
        else:
            yield name


def _working_files(root):
    if not (root / '.git').exists():
        raise _Rejected('Use --tree for a clean source directory without Git')
    output = subprocess.check_output(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'],
        cwd=root, stderr=subprocess.DEVNULL)
    if output:
        yield from output.decode('utf-8').rstrip('\0').split('\0')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--tree', action='store_true', help='inspect a clean unpacked source tree, including hidden files')
    parser.add_argument('--require-policy', action='store_true', help='require an external maintainer denylist')
    parser.add_argument('paths', nargs='*', help='relative paths using / (default: Git tracked and non-ignored files)')
    args = parser.parse_args(argv)
    if args.tree and args.paths:
        parser.error('use --tree or a list of paths')
    try:
        if args.require_policy and not private_terms(args.root):
            raise ValueError('Missing or invalid external release policy')
        paths = args.paths or (_tree(args.root) if args.tree else _working_files(args.root))
        count = check_files(args.root, paths)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        print('Cannot enumerate public files', file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f'Public check failed - {exc}', file=sys.stderr)
        return 1
    print(f'Public check passed for {count} files. Static checks cannot prove safety. Manual review required.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
