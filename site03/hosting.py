"""Optional authored prompts for the LAN host. No gameplay writes and no package-provided code."""
import hashlib
import importlib.util
from pathlib import Path
import re
import secrets

import ruxiai as rx
from store import check, Problem, check_archive

LIMIT = 1024 * 1024
CALL_LIMIT = 48
SCHEMA = """CREATE TABLE IF NOT EXISTS dm_rooms (
    room TEXT PRIMARY KEY REFERENCES rooms(code) ON DELETE CASCADE,
    addon BLOB NOT NULL, mode TEXT NOT NULL, progress BLOB NOT NULL
)"""


def _engine():
    path = Path(__file__).resolve().parents[1] / 'addons/dm/skills/ruxiai-dm/scripts/flow.py'
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location('ruxiai_host_flow', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


flow = _engine()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    check(flow is not None and len(raw) <= LIMIT, '未安装主持扩展或文件过大')
    a = rx.decode(raw)
    flow.keys(a, 'format base policy nodes')
    flow.keys(a['base'], 'id revision sha256')
    check(a['format'] == flow.FORMAT and rx.encode(a['policy']) == rx.encode(flow.POLICY),
          '主持方案必须可跳过，且不能控制进度')
    key = a['base']['sha256']
    check(type(key) is str and re.fullmatch('[0-9a-f]{64}', key), '原包摘要无效')
    return a


def validate(raw, package):
    a = decode(raw)
    pair = check_archive(package)
    m = pair[0]
    check(rx.encode(a['base']) == rx.encode(dict(id=m['id'], revision=m['revision'], sha256=digest(package))),
          '主持方案与原包版本不符')
    flow.validate(a['nodes'], pair)
    return a


class Director:
    def __init__(self, store):
        self.store = store
        self.plans = {}
        self.skipped = 0

    def scan(self):
        s = self.store
        files = sorted(s.library.glob('*.ruxidm'))
        if s.demo:
            files.append(Path(s.demo) / 'signal-room.ruxidm')
        plans = {}
        skipped = 0
        for f in files:
            try:
                if not f.exists() and s.demo and f.parent == Path(s.demo):
                    continue
                raw = rx.read_small(f, LIMIT)
                key = decode(raw)['base']['sha256']
                check(key in s.items, '先导入原包')
                if key in plans:
                    if plans[key][0] != digest(raw):
                        skipped += 1
                    continue
                validate(raw, s._source(key)[1])
                plans[key] = (digest(raw), f)
            except (OSError, Problem, ValueError, KeyError, TypeError, RecursionError, OverflowError):
                skipped += 1
        self.plans, self.skipped = plans, skipped

    def install(self, raw):
        s = self.store
        with s.condition:
            key = decode(raw)['base']['sha256']
            check(key in s.items, '请先导入与此方案完全匹配的原版主持包', 409)
            validate(raw, s._source(key)[1])
            target = s.library / (key + '.ruxidm')
            existed = key in self.plans and self.plans[key][0] == digest(raw)
            if not existed:
                check(key not in self.plans, '已有不同的方案，请先在主持设备备份并移走旧方案，再重新扫描', 409)
                try:
                    with target.open('xb') as out:
                        out.write(raw)
                except FileExistsError:
                    check(target.is_file() and rx.read_small(target, LIMIT) == raw, '同名方案冲突，已保留原文件', 409)
                self.plans[key] = (digest(raw), target)
            return dict(digest=key, existing=existed)

    def attach(self, code, key, package, mode, expected):
        s = self.store
        check(mode in ('local', 'ai') and (mode == 'local' or s.adviser), '当前主持模式不可用')
        plan = self.plans.get(key)
        check(plan and expected == plan[0], '主持方案有更新，请刷新后重新选择，或选「原版」开局', 409)
        raw = rx.read_small(plan[1], LIMIT)
        check(digest(raw) == expected, '主持方案已变动，请重新扫描', 409)
        validate(raw, package)
        s.db.execute(SCHEMA)
        state = dict(records={}, requests={}, revision=0,
                     provider=s.adviser.name if mode == 'ai' else None)
        s.db.execute('INSERT INTO dm_rooms VALUES(?,?,?,?)', (code, raw, mode, rx.encode(state)))

    def enabled(self, code):
        s = self.store
        with s.condition:
            return bool(flow and s.db is not None and
                        s.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dm_rooms'").fetchone()
                        and s.db.execute('SELECT 1 FROM dm_rooms WHERE room=?', (code,)).fetchone())

    def _load(self, token):
        s = self.store
        room, seat = s._auth(token)
        code = room['code']
        check(room['started'] and self.enabled(code), '本局未启用主持', 409)
        game = s._table(room)
        row = s.db.execute('SELECT * FROM dm_rooms WHERE room=?', (code,)).fetchone()
        a = decode(row['addon'])
        check(a['base']['sha256'] == room['digest'], '本局主持记录不匹配', 409)
        state = rx.decode(row['progress'])
        roles = {role['id']: role['name'] for role in game.roles}
        if hasattr(game, 'seats'):
            seats = {role: i for i, assigned in enumerate(game.seats) for role in assigned}
        else:
            seats = {role: i for i, role in enumerate(roles)}
        current = 0 if game.phase == 'assign' else game.index + 1
        active = game.phase == 'read' and seat not in game.answers
        session = flow.Session(a['nodes'], seats)
        for key, node in session.nodes.items():
            if node['act'] > current:
                break
            if node['act'] > session.act:
                session.enter(node['act'])
            if node['channel'] == 'per_role':
                for role, record in state['records'].get(key, {}).items():
                    session.confirm(key, seats[role], role, record['note'], record['release'])
                if (node['act'] < current or game.phase != 'read') and key not in session.closed:
                    session.expire(key)
        if session.act < current:
            session.enter(current)
        provider = s.adviser if (row['mode'] == 'ai' and s.adviser
                                 and state.get('provider') == s.adviser.name) else None
        return Room(code, seat, current, active, roles, session, state, provider, game.phase)

    def _save(self, room):
        room.data['revision'] += 1
        self.store.db.execute('UPDATE dm_rooms SET progress=? WHERE room=?', (rx.encode(room.data), room.code))

    def view(self, token):
        with self.store.condition:
            return self._load(token).view()

    def post(self, token, obj):
        check(type(obj) is dict, '请求格式错误')
        s = self.store
        op = obj.get('op')
        check(op in ('record', 'ask', 'table'), '未知主持操作')
        fields = ['op', 'act', 'node', 'role']
        rx.keys(obj, fields + (['note', 'release', 'shareAI'] if op == 'record' else
                               ['consent'] + (['note'] if op == 'ask' else [])), '主持操作')
        key, role = obj['node'], obj['role']
        rx.identifier(key, '节点')
        rx.identifier(role, '角色')
        note = obj.get('note', '')
        if note != '':
            flow.line(note)
        slot = key + '.' + role
        with s.write():
            room = self._load(token)
            session = room.session
            check(room.active and type(obj['act']) is int and room.act == obj['act'], '本幕已经结束或已确认', 409)
            if op == 'table':
                check(room.seat == 0 and role == 'table', '仅房主可以请求全桌追问', 403)
                brief = session.table(key)
                check(room.can_send(brief) and len(brief['choices']) > 1, '此时无需 AI 选题，或仍有人没同意发送。可以按剧本继续')
            else:
                check(session.seats.get(role) == room.seat, '无权操作其他角色', 403)
                brief = session.interview(key, room.seat, role, note)
            if op == 'record':
                release = obj['release']
                check(type(obj['shareAI']) is bool and (not obj['shareAI'] or (release and room.provider)),
                      '请分别确认公开与模型使用范围')
                session.confirm(key, room.seat, role, note, release)
                room.data['records'].setdefault(key, {})[role] = dict(note=note, release=release, shareAI=obj['shareAI'])
                self._save(room)
                return room.view()
            check(room.provider and obj['consent'] is True, '请先确认本次是否交给 AI 处理', 403)
            check(op == 'table' or 'followup' in brief['choices'], '请先回答有补问的题目')
            calls = room.data['requests']
            check(slot not in calls and len(calls) < CALL_LIMIT, '本项已有调用记录或本局已达上限', 409)
            ticket = secrets.token_hex(12)
            calls[slot] = dict(ticket=ticket, pick=None)
            self._save(room)
        # Never wait for the model while the game writer is locked. Save the reservation first.
        meter = {}
        try:
            pick = room.provider.choose(brief, meter=meter)
        except Exception:
            pick = None
        with s.write():
            fresh = self._load(token)
            call = fresh.data['requests'].get(slot)
            check(fresh.active and room.act == fresh.act and call and call['ticket'] == ticket
                  and role not in fresh.data['records'].get(key, {}), '进度已变，已丢弃迟到回复', 409)
            if op == 'table':
                check(fresh.session.table(key) == brief, '公开发言有变化，请先按剧本继续', 409)
            call['pick'] = pick if type(pick) is str and pick in brief['choices'] else None
            if meter:
                call['usage'] = meter
            self._save(fresh)
            return fresh.view()


class Room:
    def __init__(self, code, seat, act, active, roles, session, data, provider, phase):
        self.code, self.seat, self.act, self.active = code, seat, act, active
        self.roles, self.session, self.data = roles, session, data
        self.provider, self.phase = provider, phase

    def can_send(self, brief):
        return all(self.data['records'][ref.split('.')[0]][ref.split('.')[1]]['shareAI']
                   for ref in brief['claims'])

    def view(self):
        s = self.session
        table, mine, public = [], [], []
        requests = self.data['requests']
        for key, node in s.nodes.items():
            if node['act'] > self.act:
                break
            if node['channel'] == 'table':
                if node['act'] != self.act or self.phase != 'read':
                    continue
                brief = s.table(key)
                options = brief['choices']
                pick = requests.get(key + '.table', {}).get('pick')
                default = max(options, key=lambda k: (len(node['options'][k]['needs']), k == 'default'))
                table.append(dict(id=key, trigger=node['trigger'], line=options.get(pick, options[default]),
                                  asked=key + '.table' in requests, selected=bool(pick),
                                  canAsk=self.seat == 0 and self.can_send(brief) and len(options) > 1))
                continue
            for claim in s.released.get(key, {}).values():
                public.append(dict(act=node['act'], name=self.roles[claim['role']], text=claim['claim']))
            for role, t in node['targets'].items():
                if s.seats.get(role) != self.seat:
                    continue
                record = self.data['records'].get(key, {}).get(role)
                if not record and (node['act'] < self.act or self.phase != 'read'):
                    continue
                req = requests.get(key + '.' + role)
                prior = {ref: s.private[ref, role] for ref in node['recall']
                         if ref in s.closed and s.private.get((ref, role))}
                mine.append(dict(id=key, act=node['act'], role=role, name=self.roles[role], trigger=node['trigger'],
                                 question=t['ask'], extra=t['followup'], release=t['release'],
                                 prior=[dict(act=s.nodes[k]['act'], note=v) for k, v in prior.items()],
                                 saved=record, asked=req is not None, pick=req['pick'] if req else None))
        meter = None
        if self.seat == 0 and requests:
            usage = [r['usage'] for r in requests.values() if 'usage' in r]
            meter = dict(limit=CALL_LIMIT, sent=len(requests), reported=len(usage),
                         input=sum(x['input'] for x in usage), output=sum(x['output'] for x in usage))
        return dict(act=self.act, phase=self.phase, active=self.active, revision=self.data['revision'], meter=meter,
                    provider=self.provider.name if self.provider else None, budget=max(0, CALL_LIMIT-len(requests)),
                    public=public, mine=mine, table=table)
