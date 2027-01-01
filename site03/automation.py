"""Resumable, single-worker, local Studio imports. Keep source text out of status responses."""
import importlib.util
import io
import re
import secrets
import threading
import time

import author
import director
import ruxiai as rx
import scanbook as scan
from store import check,Problem


class Batches:
    def __init__(self,studio):
        self.studio=studio
        self.base=studio.folder/'.batches'
        self.lock=threading.RLock()
        self.running=None
        self.cancel=threading.Event()
        self.current={}

    def folder(self,key):
        check(type(key) is str and re.fullmatch('b[0-9a-f]{16}',key),'无效的导入编号')
        p=self.base/key
        check(p.is_dir() and not p.is_symlink() and p.resolve().parent==self.base.resolve(),'找不到这次导入',404)
        return author.project(p)

    def status(self,root):
        saved=scan.read(root/'batch.json')
        if saved['state']=='working' and self.running!=root.name:
            saved.update(state='paused',message='上次处理已中断。原件与已完成的识别结果仍在。')
        if self.running==root.name:saved.update(self.current)
        return saved

    def update(self,root,**fields):
        old=self.status(root)
        old.update(fields,updated=time.time())
        author.put(root/'batch.json',old,replace=True)
        return old

    def call(self,a,raw):
        with self.lock:
            self.base.mkdir(parents=True,exist_ok=True)
            check(not self.base.is_symlink() and self.base.resolve().parent.parent==self.studio.folder.parent.resolve(),'导入目录不安全')
            op=a['op']
            if op=='autoList':
                items=[]
                for p in self.base.iterdir():
                    if not re.fullmatch('b[0-9a-f]{16}',p.name):continue
                    try:items.append(self.status(self.folder(p.name)))
                    except (Problem,ValueError,OSError):continue
                cfg=director.config()
                return dict(batches=sorted(items,key=lambda x:-x['updated'])[:50],
                            ocr=all(importlib.util.find_spec(k) for k in ('numpy','PIL','rapidocr_onnxruntime')),
                            model={k:cfg[k] for k in ('model','host','local')} if cfg else None)
            if op=='autoNew':
                title=director.line(a.get('title',''),60)
                check(title and a.get('authorized') is True,'请确认原件使用权限及作品名')
                key='b'+secrets.token_hex(8)
                root=self.base/key
                author.init(root)
                item=dict(batch=key,title=title,state='upload',updated=time.time(),files=0,skipped=0,duplicates=0)
                author.put(root/'batch.json',item)
                return item
            root=self.folder(a.get('batch'))
            st=self.status(root)
            if op=='autoStatus':return st
            if op=='autoStop':
                check(self.running==root.name,'没有进行中的任务')
                self.cancel.set()
                return {'ok':True}
            check(self.running!=root.name,'任务运行中',409)
            if op in ('autoReview','autoPage'):
                check(st['state']=='confirm' and a.get('review') is True,'请先检查从主持手册中截取的图片',403)
                pending=scan.read(root/scan.DATA/'pending.json')
                check(st['ticket']==author.sha(rx.encode(pending)),'方案已改变，需要重新核对',409)
                if op=='autoReview':
                    return {'ticket':st['ticket'],'pages':pending['pages']}
                check(not self.running,'请稍后再打开图页',409)
                i=a.get('index')
                check(type(i) is int and 0<=i<len(pending['pages']),'没有这个图页')
                ref=pending['pages'][i]
                with self.studio.lock:
                    im,_=author.render(root,ref['doc'],ref['page'],ref['crop'],0,1900)
                b=io.BytesIO();im.save(b,format='WEBP',quality=90,method=4)
                return b.getvalue(),'image/webp'
            if op=='autoAdd':
                check(not self.running,'请等待上一批资料处理结束',409)
                check(st['state']=='upload' and raw,'请新建一批原件')
                with self.studio.lock:
                    result=scan.add(root,a['name'],raw)
                self.update(root,files=len(scan.read(root/scan.INDEX)),duplicates=st['duplicates']+int(result['duplicate']))
                return result
            if op=='autoTask':
                check(a.get('allowText') is True,'任务单含原文与答案，需确认后下载')
                return rx.read_small(root/scan.DATA/'task.json',32*1024*1024),'application/octet-stream'
            if op=='autoRun':
                check(not self.running,'请等待上一批处理结束',409)
                check(st['files']>0,'未导入可识别的文件')
                mode=a.get('mode')
                check(mode in ('local','prepare','host','model','approved'),'不支持的编排方式')
                if mode=='approved':
                    check(st['state']=='confirm' and st['ticket']==a.get('ticket') and a.get('review') is True,'需要核对本次方案',403)
                    pending=scan.read(root/scan.DATA/'pending.json')
                    check(author.sha(rx.encode(pending))==st['ticket'] and a.get('approved')==pending['pages'],'截图范围或页码有变化，请重新核对',409)
                    a={'mode':mode,'pending':pending,'ocr':st.get('ocr',False)}
                if mode=='model':
                    check(director.config() and a.get('consent') is True,'未配置模型或未允许本次发送')
                if mode=='host':check(type(a.get('plan')) is dict,'请导入助手生成的编排 JSON')
                if st['state']=='upload':
                    errors=director.sequence(a.get('skipped',[]),500)
                    for e in errors:
                        director.line(e['name'],600);director.line(e['reason'],220)
                    author.put(root/scan.DATA/'skipped.json',errors,replace=True)
                    self.update(root,skipped=len(errors))
                self.cancel.clear()
                self.current={}
                self.running=root.name
                result=self.update(root,state='working',mode=mode,message='正在清点原件',progress=0,ocr=a.get('ocr') is True)
                threading.Thread(target=self.process,args=(root,a),daemon=True).start()
                return result
            raise Problem(404,'没有这个操作')

    def process(self,root,a):
        def notify(message,progress):
            if self.cancel.is_set():raise InterruptedError()
            with self.lock:self.current=dict(message=message,progress=progress)
        try:
            state=scan.read(root/'batch.json')
            mode=state['mode']
            from studio import safe_tree
            safe_tree(root)
            author.analyze(root)
            if state['ocr']:
                all_pages=scan.scans(root)
                cached=sum(scan.ocr_file(root,d,n).is_file() for d,n in all_pages)
                def ocr(d,p,i,n):
                    notify('本机识别 · '+str(cached+i+1)+' / '+str(n)+' 页',int(60*(cached+i)/max(n,1)))
                scan.recognize(root,ocr,render_lock=self.studio.lock)
            notify('正在查找角色名、幕次和停读标记',61)
            task=director.prepare(root,state['title'])
            stats=scan.stats(task)
            with self.lock:self.update(root,stats=stats)
            if mode=='prepare':
                result=dict(state='prepared',message='任务单准备好了。下载后交给你的 AI 助手整理。',progress=100)
            else:
                if mode=='approved':
                    mode=a['pending']['mode']
                    plan=a['pending']['plan']
                elif mode=='model':
                    notify('模型正在写草稿，请勿重复提交',65)
                    plan=director.ask(task,a.get('consent'))
                    author.put(root/scan.DATA/('response-'+author.sha(rx.encode(plan))[:16]+'.json'),plan,replace=True)
                elif mode=='host':plan=a['plan']
                else:plan=task['sample']
                allowed=[]
                if a['mode']=='approved':
                    allowed=a['pending']['allowed']
                elif mode in ('host','model'):
                    pending=manual_pages(task,plan,mode)
                    if pending:
                        author.put(root/scan.DATA/'pending.json',pending,replace=True)
                        return self.finish(root,dict(state='confirm',progress=68,ticket=author.sha(rx.encode(pending)),
                                           message='有些图片取自主持资料。请逐页确认，别让玩家提前看到答案。'))
                total=sum(len(d['pages']) for d in task['documents'])
                def tick(kind,count):
                    if kind=='test':notify('正在模拟不同人数与分支',95)
                    else:notify('正在核对并提取原始图页 · '+str(count),70+min(23,int(count*23/max(total,1))))
                notify('正在检查草稿中引用的原件和页码',68)
                key='w'+secrets.token_hex(8)
                # Serialize optional PDF renderers with other local authoring operations.
                with self.studio.lock:
                    report=director.build(root,self.studio.folder/key,task,plan,mode,tick,excerpts=allowed)
                result=dict(state='done',mode=mode,message='新草稿已保存，等待作者核对。',progress=100,project=key,
                            checks=sum(r['routes'] for r in report['routes']),images=len(report['tasks']))
        except InterruptedError:
            result=dict(state='paused',message='已暂停。继续时会保留已经识别的文字。已发给模型的请求无法撤回。')
        except (rx.Invalid,Problem,ValueError) as exc:
            result=dict(state='failed',message=str(exc)[:190] if isinstance(exc,(rx.Invalid,Problem)) else '无法处理方案，请检查格式或素材。')
        except Exception:
            result=dict(state='failed',message='处理未完成，请检查资料、本机依赖或磁盘空间。不会自动重发模型请求。')
        self.finish(root,result)

    def finish(self,root,result):
        with self.lock:
            try:self.update(root,**result)
            finally:
                self.running=None
                self.current={}


def manual_pages(task,plan,mode):
    check(type(plan) is dict and plan.get('source')==task['source'],'方案和原稿不匹配')
    sources={d['id']:d for d in task['documents'] if d['kind']=='host'}
    pages=[];allowed=[]
    for stage,act in enumerate(director.sequence(plan['acts'],48),1):
        for item in director.sequence(act['papers'],80):
            doc=sources.get(item['doc'])
            if not doc:continue
            check(item['scope']=='table' and doc['ext'] in author.IMAGE|{'.pdf'},'手册中的公开图页只能取自图片或 PDF')
            crop=item.get('crop')
            nums=director.sequence(item['pages'],60)
            if crop is not None:
                check(type(crop) is list and len(crop)==4 and len(nums)==1 and
                      all(type(n) in (int,float) for n in crop) and 0<=crop[0]<crop[2]<=1 and
                      0<=crop[1]<crop[3]<=1,'请核对主持图页的截取范围')
            allowed.append(dict(doc=doc['id'],act=stage,pages=nums,crop=crop))
            for n in nums:
                check(type(n) is int and 1<=n<=len(doc['pages']) and len(pages)<60,'主持摘图超出页数或数量限制')
                pages.append(dict(doc=doc['id'],name=doc['names'][0],page=n,act=stage,crop=crop))
    return dict(plan=plan,mode=mode,pages=pages,allowed=allowed) if pages else None
