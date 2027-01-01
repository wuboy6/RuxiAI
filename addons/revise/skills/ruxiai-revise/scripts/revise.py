#!/usr/bin/env python3
"""Offline editorial workflow. The assistant authors the plan; this tool checks and applies it."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import os
import re
import sys
import tempfile
import unicodedata

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from replay import PROFILES as STYLES, rehearse, run

VERSION='1.0.0'
LIMIT=4*1024*1024
KINDS=('simulation','playtest')
PROFILES=('newcomer','deduction','disagreement','solo','reader','host','other')
DECISIONS=('edit','defer','decline')


def load_engine(root):
    global rx,author,engine,creator
    lib=root.resolve()/'scripts'
    for n in ('ruxiai','author','pack02','creator','mechanics','cues','evidence'):
        f=lib/(n+'.py')
        if not f.is_file() or f.is_symlink() or f.resolve().parent!=lib:
            raise ValueError('请并排安装主技能 ruxiai，或用 --base-skill 指向可信的主技能目录')
    sys.path.insert(0,str(lib))
    import ruxiai as rx, author, pack02 as engine, creator
    for module in (rx,author,engine,creator):
        rx.require(Path(module.__file__).resolve().parent==lib,'工具加载目录不一致')


def check(b,msg):
    if not b:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data if isinstance(data,bytes) else rx.encode(data)).hexdigest()


def read(path,limit=LIMIT):
    check(path.is_file() and not path.is_symlink() and path.resolve()==Path(os.path.abspath(path)),'需要普通本机文件，不接受链接')
    return rx.read_small(path,limit)


def js(path):
    return rx.decode(read(path))


def safe_target(target, protected):
    p=Path(os.path.abspath(target))
    check(not p.exists() and not p.is_symlink() and p==p.resolve() and
          not any(p.is_relative_to(x.resolve()) or x.resolve().is_relative_to(p) for x in protected),
          '请选择新的独立目录，不能写入技能、工作区、原包或现有目录')
    p.parent.mkdir(parents=True,exist_ok=True)
    return p


def save(path, contents):
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=contents if isinstance(contents,bytes) else (json.dumps(contents,ensure_ascii=False,indent=2)+'\n').encode()
    with path.open('xb') as f:
        f.write(raw)


def validate_text(text):
    check(isinstance(text,str),'需要文字')
    creator.text(text)
    return text


def inputs(path):
    check(path.suffix=='.ruxipack','需要 RuxiPack 0.2 成品')
    raw=read(path,engine.MAX)
    pair=creator.pack(raw)
    return pair,creator.summary(raw,pair)


def perspective(args):
    pair,base=inputs(args.pack)
    check(args.players in pair[0]['players'] and 1<=args.seat<=args.players,'请检查人数和座位号')
    check(1<=args.act<=len(pair[1]['acts']),'请选择真实幕次')
    check(args.point!='end' or args.act==len(pair[1]['acts']),'只能在末幕查看结局')
    found=[]
    def capture(moment,index,view):
        if index+1==args.seat and view['round']==args.act and moment==args.point:
            found.append(copy.deepcopy(view))
    run(pair,args.players,args.style,engine,rx,capture)
    check(len(found)==1,'该视角不存在')
    return dict(base=base,seat=args.seat,style=args.style,point=args.point,view=found[0])


def notes(args,base,acts):
    if args.local:
        check(not args.receipt,'本地记录不能冒充平台回执')
        doc=js(args.local)
        rx.keys(doc,['source','base','items'],'本地反馈')
        check(doc['source'] in KINDS and rx.encode(doc['base'])==rx.encode(base),'反馈来源或作品版本不匹配')
        items=doc['items']
        check(type(items) is list and 1<=len(items)<=245,'请提供 1 到 245 条去标识化的本地意见')
        seen=set()
        for t in items:
            check(isinstance(t,dict),'本地意见格式无效')
            rx.keys(t,['code','profile','summary']+(['act'] if 'act' in t else []),'本地意见')
            check(t['profile'] in PROFILES and t['code'] in creator.LABELS,'未知类型或试玩视角')
            validate_text(t['summary'])
            key=(t['code'],t.get('act'),t['summary'])
            check(key not in seen,'请合并重复反馈')
            seen.add(key)
        source=doc['source']
        link={}
    else:
        check(args.receipt is not None,'请同时提供作者回执和对应反馈')
        receipt=creator.read(args.receipt)
        snapshot=creator.read(args.feedback)
        item=creator.check_snapshot(receipt,snapshot)
        creator.matches(receipt,base)
        check(item and item['topics'],'没有可用的匿名汇总，未创建空修订')
        items=item['topics']
        source='snapshot'
        link=dict(workId=receipt['workId'],snapshotId=item['snapshotId'])
    for t in items:
        if 'act' in t:
            check(type(t['act']) is int and 1<=t['act']<=acts,'反馈所指的幕次不存在')
    return dict(source=source,items=items,**link)


def rehearsal(pair,path,expect):
    result=rehearse(pair,engine,rx)
    if expect is not None:
        import evidence
        audited=evidence.audit(path,expect)
        result['audit']={k:audited[k] for k in ('sourceOracle','matchedViews','decodedImages')}
    return result


def history(path,base):
    if not path:
        return None
    report=js(path)
    check(report.get('format')=='ruxi.revision-review/1' and rx.encode(report.get('candidate'))==rx.encode(base),
          '上一份报告的成品与当前原包不匹配')
    return dict(previous=report['base'],issues=[dict(code=t['code'],act=t.get('act'),action=t['action'])
                 for t in report['decisions']],source=report['source'])


def prepare(args):
    pair,base=inputs(args.pack)
    entry=notes(args,base,len(pair[1]['acts']))
    prior=history(args.history,base)
    oracle=read(args.expect,2*1024*1024) if args.expect else None
    run=rehearsal(pair,args.pack,args.expect)
    context=dict(format='ruxi.revise-work/1',base=base,engine=author.VERSION,tool=VERSION,
                 feedback=entry,history=prior,baseline=run,sourceHash=digest(pair[1]),
                 oracle=digest(oracle) if oracle else None)
    plan=dict(format='ruxi.edit-plan/1',context=digest(context),decisions=[
        dict(issue=i,action='defer',reason='',acceptance='',edits=[]) for i in range(1,len(entry['items'])+1)])
    target=safe_target(args.work,[args.pack,args.base_skill,HERE.parent])
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        p=Path(tmp)/'edit'
        save(p/'.gitignore',b'*\n')
        save(p/'case.json',context)
        save(p/'story.json',pair[1])
        save(p/'plan.json',plan)
        if oracle:save(p/'expect.json',oracle)
        p.rename(target)
    return dict(source=entry['source'],issues=len(entry['items']),base=base,
                baseline=totals(run),plan='plan.json',private=True,network=False)


def fields(story):
    """Only existing text leaves; the path never selects files or executable code."""
    for index,act in enumerate(story['acts']):
        stem='/acts/'+str(index)
        yield stem+'/text',act,'text',index+1
        for group in ('hints','questions'):
            for i in range(len(act[group])):
                yield f'{stem}/{group}/{i}',act[group],i,index+1
        for i,card in enumerate(act['handouts']):
            yield f'{stem}/handouts/{i}/text',card,'text',index+1
        for i,place in enumerate(act.get('search',[])):
            yield f'{stem}/search/{i}/paper/text',place['paper'],'text',index+1
    if 'finale' in story:
        yield '/finale/text',story['finale'],'text',None
    for key,end in story.get('endings',{}).items():
        yield f'/endings/{key}/text',end,'text',None


def words(value):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',value).casefold())


def protected(story):
    for obj in story['roles']:
        yield obj['brief']
    for act in story['acts']:
        yield act['text']
        yield from act['questions']
        yield from act['hints']
        for h in act['handouts']:
            yield h['text']
        for x in act.get('search',[]):
            yield x['paper']['text']
        d=act.get('decision')
        if d:
            yield d['split']
            for opt in d['options']:
                yield opt['text']
                if opt.get('echo'):yield opt['echo']['text']
    for end in story.get('endings',{'finale':story.get('finale')}).values():
        yield end['text']
        for card in end['handouts']:yield card['text']


def guard(before,after,source,feedback):
    check(after.strip() and before!=after and len(after)<=30000,'新稿为空、未修改或过长')
    check(not creator.PRIVATE.search(unicodedata.normalize('NFKC',after)),'新稿含联系方式、凭据或外部地址')
    new=words(after)
    old=words(before)
    check(new,'替换文字不可全为空白或标点')
    for t in feedback:
        text=words(t['summary'])
        check(not (len(text)>=6 and text in new and text not in old),'不要把反馈原句放进剧情')
    # A literal-overlap warning cannot detect paraphrases, implied names or visual spoilers.
    old_fragments={old[i:i+12] for i in range(len(old)-11)}
    for i in range(len(new)-11):
        phrase=new[i:i+12]
        if phrase not in old_fragments and phrase in source:
            raise ValueError('新稿复用了其他材料中连续 12 个字，请检查是否提前泄露并改写')


def edit(pair,context,plan):
    rx.keys(plan,['format','context','decisions'],'修订方案')
    check(plan['format']=='ruxi.edit-plan/1' and plan['context']==digest(context),'工作区或反馈发生变化，请重新准备')
    notes=context['feedback']['items']
    decisions=plan['decisions']
    check(type(decisions) is list and len(decisions)==len(notes),'请逐条回应每条反馈')
    m,s,images=pair
    meta,story=copy.deepcopy((m,s))
    available={path:(obj,k,act) for path,obj,k,act in fields(story)}
    locked='\n'.join(words(x) for x in protected(s))
    used=set()
    actions=[]
    for i,(topic,row) in enumerate(zip(notes,decisions),1):
        rx.keys(row,['issue','action','reason','acceptance','edits'],'处理意见')
        check(type(row['issue']) is int and row['issue']==i and row['action'] in DECISIONS,'请按反馈编号依次选择 edit、defer 或 decline')
        validate_text(row['reason'])
        validate_text(row['acceptance'])
        changes=row['edits']
        check(type(changes) is list and len(changes)<=12 and bool(changes)==(row['action']=='edit'),
              '采用的意见要有修改，暂缓或拒绝的意见不能夹带修改')
        for change in changes:
            rx.keys(change,['path','before','after'],'逐处改稿')
            path=change['path']
            check(isinstance(path,str) and path in available and path not in used,'只能修改已有正文、手卡文字、讨论题、分级提示或结局文字，每处仅一次')
            obj,key,act=available[path]
            check('act' not in topic or topic['act']==act,'反馈和改稿幕次不一致')
            before,after=change['before'],change['after']
            check(isinstance(before,str) and before.strip() and isinstance(after,str) and obj[key].count(before)==1,
                  '旧文不是该位置内唯一的原文')
            replacement=obj[key].replace(before,after,1)
            check(after.strip() and len(after)<=6000,'替换文字不能为空或超过 6000 字')
            try:
                guard(obj[key],replacement,locked,notes)
            except ValueError as exc:
                raise ValueError(f'第 {i} 条意见 {path} · {exc}') from None
            obj[key]=replacement
            used.add(path)
        actions.append(dict(issue=i,code=topic['code'],act=topic.get('act'),action=row['action'],
                            reason=row['reason'],acceptance=row['acceptance'],edits=changes))
    check(used,'所有意见均暂缓或拒绝。保留决策记录，不生成空版本')
    check(meta['revision']<2147483647,'修订号已到上限')
    meta['revision']+=1
    engine.validate02(meta,story)
    return (meta,story,images),actions


def totals(run):
    return dict(routes=sum(x['routes'] for x in run['routes']),sessions=len(run['profiles']),
                distinctTraces=len({(x['players'],x['trace']) for x in run['profiles']}),
                actVisits=sum(len(x['steps']) for x in run['profiles']),
                seatActVisits=sum(len(x['steps'])*x['players'] for x in run['profiles']))


def compare(args):
    work=args.work
    context=js(work/'case.json')
    plan=js(work/'plan.json')
    original,base=inputs(args.pack)
    check(rx.encode(base)==rx.encode(context['base']) and context['tool']==VERSION and context['engine']==author.VERSION,
          '原包、版本或工具已变化，请重新准备')
    check(digest(js(work/'story.json'))==context['sourceHash']==digest(original[1]),'原文副本有变化，请只修改 plan.json')
    expect=work/'expect.json' if context['oracle'] else None
    if expect:check(digest(read(expect))==context['oracle'],'核对表已变化')
    baseline=rehearsal(original,args.pack,expect)
    check(baseline==context['baseline'],'旧版重放与记录不符')
    pair,actions=edit(original,context,plan)
    raw=engine.encode02(pair)
    # macOS may expose its temp root through /var -> /private/var.
    # Resolve only the system temp root. Keep the input file checks strict.
    with tempfile.TemporaryDirectory(dir=Path(tempfile.gettempdir()).resolve(strict=True)) as d:
        rehearsed=Path(d)/'proof.ruxipack'
        save(rehearsed,raw)
        final,binding=inputs(rehearsed)
        current=rehearsal(final,rehearsed,expect)
    check(baseline==current,'前后流程、席位发卡、路线、结局或核对表发生变化')
    previous=context['history']
    for a in actions:
        a['seenPreviously']=bool(previous and any(
            (p['act'],p['code'])==(a['act'],a['code']) for p in previous['issues']))
    report=dict(format='ruxi.revision-review/1',source=context['feedback']['source'],
        base=base,candidate=binding,engine=author.VERSION,tool=VERSION,
        context=plan['context'],planHash=digest(plan),decisions=actions,
        snapshotId=context['feedback'].get('snapshotId'),before=totals(baseline),after=totals(current),
        controlsMatched=True,simulation=current,needsReview=True,published=False,network=False,
        rebuildCompanion=True,historyCompared=bool(previous))
    return report,raw,final


def brief(report):
    return dict(base=report['base'],candidate=report['candidate'],source=report['source'],
                before=report['before'],after=report['after'],changes=sum(len(a['edits']) for a in report['decisions']),
                retained=[x['issue'] for x in report['decisions'] if x['action']!='edit'],
                controlsMatched=True,reviewId=digest(report),published=False,network=False)


def reading_copy(report):
    names={'edit':'采用','defer':'暂缓','decline':'未采用'}
    sources={'simulation':'模拟试玩','playtest':'本地试玩','snapshot':'导入的匿名汇总'}
    totals=report['after']
    lines=['改稿对照 · 仅供作者审阅，含剧透', '',
           f"r{report['base']['revision']} → r{report['candidate']['revision']}　{sources[report['source']]}",
           f"每版 {totals['routes']} 条代表路线，另跑 {totals['sessions']} 局，其中 {totals['distinctTraces']} 种不同操作记录。",
           '所测路线能结案。请另外检查暗示、难度和文风。已有主持方案需要适配新版。']
    for item in report['decisions']:
        where=f"第 {item['act']} 幕" if item['act'] else '整版'
        lines.extend(['',f"{item['issue']}. {where} · {creator.LABELS[item['code']]} · {names[item['action']]}",
                      item['reason'],'复测时看这一点　'+item['acceptance']])
        if item['seenPreviously']:
            lines.append('上次也有同幕同类意见，需核对具体原因是否相同。')
        for e in item['edits']:
            lines.extend([e['path'],'原文　'+e['before'],'新稿　'+e['after']])
    return ('\n'.join(lines)+'\n').encode('utf8')


def build(args,report,raw,pair):
    check(args.confirm==digest(report),'对比结果已经变化，请重新审阅并确认')
    target=safe_target(args.out,[args.work,args.pack,args.base_skill,HERE.parent])
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder=Path(tmp)/'candidate'
        folder.mkdir()
        save(folder/'.gitignore',b'*\n')
        draft=folder/'project'
        author.init(draft)
        meta,story,images=pair
        save(draft/'manifest.json',meta)
        save(draft/'story.json',story)
        for name,image in images.items():
            save(draft/'media'/(name+'.webp'),image)
        check(engine.encode02(rx.source(draft))==raw,'工程与成品不一致')
        save(folder/'report.json',report)
        save(folder/'review.txt',reading_copy(report))
        save(folder/'candidate.ruxipack',raw)
        folder.rename(target)


def verify(args,report,raw):
    dest=args.out
    path=dest/'candidate.ruxipack'
    check(read(path,engine.MAX)==raw and rx.encode(js(dest/'report.json'))==rx.encode(report),'输出包或修订记录已变化')
    check(read(dest/'review.txt',8*1024*1024)==reading_copy(report),'对照稿已变化')
    check(engine.encode02(rx.source(dest/'project'))==raw,'作者工程已另外改动')
    oracle=args.work/'expect.json' if (args.work/'expect.json').is_file() else None
    check(rehearsal(rx.unpack(path),path,oracle)==report['simulation'],'实际成品重放与比较不一致')


def main():
    p=argparse.ArgumentParser(description='RuxiPack 0.2 反馈改稿与逐席对照试玩。只在本机运行。')
    sub=p.add_subparsers(dest='op',required=True)
    for op in ('identity','view','prepare','compare','build','verify'):
        c=sub.add_parser(op)
        c.add_argument('pack',type=Path)
        c.add_argument('--base-skill',type=Path,default=HERE.parents[1]/'ruxiai')
        if op=='view':
            c.add_argument('--players',type=int,required=True)
            c.add_argument('--seat',type=int,required=True)
            c.add_argument('--act',type=int,required=True)
            c.add_argument('--style',choices=STYLES,default='deduction')
            c.add_argument('--point',choices=('entry','discussion','end'),default='entry')
        if op not in ('identity','view'):
            c.add_argument('--work',required=True,type=Path)
        if op=='prepare':
            mode=c.add_mutually_exclusive_group(required=True)
            mode.add_argument('--local',type=Path)
            mode.add_argument('--feedback',type=Path)
            c.add_argument('--receipt',type=Path)
            c.add_argument('--expect',type=Path)
            c.add_argument('--history',type=Path)
        if op=='compare':
            c.add_argument('--details',action='store_true',help='显示含剧透的逐项差异')
        if op in ('build','verify'):
            c.add_argument('--out',type=Path,required=True)
        if op=='build':
            c.add_argument('--confirm',required=True,help='核对后的 reviewId')
    args=p.parse_args()
    load_engine(args.base_skill)
    if args.op=='view':
        return perspective(args)
    if args.op=='identity':
        _,base=inputs(args.pack)
        return dict(source='simulation',base=base,items=[])
    if args.op=='prepare':
        return prepare(args)
    report,raw,pair=compare(args)
    out=brief(report)
    if args.op=='build':
        build(args,report,raw,pair)
        out['needsReview']=True
    elif args.op=='verify':
        verify(args,report,raw)
        out['verified']=True
    elif args.details:
        out.update(decisions=report['decisions'],simulation=report['simulation'])
    return out


if __name__=='__main__':
    try:
        if hasattr(sys.stdout,'reconfigure'):
            sys.stdout.reconfigure(encoding='utf8')
            sys.stderr.reconfigure(encoding='utf8')
        print(json.dumps(main(),ensure_ascii=False,indent=2))
    except (OSError,KeyError,TypeError,AttributeError,IndexError,ImportError,RuntimeError,OverflowError) as e:
        sys.exit('请检查输入文件、可信技能目录和字段格式。未发布任何内容。')
    except ValueError as e:
        sys.exit('未完成改稿。'+str(e)[:240])
