"""Read a private manuscript. Nothing in the source directory is executable configuration."""
from pathlib import Path,PurePosixPath
import re
import unicodedata
from contextlib import nullcontext
import author
import ruxiai as rx

MAX_FILES=500
MAX_TOTAL=1024**3
MAX_PAGES=3000
INDEX='private/inventory.json'
DATA='private/auto'
KINDS=('host','role','clues','art','other')


def read(p,default=None):
    if default is not None and not p.exists():return default
    return rx.decode(rx.read_small(p,32*1024*1024))


def safe_name(name):
    rx.require(type(name) is str and 0<len(name)<=600,'原件路径过长')
    path=unicodedata.normalize('NFC',name)
    parts=path.split('/')
    rx.require(len(parts)<=20 and all(p and len(p)<=180 and not p.startswith(('.','~$'))
               and not p.endswith((' ','.')) and not re.search(r'[\x00-\x1f\\:*?"<>|\u202a-\u202e\u2066-\u2069]',p)
               and not re.match(r'(?i)^(con|nul|prn|aux|com\d|lpt\d)(?:\.|$)',p) for p in parts),
               '文件名含不可用字符或隐藏目录')
    return path


def add(root,name,raw):
    name=safe_name(name)
    suffix=PurePosixPath(name).suffix.lower()
    rx.require(suffix in author.EXT,'不支持该格式')
    rx.require(0<len(raw)<=160*1024*1024,'文件为空或超过 160 MiB')
    index=read(root/INDEX,[])
    digest=author.sha(raw)
    for row in index:
        if name in row['sources']:rx.require(row['sha256']==digest,'原路径已有不同版本，请新建导入')
        if row['sha256']==digest:
            if name not in row['sources']:
                row['sources'].append(name)
                author.put(root/INDEX,index,replace=True)
            return {'id':row['id'],'duplicate':True}
    rx.require(len(index)<MAX_FILES and sum(x['bytes'] for x in index)+len(raw)<=MAX_TOTAL,'超过 500 份原件或 1 GiB')
    if suffix=='.pdf':author.need_pdf()
    if suffix in author.IMAGE:author.pil()
    try:content=author.scan(raw,suffix)
    except Exception as exc:raise rx.Invalid('无法解析，请检查内容、格式和依赖') from exc
    rx.require(len(rx.encode(content))<24*1024*1024,'文字内容过大，请分卷')
    rx.require(sum(x.get('pages',1) for x in index)+content.get('pages',1)<=MAX_PAGES,'原件总页数超过 3000')
    key='d'+digest[:16]
    row={'id':key,'ext':suffix,'bytes':len(raw),'sha256':digest,'sources':[name]}
    row.update({k:content[k] for k in ('pages','size','scanPages','embedded') if k in content})
    if 'paragraphs' in content:row['paragraphCount']=len(content['paragraphs'])
    f=root/'private/source'/(key+suffix)
    if f.exists():rx.require(author.sha(rx.read_small(f,160*1024*1024))==digest,'原件快照有冲突')
    else:author.put(f,raw)
    author.put(root/'private/text'/(key+'.json'),content,replace=True)
    author.put(root/INDEX,index+[row],replace=True)
    return {'id':key,'duplicate':False}


def ingest(folder,root,progress=None):
    rx.require(folder.is_dir() and not folder.is_symlink(),'请选择原始资料目录')
    src=folder.resolve()
    rx.require(not root.resolve().is_relative_to(src) and not src.is_relative_to(root.resolve()),'工程须与原件目录分开')
    errors=[]
    for p in sorted(src.rglob('*')):
        name=p.relative_to(src).as_posix()
        if p.is_dir() and not p.is_symlink():continue
        if progress:progress(name)
        try:
            safe_name(name)
            rx.require(not p.is_symlink() and p.resolve().is_relative_to(src),'跳过链接')
            rx.require(p.suffix.lower() in author.EXT,'不支持该格式')
            add(root,name,rx.read_small(p,160*1024*1024))
        except (ValueError,OSError) as e:errors.append({'name':name,'reason':str(e) if isinstance(e,rx.Invalid) else '读取失败'})
    author.put(root/DATA/'skipped.json',errors,replace=True)
    rx.require(read(root/INDEX,[]),'未读取到支持的原件，请检查目录、文件格式和本机依赖')
    return errors


def ocr_file(root,row,page):
    return root/DATA/'ocr'/f"{row['id']}-{page}.json"


def scans(root):
    return [(r,p) for r in read(root/INDEX) for p in r.get('scanPages',[])]


def recognize(root,progress=None,limit=0,render_lock=None):
    try:
        from rapidocr_onnxruntime import RapidOCR
        import numpy as np
    except ImportError as e:raise rx.Invalid('本机 OCR 需要 rapidocr-onnxruntime、NumPy 和 Pillow') from e
    engine=None
    todo=scans(root)
    count=0
    for row,p in todo:
        out=ocr_file(root,row,p)
        if out.exists():continue
        if limit and count>=limit:break
        if progress:progress(row['id'],p,count,len(todo))
        if engine is None:engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
        with render_lock or nullcontext():
            im,_=author.render(root,row['id'],p,None,0,1440)
        lines,_=engine(np.asarray(im)[:,:,::-1].copy())
        rows=[{'text':t,'score':round(float(c),3)} for _,t,c in lines or []]
        author.put(out,{'source':row['sha256'],'page':p,'lines':rows})
        count+=1
    return count


def pages(root,row):
    data=read(root/'private/text'/(row['id']+'.json'))
    if 'pageText' in data:texts=data['pageText']
    elif 'paragraphs' in data:
        text='\n'.join(data['paragraphs'])
        for table in data.get('tables',[]):text+='\n'+'\n'.join('　'.join(r) for r in table)
        texts=[text]
    else:texts=['']
    for p,t in enumerate(texts,1):
        ocr=ocr_file(root,row,p)
        if ocr.exists():
            rec=read(ocr)
            rx.require(rec['source']==row['sha256'] and rec['page']==p,'OCR 来源不匹配')
            yield p,'\n'.join(x['text'] for x in rec['lines']),'ocr'
        elif p in row.get('scanPages',[]):yield p,t,'scan'
        else:yield p,t,'text'


STOP=re.compile(r'(?:未经|没有|未得).{0,12}(?:允许|同意)|(?:请勿|不得|不要|禁止|切勿).{0,10}(?:下[一页]|翻页|翻开|继续阅读)|(?:阅读|请读)至此|暂停阅读|停止阅读')
ROUND=re.compile(r'第([一二三四五六七八九十\d]{1,2})[轮幕章节]')
CHARS='零一二三四五六七八九十'


def number(s):
    if not s:return None
    if s.isdigit():return int(s)
    return CHARS.index(s) if s in CHARS and len(s)==1 else None


def classify(name,first=''):
    stem=PurePosixPath(name).stem
    if re.search('手册|复盘|真相|主持|答案|结局|剧透|解析|攻略|解答|^dm',stem,re.I):return 'host'
    if re.search('线索|卡片|证物|报告|附录|地图|调查记录|道具',stem):return 'clues'
    if re.search('封面|插画|立绘|宣传|海报',stem):return 'art'
    if re.search('主持|复盘|真相|答案|结局|组织者',name):return 'host'
    if re.search('线索|证物|卡片|道具',name):return 'clues'
    if re.search('人物剧本|角色|人物本|玩家剧本|剧本/|角色本|人物/',name) or re.search('角色剧本|人物剧本',first):return 'role'
    return 'other'


def digest(index):
    return author.sha(rx.encode(sorted((x['id'],x['sha256'],sorted(x['sources'])) for x in index)))


def section_starts(text):
    """One-based, non-empty lines. Flag boundaries, never infer public release from a heading."""
    items=[t.strip() for t in text.splitlines() if t.strip()]
    marker=r'^(?:第[一二三四五六七八九十0-9]+(?:回合|轮|幕)(?:对话|对白|质询|质疑|调查|陈述|阅读)?|.{0,18}的最后陈述|最后陈述|认罪声明|结局揭晓|真相复盘|指认环节)[：:。.\s]*$'
    return [i for i,t in enumerate(items,1) if re.fullmatch(marker,t)]


def inspect(root):
    index=read(root/INDEX)
    rx.require(index,'没有可用原件')
    docs=[]
    for item in index:
        lines=[]
        for n,txt,source in pages(root,item):
            compact=re.sub(r'\s+','',txt)
            head=compact[:50]
            match=ROUND.search(head[:30])
            flags=[]
            if STOP.search(compact[-240:]):flags.append('stop')
            if re.search('真相|复盘|谜底|答案|结局|主持人专用',head):flags.append('sensitive')
            if re.search('封面|角色剧本|人物剧本',head) and n==1:flags.append('cover')
            if source=='scan' or not compact:flags.append('check')
            if item['ext'] in ('.docx','.txt','.md') and any(i>1 for i in section_starts(txt)):flags.append('sections')
            lines.append(dict(page=n,method=source,round=number(match[1]) if match else None,
                              flags=flags,text=txt))
        names=item['sources']
        types=[classify(name,lines[0]['text'][:80]) for name in names]
        kind='host' if 'host' in types else types[0] if len(set(types))==1 else 'other'
        docs.append(dict(id=item['id'],names=names,kind=kind,pages=lines,ext=item['ext'],
                         sections=section_starts(lines[0]['text']) if item['ext'] in ('.docx','.txt','.md') else [],
                         embedded=len(item.get('embedded',[]))))
    return dict(source=digest(index),documents=docs,skipped=read(root/DATA/'skipped.json',[]))


def role_name(doc):
    name=PurePosixPath(doc['names'][0]).stem
    title=re.sub(r'^[\s\d.、_-]+|(?:人物|角色)?剧本|角色卡?|[（(]副本[）)]|副本|[ _-]+$','',name).strip(' _-')
    return title[:36] or name[:36]


def find_roles(insight):
    roles=[]
    for doc in insight['documents']:
        if doc['kind']!='role' or len(roles)>=10:continue
        name=role_name(doc)
        roles.append(dict(id='r'+str(len(roles)+1),name=name,doc=doc['id'],brief='阅读自己的角色材料，按本幕引导与同伴交流。'))
    return roles


def links(insight,roles):
    out=[]
    for i,a in enumerate(roles):
        for b in roles[i+1:]:
            refs=[]
            for doc in insight['documents']:
                if doc['id'] not in (a['doc'],b['doc']):continue
                target=b['name'] if doc['id']==a['doc'] else a['name']
                matches=[x['page'] for x in doc['pages'] if target in re.sub(r'\s+','',x['text'])]
                if matches:refs.append({'doc':doc['id'],'page':matches[0]})
            if refs:out.append(dict(left=a['id'],right=b['id'],note='角色材料中出现对方姓名，具体关系待核对。',refs=refs))
    return out


def proposal(info,title):
    """Conservative first pass. Never copy a manual into the player view."""
    roles=find_roles(info)
    if not roles:roles=[dict(id='r1',name='待确认角色',doc='',brief='')]
    acts=[]
    def ensure(n):
        while len(acts)<n:
            acts.append(dict(title='第 '+str(len(acts)+1)+' 幕',text='先阅读本幕分配的资料，讨论完毕后由全桌确认继续。',
                             questions=[],hints=[],minutes=0,papers=[]))
        return acts[n-1]
    ensure(1)
    for doc in info['documents']:
        assigned=next((r for r in roles if r['doc']==doc['id']),None)
        if doc['embedded'] or any(i>1 for i in doc.get('sections',[])):continue
        if not assigned and re.search('秘密|私有|绝密|个人|答案|结局',doc['names'][0]):continue
        if not assigned and doc['kind']!='clues':continue
        if not assigned:
            candidates=[r for r in roles if r['name'] in doc['names'][0]]
            scope=candidates[0]['id'] if len(candidates)==1 else 'table'
        else:scope=assigned['id']
        label=assigned['name']+' · 角色材料' if assigned else PurePosixPath(doc['names'][0]).stem[:65]
        groups={}
        matched=ROUND.search(doc['names'][0])
        act=(number(matched[1]) if matched else 1) or 1
        for p in doc['pages']:
            if 'sensitive' in p['flags'] or 'cover' in p['flags'] or p['method']=='scan':continue
            if p['round'] and p['round']<=48 and (p['round']>=act or not assigned):act=p['round']
            if act and 1<=act<=48:groups.setdefault(act,[]).append(p['page'])
            if assigned and 'stop' in p['flags']:act+=1
        for n,nums in groups.items():
            if len(nums)<=60:
                ensure(n)['papers'].append(dict(doc=doc['id'],scope=scope,title=label,pages=nums))
    return dict(format='ruxi.direct/1',source=info['source'],title=title[:60] or '未命名剧本',credit='',
                summary='',players=[len(roles)],roles=roles,acts=acts,
                finale=dict(title='真相与复盘',text='',papers=[]),
                relations=links(info,roles),art=[],warnings=['按文件名与页内标记初排。请核对停读、公开时机、角色和原作规则。'])


def stats(info):
    docs=info['documents']
    return {'documents':len(docs),'duplicates':sum(len(d['names'])-1 for d in docs),
            'pages':sum(len(d['pages']) for d in docs),'skipped':len(info['skipped']),
            'scans':sum(p['method']=='scan' for d in docs for p in d['pages']),
            'recognized':sum(p['method']=='ocr' for d in docs for p in d['pages']),
            'stops':sum('stop' in p['flags'] for d in docs for p in d['pages']),
            'roles':len(find_roles(info))}
