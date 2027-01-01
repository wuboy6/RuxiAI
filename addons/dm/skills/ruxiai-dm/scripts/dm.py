#!/usr/bin/env python3
"""Stage two only. No network, writes only a fresh external work folder and one new companion."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import flow
from flow import need

LIMIT = 1024 * 1024
MAX_PACK = 160 * 1024 * 1024


def raw(path, limit):
    need(path.is_file() and not path.is_symlink(), '输入须为普通文件')
    with path.open('rb') as file:
        data = file.read(limit + 1)
    need(len(data) <= limit, '文件超出限制')
    return data


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False,
                       allow_nan=False) + '\n').encode('utf-8')


def put(path, data):
    need(len(data) <= LIMIT, '增强内容超过 1 MiB')
    with path.open('xb') as f:
        f.write(data)


def dependency(root):
    root = root.resolve()
    need((root / 'SKILL.md').is_file() and (root / 'scripts/ruxiai.py').is_file(),
         '请先运行原 ruxiai Skill。若两者未并排安装，请用 --base-skill 指向可信原 Skill 目录')
    sys.path.insert(0, str(root / 'scripts'))
    import ruxiai
    import author
    need(Path(ruxiai.__file__).resolve().parent == root / 'scripts', '原 Skill 加载位置不正确')
    return ruxiai, author.VERSION


def gate(rx, version, path, oracle):
    need(path.suffix == '.ruxipack', '请先用原 Skill 制作并验收 .ruxipack 主持包')
    data = raw(path, MAX_PACK)
    pair = rx.unpack_bytes(data)
    m, story = pair[:2]
    routes = rx.simulate(pair)
    need([r['players'] for r in routes] == m['players'] and
         all(r['routes'] > 0 and (len(pair) == 2 or r['phase'] == 'end') for r in routes),
         '原版未完成全部人数的通关模拟')
    binding = {'id': m['id'], 'revision': m['revision'], 'sha256': sha(data)}
    report = {'base': binding, 'engine': version, 'routes': routes, 'oracle': None}
    if oracle is not None:
        from evidence import audit
        checked = audit(path, oracle)
        need(checked['artifact'] == binding['sha256'], '验收期间原包发生变化')
        report['oracle'] = checked['sourceOracle']
    return pair, report


def protect(work, base, skill):
    folder = work.resolve()
    need(not work.is_symlink() and not base.resolve().is_relative_to(folder)
         and not folder.is_relative_to(skill.resolve())
         and not folder.is_relative_to(HERE.parent)
         and not any((p / '.ruxiai').exists() for p in (folder, *folder.parents)),
         '增强工作区须放在原工程和技能目录之外的单独新目录')
    return folder


def outline(pair):
    m, story = pair[:2]
    return {'players': m['players'], 'roles': [r['id'] for r in story['roles']],
            'acts': [{'act': i, 'title': a['title'], 'questions': a.get('questions', []),
                      'hintCount': len(a.get('hints', [])),
                      'mechanisms': [k for k in ('table', 'search', 'cue') if k in a]}
                     for i, a in enumerate(story['acts'], 1)]}


def companion(binding, nodes):
    return dict(format=flow.FORMAT, base=binding, policy=flow.POLICY, nodes=nodes)


def verify(rx, data, pair, binding):
    addon = rx.decode(data)
    flow.keys(addon, 'format base policy nodes')
    need(encode(addon['base']) == encode(binding), '增强文件对应的原包已改变，须重新验收')
    need(addon['format'] == flow.FORMAT and encode(addon['policy']) == encode(flow.POLICY),
         '不受支持的增强协议或控制项')
    trials = flow.rehearse(pair, addon['nodes'])
    return addon['nodes'], trials


def optional(rx, path, pair, binding, *, enabled=False):
    """For a trusted local adapter. Disabled, absent, mismatched or malformed files yield no DM nodes."""
    if enabled is not True:
        return []
    try:
        return verify(rx, raw(path, LIMIT), pair, binding)[0]
    except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError):
        return []


def run(args):
    rx, version = dependency(args.base_skill)
    pair, baseline = gate(rx, version, args.package, args.expect)
    binding = baseline['base']
    result = {'base': binding, 'players': pair[0]['players'],
              'offlineRoutes': sum(r['routes'] for r in baseline['routes']),
              'sourceAudit': baseline['oracle'] is not None, 'modelCalls': 0}
    if args.op == 'prepare':
        work = protect(args.work, args.package, args.base_skill)
        plan = {'base': binding, 'nodes': []}
        if args.example:
            plan = rx.decode(raw(HERE.parent / 'assets/signal-room.json', LIMIT))
            need(encode(plan['base']) == encode(binding), '示范方案只适用于配套灯台教学包')
        files = {'baseline.json': baseline, 'plan.json': plan, 'outline.json': outline(pair)}
        need(sha(raw(args.package, MAX_PACK)) == binding['sha256'], '验收期间原包改变')
        work.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name, content in files.items():
            put(work / name, encode(content))
        return dict(result, stage='baseline_passed', next='仅编辑新目录 plan.json 的 nodes')
    if args.op == 'build':
        work = protect(args.work, args.package, args.base_skill)
        need(encode(rx.decode(raw(work / 'baseline.json', LIMIT))) == encode(baseline),
             '原版验收记录不匹配，请核对原包、原 Skill 版本和 --expect，再另建工作区')
        plan = rx.decode(raw(work / 'plan.json', LIMIT))
        flow.keys(plan, 'base nodes')
        need(encode(plan['base']) == encode(binding), '方案与待升级原包不匹配')
        data = encode(companion(binding, plan['nodes']))
        out = work / 'upgrade.ruxidm'
    else:
        out = args.addon
        need(out.suffix == '.ruxidm', '请指定 .ruxidm 增强文件')
        data = raw(out, LIMIT)
    nodes, trials = verify(rx, data, pair, binding)
    need(sha(raw(args.package, MAX_PACK)) == binding['sha256'], '复验期间原包改变')
    if args.op == 'build':
        put(out, data)
    if args.op == 'brief':
        target = next((n for n in nodes if n['id'] == args.node), None)
        need(target, '找不到指定节点')
        roles = {r['id']: i for i, r in enumerate(pair[1]['roles'])}
        session = flow.Session(nodes, roles)
        if target['channel'] == 'table':
            need(not args.role, '全桌预览无需指定角色')
            flow.distinct(args.simulate_release,
                          {ref + '.' + role for ref in target['recall']
                           for role, t in session.nodes[ref]['targets'].items() if t['release'] is not None}, 60)
            for node in nodes:
                ref = node['id']
                if ref not in target['recall']:
                    continue
                if node['act'] > session.act:
                    session.enter(node['act'])
                for role in node['targets']:
                    if ref + '.' + role in args.simulate_release:
                        sentence = session.disclosure(ref, roles[role], role)
                        session.confirm(ref, roles[role], role, '作者模拟', sentence)
                if ref not in session.closed:
                    session.expire(ref)
            if target['act'] > session.act:
                session.enter(target['act'])
            return session.table(args.node)
        session.enter(target['act'])
        need(not args.simulate_release, '私聊预览不接收公开模拟项')
        need(args.role in roles, '请指定要预览的目标角色')
        return {'brief': session.interview(args.node, roles[args.role], args.role),
                'showOnlyToRole': session.disclosure(args.node, roles[args.role], args.role)}
    return dict(result, stage='companion_built' if args.op == 'build' else 'verified',
                nodes=len(nodes), rehearsals=trials, companionSha256=sha(data), originalUnchanged=True)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description='可选主持升级，先离线复验原包，再另存主持方案')
    for_commands = parser.add_subparsers(dest='op', required=True)
    for name in ('prepare', 'build', 'verify', 'brief'):
        p = for_commands.add_parser(name)
        p.add_argument('package', type=Path)
        p.add_argument('--base-skill', type=Path, default=HERE.parents[1] / 'ruxiai',
                       help='可信的 ruxiai Skill 根目录，默认读取并排安装的原 Skill')
        p.add_argument('--expect', type=Path, help='原制作阶段的独立验收预期表')
        p.add_argument('--work' if name in ('prepare', 'build') else '--addon', type=Path, required=True)
        if name == 'prepare':
            p.add_argument('--example', action='store_true', help='仅用于灯台教学本')
        if name == 'brief':
            p.add_argument('--node', required=True)
            p.add_argument('--role')
            p.add_argument('--simulate-release', action='append', default=[], help='仅作者本地试演，格式为 询问ID.角色ID，可重复')
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2))
    except FileExistsError:
        parser.exit(2, '已有工作区或增强文件，保留原件。请使用新目录。\n')
    except (OSError, ValueError, ImportError, KeyError, TypeError, AttributeError, OverflowError,
            IndexError, RecursionError, RuntimeError, EOFError, zipfile.BadZipFile) as error:
        parser.exit(2, '本次升级未通过。请核对原 Skill、原包及独立方案。' + str(error)[:170] + '\n')


if __name__ == '__main__':
    main()
