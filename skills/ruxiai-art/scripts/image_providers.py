"""Trusted, opt-in transports. These never read a source file or a story."""
import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

MAX_IMAGE = 24 * 1024 * 1024
MODES = ('auto','host','api','comfyui','manual')


class ArtError(ValueError):
    pass


def expect(ok,message):
    if not ok:
        raise ArtError(message)


def local_json(path,limit=2*1024*1024):
    p=Path(path)
    expect(p.is_file() and not p.is_symlink() and p.stat().st_size<=limit,'本地 JSON 文件不存在、为链接或过大')
    try:
        value=json.loads(p.read_text(encoding='utf-8-sig'))
        expect(type(value) is dict,'需要 JSON 对象')
        return value
    except (UnicodeError,json.JSONDecodeError,RecursionError) as exc:
        raise ArtError('本地 JSON 格式无效') from exc


def endpoint(value,local=False):
    expect(isinstance(value,str) and value and not re.search(r'[\s\\\x00-\x1f]',value),'地址格式错误')
    u=urllib.parse.urlsplit(value)
    expect(u.hostname and not u.username and not u.password and not u.query and not u.fragment,'端点不得包含登录信息、参数或片段')
    try:loop=ipaddress.ip_address(u.hostname).is_loopback
    except ValueError:loop=u.hostname=='localhost'
    expect(not local or loop,'ComfyUI 仅接受本机回环地址')
    expect(u.scheme=='https' or (loop and u.scheme=='http'),'远程接口必须使用 HTTPS')
    expect(u.port is None or u.port>0,'端口无效')
    return value.rstrip('/')


def settings(path,root):
    defaults={'mode':'auto','max_images':30,'concurrency':1,'timeout':120,'api':{},'comfyui':{}}
    if not path:return defaults
    path=path.expanduser().resolve()
    expect(not path.is_relative_to(root),'提供方配置应放在创作目录外，不能由剧本指定')
    config=local_json(path)
    expect(not (config.keys()-defaults.keys()),'配置含未知字段。授权信息应保存在环境变量中')
    config={**defaults,**config}
    expect(config['mode'] in MODES,'生图模式无效')
    for k,lo,hi in [('max_images',1,100),('concurrency',1,4),('timeout',3,900)]:
        expect(type(config[k]) is int and lo<=config[k]<=hi,'参数无效 '+k)
    for k,allowed in [('api',{'base_url','model','key_env','response_format'}),('comfyui',{'endpoint','workflow','output_node'})]:
        c=config[k]
        expect(type(c) is dict and not c.keys()-allowed,'配置字段不符合要求 '+k)
        if not c:continue
        if k=='api':
            c['base_url']=endpoint(c.get('base_url'))
            expect(isinstance(c.get('model'),str) and c['model'].strip(),'请配置实际模型名称')
            expect(isinstance(c.get('key_env'),str) and re.fullmatch('[A-Z][A-Z0-9_]{1,99}',c['key_env']),'只接受环境变量名')
            expect(c.get('response_format') in (None,'b64_json'),'只支持 b64_json 图片响应')
        else:
            c['endpoint']=endpoint(c.get('endpoint','http://127.0.0.1:8188'),True)
            expect(type(c.get('workflow')) is str and c['workflow'],'请指定自有 ComfyUI API 工作流')
            wf=(path.parent/c['workflow']).resolve()
            expect(not wf.is_relative_to(root),'工作流必须放在作品目录外')
            c['workflow']=str(wf)
    return config


def choose(args,cfg):
    # A host exposes tools to the assistant, not to an ordinary Python child process.
    selected=args.mode or cfg['mode']
    if selected=='auto':
        if args.host_available or os.environ.get('RUXIAI_IMAGE_HOST')=='1':return 'host'
        if args.allow_paid and cfg['api']:return 'api'
        if args.allow_local and cfg['comfyui']:return 'comfyui'
        return 'manual'
    if selected=='api':
        expect(args.allow_paid and cfg['api'],'需要用户同意本次费用，并传入 --config 和 --allow-paid')
    if selected=='comfyui':
        expect(args.allow_local and cfg['comfyui'],'使用本地工作流需要 --config 和 --allow-local')
    return selected


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,*args,**kwargs):
        fp.close()
        raise ArtError('已拒绝转发至其他地址')


def request(url,payload=None,*,secret=None,timeout=30,binary=False):
    headers={'Accept':'image/*' if binary else 'application/json'}
    body=None
    if payload is not None:
        headers['Content-Type']='application/json'
        body=json.dumps(payload,ensure_ascii=False).encode('utf8')
    if secret:headers['Authorization']='Bearer '+secret
    limit=MAX_IMAGE if binary else 34*1024*1024
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    try:
        with opener.open(urllib.request.Request(url,body,headers),timeout=timeout) as reply:
            data=reply.read(limit+1)
            expect(len(data)<=limit,'图片响应过大')
            if binary:return data
            result=json.loads(data)
            expect(type(result) is dict,'接口未返回 JSON 对象')
            return result
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ArtError('图片接口返回 HTTP '+str(exc.code)+'，请检查配置或额度') from None
    except (OSError,UnicodeError,json.JSONDecodeError,RecursionError,ValueError) as exc:
        if isinstance(exc,ArtError):raise
        raise ArtError('图片连接或返回值异常，检查提供方后再决定是否重试') from None


def api(cfg,job):
    c=cfg['api']
    key=os.environ.get(c['key_env'],'').strip()
    expect(key and not re.search(r'[\s\x00-\x1f]',key),'API 密钥环境变量未设置或格式不正确')
    url=c['base_url']+'/images/generations'
    body={'model':c['model'],'prompt':job['prompt'],'n':1,'size':job['size']}
    if c.get('response_format'):body['response_format']=c['response_format']
    result=request(url,body,secret=key,timeout=cfg['timeout'])
    try:
        s=result['data'][0]['b64_json']
        expect(type(s) is str,'图片响应不正确')
        data=base64.b64decode(s,validate=True)
        expect(0<len(data)<=MAX_IMAGE,'图片为空或超过上限')
        return data
    except (KeyError,IndexError,TypeError,ValueError):
        raise ArtError('需要 data[0].b64_json。不会自动跟随返回的外部图片链接') from None


def workflow(c,job):
    data=local_json(c['workflow'])
    expect(data and all(isinstance(n,dict) and isinstance(n.get('inputs'),dict) and isinstance(n.get('class_type'),str) for n in data.values()),'需要从可信本地 ComfyUI 导出的 API 格式工作流')
    width,height=map(int,job['size'].split('x'))
    tokens={'{{prompt}}':job['prompt'],'{{width}}':width,'{{height}}':height,'{{seed}}':int(job['fingerprint'][:12],16)}
    found=set()
    def bind(v):
        if type(v) is dict:return {k:bind(x) for k,x in v.items()}
        if type(v) is list:return [bind(x) for x in v]
        if isinstance(v,str) and v in tokens:
            found.add(v)
            return tokens[v]
        return v
    graph=bind(data)
    expect('{{prompt}}' in found,'工作流缺少独立的 {{prompt}} 输入值')
    return graph


def comfyui(cfg,job):
    c=cfg['comfyui']
    base=c['endpoint']
    limit=cfg['timeout']
    deadline=time.monotonic()+limit
    graph=workflow(c,job)
    receipt=request(base+'/prompt',{'prompt':graph,'client_id':str(uuid.uuid4())},timeout=limit)
    pid=receipt.get('prompt_id')
    expect(isinstance(pid,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',pid),'工作流未返回有效任务编号')
    while time.monotonic()<deadline:
        data=request(base+'/history/'+pid,timeout=max(1,deadline-time.monotonic())).get(pid)
        if data:
            expect(data.get('status',{}).get('status_str')!='error','ComfyUI 报告生成失败')
            outputs=data.get('outputs',{})
            if c.get('output_node') is not None:
                outputs={k:v for k,v in outputs.items() if k==str(c['output_node'])}
            images=[im for n in outputs.values() for im in n.get('images',[]) if im.get('type')=='output']
            if images:
                expect(len(images)==1,'请指定只产生一张图的 output_node')
                im=images[0];name=im['filename'];folder=im.get('subfolder','')
                expect(isinstance(name,str) and isinstance(folder,str) and '/' not in name and name not in ('','.','..')
                       and not folder.startswith('/') and '..' not in folder.split('/')
                       and not re.search(r'[\\:\x00-\x1f]',name+folder),'ComfyUI 输出路径不符合要求')
                query=urllib.parse.urlencode({'filename':name,'subfolder':folder,'type':'output'})
                return request(base+'/view?'+query,timeout=max(1,deadline-time.monotonic()),binary=True)
            if data.get('status',{}).get('completed'):raise ArtError('指定节点没有产生 output 图片')
        time.sleep(.5)
    raise ArtError('本地队列超时，请先核对任务，避免重复生成')
