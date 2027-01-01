"""Opt-in author client and offline, non-destructive revision drafts. No platform server."""
from __future__ import annotations

import http.client
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from urllib.parse import urlsplit
import uuid
from datetime import datetime

import author
import pack02
import ruxiai as rx
from ruxiai import require, keys

BASE = '/api/creator/v1'
MAX_UPLOAD = 64 * 1024 * 1024
MAX_REPLY = 512 * 1024
STATES = ('validating','pending-review','approved','published','rejected','withdrawn')
LABELS = {'flow':'流程衔接','clue':'线索指引','spoiler':'剧透风险','suggestion':'体验建议','other':'其他'}
BANDS = ('5-9','10-19','20-49','50+')
SHA = re.compile('[0-9a-f]{64}')
REF = re.compile('[A-Za-z0-9][A-Za-z0-9_-]{0,95}')
PRIVATE = re.compile(r'@|https?://|www\.|(?:\d[ -]?){7}|(?:\d{1,3}\.){3}\d{1,3}|'
                     r'微信|联系方式|手机号|邮箱|QQ号|房间号|房号|身份证|真实姓名|'
                     r'(?:手机|QQ|电话|昵称|姓名|账号|用户ID)\s*(?:为|是|叫|[：:=])|'
                     r'\b(?:sk|pk)-[A-Za-z0-9_-]{10}',re.I)


def identifier(v):
    require(type(v) is str and REF.fullmatch(v), '无效的平台记录编号')
    return v


def number(v):
    require(type(v) is int and 1 <= v <= 2147483647, '作品修订号无效')


def text(v):
    rx.string(v, '反馈摘要', 320)
    require(not PRIVATE.search(unicodedata.normalize('NFKC',v)) and v.isprintable(), '摘要含可能识别个人的信息或不可见字符，已拒绝导入')


def instant(value):
    return datetime.fromisoformat(value[:-1]+'+00:00')


def receipt(r):
    keys(r,'submissionId workId work revision format sha256 status receivedAt updatedAt issues'.split(),'投稿回执')
    identifier(r['submissionId']); identifier(r['workId']); number(r['revision'])
    require(type(r['work']) is str and re.fullmatch('[a-z][a-z0-9_.-]{2,63}',r['work']), '作品标识无效')
    require(type(r['sha256']) is str and SHA.fullmatch(r['sha256']) and r['format']==pack02.FMT, '主持包摘要或格式无效')
    require(r['status'] in STATES, '未知审核状态')
    for key in ('receivedAt','updatedAt'):
        time=r[key]
        require(type(time) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z',time), '需要 UTC 回执时间')
        instant(time)
    require(instant(r['receivedAt'])<=instant(r['updatedAt']),'回执时间次序无效')
    require(type(r['issues']) is list and len(r['issues'])<=64,'审核意见列表无效')
    for issue in r['issues']:
        require(type(issue) is dict,'无效审核意见')
        keys(issue,['code','message']+(['field'] if 'field' in issue else []),'审核意见')
        identifier(issue['code']);text(issue['message'])
        if 'field' in issue:
            require(type(issue['field']) is str and re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_.\[\]-]{0,119}', issue['field']), '字段路径无效')
    return r


def check_snapshot(r, snapshot):
    receipt(r)
    require(r['status']=='published','只接受已经发布版本的反馈')
    keys(snapshot,['workId','items','nextCursor'],'匿名快照')
    require(snapshot['workId']==r['workId'] and snapshot['nextCursor'] is None, '需要同一作品指定修订的独立快照')
    items=snapshot['items']
    require(type(items) is list and len(items)<=1,'每次仅核对一版反馈')
    if not items:return None
    item=items[0]
    keys(item,['revision','snapshotId','topics'],'修订反馈')
    number(item['revision']);identifier(item['snapshotId'])
    require(item['revision']==r['revision'], '反馈属于其他修订')
    topics=item['topics']
    require(type(topics) is list and len(topics)<=245,'主题列表无效')
    seen=set()
    for t in topics:
        require(type(t) is dict,'无效主题')
        keys(t,['code','countBand','summary']+(['act'] if 'act' in t else []),'反馈主题')
        code=t['code'];act=t.get('act',0)
        require(type(code) is str and code in LABELS and t['countBand'] in BANDS,'未知主题或不足披露门槛')
        require(type(act) is int and ('act' not in t or 1<=act<=48),'无效幕次')
        require((code,act) not in seen, '同一幕和主题只能有一份匿名汇总')
        text(t['summary'])
        seen.add((code,act))
    return item


def origin():
    raw=os.environ.get('RUXIAI_CREATOR_ORIGIN','').strip().rstrip('/')
    require(raw and len(raw)<320 and raw.isascii() and not re.search(r'[\s\\?#@%]',raw),
            '未配置可信投稿地址，作品仍保存在本机')
    u=urlsplit(raw)
    require(u.scheme=='https' and u.hostname and not u.path and not u.username and not u.password and u.port!=0,
            '投稿地址须为 HTTPS 站点根地址')
    return raw


def request(method,path, *, data=None, ticket=None):
    endpoint=origin()
    key=os.environ.get('RUXIAI_CREATOR_TOKEN','')
    require(key and re.fullmatch(r'[!-~]{1,2048}',key), '请在当前进程配置专用作者凭证，勿使用玩家登录或管理凭据')
    u=urlsplit(endpoint)
    headers={'Authorization':'Bearer '+key, 'Accept':'application/json', 'Cache-Control':'no-store'}
    if data is not None:
        require(ticket is not None and endpoint==ticket['origin'],'投稿目标与准备记录不一致')
        headers.update({'Content-Type':'application/octet-stream','Content-Length':str(len(data)),
                        'X-Ruxi-Pack-SHA256':ticket['sha256'],'Idempotency-Key':ticket['idempotencyKey']})
    c=http.client.HTTPSConnection(u.hostname,u.port or 443,timeout=45)
    try:
        c.request(method,BASE+path,body=data,headers=headers)
        result=c.getresponse()
        status=result.status
        if status not in ((200,202) if data is not None else (200,)):
            label={401:'请核对作者凭证',403:'作者凭证权限不足',404:'记录不可用',409:'作品修订或幂等键冲突',
                   413:'超过平台投稿上限，原包不受影响',422:'作品未通过平台校验',429:'已限流，请稍后再试',
                   503:'平台暂不可用，请保留原投稿单'}.get(status,'未接收结果，未跟随重定向')
            raise rx.Invalid(f'HTTP {status} · {label}。未自动重发')
        require(result.headers.get_content_type()=='application/json','响应不是 JSON，未采纳结果')
        blob=result.read(MAX_REPLY+1)
        require(len(blob)<=MAX_REPLY,'平台回执过大')
        require(key.encode('utf8') not in blob,'响应含凭据信息，未保存')
        return rx.decode(blob)
    except (OSError,http.client.HTTPException):
        raise rx.Invalid('连接中断，未自动重试。提交结果可能未知，保留原投稿单重试') from None
    finally:c.close()


def pack(raw):
    pair=rx.unpack_bytes(raw)
    require(len(pair)==3,'投稿与反馈修订仅支持 0.2 主持包')
    require(pack02.encode02(pair)==raw or pack02.encode02(pair,create_system=3)==raw,
            '请用创作工具重新导出标准主持包，排除多余数据')
    return pair


def load_pack(path):
    require(path.suffix=='.ruxipack','仅接收完整的 .ruxipack 主持包')
    return rx.read_small(path,pack02.MAX)


def read(path):
    return rx.decode(rx.read_small(path,MAX_REPLY))


def summary(raw, pair=None):
    m=(pack(raw) if pair is None else pair)[0]
    return dict(work=m['id'],revision=m['revision'],format=m['format'],sha256=author.sha(raw))


def matches(obj, fields):
    require(all(type(obj.get(k)) is type(v) and obj[k]==v for k,v in fields.items()),
            '作品 ID、修订或整包摘要不同，请使用实际发布的原包和对应回执')


def prepare(raw):
    require(len(raw)<=MAX_UPLOAD,'此投稿协议限 64 MiB，仍可本地游玩')
    pair=pack(raw)
    m=pair[0]
    require(m['rights']['credit']!='作者待核实','请先核实并填写作品署名')
    require(m['rights']['redistribute']=='yes','原包未明确允许分发。请先核实权利并由作者决定是否另行授权')
    routes=rx.simulate(pair)
    return dict(**summary(raw,pair),title=m['title'],size=len(raw),players=m['players'],
                routes=sum(x['routes'] for x in routes),includesEnding=True)


def submit(raw,ticket,confirm,authorized):
    require(type(ticket) is dict and authorized is True,'提交前必须单独核实平台托管和素材使用授权')
    keys(ticket,'work revision format sha256 title size players routes includesEnding origin idempotencyKey'.split(),'投稿单')
    expected=prepare(raw)
    matches(ticket,expected)
    require(confirm==expected['sha256'],'请确认要发送的完整包摘要')
    require(type(ticket['idempotencyKey']) is str and
            re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}',ticket['idempotencyKey']),
            '无效幂等键，重新准备投稿单')
    require(origin()==ticket['origin'],'投稿目标已变化，未发送')
    r=receipt(request('POST','/submissions',data=raw,ticket=ticket))
    matches(r,{k:ticket[k] for k in ('sha256','work','revision','format')})
    return r


def get_status(r):
    receipt(r)
    updated=receipt(request('GET','/submissions/'+r['submissionId']))
    matches(updated,{k:r[k] for k in ('sha256','work','revision','format','submissionId','workId','receivedAt')})
    require(instant(updated['updatedAt'])>=instant(r['updatedAt']), '拒绝过时的状态回执')
    prior=r['status']
    current=updated['status']
    if prior in ('withdrawn','rejected','published'):
        require(current in (prior,'withdrawn'), '回执状态倒退')
    else:
        require(STATES.index(current)>=STATES.index(prior), '回执状态倒退')
    return updated


def get_feedback(r):
    receipt(r)
    require(r['status']=='published','请先取得已发布版本的回执')
    result=request('GET',f"/works/{r['workId']}/feedback?revision={r['revision']}")
    check_snapshot(r,result)
    return result


def review(raw, r, feedback):
    """Only enumerated issue classes can propose a change. Never use feedback prose as game content."""
    pair=pack(raw)
    m,s,media=pair
    original=summary(raw,pair)
    check_snapshot(r,feedback)
    matches(r,original)
    items=feedback['items']
    require(items and items[0]['topics'],'本版尚无达到匿名门槛的反馈，未创建新修订')
    item=items[0]
    require(m['revision']<2147483647,'修订号已达到上限')
    actions=[]
    for topic in item['topics']:
        code=topic['code'];number=topic.get('act')
        require(number is None or number<=len(s['acts']),'反馈幕次不存在')
        reason={'flow':'检查这一幕的完成条件和下一步入口。','clue':'核对提示顺序与线索首发时点。',
                'spoiler':'逐席检查是否能提前读到关键信息。','suggestion':'结合作者意图判断是否采用。','other':'人工复核问题和影响范围。'}[code]
        result=dict(**topic,label=LABELS[code],reason=reason,change=None)
        if number:
            act=s['acts'][number-1]
            if code=='flow':
                cue=act.get('cue',{})
                tasks=[]
                if act.get('search') or cue.get('turns'):tasks.append('完成本幕搜证')
                if cue.get('show'):tasks.append('按台词出示指定材料')
                if act.get('table'):tasks.append('检查桌面上的必做行动')
                if act['questions']:tasks.append('核对本幕讨论题')
                tasks.append('每席选择一种行动' if act.get('decision') else
                             '每人独立提交指认' if cue.get('accuse') else '每人确认读完本幕')
                sentence='本幕步骤　'+'，再'.join(tasks)+'。'
                if sentence not in act['text'] and len(act['text'])+len(sentence)+2<=30000:
                    act['text']+='\n\n'+sentence
                    result['change']=dict(field='text',added=sentence)
            elif code=='clue':
                sentence='先指出你亲眼看见的部分，再找一件已经公开的材料来核对推断。'
                if sentence not in act['hints'] and len(act['hints'])<50:
                    act['hints'].insert(0,sentence)
                    result['change']=dict(field='hints',added=sentence)
        actions.append(result)
    m['revision']+=1
    staged=pack02.encode02(pair)
    checked=rx.unpack_bytes(staged)
    routes=rx.simulate(checked)
    report={'format':'ruxi.revision/1','base':original, 'workId':r['workId'],
            'snapshotId':item['snapshotId'],'actions':actions,'revision':m['revision'],
            'routes':sum(x['routes'] for x in routes),'autoChanges':sum(bool(a['change']) for a in actions),
            'candidateSha256':author.sha(staged),'published':False}
    return pair,report


def draft(raw,r,feedback,target):
    pair,report=review(raw,r,feedback)
    target=Path(target)
    require(not target.exists() and not target.is_symlink(),'请使用新的修订目录，原件未改变')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        work=Path(tmp)/'new'
        author.init(work)
        m,s,media=pair
        author.put(work/'manifest.json',m)
        author.put(work/'story.json',s)
        for key,blob in media.items():author.put(work/'media'/(key+'.webp'),blob)
        author.put(work/'private/feedback.json',report)
        require(author.sha(pack02.encode02(rx.source(work)))==report['candidateSha256'],'修订工程往返不一致')
        work.rename(target)
    return {k:v for k,v in report.items() if k!='actions'} | {'needsReview':True}


def dispatch(a):
    require(not a.out.exists() and not a.out.is_symlink(),'输出已存在，请使用新的文件或目录')
    if a.op in ('submit','status','feedback','sync'):
        # Establish that a receipt/draft can be written before sending anything.
        require(next((p.is_dir() for p in a.out.absolute().parents if p.exists()),False),
                '无法创建输出目录，未发出请求')
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryFile(dir=a.out.parent):
            pass
    if a.op=='prepare':
        raw=load_pack(a.package)
        data=dict(**prepare(raw),origin=origin() if os.environ.get('RUXIAI_CREATOR_ORIGIN') else None,
                  idempotencyKey=str(uuid.uuid4()))
        author.put(a.out,data)
        return dict(data,network=False)
    if a.op=='submit':
        raw=load_pack(a.package)
        data=submit(raw,read(a.ticket),a.confirm,a.rights_checked)
    elif a.op=='status':
        data=get_status(read(a.receipt))
    else:
        r=read(a.receipt)
        if a.op in ('revise','sync'):
            raw=load_pack(a.package)
            matches(receipt(r),summary(raw))
            result=get_feedback(r) if a.op=='sync' else read(a.feedback)
            return draft(raw,r,result,a.out)
        data=get_feedback(r)
    author.put(a.out,data)
    return data


def attach(subs):
    parser=subs.add_parser('creator',help='投稿预检、作者接口与匿名反馈修订')
    actions=parser.add_subparsers(dest='op',required=True)
    labels=dict(prepare='仅在本机验证可投稿的成品',submit='授权后提交已核对的成品包',status='查询本人的投稿状态',
                feedback='下载已发布版本的匿名汇总',revise='离线生成独立的新修订',sync='获取本版反馈并生成独立的新修订')
    for op,desc in labels.items():
        p=actions.add_parser(op,help=desc)
        p.set_defaults(handler=dispatch)
        if op in ('prepare','submit','revise','sync'):p.add_argument('package',type=Path)
        if op=='submit':
            p.add_argument('--ticket',type=Path,required=True)
            p.add_argument('--confirm',required=True,help='确认发送的整包 SHA-256')
            p.add_argument('--rights-checked',action='store_true',required=True)
        if op in ('status','feedback','revise','sync'):p.add_argument('--receipt',type=Path,required=True)
        if op=='revise':p.add_argument('--feedback',type=Path,required=True)
        p.add_argument('--out',type=Path,required=True)
