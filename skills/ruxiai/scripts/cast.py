"""Private, offline character art direction and exact reuse of approved portraits."""
from contextlib import contextmanager
from pathlib import Path
import re

import author
import pack02
import ruxiai as rx
from ruxiai import require

DATA = 'private/cast'
ALBUM = DATA + '/album.json'
CAP = 'role-portraits/1'
MAX_IMAGE = 8 * 1024 * 1024
STYLE = '原创人物插画，统一写实比例、柔和侧光和细腻笔触，素色中性背景。'


def _concept(key):
    # These cues are proposed art direction only. They never become source evidence.
    identity = author.sha(key.encode())
    accent = ('墨青', '栗棕', '海蓝', '灰绿', '赭红', '烟灰', '靛青', '米白')[int(identity[:2], 16) % 8]
    contour = ('轮廓方正', '眉弓清晰', '面部线条柔和', '下颌线分明', '脸颊圆润', '眉形平直')[int(identity[2:4], 16) % 6]
    return f'原文外貌待核。试画建议：{contour}，衣饰以{accent}点色。请按时代背景设计，交作者确认。'


# Emit only short visual attributes. Speech, plot context, jobs and relationship
# evidence are never copied into a request, even when they share a paragraph.
TRAITS = re.compile(
    r'(?:乌黑|银白|花白|灰白|雪白|黑色?|银色?|白色?|金色?|栗色|棕色|红色|深棕色|浅棕色|亚麻色)?'
    r'(?:齐肩短发|齐耳短发|披肩长发|长卷发|短卷发|长直发|寸头|平头|光头|双马尾|高马尾|马尾辫|麻花辫|'
    r'短发|长发|卷发|直发|碎发|刘海|络腮胡|山羊胡|八字胡|胡茬|胡须)'
    r'|(?:黑|白|银|金|红|灰)发|(?:浓|剑|细|柳叶)眉|(?:丹凤|杏|桃花|单眼皮|双眼皮)眼|单眼皮|双眼皮'
    r'|(?:鹅蛋|国字|瓜子|方|圆|长)脸|高鼻梁|雀斑|酒窝|(?:金丝|金框|黑框|银框|银丝|圆框|细框|无框|圆形)?眼镜'
    r'|(?:乌黑|银白|灰白|雪白|花白|棕色)的?头发|(?:皮肤|肤色|脸色|面色)(?:苍白|白皙|黝黑|古铜色)'
    r'|宽肩|肩膀宽阔|身材高大|高大|清瘦|瘦削|运动背心'
    r'|(?:黑|白|红|灰|蓝|靛蓝|青|墨绿|深蓝|藏蓝|浅蓝|米白|浅灰|深灰|棕|咖啡|褐|紫|黄|绿色?)色?'
    r'(?:运动背心|长衫|西装|外套|大衣|风衣|衬衣|衬衫|夹克|旗袍|长裙|连衣裙|毛衣|连帽衫|围巾|发带|帽子)'
    r'|\b(?:short|long|curly|straight|black|blond|brown|silver|red|grey|gray) hair\b'
    r'|\b(?:freckles|round glasses|beard|moustache|ponytail|blue eyes|brown eyes)\b', re.I)
UNSAFE = re.compile(r'(?i)(?:https?://|file://|[a-z]:[\\/]|\\\\|[<>]|\bBearer\s+|\bsk-[\w-]{8,}|'
                    r'(?:api[_ -]?key|token|密钥|密码)\s*[:=：])')


def _path(root, relative):
    path = root / relative
    require(not path.is_symlink() and path.resolve().is_relative_to(root), '形象册路径越界或指向链接')
    return path


def _file(root, folder, key, ext='.webp'):
    rx.identifier(key, '角色')
    # Prefix Windows device names even when they are legal package IDs.
    if re.fullmatch(r'con|prn|aux|nul|com\d|lpt\d', key):
        key = '_' + key
    return _path(root, f'{DATA}/{folder}/{key}{ext}')


def _json(root, name, limit=8 * 1024 * 1024):
    return rx.decode(rx.read_small(_path(root, name), limit))


def _clean(text, label, limit=600):
    pack02.text(text, label, limit)
    require(len(text) <= limit and not UNSAFE.search(text), label + ' 含地址、凭据或无效内容')
    return text.strip()


def _prompt(appearance, style):
    return ('为同一系列创作一张单人定妆照。2:3 竖幅，半身像，平视，双眼与完整发型清晰可辨，脸居中。'
            + appearance + '\n' + style + '\n保持同一张脸、发型与服装。无文字、水印、边框、证物或剧情提示。')


def _seal(row):
    fields = ('id', 'name', 'kind', 'asset', 'appearance', 'prompt', 'style', 'sha256', 'bound', 'boundToCard')
    return author.sha(rx.encode({k: row.get(k) for k in fields}))


def _album(root, required=True):
    if not _path(root, ALBUM).exists():
        require(not required, '请先运行 cast prepare 建立私有形象册')
        return None
    data = _json(root, ALBUM)
    require(type(data) is dict and data.get('version') == 1 and type(data.get('characters')) is list,
            '形象册格式不正确')
    seen, assets, hashes = set(), set(), set()
    for row in data['characters']:
        require(type(row) is dict and set('id name kind asset appearance prompt style sha256 pixels status bound'.split()) <= set(row),
                '角色定妆记录不完整')
        key = row['id']
        rx.identifier(key, '角色')
        rx.identifier(row['asset'], '定妆图')
        require(key not in seen and row['asset'] not in assets and row['kind'] in ('role', 'npc') and
                row['status'] in ('planned', 'review', 'locked'), '形象册有重复人物、素材或非法状态')
        seen.add(key)
        assets.add(row['asset'])
        prompt = _prompt(_clean(row['appearance'], '外貌设定'), _clean(row['style'], '统一风格'))
        require(row['prompt'] in (prompt, prompt.replace('2:3 竖幅，半身像', '正方形，胸像', 1)),
                '定妆提示已被改动，请通过 cast describe 修改未锁定的角色')
        if row['status'] != 'planned':
            require(type(row['sha256']) is str and re.fullmatch('[a-f0-9]{64}', row['sha256']) and
                    row['sha256'] not in hashes, '定妆图摘要无效或多个人物共用了同一张图')
            hashes.add(row['sha256'])
        if row['status'] == 'locked':
            legacy = 'boundToCard' not in row and row.get('seal') == author.sha(rx.encode({
                k: row[k] for k in ('id', 'name', 'kind', 'asset', 'appearance', 'prompt', 'style', 'sha256')}))
            require(legacy or row.get('seal') == _seal(row), '锁定的人物设定或图片摘要已改变')
        else:
            require('seal' not in row and not _file(root, 'locked', key).exists(), '不能回退已锁定人物')
    return data


def _person(data, role):
    rx.identifier(role, '角色')
    row = next((r for r in data['characters'] if r['id'] == role), None)
    require(row, '形象册没有这个人物')
    return row


def _portrait(root, row):
    require(row['status'] in ('review', 'locked'), '该角色尚未收图')
    folder = 'locked' if row['status'] == 'locked' else 'review'
    raw = rx.read_small(_file(root, folder, row['id']), MAX_IMAGE)
    require(author.sha(raw) == row['sha256'], '定妆图与审核摘要不一致')
    pack02.picture(raw)
    return raw


def image(root, role):
    root = author.project(root)
    return _portrait(root, _person(_album(root), role))


def _write_once(path, raw):
    if path.exists():
        require(rx.read_small(path, MAX_IMAGE) == raw, '原有图片不同，未覆盖')
    else:
        author.put(path, raw)


@contextmanager
def _edit(folder):
    root = author.project(folder)
    home = _path(root, DATA)
    home.mkdir(exist_ok=True)
    lock = _path(root, DATA + '/.busy')
    try:
        lock.mkdir()
    except FileExistsError:
        raise rx.Invalid('已有定妆操作进行中，请稍后重试') from None
    try:
        yield root
    finally:
        lock.rmdir()


def _save(root, data):
    # A request contains only a visual brief. Once a face is fixed the old
    # request is replaced by a receipt, so batch readers cannot submit it again.
    for row in data['characters']:
        job = dict(id=row['id'], status=row['status'], size='1024x1536', network=False)
        if row['status'] == 'planned':
            job.update(prompt=row['prompt'])
        else:
            job.update(sha256=row['sha256'])
        dest = _file(root, 'requests', row['id'], '.json')
        encoded = rx.encode(job)
        if not dest.exists() or rx.read_small(dest, 65536) != encoded:
            author.put(dest, encoded, replace=True)
    author.put(_path(root, ALBUM), data, replace=True)


def _requirements(story):
    records = {}
    for role in story['roles']:
        key = role['id']
        rx.identifier(key, '角色')
        require(key not in records and key != 'table', '玩家角色 ID 重复或保留')
        records[key] = dict(id=key, name=role['name'], kind='role', aliases=[], refs=[])
    return records


def status(root):
    root = author.project(root)
    story = _json(root, 'story.json', 2 * 1024 * 1024)
    data = _album(root, required=False)
    rows = data['characters'] if data else []
    present = {a['subject'] for a in story.get('art', []) if 'subject' in a}
    missing = [r['id'] for r in story['roles'] if r['id'] not in present]
    approved = {r['id'] for r in rows if r['kind'] == 'role' and r['status'] == 'locked' and r['bound']}
    pending = [r['id'] for r in story['roles'] if r['id'] in present and r['id'] not in approved]
    return dict(version=1, ready=data is not None, style=data['style'] if data else STYLE, characters=rows,
                existing=len(present), missing=missing, pendingReview=pending, complete=not (missing or pending), network=False)


def _source_text(report, job):
    if job is not None:
        import novel
        home = novel._private(job)
        task = novel._task(home)
        require(report.get('source') == task['source'], '小说原稿与本工程的来源不一致')
        for n in range(1, len(task['chunks']) + 1):
            for row in novel._chunk(home, task, n)['paragraphs']:
                yield row['p'], row['text']
    else:
        groups = ('roles', 'npcs', 'timeline', 'relations', 'acts', 'materials')
        rows = [r for key in groups for r in report.get(key, [])]
        rows.extend(report.get('endings', {}).values())
        if 'finale' in report:
            rows.append(report['finale'])
        for item in rows:
            for ref in item.get('refs', []):
                yield ref['p'], ref['quote']


def _traits(records, report, job):
    names = {}
    for record in records.values():
        for v in [record['name'], *record['aliases']]:
            _clean(v, '人物名或别名', 48)
            if v in names and names[v] != record['id']:
                names[v] = None
            else:
                names[v] = record['id']
    require(names, '至少需要一个角色')
    pattern = re.compile('|'.join(re.escape(v) for v in sorted(names, key=len, reverse=True)))
    for p, text in _source_text(report, job):
        require(type(p) is int and p >= 1 and type(text) is str, '小说证据信息不完整')
        for sentence in re.split(r'[。！？；!?\n]', text):
            if not TRAITS.search(sentence) or UNSAFE.search(sentence):
                continue
            people = {names[m[0]] for m in pattern.finditer(sentence)}
            if len(people) != 1 or None in people or re.search('没有|并非|不戴|不是|据说|像是|曾经|曾是', sentence):
                continue
            row = records[people.pop()]
            if len(row['refs']) >= 5 or len(row['traits']) >= 8:
                continue
            match = pattern.search(sentence)
            left = max(0, match.start() - 36)
            snippet = sentence[left:match.end() + 56].strip()
            traits = [m[0] for m in TRAITS.finditer(snippet) if m[0] not in row['traits']]
            if traits:
                row['traits'].extend(traits[:8 - len(row['traits'])])
                row['refs'].append(dict(p=p, quote=snippet))


def _profiles(rows, records):
    require(type(rows) is list, '人物设定须为数组')
    result = {}
    for row in rows:
        rx.keys(row, ['id', 'appearance'], '人物设定')
        key = row['id']
        rx.identifier(key, '人物设定')
        require(key in records and key not in result, '人物设定 ID 不存在或重复')
        result[key] = _clean(row['appearance'], '外貌设定')
    return result


def _identity(root, story, job):
    records = _requirements(story)
    report = {}
    if _path(root, 'private/novel/report.json').is_file():
        report = _json(root, 'private/novel/report.json', 32 * 1024 * 1024)
        for key, kind in [('roles', 'role'), ('npcs', 'npc')]:
            for item in report.get(key, []):
                identity = item['id']
                rx.identifier(identity, '小说人物')
                if kind == 'role':
                    if identity not in records or item['name'] != records[identity]['name']:
                        continue
                else:
                    require(identity not in records, 'NPC 与玩家编号冲突')
                    records[identity] = dict(id=identity, name=item['name'], kind='npc', refs=[])
                records[identity]['aliases'] = item.get('aliases', [])
    require(1 <= len(records) <= 210, '人物过多或未添加可玩角色')
    for row in records.values():
        row['traits'] = []
    _traits(records, report, job)
    return records


def _set_appearance(row, value, origin):
    row.update(appearance=value, origin=origin, prompt=_prompt(value, row['style']))


def prepare(root, *, job=None, style=None, profiles=None):
    with _edit(root) as root:
        story = _json(root, 'story.json', 2 * 1024 * 1024)
        records = _identity(root, story, job)
        existing = _album(root, required=False)
        old = {r['id']: r for r in existing['characters']} if existing else {}
        style = _clean(style or (existing['style'] if existing else STYLE), '统一风格')
        edits = _profiles(profiles if profiles is not None else [], records)
        portraits = {a['subject']: a for a in story.get('art', []) if 'subject' in a}
        require(all(k in records or r['status'] == 'planned' for k, r in old.items()),
                '已收图的人物不在最新名单中，请使用保留原人物的工程')
        data = dict(version=1, style=style, characters=[])
        for key, row in records.items():
            prior = old.get(key)
            if prior and prior['status'] != 'planned':
                require(prior['name'] == row['name'] and prior['kind'] == row['kind'], '已收图人物的身份已变化')
                require(key not in edits or edits[key] == prior['appearance'], '已收图的角色不能通过批量设定覆盖')
                data['characters'].append(prior)
                continue
            if prior and prior['name'] == row['name'] and job is None and prior['traits']:
                row.update(traits=prior['traits'], refs=prior['refs'])
            value = '、'.join(row['traits']) if row['traits'] else _concept(key)
            origin = 'source' if row['traits'] else 'design'
            if prior and prior['origin'] == 'manual' and prior['name'] == row['name']:
                value, origin = prior['appearance'], 'manual'
            if key in edits:
                value, origin = edits[key], 'manual'
            row.update(style=style, status='planned', pixels=None, sha256=None, bound=None,
                       asset='cast_' + author.sha(key.encode())[:20], boundToCard=None)
            _set_appearance(row, value, origin)
            if key in portraits:
                existing_ref = portraits[key]
                asset = existing_ref['id']
                rx.identifier(asset, '原有定妆图')
                raw = rx.read_small(_path(root, f'media/{asset}.webp'), MAX_IMAGE)
                pack02.picture(raw)
                row.update(asset=asset, bound=existing_ref, sha256=author.sha(raw), status='review', imported=True)
                _write_once(_file(root, 'review', key), raw)
            data['characters'].append(row)
        _save(root, data)
    return status(root)


def describe(root, role, appearance):
    with _edit(root) as root:
        data = _album(root)
        row = _person(data, role)
        require(row['status'] != 'locked', '人物已锁定，不能更换设定')
        _set_appearance(row, _clean(appearance, '外貌设定'), 'manual')
        _save(root, data)
    return status(root)


def _unique(data, row, digest):
    require(all(r['id'] == row['id'] or r.get('sha256') != digest for r in data['characters']),
            '不同人物不能使用同一张定妆图')


def receive(root, role, raw):
    import art
    with _edit(root) as root:
        data = _album(root)
        row = _person(data, role)
        require(row['status'] != 'locked' and not row['bound'], '已锁定或已绑定的定妆图不能更换')
        try:
            image_data, pixels = art.normalize(raw)
        except art.ArtError as exc:
            raise rx.Invalid(str(exc)) from None
        digest = author.sha(image_data)
        _unique(data, row, digest)
        author.put(_file(root, 'review', role), image_data, replace=True)
        row.update(status='review', sha256=digest, pixels=pixels, sourceSha256=author.sha(raw))
        _save(root, data)
    return status(root)


def approve(root, role, *, reviewed, sha256=None):
    with _edit(root) as root:
        data = _album(root)
        row = _person(data, role)
        require(reviewed is True and row['status'] in ('review', 'locked'), '请先收图并明确确认已核对人物、画面和泄密风险')
        raw = _portrait(root, row)
        require(sha256 is None or sha256 == row['sha256'], '待审图片已经变化，请重新查看')
        _write_once(_file(root, 'locked', role), raw)
        row.update(status='locked', seal=_seal(row))
        _save(root, data)
    return status(root)


def reuse(root, prior, role=None, *, confirmed=False, source_role=None):
    require(confirmed is True, '请逐一核对姓名和原图，确认是同一人物后再复用')
    require(not source_role or role is not None, '跨编号复用须同时指定当前角色 ID')
    prior = author.project(prior)
    require(root.resolve() != prior, '请选择另一份作者工程')
    verify_bound(prior, _json(prior, 'story.json', 2 * 1024 * 1024))
    library = _album(prior)
    sources = {r['id']: r for r in library['characters'] if r['status'] == 'locked'}
    with _edit(root) as root:
        data = _album(root)
        if source_role is not None:
            rx.identifier(source_role, '原人物')
        rows = [_person(data, role)] if role is not None else [r for r in data['characters'] if r['id'] in sources]
        require(rows, '上一册没有可按相同 ID 复用的已锁定人物')
        pending = []
        for row in rows:
            key = source_role or row['id']
            original = sources.get(key)
            require(original and original['name'] == row['name'], '原册未锁定该角色或姓名不一致，未套用旧定妆')
            raw = _portrait(prior, original)
            if row['status'] == 'locked':
                require(all(row[k] == original[k] for k in ('appearance', 'prompt', 'sha256')) and
                        _portrait(root, row) == raw, '已有不同定妆，不能覆盖')
                continue
            require(row['status'] == 'planned' and not row['bound'], '已有候选图或绑定，请勿用其他版本覆盖')
            _unique(data, row, original['sha256'])
            for k in ('appearance', 'prompt', 'style', 'sha256', 'pixels'):
                row[k] = original[k]
            row.update(status='locked', origin='reused', reusedFrom=key, seal=_seal(row))
            pending.append((row, raw))
        for row, raw in pending:
            _write_once(_file(root, 'locked', row['id']), raw)
        _save(root, data)
    return status(root)


def _cards(story):
    for act, scene in enumerate(story['acts'], 1):
        for card in scene['handouts']:
            yield card, dict(id=card['id'], act=act, scope=card['scope'], kind='handout', ending=None)
        for spot in scene.get('search', []):
            card = spot['paper']
            yield card, dict(id=card['id'], act=act, scope=card['scope'], kind='search', ending=None)
    endings = story['endings'] if 'endings' in story else {None: story['finale']}
    for ending, scene in endings.items():
        for card in scene['handouts']:
            yield card, dict(id=card['id'], act='finale', scope=card['scope'], kind='handout', ending=ending)


def verify_bound(folder, story):
    """Used by pack02.source02. A standard package does not need a private album."""
    root = folder.resolve()
    data = _album(root, required=False)
    if data is None:
        return
    playable = {r['id']: r['name'] for r in story['roles']}
    art = story.get('art', [])
    pages = {}
    for card, info in _cards(story):
        for index, asset in enumerate(card['pages'], 1):
            pages.setdefault(asset, []).append(dict(info, page=index))
    for reference in art:
        if 'subject' in reference:
            row = _person(data, reference['subject'])
            require(row['bound'] == reference, '公开定妆与形象册中的绑定不一致')
    protected = {}
    for row in data['characters']:
        ref = row['bound']
        card = row.get('boundToCard')
        if card is not None:
            require(row['kind'] == 'npc' and ref is None and pages.get(row['asset']) == [card] and
                    not any(a['id'] == row['asset'] for a in art), 'NPC 定妆的卡片、页码、可见范围或结局发生变化')
        elif ref is None:
            continue
        elif not (type(ref) is dict and ref in art and ref['id'] == row['asset'] and ref['use'] == 'portrait'):
            raise rx.Invalid('定妆已被删除或改变了发放位置')
        elif row['kind'] == 'role':
            require(playable.get(row['id']) == row['name'] and ref.get('subject') == row['id'] and
                    ref['act'] == 0 and ref['scope'] == 'table', '已锁定人物的身份或归属发生变化')
        else:
            require('subject' not in ref and 1 <= ref['act'] <= len(story['acts']) and
                    (ref['scope'] == 'table' or ref['scope'] in playable), '非玩家人物的发放范围无效')
        require(row['status'] == 'locked', '仍有未审核的导入定妆，请先核对原图并锁定')
        raw = rx.read_small(_path(root, f"media/{row['asset']}.webp"), MAX_IMAGE)
        require(raw == _portrait(root, row), '发布图片与已锁定定妆不一致')
        if row['kind'] == 'npc':
            protected[row['sha256']] = row['asset']
    if protected:
        # Changing only the asset ID must not bypass a discovery or ending gate.
        for asset in set(pages) | {a['id'] for a in art}:
            if asset in protected.values():
                continue
            rx.identifier(asset, '素材')
            raw = rx.read_small(_path(root, f'media/{asset}.webp'), MAX_IMAGE)
            require(author.sha(raw) not in protected, 'NPC 定妆不能以其他素材编号重复发放')


def _addition(root, row, raw):
    asset = row['asset']
    image_path = _path(root, f'media/{asset}.webp')
    record_path = _path(root, f'private/provenance/{asset}.json')
    require(not image_path.exists() and not record_path.exists(), '已有同名证物、图片或来源记录，未覆盖')
    row['seal'] = _seal(row)
    record = dict(id=asset, provider='cast', use='portrait', reviewed=True,
                  subject=row['id'], sha256=row['sha256'], fingerprint=row['seal'])
    return [(image_path, raw), (record_path, rx.encode(record))]


def _publish(root, data, meta, story, additions):
    pack02.validate02(meta, story)
    if not additions:
        return
    # Check all previously bound images, including imported portraits, before writing media.
    verify_bound(root, _json(root, 'story.json', 2 * 1024 * 1024))
    before = {k: _path(root, k).read_bytes() for k in ('story.json', 'manifest.json', ALBUM)}
    created = []
    try:
        for path, raw in additions:
            author.put(path, raw)
            created.append((path, raw))
        author.put(_path(root, ALBUM), data, replace=True)
        verify_bound(root, story)
        author.put(root / 'story.json', rx.encode(story), replace=True)
        author.put(root / 'manifest.json', meta, replace=True)
    except (ValueError, OSError):
        for path, raw in reversed(created):
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root) and path.read_bytes() == raw:
                path.unlink()
        for path, raw in before.items():
            if _path(root, path).read_bytes() != raw:
                author.put(_path(root, path), raw, replace=True)
        raise


def bind_card(root, role, card_id):
    """Place an NPC portrait only on an existing handout, discovery or ending card."""
    rx.identifier(card_id, '目标手卡')
    with _edit(root) as root:
        data = _album(root)
        row = _person(data, role)
        require(row['kind'] == 'npc' and row['status'] == 'locked' and not row['bound'],
                '仅未绑定公开立绘的已锁定 NPC 可追加到手卡')
        story = _json(root, 'story.json', 2 * 1024 * 1024)
        meta = _json(root, 'manifest.json', rx.LIMIT)
        matches = [(card, ref) for card, ref in _cards(story) if card['id'] == card_id]
        require(len(matches) == 1, '目标手卡不存在或 ID 有歧义')
        card, info = matches[0]
        if row.get('boundToCard'):
            require(row['boundToCard']['id'] == card_id, '该定妆已绑定其他手卡')
            verify_bound(root, story)
        else:
            card['pages'].append(row['asset'])
            row['boundToCard'] = dict(info, page=len(card['pages']))
            _publish(root, data, meta, story, _addition(root, row, _portrait(root, row)))
    return status(root)


def apply(root, role=None, *, act=None, scope=None):
    with _edit(root) as root:
        data = _album(root)
        story = _json(root, 'story.json', 2 * 1024 * 1024)
        meta = _json(root, 'manifest.json', rx.LIMIT)
        names = {r['id']: r['name'] for r in story['roles']}
        art = story.setdefault('art', [])
        selected = [_person(data, role)] if role is not None else [
            r for r in data['characters'] if r['kind'] == 'role' and r['status'] == 'locked']
        require(selected, '暂无可绑定的已锁定玩家定妆')
        additions = []
        for row in selected:
            require(row['status'] == 'locked', '请先审核并锁定这张定妆')
            require(not row.get('boundToCard'), '定妆已随手卡发放，不能改为通用立绘')
            key, asset = row['id'], row['asset']
            raw = _portrait(root, row)
            if row['kind'] == 'role':
                require(act is None and scope is None and names.get(key) == row['name'], '玩家定妆须与当前角色一致，并在选角时公开')
                ref = dict(id=asset, use='portrait', label=row['name'], act=0, scope='table', subject=key)
            else:
                require(type(act) is int and 1 <= act <= len(story['acts']) and type(scope) is str and
                        (scope == 'table' or scope in names), '非玩家人物须明确指定可见幕次与可见角色或 table')
                ref = dict(id=asset, use='portrait', label=row['name'], act=act, scope=scope)
            if row['bound'] is not None:
                bound = row['bound']
                require(bound in art and dict(bound, label=ref['label']) == ref, '该定妆已有其他绑定，不能暗中替换')
                require(rx.read_small(_path(root, f'media/{asset}.webp'), MAX_IMAGE) == raw, '已绑定的定妆图发生变化')
                continue
            require(not any(a['id'] == asset or a.get('subject') == key for a in art), '素材或玩家位置已被占用')
            row['bound'] = ref
            art.append(ref)
            additions.extend(_addition(root, row, raw))
        if any('subject' in item for item in art) and CAP not in meta['requires']:
            meta['requires'].append(CAP)
        _publish(root, data, meta, story, additions)
    return status(root)


def command(a):
    if a.op == 'prepare':
        profiles = rx.decode(rx.read_small(a.profiles, 512 * 1024)) if a.profiles else None
        return prepare(a.project, job=a.job, style=a.style, profiles=profiles)
    if a.op == 'status':
        return status(a.project)
    if a.op == 'describe':
        return describe(a.project, a.id, a.appearance)
    if a.op == 'receive':
        return receive(a.project, a.id, rx.read_small(a.file, 24 * 1024 * 1024))
    if a.op == 'approve':
        return approve(a.project, a.id, reviewed=a.reviewed, sha256=a.sha256)
    if a.op == 'reuse':
        return reuse(a.project, a.prior, a.id, confirmed=a.same_person, source_role=a.source_id)
    if a.card is not None:
        require(a.id and a.act is None and a.scope is None, '绑定手卡必须指定 NPC ID，并继承原卡的幕次与范围')
        return bind_card(a.project, a.id, a.card)
    return apply(a.project, a.id, act=a.act, scope=a.scope)


def _options(parser):
    ops = parser.add_subparsers(dest='op', required=True)
    for name, desc in [('prepare', '从小说或现有角色建立私有定妆任务'), ('status', '查看定妆状态、审核证据和缺图角色'),
                       ('describe', '补充未锁定人物的外貌设定'), ('receive', '接收一张本机图片供审核'),
                       ('approve', '目视审核后锁定图片与设定'), ('reuse', '从上一卷或上一版复用已锁定形象'),
                       ('apply', '绑定已锁定的玩家肖像或显式安排 NPC 出场')]:
        p = ops.add_parser(name, help=desc)
        p.set_defaults(handler=command)
        p.add_argument('project', type=Path)
        if name == 'prepare':
            p.add_argument('--job', type=Path, help='与该改编工程同源的小说分析目录')
            p.add_argument('--style')
            p.add_argument('--profiles', type=Path, help='作者补充的 JSON 数组，每项含 id、appearance')
        if name not in ('prepare', 'status'):
            p.add_argument('--id', required=name in ('describe', 'receive', 'approve'), help='固定角色 ID')
        if name == 'describe':
            p.add_argument('--appearance', required=True)
        if name == 'receive':
            p.add_argument('--file', type=Path, required=True)
        if name == 'approve':
            p.add_argument('--reviewed', action='store_true')
            p.add_argument('--sha256', help='确认审核时看到的 WebP 摘要')
        if name == 'reuse':
            p.add_argument('--from', type=Path, dest='prior', required=True)
            p.add_argument('--source-id', help='同一人物在原工程中的编号，同时指定 --id')
            p.add_argument('--same-person', action='store_true', help='已逐一核对原图、姓名与身份')
        if name == 'apply':
            p.add_argument('--card', help='将 NPC 形象仅追加给既有手卡、搜证卡或结局卡')
            p.add_argument('--act', type=int, help='NPC 首次出场幕次')
            p.add_argument('--scope', help='NPC 可见范围，玩家 ID 或 table')


def attach(subs):
    _options(subs.add_parser('cast', help='定妆、审图并复用锁定的角色形象，不联网'))


if __name__ == '__main__':
    import argparse
    import json
    import sys
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty() and hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf8', errors='backslashreplace')
    cli = argparse.ArgumentParser(description='入戏 · 本地角色定妆')
    _options(cli)
    try:
        print(json.dumps(command(cli.parse_args()), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print('无法完成定妆。', error, file=sys.stderr)
        sys.exit(2)
