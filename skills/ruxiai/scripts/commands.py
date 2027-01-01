"""CLI surface shared by the editor, the skill and local previews."""
import os
import sys
import importlib.util
from pathlib import Path
import author
import ruxiai as rx


def doctor(_):
    mods=['pypdfium2','PIL','rapidocr_onnxruntime','numpy']
    return {'version':author.VERSION,'python':sys.version.split()[0],
            'folderAuthoring':Path(__file__).with_name('director.py').is_file() and author.art_available(),
            'imageModes':['host','api','comfyui','manual'],'hostCapability':'reported by harness',
            'optional':{k:importlib.util.find_spec(k) is not None for k in mods},
            'preview':'loopback','official':'sandbox-only','externalModels':False,
            'novel':Path(__file__).with_name('novel.py').is_file(),
            'creator':'opt-in-client' if Path(__file__).with_name('creator.py').is_file() else 'unavailable'}


def preview(a):
    pair=rx.source(a.project)
    rx.serve(pair,a.players if a.players is not None else pair[0]['players'][0],launch=a.open)
    return {'preview':'stopped'}


def official(a):
    """The only adapter is an offline directory, never a real website or credential."""
    import re, time
    d=a.sandbox.resolve()
    mark=d/'.ruxiai-sandbox'
    if a.op=='init':
        rx.require(not d.exists() or d.is_dir() and not any(d.iterdir()),'请使用新的空演练目录')
        d.mkdir(parents=True,exist_ok=True)
        author.put(mark,b'local-demo-v1')
        (d/'inbox').mkdir()
        (d/'records').mkdir()
        (d/'catalog').mkdir()
        return {'mode':'offline-sandbox','production':False}
    rx.require(mark.is_file() and mark.read_bytes()==b'local-demo-v1','未初始化演练目录')
    for name in ('inbox','records','catalog'):
        rx.require((d/name).resolve().parent==d and not (d/name).is_symlink(),'演练目录不安全')
    if a.op=='catalog':
        return {'mode':'offline-sandbox','items':[rx.decode(f.read_bytes()) for f in sorted((d/'catalog').glob('*.json')) if not f.is_symlink()]}
    if a.op=='submit':
        rx.require(a.file and a.file.suffix=='.ruxipack','需要本地主持包 --file')
        data=rx.read_small(a.file,160*1024*1024)
        digest=author.sha(data)
        blob=d/'inbox'/(digest+'.ruxipack')
        record=d/'records'/(digest+'.json')
        if record.exists():
            return {'duplicate':True,'receipt':digest,'network':False}
        # Verify a snapshot of the exact bytes that will be reviewed.
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            copy=Path(folder)/'verify.ruxipack'
            copy.write_bytes(data)
            pair=rx.unpack(copy)
            reports=rx.simulate(pair)
        m=pair[0]
        item={'contract':'ruxiai.submission/0.2','receipt':digest,'work':m['id'],
              'revision':m['revision'],'title':m['title'],'summary':m['summary'],'players':m['players'],
              'rights':m['rights'],'format':m['format'],'requires':m['requires'],
              'acceptedAt':int(time.time()),'status':'pending-review','network':False,'tests':reports}
        if not blob.exists():author.put(blob,data)
        rx.require(author.sha(rx.read_small(blob,len(data)))==digest,'本地暂存件与摘要不一致')
        author.put(record,item)
        return item
    rx.require(a.receipt and re.fullmatch('[0-9a-f]{64}',a.receipt),'请提供本地回执 --receipt')
    digest=a.receipt
    record=d/'records'/(digest+'.json')
    item=rx.decode(rx.read_small(record,1024*1024))
    rx.require(item.get('receipt')==digest,'回执不匹配')
    blob=d/'inbox'/(digest+'.ruxipack')
    rx.require(author.sha(rx.read_small(blob,160*1024*1024))==digest,'本地副本已改变')
    m=rx.unpack(blob)[0]
    if a.op=='status':return item
    if a.op=='play':
        rx.require(item['status']=='sandbox-approved' and (d/'catalog'/(digest+'.json')).is_file(),'请先在沙盒审核作品')
        rx.serve(rx.unpack(blob),a.players if a.players is not None else m['players'][0],launch=a.open)
        return {'preview':'stopped'}
    rx.require(a.decision in ('approve','reject','withdraw'),'需要明确本地审核动作')
    target=d/'catalog'/(digest+'.json')
    if a.decision=='approve':
        rx.require(item['status']=='pending-review' and a.rights_checked,'请先核对演练作品权利并加 --rights-checked')
        rx.require(m['rights']['redistribute']=='yes','未声明可分发，仅可在个人工作区试玩')
        for f in (d/'catalog').glob('*.json'):
            if f==target:continue
            old=rx.decode(rx.read_small(f,1024*1024))
            rx.require((m['id'],m['revision'])!=(old['id'],old['revision']),'同 ID 同修订已存在不同包')
        listing={k:m[k] for k in ['id','revision','title','summary','players']}
        listing.update({'mode':'offline-sandbox','receipt':digest})
        author.put(target,listing,replace=True)
        item['status']='sandbox-approved'
    elif a.decision=='reject':
        rx.require(item['status']=='pending-review','只能驳回待审作品')
        item['status']='rejected'
    else:
        rx.require(item['status'] in ('pending-review','sandbox-approved'),'该作品已不在待审或可玩列表')
        if target.is_file():target.unlink()
        item['status']='withdrawn'
    author.put(record,item,replace=True)
    return {'receipt':digest,'status':item['status'],'network':False}


def extensions(subs):
    def sub(n,h,fn):
        p=subs.add_parser(n,help=h,description=h)
        p.set_defaults(handler=fn)
        return p
    def proj(p):
        p.add_argument('project',type=Path)
        return p
    sub('doctor','检查本地依赖与运行方式',doctor)
    if Path(__file__).with_name('cast.py').is_file():
        import cast
        cast.attach(subs)
    if Path(__file__).with_name('novel.py').is_file():
        import novel
        novel.attach(subs)
    if Path(__file__).with_name('creator.py').is_file():
        import creator
        creator.attach(subs)
    if Path(__file__).with_name('director.py').is_file() and author.art_available():
        import director
        director.attach(subs)
    if author.art_available():
        import art
        art.attach(subs.add_parser('art', help='管理宿主、API、ComfyUI 或手动生图'))
    sub('selftest','在临时目录验证内置练习本，离线打包并检查所有声明人数',lambda _:author.selftest())
    proj(sub('example','复制独立练习本到新目录，不覆盖已有目录',lambda a:author.example(a.project)))
    proj(sub('init','创建私有作者工程',lambda a:author.init(a.project)))
    p=sub('import','只读导入本地原件，提取 PDF、Word 及文本',lambda a:author.ingest(a.source,a.into))
    p.add_argument('source',type=Path)
    p.add_argument('--into',type=Path,required=True)
    proj(sub('analyze','生成本地材料分析与人工确认清单',lambda a:author.analyze(a.project)))
    p=proj(sub('generate','生成需由作者或 AI 补齐的 0.2 草稿，不发起模型调用',
        lambda a:author.template(a.project,a.id,a.title,[x.strip() for x in a.roles.split(',')],a.minimum,a.share_roles)))
    p.add_argument('--id',required=True)
    p.add_argument('--title',required=True)
    p.add_argument('--roles',required=True,help='用半角逗号分隔全部角色')
    p.add_argument('--min',dest='minimum',type=int,help='默认固定人数。向下扩展需确认原作允许兼角')
    p.add_argument('--share-roles',action='store_true',help='作者已确认允许无冲突兼角')
    import evidence
    proj(sub('sheets','在 private/sheets 中输出带编号的逐页缩略图',lambda a:evidence.sheets(a.project)))
    p=sub('audit','核对主持包和预先制定的独立原件预期表',lambda a:evidence.audit(a.file,a.expect))
    p.add_argument('file',type=Path)
    p.add_argument('--expect',type=Path,required=True)
    for n,h,fn in [('asset','从本地原件渲染、旋转或裁切一张图',author.asset),('ocr','可选的单页本地 OCR',author.ocr)]:
        p=proj(sub(n,h,fn))
        p.add_argument('--doc',required=True)
        p.add_argument('--page',type=int,default=1)
        p.add_argument('--rotate',type=int,choices=[0,90,180,270],default=0)
        if n=='asset':
            p.add_argument('--id',required=True)
            p.add_argument('--edge',type=int,default=1800)
            p.add_argument('--crop',type=float,nargs=4,metavar=('X1','Y1','X2','Y2'))
    p=proj(sub('preview','从工程启动本机浏览器预览，Ctrl+C 退出',preview))
    p.add_argument('--players',type=int)
    p.add_argument('--open',action='store_true')
    p=sub('install-skill','按宿主复制一份项目技能，不覆盖已有安装',lambda a:author.skills(a.target,a.host,a.dry_run))
    p.add_argument('--host',choices=['codex','qwen','claude','trae','qoder','codebuddy','agy','shared'],required=True)
    p.add_argument('--target',type=Path,required=True)
    p.add_argument('--dry-run',action='store_true')
    p=sub('official','官方投稿接口的纯本地预演，无远程连接或发布功能',official)
    p.add_argument('op',choices=['init','submit','status','review','catalog','play'])
    p.add_argument('--sandbox',type=Path,required=True)
    p.add_argument('--file',type=Path)
    p.add_argument('--receipt')
    p.add_argument('--decision',choices=['approve','reject','withdraw'])
    p.add_argument('--rights-checked',action='store_true')
    p.add_argument('--players',type=int)
    p.add_argument('--open',action='store_true')
