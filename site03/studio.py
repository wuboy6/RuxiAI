"""Loopback-only authoring on the same project files used by the standalone Skill."""
from copy import deepcopy
import importlib.util
import hashlib
import io
from pathlib import Path
import re
import secrets
import tempfile
import threading
from types import SimpleNamespace
import zipfile

import author
import automation
import art
import pack02
import ruxiai as rx
from store import check,check_archive,Problem

HERE=Path(__file__).resolve().parent
LIMIT=4*1024*1024
KINDS=('role','clues','host','art','unclassified','skip')
PROJECT=r'[a-z][a-z0-9_-]{0,39}'
PROTECTED=('choices','endings','finale','ballot')
DEFAULT={'title':'复盘','text':'','handouts':[]}


def load(path,default=None):
    if not path.exists() and default is not None:return deepcopy(default)
    return rx.decode(rx.read_small(path,32*1024*1024))


def checked_name(value):
    check(isinstance(value,str) and re.fullmatch(PROJECT,value),'无效作品编号')
    return value


def uid(prefix):
    return prefix+secrets.token_hex(8)


def decision_stub(d):
    return dict(question=d['question'],options=[dict(id=o['id'],label=o['label']) for o in d['options']])


def portraits(story):
    return [x for x in story.get('art',[]) if 'subject' in x]


def fixed_roles(root,story):
    # A candidate also belongs to a particular person, even before first publication.
    result={x['subject'] for x in portraits(story)}
    album=load(root/'private/cast/album.json',{'characters':[]})
    result.update(x['id'] for x in album['characters'] if x['kind']=='role' and x['status'] in ('review','locked'))
    return sorted(result)


def keep_portraits(root,old,new):
    pins=portraits(old)
    check(pins==portraits(new),'公开定妆只能在角色管理中审核绑定，不能用普通插画替换',409)
    for role in fixed_roles(root,old):
        names=[r['name'] for r in new['roles'] if r['id']==role]
        check(len(names)==1 and names==[r['name'] for r in old['roles'] if r['id']==role],
              '已有定妆或候选图的角色不能移除或换名，请保留原角色身份',409)


def flags(m,s):
    previous=m.get('requires')
    m['requires']=list(author.CAPS)
    if len(m['players'])>1:m['requires'].append('multi-role/1')
    if 'choices' in s:m['requires'].append('vote-plurality/1' if s.get('ballot')=='plurality' else 'vote-unanimous/1')
    if any('table' in a for a in s['acts']):m['requires'].append('tabletop/1')
    if any('cue' in a for a in s['acts']):m['requires'].append('stage-cues/1')
    if any('decision' in a for a in s['acts']):m['requires'].append('scene-decision/1')
    if any('search' in a for a in s['acts']):m['requires'].append('search/1')
    if portraits(s):m['requires'].append('role-portraits/1')
    # A review-only save must not reorder equivalent flags and invalidate a published digest.
    if isinstance(previous,list) and all(type(x) is str for x in previous) and sorted(previous)==sorted(m['requires']):
        m['requires']=previous


def safe_tree(root):
    for child in root.rglob('*'):
        check(not child.is_symlink() and child.resolve().is_relative_to(root),'工程中不能包含链接或外部目录')


def validate_shape(m,s,details):
    # Incomplete prose may be saved, but never persist paths or malformed containers.
    check(type(m) is dict and type(s) is dict and type(details) is dict)
    check(m['format']==pack02.FMT and m['kind']=='host' and type(m['rights']) is dict)
    check(type(m['revision']) is int and 1<=m['revision']<=2147483647)
    check(all(isinstance(m[x],str) for x in ('title','summary','id')))
    check(type(s['roles']) is list and 1<=len(s['roles'])<=10 and type(s['acts']) is list and 1<=len(s['acts'])<=48)
    check(type(m['players']) is list and m['players'] and all(type(n) is int and 1<=n<=len(s['roles']) for n in m['players']))
    check(sorted(set(m['players']))==m['players'] and max(m['players'])==len(s['roles']))
    for r in s['roles']:
        rx.identifier(r['id'],'角色')
        check(type(r['name']) is str and type(r['brief']) is str)
    for a in s['acts']:
        check(type(a) is dict and type(a['title']) is str and type(a['text']) is str)
        if 'cue' in a:
            c=a['cue']
            check(type(c) is dict and type(c['turns']) is list and type(c['show']) is list)
            check(all(type(x) is str for x in c['show']) and all(type(x) is dict for x in c['turns']))
            check(c['accuse'] is None or type(c['accuse']) is dict)
        for f in ('handouts','questions','hints','search'):check(type(a.get(f,[])) is list)
        check(all(isinstance(t,str) for t in a['hints']+a['questions']))
        if 'decision' in a:
            choice=a['decision']
            check(type(choice) is dict and type(choice.get('question')) is str and
                  type(choice.get('options')) is list and type(choice.get('split')) is str)
            for item in choice['options']:
                check(type(item) is dict and all(type(item.get(k)) is str for k in ('label','text','id')))
                rx.identifier(item['id'],'行动选项')
                if 'echo' in item:
                    check(type(item['echo']) is dict and type(item['echo'].get('act')) is int and
                          type(item['echo'].get('text')) is str)
        if 'table' in a:
            t=a['table']
            check(type(t) is dict and all(type(t[k]) is list for k in ('deck','skills','triggers')))
            check(all(isinstance(x,dict) for group in (t['deck'],t['skills'],t['triggers']) for x in group))
            check(type(t['points']) is int and type(t['minimum']) is int and type(t['exchange']) is bool
                  and type(t['question']) is str and (t['die'] is None or type(t['die']) is dict))
    if 'choices' in s:
        check(type(s['choices']) is list and type(s['endings']) is dict and 'finale' not in s)
        check(2<=len(s['choices'])<=6 and 'split' in s['endings'])
        for c in s['choices']:
            rx.identifier(c['id'],'选项')
            check(c['id'] in s['endings'] and type(c['label']) is str)
        finals=list(s['endings'].values())
    else:
        check('endings' not in s)
        finals=[s['finale']]
    for a in s['acts']+finals:
        check(type(a['handouts']) is list and type(a['title']) is str and type(a['text']) is str)
        for p in a['handouts']+[x['paper'] for x in a.get('search',[])]:
            rx.identifier(p['id'],'材料')
            check(type(p['pages']) is list and all(type(p[k]) is str for k in ('text','title','scope')))
            for k in p['pages']:rx.identifier(k,'图片')
    subjects=set()
    for x in s.get('art',[]):
        rx.identifier(x['id'],'美术')
        check(type(x['act']) is int and x['use'] in art.KINDS and type(x['scope']) is str and type(x['label']) is str)
        if 'subject' in x:
            who=x['subject']
            check(type(who) is str and who not in subjects and x['use']=='portrait' and x['act']==0 and
                  x['scope']=='table' and sum(r['id']==who for r in s['roles'])==1,'定妆必须对应唯一的可玩角色')
            subjects.add(who)
    check(type(details.get('docs')) is dict and type(details.get('links')) is dict)
    for d in details['docs'].values():
        check(d['kind'] in KINDS and type(d['confirmed']) is bool and type(d.get('note','')) is str)
    check(len(rx.encode(s))<=2*1024*1024 and len(rx.encode(m))<=rx.LIMIT and len(rx.encode(details))<=1024*1024,'工程文本过大，请拆分作品')


def document_list(root):
    return load(root/'private/inventory.json',[])


def revision(root):
    h=hashlib.sha256()
    for f in ['manifest.json','story.json','private/studio.json','private/inventory.json','private/art-plan.json',
              'private/cast/album.json']:
        path=root/f
        if path.is_file():h.update(rx.read_small(path,32*1024*1024))
        h.update(b'\0')
    for f in sorted((root/'media').glob('*.webp')):
        info=f.stat()
        h.update(f.name.encode('utf8'))
        h.update(f'{info.st_size}:{info.st_mtime_ns}'.encode('ascii'))
    return h.hexdigest()


def write_project(root,m,s,details):
    validate_shape(m,s,details)
    journal=root/'private/studio-next.json'
    author.put(journal,[m,s,details],replace=True)
    finish_write(root)


def finish_write(root):
    journal=root/'private/studio-next.json'
    if journal.exists():
        m,s,d=load(journal)
        validate_shape(m,s,d)
        for f,doc in [('manifest.json',m),('story.json',s),('private/studio.json',d)]:
            author.put(root/f,doc,replace=True)
        journal.unlink()


def diagnostics(root,m,s,d):
    issues=[]
    def add(tab,label,index=0):
        issues.append(dict(tab=tab,label=label,index=index))
    def missing(t):return not t.strip() or '[待填]' in t
    if (root/'private/auto/report.json').is_file() and d.get('autoChecked') is not True:
        add('auto','请打开审稿模式，检查草稿里有没有漏页、认错人或排错顺序')
    if (root/'private/novel/report.json').is_file() and d.get('novelChecked') is not True:
        add('novel','请打开审稿模式，对照原文检查人物关系和每位玩家能读到的内容')
    if (root/'private/feedback.json').is_file() and d.get('feedbackChecked') is not True:
        add('feedback','请打开审稿模式，对照玩家反馈检查改了哪些地方')
    for k,label in [('title','作品标题'),('summary','玩家简介')]:
        if missing(m[k]):add('info','请填写'+label)
    if missing(m['rights']['credit']) or m['rights']['credit']=='作者待核实':add('info','请补充作者和来源署名')
    for r in s['roles']:
        if missing(r['name']) or missing(r['brief']):add('roles','请补全角色姓名和私密任务')
    if (root/'private/cast/album.json').is_file():
        if not Path(pack02.__file__).with_name('cast.py').is_file():
            add('roles','请用完整创作工具核对已锁定的角色')
        else:
            import cast
            try:cast.verify_bound(root,s)
            except rx.Invalid as err:add('roles',str(err))
    for i,a in enumerate(s['acts']):
        prefix=f'第 {i+1} 幕　'
        if 'decision' in a:
            try:pack02.validate_decision(a['decision'],i+1,len(s['acts']))
            except rx.Invalid as err:add('decision',prefix+str(err),i)
            if a.get('cue',{}).get('accuse'):add('decision',prefix+'同一幕不能既指认又作选择',i)
        if 'cue' in a:
            import cues
            try:cues.validate(a,{r['id'] for r in s['roles']},m['players'],prefix)
            except rx.Invalid as e:add('cue',prefix+str(e).removeprefix(prefix),i)
        if 'table' in a:
            import mechanics
            try:mechanics.validate(a['table'],{r['id'] for r in s['roles']},m['players'],prefix)
            except rx.Invalid as e:add('rules',prefix+str(e).removeprefix(prefix),i)
        if missing(a['title']) or missing(a['text']):add('acts',prefix+'请填写幕名和引导',i)
        if any(missing(t) for t in a['hints']+a['questions']):add('acts',prefix+'有空白讨论题或提示',i)
        for p in a['handouts']+[x['paper'] for x in a.get('search',[])]:
            if missing(p['title']) or (not p['pages'] and missing(p['text'])):
                add('papers',prefix+'请补全线索标题及正文或图片',i)
        if any(missing(x['label']) for x in a.get('search',[])):add('papers',prefix+'请填写地点名称',i)
    finals=s['endings'].values() if 'choices' in s else [s['finale']]
    if any(missing(x['title']) or missing(x['text']) for x in finals) or any(missing(x['label']) for x in s.get('choices',[])):
        add('review','请在审稿模式补全结局和投票选项')
    for doc in document_list(root):
        row=d['docs'].get(doc['id'],{})
        if not row.get('confirmed') or row.get('kind')=='unclassified':
            add('source','请核对原件用途　'+doc['sources'][0])
    if not issues:
        try:
            wanted=pack02.validate02(m,s)
            for k in wanted:
                if not (root/'media'/(k+'.webp')).is_file():add('art','缺少素材 '+k)
        except (rx.Invalid,TypeError,KeyError) as e:
            msg=str(e) if isinstance(e,rx.Invalid) else '部分字段格式不正确'
            tab='roles' if '角色' in msg else 'review' if any(k in msg for k in ('结局','选项','复盘')) else 'art' if '美术' in msg else 'papers' if '材料' in msg or '搜证' in msg else 'info'
            number=re.search(r'第 (\d+) 幕',msg)
            add(tab,msg,int(number[1])-1 if number else 0)
    return issues


def preview(m,s,a):
    n=a['players']
    target=a['act']
    role=a['role']
    check(type(n) is int and n in m['players'] and type(target) is int and 1<=target<=len(s['acts']))
    check(role in [r['id'] for r in s['roles']])
    # No ending is required to try a draft. Never visit a future act or open a ballot here.
    game=pack02.Table((m,s,{}),n)
    def move(i,op,choice=None):
        cmd={'action':op,'version':game.version}
        if choice is not None:cmd['choice']=choice
        return game.apply(i,cmd)
    if n>1:
        order=[role]+[r['id'] for r in s['roles'] if r['id']!=role]
        for j,v in enumerate(order):move(j%n,'claim',v)
    paths=a.get('decisions',{})
    check(type(paths) is dict and len(paths)<=48,'预览路径无效')
    for step in range(target-1):
        pack02.exercise_search(game)
        import cues
        cues.exercise(game)
        if game.active:
            from mechanics import exercise
            exercise(game)
        for i in range(n):cues.finish(game,i,paths.get(str(step+1)))
    picks=a.get('picks',[])
    hints=a.get('hints',0)
    check(isinstance(picks,list) and len(picks)<=40 and type(hints) is int and 0<=hints<=50)
    for k in picks:move(0,'search',k)
    for _ in range(hints):move(0,'hint')
    trials=a.get('moves',[])
    check(type(trials) is list and len(trials)<=80,'请重置试演')
    for op in trials:
        check(type(op) is dict and op.get('action') in ('roll','draw','skill','reveal'),'试演动作无效')
        data={'version':game.version,'action':op['action']}
        if 'choice' in op:data['choice']=op['choice']
        game.apply(0,data,replay=op.get('sample',0))
    v=game.view(0)
    fields=['role','scene','handouts','hints','questions','canHint','minutes','round','total','search','art','board','cue','decision','options',
            'roster','seatNumber']
    if a.get('review') is True:fields+=['trail','echo']
    return {k:v[k] for k in fields if k in v}


class Studio:
    def __init__(self,directory,store):
        self.folder=directory/'studio'
        self.store=store
        self.lock=threading.RLock()
        self.batches=automation.Batches(self)

    def root(self,key):
        p=self.folder/checked_name(key)
        check(p.is_dir() and not p.is_symlink() and p.resolve().parent==self.folder.resolve(),'找不到作品',404)
        p=author.project(p)
        safe_tree(p)
        finish_write(p)
        return p

    def catalog(self):
        projects=[]
        for p in self.folder.iterdir():
            if not p.is_dir() or not re.fullmatch(PROJECT,p.name):continue
            try:
                root=self.root(p.name)
                m=load(root/'manifest.json')
                if m['format']!=pack02.FMT:continue
                projects.append(dict(key=p.name,title=m['title'],revision=m['revision'],updated=(p/'story.json').stat().st_mtime))
            except (OSError,ValueError,KeyError,TypeError,Problem):continue
        return dict(projects=sorted(projects,key=lambda x:-x['updated']),cast=Path(pack02.__file__).with_name('cast.py').is_file(),
                    pdf=bool(importlib.util.find_spec('pypdfium2')),images=bool(importlib.util.find_spec('PIL')))

    def create(self,a,raw=None):
        key=uid('w')
        template=a.get('template','blank')
        if raw is not None:
            pair=check_archive(raw)
            check(len(pair)==3,'创作台只能编辑 RuxiPack 0.2。0.1 作品仍可在剧本库游玩。')
            m,s,media=pair
            m['revision']+=1
        elif template=='radio':
            m,s,media=rx.unpack(HERE.parent/'demo/radio.ruxipack')
            m['id']='studio.'+key
        elif template in ('post','signal-room'):
            m,s,media=rx.unpack(HERE.parent/'demo'/(template+'.ruxipack'))
            use='post' if template=='post' else 'signal'
            media['cover']=(HERE/(use+'.webp')).read_bytes()
            s['art']=[dict(id='cover',use='cover',label='封面',act=0,scope='table')]
            m['id']='studio.'+key
        else:
            check(template=='blank')
            m=dict(format=pack02.FMT,kind='host',id='studio.'+key,revision=1,title=a.get('title') or '未命名剧本',summary='',players=[2],
                   rights=dict(credit='',play='personal',adapt='ask',commercial='ask',redistribute='ask'))
            s=dict(roles=[dict(id='r1',name='角色一',brief=''),dict(id='r2',name='角色二',brief='')],
                   acts=[dict(title='序幕',text='',minutes=5,hints=[],questions=[],handouts=[])],finale=deepcopy(DEFAULT))
            media={}
        flags(m,s)
        with tempfile.TemporaryDirectory(dir=self.folder) as stage:
            root=Path(stage)/key
            author.init(root)
            for k,data in media.items():author.put(root/'media'/(k+'.webp'),data)
            write_project(root,m,s,dict(docs={},links={}))
            root.rename(self.folder/key)
        return {'key':key}

    def opened(self,root,m,s,d,review):
        warnings=diagnostics(root,m,s,d)
        visible=deepcopy(s)
        if not review:
            for k in PROTECTED:visible.pop(k,None)
            for scene in visible['acts']:
                if 'decision' in scene:scene['decision']=decision_stub(scene['decision'])
        tasks=load(root/'private/art-plan.json',{'tasks':[]})['tasks']
        report=load(root/'private/auto/report.json',{})
        novel=load(root/'private/novel/report.json',{})
        feedback=load(root/'private/feedback.json',{})
        if not review:
            feedback={k:feedback[k] for k in ('revision','autoChanges') if k in feedback}
            novel={k:novel[k] for k in ('stats','routes') if k in novel}
            report={k:report[k] for k in ('mode','stats','routes','tasks') if k in report}
        return dict(key=root.name,etag=revision(root),meta=m,story=visible,details=d,issues=warnings,auto=report or None,
                    fixedRoles=fixed_roles(root,s),
                    files=document_list(root),review=review,voting='choices' in s,novel=novel or None,feedback=feedback or None,
                    tasks=[{k:t[k] for k in ('id','label','act','scope','use','prompt','status','provider','warning') if k in t} for t in tasks])

    def upload(self,root,a,data,d):
        name=a.get('name','')
        check(isinstance(name,str) and name==Path(name).name and 1<=len(name)<=170 and not re.search(r'[\\/:<>"|?*\x00-\x1f]',name)
              and not name.startswith(('.','~$')) and not name.endswith((' ','.')) and not re.match(r'(?i)^(con|nul|com[0-9]|aux|prn|lpt[0-9])\.',name),'文件名无效')
        ext=Path(name).suffix.lower()
        check(ext in author.EXT,'支持 PDF、DOCX、TXT、Markdown 和常见图片')
        check(data and len(data)<=64*1024*1024,'每份原件限 64 MiB')
        if ext=='.pdf':author.need_pdf()
        if ext in author.IMAGE:author.pil()
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            p=Path(tmp)/name
            p.write_bytes(data)
            author.ingest(p,root)
        author.analyze(root)
        tag='d'+author.sha(data)[:16]
        item=next(x for x in load(root/'private/analysis.json')['evidence'] if x['id']==tag)
        d['docs'].setdefault(tag,dict(kind=item['suggestedType'],confirmed=False,note=''))
        author.put(root/'private/studio.json',d,replace=True)
        return {'doc':tag}

    def source(self,root,a,d,review):
        doc=next((v for v in document_list(root) if v['id']==a.get('doc')),None)
        check(doc,'没有该原件',404)
        kind=d['docs'].get(doc['id'],{}).get('kind','unclassified')
        check(review or kind in ('role','clues','art'),'请先核对用途。主持手册仅限审稿模式。',403)
        page=a.get('page',1)
        length=doc.get('pages',max(1,len(doc.get('embedded',[]))))
        check(type(page) is int and 1<=page<=length,'页码超出范围')
        if a['op']=='text':
            info=load(root/'private/text'/(doc['id']+'.json'))
            if 'pageText' in info:txt=info['pageText'][page-1]
            else:
                txt='\n'.join(info.get('paragraphs',[]))
                for table in info.get('tables',[]):txt+='\n'+'\n'.join('　'.join(row) for row in table)
            ocr=root/'private/auto/ocr'/(doc['id']+'-'+str(page)+'.json')
            if ocr.is_file():
                doc_ocr=load(ocr)
                check(doc_ocr['source']==doc['sha256'],'识别页与当前原件不一致')
                txt='\n'.join(x['text'] for x in doc_ocr['lines'])
            return {'text':txt[:100000],'truncated':len(txt)>100000,'ocr':ocr.is_file()}
        check(doc['ext'] in author.IMAGE|{'.pdf'} or doc.get('embedded'),'文件没有可用的原始图像')
        if a['op']=='page':
            im,_=author.render(root,doc['id'],page,None,0,1280)
            b=io.BytesIO();im.save(b,format='WEBP',quality=86)
            return b.getvalue(),'image/webp'
        check(kind!='host','主持手册不能直接作为证物，请先拆分并核对')
        angle=a.get('rotate',0)
        check(angle in (0,90,180,270))
        crop=a.get('crop')
        check(crop is None or (isinstance(crop,list) and len(crop)==4 and all(type(v) in (float,int) for v in crop)))
        return author.asset(SimpleNamespace(project=root,id=uid('p'),doc=doc['id'],page=page,crop=crop,rotate=angle,edge=2200))

    def artwork(self,root,a,raw,m,s,d):
        op=a['op']
        def run(cmd,**args):
            return art.handle(SimpleNamespace(op=cmd,project=root,**args))
        if op=='task':
            check(a['use'] in art.KINDS and type(a['act']) is int and 0<=a['act']<=len(s['acts']))
            check(a['scope'] in ['table']+[r['id'] for r in s['roles']])
            mode=a['mode']
            check(mode in ('host','manual'),'网页只创建宿主或手动交付请求')
            run('init',style=None)
            key=uid('i')
            run('add',id=key,use=a['use'],act=a['act'],scope=a['scope'],label=a['label'],prompt=a['prompt'],size=None)
            run('run',id=key,mode=mode,config=None,host_available=mode=='host',allow_paid=False,allow_local=False,retry=False)
            return {'id':key}
        key=a.get('id')
        rx.identifier(key,'美术')
        t=next((x for x in load(root/'private/art-plan.json')['tasks'] if x['id']==key),None)
        check(t,'找不到该任务')
        if op=='request':return load(root/'private/art/requests'/(key+'.json'))
        if op=='receive':
            check(raw and len(raw)<=art.MAX_IMAGE,'图片为空或过大')
            with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
                f=Path(tmp)/'candidate.png';f.write_bytes(raw)
                run('receive',id=key,file=f)
            return {}
        check(a.get('reviewed') is True,'请先检查画面和剧透风险')
        check(t['act']<=len(s['acts']) and t['scope'] in ['table']+[r['id'] for r in s['roles']],'幕次或角色已变化，请重新创建任务')
        ref={k:t[k] for k in ('id','act','scope','use','label')}
        rows=s.get('art',[])
        replace=a.get('replace')
        check(not any(x['id'] in (replace,key) for x in portraits(s)),'定妆已锁定，不能替换',409)
        if replace:
            check(any(row['id']==replace for row in rows),'原图已经改变',409)
        rows=[x for x in rows if x['id'] not in (key,replace)]
        check(not any(x['use']==t['use'] and t['use'] in ('cover','scene') and x['act']==t['act'] for x in rows),
              '该位置已有图片，请在美术页选择要替换的原图')
        check(len(rows)<100,'美术数量超过上限')
        run('approve',id=key,reviewed=True)
        s['art']=rows+[ref]
        write_project(root,m,s,d)
        return {}

    def casting(self,root,a,raw,s):
        """Only the local review screen can see the private album or publish a portrait."""
        check(a.get('review') is True,'请进入审稿模式管理定妆',403)
        check(Path(pack02.__file__).with_name('cast.py').is_file(),'请安装配套的本地定妆工具')
        import cast
        op=a['op']
        who=a.get('role')
        names=[r['name'] for r in s['roles'] if r['id']==who]
        check(len(names)==1 and names[0].strip(),'请先确定可玩角色的姓名和身份')

        def character(status):
            row=next((x for x in status['characters'] if x['kind']=='role' and x['id']==who),None)
            check(row and row['name']==names[0],'角色编号或姓名不匹配，不能跨角色复用')
            return row

        if op=='castPrepare':
            return dict(character=character(cast.prepare(root)))
        current=character(cast.status(root))
        if op=='castStatus':
            return dict(character=current)
        if op=='castDescribe':
            return dict(character=character(cast.describe(root,who,a['appearance'])))
        if op=='castReceive':
            check(a.get('authorized') is True,'请先核对这张图的使用授权')
            check(raw and len(raw)<=art.MAX_IMAGE,'定妆图为空或过大')
            check(not current['bound'] and current['status']!='locked','定妆已固定，不会替换原图',409)
            return dict(character=character(cast.receive(root,who,raw)))
        if op in ('castSource','castReuse') or op=='castImage' and 'prior' in a:
            prior=self.root(a['prior'])
            check(prior!=root,'请选择另一部本机作品')
            source=character(cast.status(prior))
            check(source['status']=='locked','原作品的定妆尚未锁定')
            if op=='castSource':return dict(sha256=source['sha256'])
        else:
            prior=root
            source=current
        check(source['sha256'] and a.get('sha256')==source['sha256'],'定妆图已变化，请重新查看',409)
        if op=='castImage':
            blob=cast.image(prior,who)
            check(author.sha(blob)==source['sha256'],'定妆图已变化，请重新查看',409)
            return blob,'image/webp'
        check(a.get('authorized') is True and a.get('reviewed') is True,
              '请确认图片有权使用，且适合公开给所有玩家')
        if op=='castReuse':
            check(a.get('samePerson') is True,'请确认两部作品中是同一人物')
            check(current['status']=='planned' and not current['bound'],'本角色已有候选或定妆，不能覆盖',409)
            character(cast.reuse(root,prior,who,confirmed=True))
        elif op=='castApprove':
            if current['status']!='locked':
                character(cast.approve(root,who,reviewed=True,sha256=source['sha256']))
        else:raise Problem(404,'无此定妆操作')
        # Locking is useful even for a work in progress. Binding requires a valid playable
        # story. Return the new revision so the author can continue editing and retry.
        try:
            return dict(character=character(cast.apply(root,who)))
        except rx.Invalid as err:
            locked=character(cast.status(root))
            if locked['status']!='locked' or locked['bound']:raise
            return dict(character=locked,deferred=str(err))

    def export(self,root,m,s,d,a):
        check(a.get('confirmed') is True,'请确认授权和资料检查结果')
        check(not diagnostics(root,m,s,d),'还有待确认问题，请先完成检查',409)
        pair=pack02.source02(root,m)
        data=pack02.encode02(pair)
        loaded=check_archive(data)
        report=rx.simulate(loaded)
        if a['op']=='verify':
            return dict(routes=report,sha=author.sha(data),size=len(data),media=len(loaded[2]))
        check(a.get('sha')==author.sha(data),'内容已更改，请重新模拟',409)
        if a['op']=='install':return self.store.install(data)
        if a['op']=='export':return data,'application/octet-stream'
        # An editable transfer contains only the public CLI file layout and referenced media.
        dest=io.BytesIO()
        with zipfile.ZipFile(dest,'w',compression=zipfile.ZIP_STORED) as z:
            z.writestr('.ruxiai',author.MARK+'\n')
            z.writestr('.gitignore','*\n!.gitignore\n')
            z.writestr('manifest.json',rx.encode(m));z.writestr('story.json',rx.encode(s))
            for name in ('private/','media/','build/'):z.writestr(name,b'')
            for k,blob in loaded[2].items():z.writestr('media/'+k+'.webp',blob)
        return dest.getvalue(),'application/zip'

    def feedback(self, a, root, meta):
        """Local snapshots only. The browser cannot configure a server, send a package or read a credential."""
        import creator
        source = a.get('source', 'current')
        if source == 'sample':
            folder = HERE.parent
            raw = rx.read_small(folder/'demo/signal-room.ruxipack', pack02.MAX)
            bundle = load(folder/'examples/creator/feedback.json')
            r, feedback = bundle['receipt'], bundle['feedback']
        else:
            check(source in ('current','library'), '请选已发表版本的来源')
            r, feedback = a['receipt'], a['feedback']
            creator.check_snapshot(r,feedback)
            if source == 'current':
                raw = pack02.encode02(pack02.source02(root,meta))
            else:
                with self.store.condition:
                    raw = self.store._source(r['sha256'])[1]
        _, preview = creator.review(raw,r,feedback)
        fingerprint = author.sha(rx.encode(preview))
        if a['op'] == 'feedbackPreview':
            return dict(preview, ticket=fingerprint, title=rx.unpack_bytes(raw)[0]['title'])
        check(a.get('confirmed') is True and a.get('ticket') == fingerprint,
              '作品或反馈有变化，请重新核对差异',409)
        # The immutable base and snapshot identify one proposal, independent of the title.
        key = 'wrev' + author.sha(rx.encode([preview['base'],preview['workId'],preview['snapshotId']]))[:28]
        target = self.folder/key
        if target.exists():
            old=load(self.root(key)/'private/feedback.json',{})
            check(author.sha(rx.encode(old)) == fingerprint, '这份快照已经处理过，保留现有修订',409)
            return dict(key=key, existing=True)
        creator.draft(raw,r,feedback,target)
        return dict(key=key,existing=False)

    def dispatch(self,a,raw):
        op=a.get('op')
        check(isinstance(op,str))
        self.folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        check(not self.folder.is_symlink() and self.folder.resolve().parent==self.folder.parent.resolve(),'作品根目录不能是链接')
        if op.startswith('novel'):
            import novel_studio
            return novel_studio.dispatch(self,a,raw)
        if op=='list':return self.catalog()
        if op=='new':return self.create(a)
        if op=='import':
            check(raw and a.get('authorized') is True,'请确认你有权编辑此包')
            return self.create(a,raw)
        root=self.root(a['key'])
        m=load(root/'manifest.json');s=load(root/'story.json')
        d=load(root/'private/studio.json',dict(docs={},links={}))
        review=a.get('review') is True
        validate_shape(m,s,d)
        if op=='open':return self.opened(root,m,s,d,review)
        if op=='image':
            key=a['id']
            rx.identifier(key,'素材')
            if a.get('candidate'):
                f=root/'private/art/review'/(key+'.webp')
            else:
                visible={p for act in s['acts'] for card in act['handouts']+[x['paper'] for x in act.get('search',[])] for p in card['pages']}
                visible.update(x['id'] for x in s.get('art',[]))
                check(review or key in visible,'当前视角下无法查看这张图',403)
                f=root/'media'/(key+'.webp')
            blob=rx.read_small(f,8*1024*1024)
            pack02.picture(blob)
            return blob,'image/webp'
        check(a.get('etag')==revision(root),'另一窗口或创作工具已经修改了作品。请先保留当前内容，再重新载入。',409)
        if op.startswith('cast'):
            result=self.casting(root,a,raw,s)
            return result if isinstance(result,tuple) else dict(result,etag=revision(root))
        if op in ('feedbackPreview','feedbackDraft'):
            return self.feedback(a,root,m)
        if op=='save':
            meta=deepcopy(a['meta']);story=deepcopy(a['story']);detail=a['details']
            check(meta['id']==m['id'] and meta['format']==m['format'],'不能修改作品标识')
            if not review:
                check(detail.get('autoChecked')==d.get('autoChecked'),'请在审稿模式确认编排',403)
                check(detail.get('novelChecked')==d.get('novelChecked'),'请在审稿模式核对小说原文',403)
                check(detail.get('feedbackChecked')==d.get('feedbackChecked'),'请在审稿模式核对玩家反馈',403)
                check(not any(k in story for k in PROTECTED),'请进入审稿模式编辑结局',403)
                masked=[(i,scene.get('decision')) for i,scene in enumerate(story['acts']) if 'decision' in scene]
                originals=[(i,scene['decision']) for i,scene in enumerate(s['acts']) if 'decision' in scene]
                check(masked==[(i,decision_stub(d)) for i,d in originals],'请进入审稿模式编辑或移动幕内选择',403)
                for i,d in originals:story['acts'][i]['decision']=d
                story.update({k:s[k] for k in PROTECTED if k in s})
            validate_shape(meta,story,detail)
            keep_portraits(root,s,story)
            flags(meta,story)
            write_project(root,meta,story,detail)
            return dict(etag=revision(root),issues=diagnostics(root,meta,story,detail))
        if op=='preview':return preview(m,s,a)
        if op in ('verify','install','export','editable'):return self.export(root,m,s,d,a)
        if op=='upload':result=self.upload(root,a,raw,d)
        elif op=='asset':result=self.source(root,a,d,review)
        elif op in ('text','page'):return self.source(root,a,d,review)
        elif op in ('task','request','receive','approve'):result=self.artwork(root,a,raw,m,s,d)
        else:raise Problem(404,'无此操作')
        return dict(result,etag=revision(root))

    def call(self,a,raw=None):
        if isinstance(a.get('op'),str) and a['op'].startswith('auto'):
            try:return self.batches.call(a,raw)
            except rx.Invalid as e:raise Problem(400,str(e)) from None
            except (KeyError,ValueError,AttributeError,TypeError,OverflowError,IndexError) as e:
                raise Problem(400,'导入参数有误，请检查文件和方案') from e
        with self.lock:
            try:return self.dispatch(a,raw)
            except Problem:raise
            except (rx.Invalid,art.ArtError) as e:raise Problem(400,str(e)) from None
            except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,RecursionError,zipfile.BadZipFile) as e:
                if isinstance(e,ValueError) and a.get('op') in ('task','receive','approve'):
                    raise Problem(400,str(e)[:180]) from None
                raise Problem(400,'作品结构或请求无效，请检查输入内容') from None


def handle(handler,post):
    from urllib.parse import unquote
    check(handler.server.local,'创作工具仅在主持设备本机开放',403)
    path=handler.path
    if not post:
        files={'/studio':('studio.html','text/html'),'/studio.css':('studio.css','text/css'),'/studio.js':('studio.js','text/javascript'),
               '/studio-auto.js':('studio-auto.js','text/javascript'),
               '/studio-novel.js':('studio-novel.js','text/javascript'),
               '/studio-novel.css':('studio-novel.css','text/css')}
        check(path in files,'没有这个页面',404)
        name,mime=files[path]
        return handler.send_data(200,(HERE/name).read_bytes(),mime+'; charset=utf-8')
    check(path=='/studio/api' and handler.headers.get('X-Ruxi-Studio')=='1','请从本机创作台操作',403)
    info=handler.headers.get('X-Ruxi-Upload','')
    if info:
        check(len(info)<4096)
        a=rx.decode(unquote(info).encode())
        check(type(a) is dict and a.get('op') in ('upload','import','receive','castReceive','autoAdd','novelInspect','novelPrepare','novelPreview'))
        raw=handler.read_body(True)
    else:
        a=handler.read_body(limit=LIMIT)
        raw=None
    result=handler.server.studio.call(a,raw)
    if isinstance(result,tuple):return handler.send_data(200,*result)
    return result
