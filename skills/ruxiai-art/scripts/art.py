"""RuxiAI image tasks, usable from an isolated art skill or the full CLI."""
import argparse
import concurrent.futures
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from image_providers import ArtError, expect, local_json, settings, choose, api, comfyui, MAX_IMAGE, MODES

KINDS=('cover','scene','portrait','back','illustration')
MARK='ruxiai.author/0.2'
DEFAULT_STYLE='使用一致的色彩、材质、年代与光线，无字、无标识，不画出谜底或未公开的人物关系。'
SAMPLE={'mode':'auto','max_images':30,'concurrency':1,'timeout':120,'api':{},'comfyui':{}}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(d):
    return (json.dumps(d,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode('utf8')


def write(p,data,replace=False):
    p.parent.mkdir(parents=True,exist_ok=True)
    expect(not p.is_symlink(),'不写入链接')
    if not replace:
        with p.open('xb') as f:f.write(data)
    else:
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:f.write(data)
        os.replace(f.name,p)


def safe(root,rel):
    path=root/rel
    expect(not path.is_symlink() and path.resolve().is_relative_to(root),'工作区路径越界')
    return path


def ident(v):
    expect(isinstance(v,str) and re.fullmatch('[a-z][a-z0-9_-]{0,31}',v),'ID 用小写字母开头，最多 32 个字母、数字、短横线或下划线')
    return v


def plain(s,maximum):
    expect(isinstance(s,str) and 0<len(s.strip())<=maximum and '\0' not in s,'提示或素材名称为空或过长')
    return s.strip()


def init(folder,style):
    root=folder.resolve()
    expect(not root.is_relative_to(Path(__file__).resolve().parents[1]),'工作区应建在 Skill 外面')
    if not root.exists() or not any(root.iterdir()):
        root.mkdir(parents=True,exist_ok=True)
        write(root/'.ruxiai',(MARK+'\n').encode())
        write(root/'.gitignore',b'*\n!.gitignore\n')
    expect((root/'.ruxiai').is_file() and (root/'.ruxiai').read_text('utf8').strip()==MARK,'请选择已初始化的 RuxiAI 工作区或空文件夹')
    for sub in ('media','build','private/art/inbox','private/art/requests','private/art/review','private/provenance'):
        safe(root,sub).mkdir(parents=True,exist_ok=True)
    path=safe(root,'private/art-plan.json')
    previous=local_json(path) if path.exists() else {}
    expect(type(previous.get('tasks',[])) is list,'美术计划格式不符')
    tasks=[row for row in previous.get('tasks',[]) if not (row.get('status')=='optional' and not row.get('prompt'))]
    if style and tasks and style!=previous.get('style'):
        raise ArtError('已有任务，请先在新作品或新的美术计划中修改统一风格')
    if any('fingerprint' not in t for t in tasks):raise ArtError('请先另存旧版自定义任务，禁止直接覆盖')
    plan={'version':1,'style':plain(style or previous.get('style') or DEFAULT_STYLE,1800),'tasks':tasks}
    write(path,encode(plan),replace=path.exists())
    return {'plan':'private/art-plan.json','tasks':len(tasks),'network':False}


def jobof(t,style):
    name=ident(t['id']); use=t['use']; act=t['act']; scope=t['scope']
    expect(use in KINDS and type(act) is int and 0<=act<=48,'用途或首次可见幕次无效')
    expect(use=='cover' and act==0 or use!='cover' and act>=1,'封面从 0 开始，其余按 1 起算')
    expect(scope=='table' or ident(scope),'无效可见范围')
    expect(use not in ('cover','scene') or scope=='table','横幅只能用全桌可见的内容')
    size=t['size']
    expect(isinstance(size,str) and re.fullmatch(r'[1-9]\d{2,3}x[1-9]\d{2,3}',size),'尺寸格式如 1536x1024')
    expect(all(256<=int(k)<=3000 for k in size.split('x')),'尺寸超限')
    prompt=plain(t['prompt'],5000)+'\n统一风格：'+plain(style,1800)
    if use in ('cover','scene'):
        prompt+='\n横向场景，主体在右侧，左侧供界面叠字，不含可读文字。'
    prompt+='\n仅作氛围美术，不要虚构案件线索、文字、号码、时刻或解答。'
    body={'id':name,'use':use,'scope':scope,'act':act,'label':plain(t['label'],70),'size':size,'prompt':prompt}
    body['fingerprint']=digest(encode(body))
    return body


def normalize(raw):
    expect(0<len(raw)<=MAX_IMAGE,'图片文件为空或过大')
    try:
        from PIL import Image,ImageOps
    except ImportError as e:raise ArtError('美术导入需要 Pillow，未进行自动安装') from e
    try:
        with Image.open(io.BytesIO(raw)) as im:
            expect(im.format in ('PNG','JPEG','WEBP') and getattr(im,'n_frames',1)==1,'仅接受单帧 PNG、JPEG、WebP')
            expect(im.width*im.height<=24000000 and min(im.size)>=96,'图片分辨率异常')
            im.load()
            view=ImageOps.exif_transpose(im).convert('RGB')
            view.thumbnail((2560,2560),Image.Resampling.LANCZOS)
            view.info.clear()
            out=io.BytesIO()
            view.save(out,format='WEBP',quality=90,method=4)
            encoded=out.getvalue()
            expect(len(encoded)<=8*1024*1024,'请压缩后再导入')
            return encoded,list(view.size)
    except ArtError:raise
    except Exception:raise ArtError('无法安全解码生图结果') from None


def receive(root,t,raw):
    data,size=normalize(raw)
    dest=safe(root,'private/art/review/'+t['id']+'.webp')
    if dest.exists():expect(digest(dest.read_bytes())==digest(data),'已有不同候选图，请新建 ID')
    else:write(dest,data)
    t.update(status='review',sha256=digest(data),sourceSha256=digest(raw),pixels=size,
             warning='横幅建议使用横图' if t['use'] in ('cover','scene') and size[0]<=size[1] else '')
    return t


def apply(root,rows):
    story=safe(root,'story.json')
    data=local_json(story)
    roles={x['id'] for x in data['roles']}
    art=data.setdefault('art',[])
    for t in rows:
        expect(t['status']=='approved','只允许绑定已审核的图')
        expect(t['scope']=='table' or t['scope'] in roles,'指定的角色不存在')
        expect(t['act']<=len(data['acts']),'指定的幕次不存在')
        image=safe(root,'media/'+t['id']+'.webp')
        expect(image.is_file() and digest(image.read_bytes())==t['sha256'],'美术文件内容已变更，请重新核对')
        ref={k:t[k] for k in ['id','use','scope','act','label']}
        if ref in art:continue
        expect(not any(x['id']==t['id'] or (x['use']==t['use'] and t['use'] in ('cover','scene') and x['act']==t['act']) for x in art),'同一位置已有图片，未覆盖')
        art.append(ref)
    if art and encode(data)!=story.read_bytes():
        previous=story.read_bytes()
        backup=safe(root,'private/art/story-before-'+digest(previous)[:16]+'.json')
        if not backup.exists():write(backup,previous)
        write(story,encode(data),True)
    return {'bound':len(rows),'artworks':len(art),'next':'check → pack → test → audit'}


@contextlib.contextmanager
def exclusive(root):
    lock=safe(root,'private/art/.busy')
    try:lock.mkdir()
    except FileExistsError:raise ArtError('已有美术操作进行中。如任务意外中止，请核实提供方状态和 .busy 后再处理。') from None
    try:yield
    finally:lock.rmdir()


def dispatch(a):
    if a.op=='config':
        write(a.out,encode(SAMPLE))
        return {'created':str(a.out),'externalModels':False}
    if a.op=='init':return init(a.project,a.style)
    root=a.project.resolve()
    expect((root/'.ruxiai').is_file() and (root/'.ruxiai').read_text('utf8').strip()==MARK,'请先 art init')
    path=safe(root,'private/art-plan.json')
    expect(path.is_file() and safe(root,'private/art').is_dir(),'请先运行 art init')
    with exclusive(root):
        plan=local_json(path)
        tasks=plan['tasks']
        expect(plan.get('version')==1 and isinstance(tasks,list) and len(tasks)<=100,'计划格式不符')
        by_id={}
        for t in tasks:
            j=jobof(t,plan['style'])
            expect(t['id'] not in by_id and j['fingerprint']==t['fingerprint'],'任务内容或 ID 已更改，请新建任务')
            by_id[t['id']]=t
        def save():write(path,encode(plan),True)
        if a.op=='add':
            name=ident(a.id)
            expect(name not in by_id and len(tasks)<100,'任务过多或同名，请为新版本使用不同 ID')
            t={'id':name,'use':a.use,'label':a.label or name,'prompt':a.prompt,
               'scope':a.scope,'act':a.act if a.act is not None else (0 if a.use=='cover' else 1),
               'size':a.size or ('1536x1024' if a.use in ('cover','scene') else '1024x1024'),'status':'planned'}
            t['fingerprint']=jobof(t,plan['style'])['fingerprint']
            expect(not safe(root,'media/'+name+'.webp').exists(),'不能替换已有证物或图片')
            tasks.append(t);save()
            return {'added':name,'status':'planned','fingerprint':t['fingerprint']}
        requested=getattr(a,'id',None)
        if requested:expect(ident(requested) in by_id,'没有此任务')
        rows=[by_id[requested]] if requested else tasks
        expect(rows,'目前还没有图片任务')
        if a.op=='apply':return apply(root,rows)
        if a.op=='run':
            cfg=settings(a.config,root)
            mode=choose(a,cfg)
            selected=[]
            for t in rows:
                if t['status'] in ('review','approved'):continue
                if t['status'] in ('running','uncertain'):
                    expect(requested and a.retry,'上次请求结果未确定，请先查账或查队列，确需重新提交时指定 --id 和 --retry')
                if t['status'] in ('awaiting_host','awaiting_manual') and t.get('provider')==mode and not a.retry:continue
                selected.append(t)
            expect(len(selected)<=cfg['max_images'],'超过本批图片上限，请缩小范围')
            if mode in ('api','comfyui') and selected:
                import importlib.util
                expect(importlib.util.find_spec('PIL') is not None,'请先准备 Pillow，未发起生成')
                if mode=='api':expect(os.environ.get(cfg['api']['key_env'],''),'未配置图片接口密钥')
            pending=[]
            for t in selected:
                job=jobof(t,plan['style'])
                job.update(provider=mode)
                t.update(provider=mode,status='awaiting_'+mode if mode in ('host','manual') else 'running')
                write(safe(root,'private/art/requests/'+t['id']+'.json'),encode(job),True)
                if mode in ('api','comfyui'):pending.append((t,job))
            save()
            if pending:
                def generate(job):
                    return api(cfg,job) if mode=='api' else comfyui(cfg,job)
                failures=[]
                with concurrent.futures.ThreadPoolExecutor(max_workers=cfg['concurrency']) as pool:
                    queued={pool.submit(generate,j):t for t,j in pending}
                    for fut in concurrent.futures.as_completed(queued):
                        t=queued[fut]
                        try:receive(root,t,fut.result())
                        except Exception as error:
                            t['status']='uncertain'
                            failures.append(t['id']+' '+(str(error) if isinstance(error,ArtError) else '接口结果未确认'))
                        save()
                if failures:raise ArtError('未自动改用其他通道。'+' / '.join(failures))
            result={'mode':mode,'submitted':len(pending),'prepared':len(selected)-len(pending),
                    'reused':len(rows)-len(selected),'requests':'private/art/requests','network':bool(pending)}
        elif a.op=='receive':
            if a.file:expect(requested,'指定文件时同时指定 --id')
            received=[]
            for t in rows:
                if t['status'] not in ('awaiting_host','awaiting_manual','uncertain'):
                    expect(not requested,'请先 run 生成任务，已收图的任务不重复处理')
                    continue
                if a.file:files=[a.file]
                else:files=[p for p in safe(root,'private/art/inbox').iterdir()
                            if p.stem==t['id'] and p.suffix.lower() in ('.webp','.png','.jpeg','.jpg')]
                if not files and not requested:continue
                expect(len(files)==1,'每项应有且仅有一张 ID 同名图片')
                f=files[0]
                expect(not f.is_symlink() and f.is_file() and f.stat().st_size<=MAX_IMAGE,'请选择有效的本机图片')
                receive(root,t,f.read_bytes())
                save();received.append(t['id'])
            expect(received,'尚无可匹配的待收图片')
            result={'received':received,'review':'private/art/review'}
        elif a.op=='approve':
            t=rows[0]
            expect(t['status'] in ('review','approved') and a.reviewed,'请先检查画面与泄密风险，再传 --reviewed')
            data=safe(root,'private/art/review/'+t['id']+'.webp').read_bytes()
            expect(digest(data)==t.get('sha256'),'候选图已改变，停止绑定')
            origin=safe(root,'private/provenance/'+t['id']+'.json')
            if origin.exists():
                expect(local_json(origin).get('provider')!='cast','角色定妆已锁定，不能用普通美术任务覆盖')
            dest=safe(root,'media/'+t['id']+'.webp')
            if dest.exists():expect(digest(dest.read_bytes())==t['sha256'],'同名图片内容冲突')
            else:write(dest,data)
            t.update(status='approved',reviewed=True)
            record={k:t[k] for k in ('id','provider','fingerprint','use','act','scope','sha256','sourceSha256','pixels','reviewed')}
            write(origin,encode(record),True)
            save();result={'approved':t['id']}
        else:result={'network':False}
        result['tasks']=[{k:t[k] for k in ('id','status','provider','use','pixels','warning') if k in t} for t in rows]
        return result


def handle(a):
    try:return dispatch(a)
    except ArtError as e:raise ValueError(str(e)) from None
    except (KeyError,TypeError,AttributeError,IndexError,OverflowError):
        raise ValueError('美术任务或提供方数据不完整，请检查配置') from None


def attach(parser):
    parser.set_defaults(handler=handle)
    subs=parser.add_subparsers(dest='op',required=True)
    for k,desc in [('init','在作者工作区初始化美术计划'),('config','创建不含凭据的外部配置'),
                   ('add','登记非证据美术任务'),('run','选择提供方，准备宿主任务、导出提示词或显式调用接口'),
                   ('receive','收回宿主产物或按 ID 批量匹配本机图片'),('approve','核对并接受单张候选图'),
                   ('apply','将已审核图片按位置绑定到剧情'),('status','查看任务和真实来源')]:
        p=subs.add_parser(k,help=desc)
        if k=='config':
            p.add_argument('--out',type=Path,required=True)
            continue
        p.add_argument('project',type=Path)
        if k=='init':p.add_argument('--style')
        else:p.add_argument('--id',required=k in ('add','approve'))
        if k=='add':
            p.add_argument('--use',choices=KINDS,required=True)
            p.add_argument('--prompt',required=True)
            p.add_argument('--label')
            p.add_argument('--size')
            p.add_argument('--scope',default='table')
            p.add_argument('--act',type=int)
        if k=='run':
            p.add_argument('--mode',choices=MODES)
            p.add_argument('--config',type=Path)
            p.add_argument('--host-available',action='store_true')
            p.add_argument('--allow-paid',action='store_true')
            p.add_argument('--allow-local',action='store_true')
            p.add_argument('--retry',action='store_true')
        if k=='receive':p.add_argument('--file',type=Path)
        if k=='approve':p.add_argument('--reviewed',action='store_true')


if __name__=='__main__':
    for stream in (sys.stdout,sys.stderr):
        if not stream.isatty() and hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf8')
    parser=argparse.ArgumentParser(description='RuxiAI Art · 本地美术交付')
    attach(parser)
    try:print(json.dumps(handle(parser.parse_args()),ensure_ascii=False,indent=2))
    except (OSError,ValueError) as e:
        print('美术工具无法完成任务。',e,file=sys.stderr);sys.exit(2)
