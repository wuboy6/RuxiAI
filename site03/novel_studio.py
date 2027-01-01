"""Private novel adaptation jobs. Only called by the loopback Studio handler."""
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path

import author
import novel
import ruxiai as rx
from store import Problem, check
from studio import safe_tree, validate_shape, load

JOB = r'n[0-9a-f]{16}'
PLAN_LIMIT = novel.MAX_PLAN
EXAMPLE = Path(__file__).resolve().parents[1] / 'examples/novel'
PLAN_FILE = 'private/novel/studio-plan.json'
MODEL_FILE = 'private/novel/studio-model.json'
MODEL_PLAN = 'private/novel/model-plan.json'


def job_folder(base, key):
    check(type(key) is str and re.fullmatch(JOB, key), '改编任务编号无效')
    root = base / key
    check(root.is_dir() and not root.is_symlink() and root.resolve().parent == base.resolve(),
          '找不到这次改编，请重新选择小说。', 404)
    return root


def status(root):
    # History never needs the source text, plan, report or an absolute path.
    info = rx.decode(rx.read_small(root / 'studio-job.json', 4096))
    return dict(job=root.name, title=info['title'], stats=info['stats'], chapters=info['chapters'],
                created=info['created'], coverage=info.get('coverage'), hasManual=(root / PLAN_FILE).is_file(),
                hasPlan=(root / PLAN_FILE).is_file() or (root / MODEL_PLAN).is_file())


def private_job(base, key):
    root = job_folder(base, key).resolve()
    safe_tree(root)
    return author.project(root)


def prepare(base, a, raw):
    check(a.get('authorized') is True, '请确认你有权改编这部小说。')
    title = a.get('title')
    check(isinstance(title, str) and 1 <= len(title.strip()) <= 60,
          '请填写不超过 60 字的作品名。')
    chapters = a.get('chapters')
    previous = None
    if 'previous' in a:
        check(chapters is None, '续卷由上次的结尾开始，不能另外指定章节。')
        previous = private_job(base, a['previous'])
        coverage = status(previous).get('coverage')
        check(coverage and coverage.get('next'), '这次改编没有可接续的章节。')
    elif 'chapters' in a:
        check(type(chapters) is list and len(chapters) == 2 and all(type(n) is int for n in chapters)
              and 0 <= chapters[0] <= chapters[1], '请按顺序选择起止章节。')
    key = 'n' + secrets.token_hex(8)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        root = Path(tmp) / key
        task = novel.prepare_bytes(root, raw, title=title.strip(), chapters=chapters, previous=previous)
        scope = task['coverage']
        if scope['kind'] == 'excerpt':
            check(a.get('excerpt') is True, '这段内容跳过了开篇。请明确选择节选，或恢复从开篇改编。')
        if previous:
            check(scope['kind'] == 'continuation' and scope['chapters'] == coverage['next'],
                  '续卷范围已变化，请重新核对原稿。')
        info = dict(title=title.strip(), stats=task['stats'], chapters=scope['chapters'],
                    coverage={k: scope[k] for k in ('kind', 'label', 'chapters', 'start', 'end', 'volume', 'openingP', 'next')},
                    created=time.time())
        author.put(root / 'studio-job.json', info)
        root.rename(base / key)
    return status(base / key)


def guide_preview(root):
    # Keep the private candidate list out of job history and normal project responses.
    guide = load(root / 'private/novel/task.json').get('guide', {})
    groups = ('people', 'relations', 'beats', 'outline')
    return dict(counts={k: len(guide.get(k, [])) for k in groups},
                warnings=guide.get('warnings', [])[:3],
                **{k: guide.get(k, [])[:6] for k in groups})


def model_snapshot(root, provider):
    """Bind the review screen to this job, its source and the current manual plan."""
    data = rx.read_small(root / 'private/novel/task.json', 32 * 1024 * 1024)
    task = rx.decode(data)
    manual = root / PLAN_FILE
    prior = [manual.stat().st_mtime_ns, author.sha(rx.read_small(manual, PLAN_LIMIT))] if manual.is_file() else None
    ticket = author.sha(rx.encode([root.name, provider, author.sha(data), prior]))
    return ticket, task


def run_model(studio, root, request_id, provider, ticket, source):
    # No Studio lock while the provider is contacted or its proposal is simulated.
    payload = None
    state = 'failed'
    try:
        plan, _ = novel.propose(root, consent=True, provider=provider, expected_source=source)
        payload = rx.encode(plan)
    except rx.Invalid as err:
        if str(novel.MAX_REQUEST) in str(err):
            state = 'tooLarge'
    except Exception:
        # Never persist or relay a provider response, credential, or exception body.
        pass
    with studio.lock:
        try:
            current = private_job(studio.folder / '.novels', root.name)
            if current != root or load(root / MODEL_FILE).get('request') != request_id:
                return
            if model_snapshot(root, provider)[0] != ticket:
                state = 'changed'
            elif payload is not None:
                author.put(root / MODEL_PLAN, payload, replace=True)
                state = 'ready'
            author.put(root / MODEL_FILE, dict(request=request_id, state=state), replace=True)
        except (Problem, OSError, ValueError, KeyError, TypeError):
            # A missing/corrupt record must never trigger a second provider call.
            pass
        finally:
            studio.novel_requests.discard(request_id)


def model_request(studio, root, a):
    """Studio.dispatch holds its lock for this short check and durable reservation."""
    sending = a['op'] == 'novelPropose'
    if sending:
        check(a.get('consent') is True, '请确认本次原文发送和费用风险。', 403)
    marker = root / MODEL_FILE
    if not hasattr(studio, 'novel_requests'):
        studio.novel_requests = set()
    if marker.exists():
        # The record may survive a process exit even if the response never arrived.
        try:
            saved = rx.decode(rx.read_small(marker, 4096))
            state = saved['state']
            if state == 'working' and saved['request'] not in studio.novel_requests:
                state = 'interrupted'
            if state not in ('working', 'ready', 'tooLarge', 'failed', 'changed'):
                state = 'interrupted'
            if state == 'ready' and not (root / MODEL_PLAN).is_file():
                state = 'interrupted'
        except (OSError, ValueError, TypeError, KeyError):
            state = 'interrupted'
        return dict(state=state)
    cfg = novel.model_status()
    if not cfg:
        check(not sending, '未配置可用的文本模型，未发送。', 409)
        return dict(state='disabled')
    ticket, task = model_snapshot(root, cfg['provider'])
    if not sending:
        chapters = task['chapters']
        return dict(state='available', ticket=ticket, origin=cfg['origin'], model=cfg['model'],
                    chapters=[chapters[0]['number'], chapters[-1]['number']], chars=task['stats']['chars'])
    check(a.get('ticket') == ticket, '模型、选段或方案已变化。请重新打开任务核对后再授权。', 409)
    request_id = secrets.token_hex(16)
    # Exclusive create consumes this job's one attempt before any bytes leave the machine.
    author.put(marker, dict(request=request_id, state='working'))
    studio.novel_requests.add(request_id)
    try:
        threading.Thread(target=run_model, daemon=True,
                         args=(studio, root, request_id, cfg['provider'], ticket, task['source'])).start()
    except RuntimeError:
        studio.novel_requests.discard(request_id)
        return dict(state='interrupted')
    return dict(state='working')


def adapt(studio, root, op, a, raw):
    check(a.get('review') is True, '核对方案会显示剧透，请先进入审稿。', 403)
    model_plan = op != 'novelPreview' and (a.get('modelPlan') is True or
                                         not (root / PLAN_FILE).is_file() and (root / MODEL_PLAN).is_file())
    saved = root / (MODEL_PLAN if model_plan else PLAN_FILE)
    if op == 'novelPreview':
        check(raw and len(raw) <= PLAN_LIMIT, '请选择不超过 4 MiB 的方案文件。')
        plan = rx.decode(raw)
        check(isinstance(plan, dict) and plan.get('format') == novel.PLAN,
              '请选择助手返回的小说改编方案，不能导入原任务单。')
        data = rx.encode(plan)
        check(len(data) <= PLAN_LIMIT, '改编方案过大，请分卷处理。')
    else:
        check(saved.is_file(), '请先导入方案并核对人物关系。')
        data = rx.read_small(saved, PLAN_LIMIT)
        plan = rx.decode(data)
    ticket = author.sha(data)
    if op == 'novelBuild':
        check(a.get('confirmed') is True and a.get('ticket') == ticket,
              '请重新打开并核对当前方案，再生成副本。', 409)
    # Recheck the exact previewed plan against its original before publishing a
    # new Studio directory. A failed import cannot replace the last good plan.
    key = 'w' + secrets.token_hex(8)
    with tempfile.TemporaryDirectory(dir=studio.folder) as tmp:
        out = Path(tmp) / key
        report = novel.build(root, out, plan)
        validate_shape(load(out / 'manifest.json'), load(out / 'story.json'), load(out / 'private/studio.json'))
        if op == 'novelBuild':
            out.rename(studio.folder / key)
            return dict(project=key, title=plan['title'])
        if op == 'novelPreview':
            author.put(saved, data, replace=True)
        return dict(ticket=ticket, title=plan['title'], report=report, modelPlan=model_plan)


def dispatch(studio, a, raw):
    op = a['op']
    if op in ('novelInspect', 'novelPrepare'):
        check(isinstance(raw, bytes) and 0 < len(raw) <= novel.MAX_SOURCE, '请选择不超过 32 MiB 的非空 TXT 文件。')
        if op == 'novelInspect':
            return novel.inspect_bytes(raw)
    base = studio.folder / '.novels'
    base.mkdir(mode=0o700, exist_ok=True)
    check(not base.is_symlink() and base.resolve().parent == studio.folder.resolve(), '改编目录不能指向外部位置。')
    if op == 'novelList':
        jobs = []
        for p in base.iterdir():
            if not re.fullmatch(JOB, p.name):
                continue
            try:
                jobs.append(status(job_folder(base, p.name)))
            except (Problem, rx.Invalid, KeyError, TypeError, OSError):
                continue
        return dict(jobs=sorted(jobs, key=lambda j: -j['created'])[:50],
                    example=all((EXAMPLE / name).is_file() for name in ('sample.txt', 'plan.json')))
    if op == 'novelExample':
        check(a.get('review') is True, '示例包含剧透，请先进入审稿。', 403)
        sample = rx.read_small(EXAMPLE / 'sample.txt', novel.MAX_SOURCE)
        plan = rx.decode(rx.read_small(EXAMPLE / 'plan.json', PLAN_LIMIT))
        sections = novel.inspect_bytes(sample)['chapters']
        span = [sections[0]['number'], sections[-1]['number']]
        info = prepare(base, dict(authorized=True, title=plan['title'], chapters=span), sample)
        root = base / info['job']
        plan['source'] = load(root / 'private/novel/task.json')['source']
        preview = adapt(studio, root, 'novelPreview', a, rx.encode(plan))
        return dict(preview, info=status(root))
    if op == 'novelPrepare':
        return prepare(base, a, raw)
    check(op in ('novelTask', 'novelGuide', 'novelPreview', 'novelReview', 'novelBuild',
                 'novelModelStatus', 'novelPropose'), '无此改编操作', 404)
    root = private_job(base, a.get('job'))
    if op in ('novelModelStatus', 'novelPropose'):
        return model_request(studio, root, a)
    if op == 'novelGuide':
        check(a.get('review') is True, '候选线索可能透露剧情，请先进入审稿。', 403)
        return guide_preview(root)
    if op == 'novelTask':
        check(a.get('allowText') is True, '任务单包含选定章节的原文，请确认后下载。', 403)
        return rx.encode(novel.export_task(root)), 'application/octet-stream'
    return adapt(studio, root, op, a, raw)
