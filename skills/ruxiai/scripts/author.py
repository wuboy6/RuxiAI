"""Local authoring pipeline. Inputs never enter a package without a named export."""
import hashlib
from contextlib import closing, contextmanager
import math
import threading
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree as ET

from ruxiai import require, Invalid, identifier, decode

EXT = {'.pdf', '.docx', '.txt', '.md', '.jpg', '.jpeg', '.png', '.webp', '.bmp'}
IMAGE = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}
CAPS = ['reading/1', 'ready/1', 'role-pick/1', 'handouts/1', 'hints/1', 'review/1']
MARK = "ruxiai.author/0.2"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def put(path, value, *, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.is_symlink(), "不能写入符号链接")
    data = value if isinstance(value, bytes) else (json.dumps(value, indent=2, ensure_ascii=False)+'\n').encode()
    if not replace:
        with path.open("xb") as f:
            f.write(data)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as t:
            t.write(data)
        os.replace(t.name, path)


def project(p):
    p = p.resolve()
    require((p/'.ruxiai').is_file() and (p/'.ruxiai').read_text('utf8').strip() == MARK,
            '请先 init 创建独立的 0.2 工作区')
    for f in ('private','media','build'):
        require(not (p/f).is_symlink() and (p/f).resolve().is_relative_to(p), '工作目录不能指向外部位置')
    return p


def init(p):
    require(not p.exists() or (p.is_dir() and not any(p.iterdir())), "请指定新目录或空目录")
    p.mkdir(parents=True, exist_ok=True)
    (p/'.ruxiai').write_text(MARK+'\n',encoding='utf8')
    (p/'.gitignore').write_text("*\n!.gitignore\n",encoding='utf8')
    for f in ('private','media','build'):
        (p/f).mkdir()
    return {'workspace':MARK,'network':False}


_pdf_lock = threading.RLock()


def need_pdf():
    try:
        import pypdfium2
    except (ImportError, OSError) as e:
        raise Invalid('读取 PDF 需要 pypdfium2 5.x，请检查作者工具依赖') from e
    return pypdfium2


@contextmanager
def pdf_document(raw):
    # PDFium calls must be serialized even for unrelated documents.
    with _pdf_lock:
        lib=need_pdf()
        try:
            with lib.PdfDocument(raw) as doc:
                require(lib.raw.FPDF_GetSecurityHandlerRevision(doc) == -1 and 0 < len(doc) <= 1500,
                        '请使用可正常打开、未加密且不超过 1500 页的 PDF')
                yield doc
        except lib.PdfiumError as exc:
            raise Invalid('无法读取 PDF，请确认文件完整且未加密') from exc


def pil():
    try:
        from PIL import Image, ImageOps
    except ImportError as e:
        raise Invalid('处理图片需要 Pillow，见作者工具依赖说明') from e
    return Image, ImageOps


def docx(raw):
    w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(z.getinfo('word/document.xml').file_size<=12*1024*1024, 'Word 正文过大')
        xml=z.read('word/document.xml')
        require(b'<!DOCTYPE' not in xml.upper(), '不支持 DTD')
        body=ET.fromstring(xml).find(w+'body')
        require(body is not None,'Word 文档缺少正文')
        paragraphs=[''.join(t.text or '' for t in x.iter(w+'t')) for x in body if x.tag==w+'p']
        tables=[[[''.join(t.text or '' for t in cell.iter(w+'t')) for cell in row.findall(w+'tc')]
                 for row in table.findall(w+'tr')] for table in body.iter(w+'tbl')]
        return {'paragraphs':paragraphs,'tables':tables,
                'embedded':[s for s in z.namelist() if s.startswith('word/media/') and not s.endswith('/')]}


def scan(raw, ext):
    if ext=='.pdf':
        with pdf_document(raw) as doc:
            pages=[]
            for i in range(len(doc)):
                with closing(doc[i]) as page, closing(page.get_textpage()) as text:
                    pages.append(text.get_text_bounded().replace('\r\n','\n'))
            return {'pageText':pages,'pages':len(pages),'scanPages':[i+1 for i,s in enumerate(pages) if len(s.strip())<16]}
    if ext=='.docx':
        return docx(raw)
    if ext in IMAGE:
        Image,_=pil()
        with Image.open(io.BytesIO(raw)) as im:
            require(im.width*im.height<=40000000,'图片像素过多')
            im.verify()
            return {'pages':1,'size':list(im.size),'scanPages':[1]}
    try:
        return {'paragraphs':raw.decode('utf-8-sig').splitlines()}
    except UnicodeError:
        return {'paragraphs':raw.decode('gb18030').splitlines()}


def ingest(src, folder):
    root=project(folder)
    require(src.exists() and not src.is_symlink(), '找不到原件或输入是符号链接')
    src=src.resolve()
    require(not root.is_relative_to(src) and not src.is_relative_to(root), '原件和作品目录应相互独立')
    index=root/'private'/'inventory.json'
    before=decode(index.read_bytes()) if index.exists() else []
    prior={f['sha256']:f for f in before}
    records=list(before)
    skipped=[]
    files=[src] if src.is_file() else sorted(src.rglob('*'))
    for f in files:
        if not f.is_file():
            continue
        rel=f.relative_to(src.parent if src.is_file() else src).as_posix()
        ext=f.suffix.lower()
        if f.is_symlink() or not f.resolve().is_relative_to(src) or ext not in EXT or f.name.startswith(('~$', '.')):
            skipped.append(rel)
            continue
        require(f.stat().st_size<=160*1024*1024,'单个原件超过 160 MiB，请先分卷')
        raw=f.read_bytes()
        digest=sha(raw)
        if digest in prior:
            aliases=prior[digest]['sources']
            if rel not in aliases: aliases.append(rel)
            continue
        tag='d'+digest[:16]
        record={'id':tag,'sources':[rel],'ext':ext,'sha256':digest,'bytes':len(raw)}
        try:
            content=scan(raw,ext)
        except Exception as e:
            raise Invalid(f'{tag} 无法解析，请核对原件与本机依赖。{type(e).__name__}') from e
        record.update({k:content[k] for k in ('pages','size','scanPages','embedded') if k in content})
        if 'paragraphs' in content: record['paragraphCount']=len(content['paragraphs'])
        loc=root/'private'/'source'/(tag+ext)
        if loc.exists():require(sha(loc.read_bytes())==digest,'原件快照校验失败')
        else:put(loc,raw)
        put(root/'private'/'text'/(tag+'.json'),content,replace=True)
        prior[digest]=record
        records.append(record)
    put(index,records,replace=True)
    put(root/'private'/'skipped.json',skipped,replace=True)
    return {'imported':len(records)-len(before),'total':len(records),'skipped':len(skipped),
            'index':'private/inventory.json','text':'private/text','network':False}


def analyze(folder):
    root=project(folder)
    inventory=decode((root/'private'/'inventory.json').read_bytes())
    rows=[]
    for item in inventory:
        name=item['sources'][0]
        kind=next((k for k,pattern in [('host','主持|手册|组织者|复盘|真相|答案'),('clues','线索|证物|道具'),
                   ('role','剧本|角色|人物'),('art','封面|海报|背景')] if re.search(pattern,name)), 'unclassified')
        rows.append({'id':item['id'],'suggestedType':kind,'name':name,'pages':item.get('pages',0),
                     'needsReview':item.get('scanPages',[]),'paragraphs':item.get('paragraphCount',0),
                     'embeddedMedia':len(item.get('embedded',[]))})
    report={'evidence':rows,'manualChecks':['核对所有幕次、人数与角色分配','区分卡面、卡背、答案和主持人材料',
             '记录每条证物的首次可见时机与依据','确认模型外发范围及素材许可','给出未覆盖机制和验收计划']}
    put(root/'private'/'analysis.json',report,replace=True)
    return {'documents':len(rows),'pages':sum(i['pages'] for i in rows),
            'pagesToVerify':sum(len(i['needsReview']) for i in rows),'report':'private/analysis.json',
            'note':'仅按文件名及页数清点，剧情分析由作者或 Skill 完成。'}


def template(p,slug,title,names,minimum=None,share_roles=False):
    root=project(p)
    if minimum is None:minimum=len(names)
    require(all(names) and (minimum==len(names) or share_roles),'降低人数需要原作允许并显式传入 --share-roles')
    require(1<=minimum<=len(names)<=10 and len(set(names))==len(names),'角色与人数不匹配')
    require(re.fullmatch(r'[a-z][a-z0-9_.-]{2,63}',slug),'作品 ID 无效')
    require(all(not (root/f).exists() for f in ['manifest.json','story.json']), '工程已有剧本，不能覆盖')
    m={'format':'ruxi.pack/0.2','kind':'host','id':slug,'revision':1,'title':title,
       'summary':'[待填] 公开简介','players':list(range(minimum,len(names)+1)),'requires':CAPS+(['multi-role/1'] if minimum<len(names) else []),
       'rights':{'credit':'[待填] 署名','play':'personal','redistribute':'ask','adapt':'ask','commercial':'ask'}}
    roles=[{'id':'r'+str(i+1),'name':v,'brief':'[待填] 该角色的任务'} for i,v in enumerate(names)]
    s={'roles':roles,'acts':[{'title':'开场','text':'[待填] 本幕公开说明','minutes':0,'questions':[],
        'hints':[],'handouts':[]}],'finale':{'title':'复盘','text':'[待填] 结局与推理依据','handouts':[]}}
    put(root/'manifest.json',m)
    put(root/'story.json',s)
    if art_available() and not (root/'private'/'art-plan.json').exists():
        from art import init as art_init
        art_init(root,None)
    return {'draft':True,'next':'按资料修改 manifest.json 和 story.json。替换所有 [待填] 后再 check。'}


def render(folder, doc, page, crop, rotate, edge):
    root=project(folder)
    index=decode((root/'private'/'inventory.json').read_bytes())
    item=next((a for a in index if a['id']==doc),None)
    require(item and re.fullmatch(r'd[0-9a-f]{16}',doc) and item['ext'] in EXT,'请用清点表中的原件 ID')
    raw=(root/'private'/'source'/(doc+item['ext'])).read_bytes()
    require(sha(raw)==item['sha256'],'原件快照已改变')
    require(240<=edge<=3000 and page>=1,'长边须为 240 至 3000 像素，页码从 1 开始')
    Image,ImageOps=pil()
    if item['ext']=='.pdf':
        with pdf_document(raw) as file:
            require(page<=len(file),'页码超出范围')
            with closing(file[page-1]) as p:
                w,h=p.get_size()
                require(all(math.isfinite(v) and v>0 for v in (w,h)), 'PDF 页面尺寸无效')
                scale=min(4, max(edge,1800)/max(w,h))
                with closing(p.render(scale=scale,may_draw_forms=False)) as bitmap:
                    # Detach from PDFium's pixels before the bitmap is closed.
                    im=bitmap.to_pil().convert('RGB').copy()
    else:
        if item['ext']=='.docx':
            require(page<=len(item['embedded']),'Word 内嵌图序号超出范围')
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                name=item['embedded'][page-1]
                require(name.startswith('word/media/') and z.getinfo(name).file_size<=24000000,'Word 内嵌图无效')
                raw=z.read(name)
        else:require(item['ext'] in IMAGE and page==1,'该类型不支持渲染或页码不为 1')
        with Image.open(io.BytesIO(raw)) as original:
            require(original.width*original.height<=40000000,'图片像素过多')
            im=ImageOps.exif_transpose(original).convert('RGB')
    if rotate:im=im.rotate(-rotate,expand=True)
    if crop:
        x,y,r,b=crop
        require(0<=x<r<=1 and 0<=y<b<=1,'裁切坐标为旋转后的相对左、上、右、下边界')
        im=im.crop((round(x*im.width),round(y*im.height),round(r*im.width),round(b*im.height)))
    require(im.width>=2 and im.height>=2,'裁切区域太小')
    im.thumbnail((edge,edge),Image.Resampling.LANCZOS)
    im.info.clear()
    return im,item


def asset(args):
    root=project(args.project)
    identifier(args.id,'素材')
    im,item=render(root,args.doc,args.page,args.crop,args.rotate,args.edge)
    out=io.BytesIO()
    im.save(out,format='WEBP',quality=90,method=4)
    data=out.getvalue()
    path=root/'media'/(args.id+'.webp')
    if path.exists():
        require(sha(path.read_bytes())==sha(data),'该素材 ID 已被占用，请使用新 ID')
    else:put(path,data)
    row={'id':args.id,'doc':args.doc,'sourceDigest':item['sha256'],'page':args.page,'rotate':args.rotate,
         'crop':args.crop,'edge':args.edge,'pixels':list(im.size),'sha256':sha(data)}
    put(root/'private'/'provenance'/(args.id+'.json'),row,replace=True)
    return {'asset':args.id,'pixels':list(im.size),'bytes':len(data)}


def ocr(args):
    root=project(args.project)
    im,_=render(root,args.doc,args.page,None,args.rotate,1800)
    try:
        from rapidocr_onnxruntime import RapidOCR
        import numpy as np
    except ImportError as e:
        raise Invalid('可选 OCR 需要 rapidocr-onnxruntime 与 numpy，未自动安装') from e
    engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
    lines,_=engine(np.array(im)[:,:,::-1].copy())
    boxes=[{'text':x[1],'confidence':round(float(x[2]),4),'polygon':x[0]} for x in lines or []]
    dst=root/'private'/'ocr'/f'{args.doc}-p{args.page}-r{args.rotate}.json'
    put(dst,boxes,replace=True)
    return {'recognized':len(boxes),'review':sum(x['confidence']<.90 for x in boxes),
            'output':dst.relative_to(root).as_posix(),'verified':False}


SKILL_ROOT=Path(__file__).resolve().parents[1]
VERSION='1.0.0'
RUNTIME=('ruxiai.py','commands.py','pack02.py','author.py','evidence.py','preview.html')
RUNTIME+=('mechanics.py','cues.py','table/desk.css','table/desk.js','table/card.webp','table/felt.webp','table/cast.webp')
ART_TOOLS=('art.py','image_providers.py')


def art_available():
    # The playback-only ZIP must not import providers from the host's Python path.
    return all(Path(__file__).with_name(name).is_file() for name in ART_TOOLS)


STARTER=('manifest.json','story.json','expect.json','media/clock.webp','media/compare.webp')
BUNDLE=('LICENSE','NOTICE.md','THIRD_PARTY_NOTICES.md','SECURITY.md',
        'SKILL.md','agents/openai.yaml','references/profile.md','references/production.md','references/art.md',
        'references/auto.md','references/novel.md','references/creator.md','references/cast.md','scripts/cast.py',
        'scripts/novel.py','scripts/novel_guide.py','scripts/creator.py','scripts/director.py','scripts/scanbook.py')+tuple(
    'scripts/'+f for f in RUNTIME+ART_TOOLS)+tuple('assets/quickstart/'+f for f in STARTER)


def copy_verified(src,dst,files):
    require(not dst.exists() and not dst.is_symlink(),'已存在目标，未覆盖')
    staged=[]
    for name in files:
        p=src/name
        require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(src),
                '安装文件不完整或包含链接，请重新取得完整的 Skill。缺少 '+name)
        staged.append((name,p.read_bytes()))
    dst.mkdir(parents=True,exist_ok=False)
    for name,data in staged:
        put(dst/name,data)


def skills(target,host,dry=False):
    path={'codex':'.agents','qwen':'.qwen','claude':'.claude','trae':'.trae',
          'qoder':'.qoder','codebuddy':'.codebuddy','agy':'.agents','shared':'.agents'}
    base=target.resolve()
    dst=base/path[host]/'skills'/'ruxiai'
    require(dst.resolve().is_relative_to(base) and not dst.exists() and not dst.is_symlink(),
            '目标越界或已有同名技能，没有修改')
    if not dry:copy_verified(SKILL_ROOT,dst,BUNDLE)
    return {'path':dst.relative_to(base).as_posix(),'installed':not dry,'hostTested':False,
            'version':VERSION,'files':len(BUNDLE)}


def example(dst):
    dest=dst.resolve()
    require(not dest.is_relative_to(SKILL_ROOT),'将作品建在自己的目录，勿改写技能目录')
    copy_verified(SKILL_ROOT/'assets/quickstart',dest,STARTER)
    (dest/'.ruxiai').write_text(MARK+'\n',encoding='utf8')
    (dest/'.gitignore').write_text('*\n!.gitignore\n',encoding='utf8')
    for name in ('private','build'):(dest/name).mkdir()
    (dest/'expect.json').rename(dest/'private'/'expect.json')
    return {'workspace':str(dst),'profile':MARK,'next':'检查目录后使用 preview 或 pack','network':False}


def selftest():
    import ruxiai as rx
    with tempfile.TemporaryDirectory(prefix='rx-skill-') as temp:
        target=Path(temp)/'中文 空格'
        example(target)
        package=target/'build/quickstart.ruxipack'
        digest=rx.pack(target,package)
        pair=rx.unpack(package)
        routes=rx.simulate(pair)
        require([r['players'] for r in routes]==[1,2,3] and all(r['phase']=='end' for r in routes),
                '练习本不能完整结案')
        require((Path(__file__).parent/'preview.html').is_file(),'缺少网页播放器')
        return {'version':VERSION,'ok':True,'players':[1,2,3],'routes':sum(r['routes'] for r in routes),
                'sampleDigest':digest,'network':False,'browserTested':False}
