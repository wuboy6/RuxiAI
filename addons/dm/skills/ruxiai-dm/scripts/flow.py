"""Optional DM rehearsal. This module cannot open a package, act on a room or call a provider."""
import re
from copy import deepcopy
from itertools import product

FORMAT = 'ruxi.dm/0.1'
POLICY = {'optional': True, 'fallback': 'original_game', 'modelConsent': 'per_call',
          'onTimeout': 'skip', 'publish': 'approved_claims_only', 'progression': 'none'}


def need(cond, reason):
    if not cond:
        raise ValueError(reason)


def keys(row, names):
    need(type(row) is dict and set(row) == set(names.split()), '字段缺失或含未支持的控制项')


def ident(s):
    need(isinstance(s, str) and re.fullmatch('[a-z][a-z0-9_-]{0,31}', s), '无效的节点或选项 ID')


def line(s):
    need(isinstance(s, str) and 0 < len(s.strip()) <= 400 and '[待填]' not in s
         and not re.search(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]', s),
         '主持话术需为 1 至 400 字的已审阅单行文本')


def distinct(items, possible, limit):
    need(type(items) is list and len(items) <= limit
         and all(type(k) is str and k in possible for k in items)
         and len(set(items)) == len(items), '引用重复、越界或未在前文声明')


def validate(nodes, pair):
    """Only static questions. No code, write targets, credentials, arbitrary story paths or game actions."""
    meta, story = pair[:2]
    roles = {r['id'] for r in story['roles']}
    need(type(nodes) is list and 1 <= len(nodes) <= 64, '方案须有 1 至 64 个可选主持节点')
    known, interviews, previous = set(), {}, 0
    for node in nodes:
        need(type(node) is dict and node.get('channel') in ('table', 'per_role'), '未知频道')
        private = node['channel'] == 'per_role'
        keys(node, 'id act trigger channel task recall ' + ('targets' if private else 'options'))
        key, act = node['id'], node['act']
        ident(key)
        need(key not in known, '节点 ID 冲突')
        known.add(key)
        need(type(act) is int and max(1, previous) <= act <= len(story['acts']), '请按原幕次顺序编排')
        previous = act
        need(node['trigger'] in ('enter', 'request', 'before_ready'), '未知触发时点')
        line(node['task'])
        refs = node['recall']
        distinct(refs, interviews, 6)
        if private:
            targets = node['targets']
            need(type(targets) is dict and targets and set(targets) <= roles, '需要原作中的目标角色')
            for role, t in targets.items():
                keys(t, 'ask followup release')
                line(t['ask'])
                if t['followup'] is not None:
                    line(t['followup'])
                if t['release'] is not None:
                    line(t['release'])
            interviews[key] = targets
        else:
            choices = node['options']
            need(type(choices) is dict and 1 <= len(choices) <= 8 and 'default' in choices,
                 '全桌节点需要 default 以及至多七个追问')
            allowed = {ref + '.' + r for ref in refs for r, t in interviews[ref].items()
                       if t['release'] is not None}
            for option, item in choices.items():
                ident(option)
                keys(item, 'line needs')
                line(item['line'])
                distinct(item['needs'], allowed, 10)
            need(not choices['default']['needs'], '默认追问不得依赖玩家披露')


class Session:
    """One game only. Caller provides authenticated role bindings and current read-phase act.
    All results are expendable advice, never game commands. Do not expose this object to clients.
    """
    def __init__(self, nodes, seats):
        self.nodes = {n['id']: deepcopy(n) for n in nodes}
        self.seats = dict(seats)
        self.act = 0
        self.closed = set()
        self.pending = {}
        self.released = {}
        self.private = {}
        self.followed = set()

    def enter(self, act):
        need(type(act) is int and act > self.act, '幕次不可回退')
        for key in list(self.pending):
            self.expire(key)
        self.act = act

    def _node(self, key, channel):
        n = self.nodes.get(key)
        need(n and n['act'] == self.act and n['channel'] == channel and key not in self.closed,
             '节点不可用或已经结束')
        return n

    def _target(self, key, seat, role):
        n = self._node(key, 'per_role')
        need(type(seat) is int and self.seats.get(role) == seat and role in n['targets'],
             '不能操作该角色')
        need(role not in self.pending.get(key, {}), '已经确认')
        return n, n['targets'][role]

    def interview(self, key, seat, role, answer=''):
        n, t = self._target(key, seat, role)
        if answer:
            line(answer)
        choices = {'finish': '结束询问'}
        if t['followup'] and answer and (key, role) not in self.followed:
            choices['followup'] = t['followup']
        return {'task': n['task'], 'audience': role, 'question': t['ask'], 'answer': answer,
                'prior': {ref: self.private[(ref, role)] for ref in n['recall']
                          if (ref, role) in self.private and ref in self.closed},
                'choices': choices}

    def followup(self, key, seat, role, answer, model=None, *, consent=False):
        brief = self.interview(key, seat, role, answer)
        if 'followup' not in brief['choices'] or model is None or consent is not True:
            return None
        self.followed.add((key, role))
        reply = choose(brief, model, consent=True)
        if self.act != self.nodes[key]['act'] or key in self.closed or role in self.pending.get(key, {}):
            return None
        return reply

    def disclosure(self, key, seat, role):
        """Show only this role the exact sentence before asking for approval."""
        return self._target(key, seat, role)[1]['release']

    def confirm(self, key, seat, role, note, approved_text=None):
        n, t = self._target(key, seat, role)
        approve = approved_text is not None
        need(not approve or (type(approved_text) is str and approved_text == t['release']),
             '仅能确认当前角色看过并批准的准确公开句')
        if note != '':
            line(note)
        need(not approve or note.strip(), '未回答默认不公开')
        self.private[(key, role)] = note
        answers = self.pending.setdefault(key, {})
        answers[role] = approve
        if set(answers) == set(n['targets']).intersection(self.seats):
            self.expire(key)

    def expire(self, key):
        """Resolve outstanding replies as withheld. Never expose raw notes, non-replies or refusal reasons."""
        n = self._node(key, 'per_role')
        answered = self.pending.pop(key, {})
        self.released[key] = {key + '.' + r: {'role': r, 'claim': t['release'], 'status': 'player_claim'}
                              for r, t in n['targets'].items() if answered.get(r) is True}
        self.closed.add(key)

    def table(self, key):
        n = self._node(key, 'table')
        claims = {k: deepcopy(v) for ref in n['recall'] for k, v in self.released.get(ref, {}).items()}
        options = {k: v['line'] for k, v in n['options'].items() if set(v['needs']) <= claims.keys()}
        return {'task': n['task'], 'audience': 'table', 'claims': claims, 'choices': options}


def choose(brief, model=None, *, consent=False):
    """Only a known question ID may cross the model boundary. None means play the original flow."""
    if model is None or consent is not True:
        return None
    try:
        result = model(deepcopy(brief))
    except Exception:
        return None
    if type(result) is not str or (result == 'finish' and 'claims' not in brief):
        return None
    return brief['choices'].get(result)


def rehearse(pair, nodes):
    validate(nodes, pair)
    m, s = pair[:2]
    roles = [r['id'] for r in s['roles']]
    runs = 0
    def failure(_):
        raise TimeoutError
    for players in m['players']:
        cast = roles if len(pair) == 3 else roles[:players]
        for order, mode in product((cast, list(reversed(cast))), ('allow', 'withhold', 'some', 'expire')):
            seats = {role: i % players for i, role in enumerate(order)}
            session = Session(nodes, seats)
            expected = {}
            for n in nodes:
                k = n['id']
                if n['act'] > session.act:
                    session.enter(n['act'])
                if n['channel'] == 'per_role':
                    for i, role in enumerate(order):
                        if role not in n['targets'] or mode == 'expire' and i % 2 == 0:
                            continue
                        brief = session.interview(k, seats[role], role, '试演答复')
                        need(all(value == '演练-' + role for value in brief['prior'].values()), '跨角色记忆泄露')
                        allow = n['targets'][role]['release'] is not None and (
                            mode == 'allow' or mode == 'some' and i % 2 == 0)
                        sentence = session.disclosure(k, seats[role], role) if allow else None
                        session.confirm(k, seats[role], role, '演练-' + role, sentence)
                        if allow:
                            expected[k + '.' + role] = n['targets'][role]['release']
                    if k not in session.closed:
                        session.expire(k)
                else:
                    brief = session.table(k)
                    need({r: v['claim'] for r, v in brief['claims'].items()} ==
                         {r: val for r, val in expected.items() if r.split('.')[0] in n['recall']},
                         '跨幕公开范围错误')
                    for opt, row in n['options'].items():
                        need((opt in brief['choices']) == all(x in expected for x in row['needs']),
                             '追问来源未获批准')
                need(choose(brief, failure, consent=True) is None and
                     choose(brief, lambda _: {'advance': True}, consent=True) is None, '无效回复不能推进')
            runs += 1
    return runs
