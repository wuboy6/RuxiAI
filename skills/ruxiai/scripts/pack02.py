"""0.2 data-only scenario profile. Static content, server-side view/asset projection."""
import hashlib
import io
import re
import stat
import zipfile
from pathlib import Path

from ruxiai import decode, encode, read_small, keys, identifier, require, string, Invalid, validate
from author import CAPS, sha

FMT='ruxi.pack/0.2'
MAX=160*1024*1024
META='manifest.json'
STORY='host/story.json'


def text(v,context,limit=30000):
    string(v,context,limit)
    require('[待填]' not in v,context+' 仍有占位符')


def picture(data):
    require(20<len(data)<=8*1024*1024 and data[:4]==b'RIFF' and data[8:12]==b'WEBP'
            and int.from_bytes(data[4:8],'little')+8==len(data), '只支持完整的静态 WebP')
    size=int.from_bytes(data[16:20],'little')
    require(20+size+size%2==len(data),'图片含额外数据，请重新导出')
    if data[12:16]==b'VP8 ' and len(data)>=30 and data[23:26]==b'\x9d\x01\x2a':
        w,h=(int.from_bytes(data[k:k+2],'little')&16383 for k in (26,28))
    elif data[12:16]==b'VP8L' and len(data)>=25 and data[20]==47:
        n=int.from_bytes(data[21:25],'little')
        w,h=(n&16383)+1,((n>>14)&16383)+1
    else:raise Invalid('请用 asset 生成无附加信息的 WebP')
    require(1<w<=3000 and 1<h<=3000,'图片尺寸超限')


def validate_decision(d, act, total):
    keys(d,['question','options','split'],'幕内选择')
    require(1<=act<total,'幕内选择须有后续幕。最后一幕请用结局表决')
    text(d['question'],'选择问题',360)
    text(d['split'],'平票后果',4000)
    require(type(d['options']) is list and 2<=len(d['options'])<=6,'每处选择须有 2 至 6 项')
    ids={'split'};labels=set();outcomes=set()
    for opt in d['options']:
        require(type(opt) is dict,'无效选择项')
        keys(opt,['id','label','text']+(['echo'] if 'echo' in opt else []),'选择项')
        identifier(opt['id'],'选择项')
        text(opt['label'],'选择项名称',90)
        text(opt['text'],'选择后果',4000)
        label=opt['label'].strip().casefold()
        require(opt['id'] not in ids and label not in labels,'选择 ID 或文字重复，或 ID 使用了 split')
        if 'echo' in opt:
            echo=opt['echo']
            keys(echo,['act','text'],'后续线索')
            require(type(echo['act']) is int and act+2<=echo['act']<=total,'后续线索至少隔一幕，且须在本卷内出现')
            text(echo['text'],'后续线索',4000)
        effect=(opt['text'].strip(),encode(opt.get('echo')))
        require(effect not in outcomes,'不同选择需要不同的后果或后续线索')
        ids.add(opt['id']);labels.add(label);outcomes.add(effect)


def validate02(m,s):
    require(type(m) is dict and m.get('format')==FMT, '只支持 0.1/0.2 主持包')
    # Reuse the legacy metadata constraints, not its story model.
    from ruxiai import metadata
    require(isinstance(m.get('players'),list) and m['players'],'缺少有效人数')
    flags=CAPS+(['multi-role/1'] if len(m['players'])>1 else [])+(['vote-unanimous/1'] if 'choices' in s else [])
    if isinstance(s.get('acts'),list) and any(isinstance(a,dict) and 'search' in a for a in s['acts']):
        flags+=['search/1']
    if isinstance(s.get('acts'),list) and any(isinstance(a,dict) and 'table' in a for a in s['acts']):
        flags+=['tabletop/1']
    if isinstance(s.get('acts'),list) and any(isinstance(a,dict) and 'cue' in a for a in s['acts']):
        flags+=['stage-cues/1']
    if isinstance(s.get('acts'),list) and any(isinstance(a,dict) and 'decision' in a for a in s['acts']):
        flags+=['scene-decision/1']
    if isinstance(s.get('art'),list) and any(type(x) is dict and 'subject' in x for x in s['art']):
        flags+=['role-portraits/1']
    if 'ballot' in s:
        require('choices' in s and s['ballot']=='plurality','未知表决规则')
        flags.remove('vote-unanimous/1');flags.append('vote-plurality/1')
    metadata(m,FMT,flags)
    text(m['title'],'标题');text(m['summary'],'简介');text(m['rights']['credit'],'署名')
    voting='choices' in s
    keys(s, ['roles','acts']+(['choices','endings'] if voting else ['finale'])+[k for k in ('art','ballot') if k in s], '剧情')
    require(type(s['roles']) is list and len(s['roles'])==max(m['players']), '角色数应等于最大人数')
    ids=set();names=set();docs=set();media=set()
    for i,role in enumerate(s['roles'],1):
        keys(role,('id','name','brief'),f'角色 {i}')
        identifier(role['id'],'角色')
        text(role['name'],'角色名',48);text(role['brief'],'角色简介',3100)
        require(role['id']!='table' and role['id'] not in ids and role['name'] not in names,'角色 ID 或名称重复、使用保留名')
        ids.add(role['id']); names.add(role['name'])
    def papers(rows,context,discovery=False):
        require(type(rows) is list and len(rows)<=80,context+' 的材料列表无效')
        for d in rows:
            keys(d,('id','scope','title','text','pages'),context+' 材料')
            identifier(d['id'],'材料')
            require(d['id'] not in docs,context+' 材料 ID 重复')
            docs.add(d['id'])
            scopes={'finder','table'} if discovery else ids|{'table'}
            require(type(d['scope']) is str and d['scope'] in scopes,context+' 材料可见范围不存在')
            text(d['title'],context+' 材料名',80)
            require(type(d['pages']) is list and len(d['pages'])<=60,'每项最多 60 页')
            require(type(d['text']) is str and (d['text'].strip() or d['pages']),context+' 材料为空')
            if d['text']:text(d['text'],context+' 材料正文')
            for k in d['pages']:
                identifier(k,'图片')
                media.add(k)
    require(type(s['acts']) is list and 1<=len(s['acts'])<=48,'幕数须为 1 至 48')
    for i,a in enumerate(s['acts'],1):
        name=f'第 {i} 幕'
        require(type(a) is dict,name+' 格式无效')
        keys(a,['title','text','minutes','questions','hints','handouts']+[k for k in ('search','table','cue','decision') if k in a],name)
        if 'table' in a:
            from mechanics import validate as validate_table
            validate_table(a['table'],ids,m['players'],name)
        if 'search' in a:
            spots=a['search']
            require(type(spots) is list and 1<=len(spots)<=40,name+' 搜证点须为 1 至 40 个')
            for spot in spots:
                keys(spot,['label','paper'],name+' 搜证点')
                text(spot['label'],name+' 地点',40)
                papers([spot['paper']],name,True)
            require(len({x['label'] for x in spots})==len(spots),name+' 搜证地点重名')
        text(a['title'],name+'标题',100);text(a['text'],name+'引导')
        require(type(a['minutes']) is int and 0<=a['minutes']<=480,name+'建议时长无效')
        for field in ['questions','hints']:
            require(type(a[field]) is list and len(a[field])<=50,name+'问题或提示过多')
            for t in a[field]:text(t,name+'问题或提示',4000)
        papers(a['handouts'],name)
        if 'cue' in a:
            from cues import validate as check_cues
            check_cues(a,ids,m['players'],name)
        if 'decision' in a:
            require(not a.get('cue',{}).get('accuse'),'同一幕不能同时指认和作出选择')
            validate_decision(a['decision'],i,len(s['acts']))
    if voting:
        options=s['choices']
        require(type(options) is list and 2<=len(options)<=6,'选项数量无效')
        endings={'split'}
        for c in options:
            keys(c,['id','label'],'选项');identifier(c['id'],'选项')
            require(c['id'] not in endings,'保留或重复的选项')
            text(c['label'],'选项',90);endings.add(c['id'])
        keys(s['endings'],endings,'结局')
        final=s['endings'].values()
    else:final=[s['finale']]
    for a in final:
        keys(a,('title','text','handouts'),'复盘')
        text(a['title'],'复盘标题',100);text(a['text'],'复盘',64000)
        papers(a['handouts'],'终局')
    art=s.get('art',[])
    require(type(art) is list and len(art)<=100,'美术清单无效')
    slots=set()
    subjects=set()
    for row in art:
        require(type(row) is dict,'美术引用格式无效')
        keys(row,['id','label','act','scope','use']+(['subject'] if 'subject' in row else []),'美术引用')
        identifier(row['id'],'美术');text(row['label'],'图片名称',70)
        require(type(row['scope']) is str and row['scope'] in ids|{'table'},'美术范围无效')
        require(row['id'] not in media,'不能重复绑定美术或复用证物图片 ID')
        use=row['use'];act=row['act']
        require(use in ('cover','scene','portrait','back','illustration') and type(act) is int,'美术类型无效')
        if 'subject' in row:
            who=row['subject']
            require(use=='portrait' and act==0 and row['scope']=='table','定妆仅可绑定开局公开的角色立绘')
            require(type(who) is str and who in ids and who not in subjects,'定妆人物不存在或已绑定其他立绘')
            subjects.add(who)
        else:
            require(act==0 if use=='cover' else 1<=act<=len(s['acts']),'美术解锁阶段无效')
        if use in ('cover','scene'):
            require(row['scope']=='table' and act not in slots,'重复或私密横幅')
            slots.add(act)
        media.add(row['id'])
    require(len(media)<=600 and len(encode(s))<=2*1024*1024,'作品超出素材或正文限制')
    return media


def check_portraits(story,assets):
    faces=[sha(assets[a['id']]) for a in story.get('art',[]) if 'subject' in a]
    require(len(faces)==len(set(faces)), '不同玩家角色不得共用同一张定妆图')


def source02(folder,m):
    s=decode(read_small(folder/'story.json',2*1024*1024))
    require(type(s) is dict,'需要剧情对象')
    wanted=validate02(m,s)
    if (folder/'private/cast/album.json').exists():
        require(Path(__file__).with_name('cast.py').is_file(),'请用完整创作工具校验已锁定角色')
        import cast
        cast.verify_bound(folder,s)
    assets={};total=0
    for k in sorted(wanted):
        f=folder/'media'/(k+'.webp')
        require(f.resolve().is_relative_to(folder.resolve()) and f.is_file() and not f.is_symlink(),'缺少或不安全的图片 '+k)
        b=read_small(f,8*1024*1024)
        picture(b)
        if any(item['id']==k for item in s.get('art',[])):
            prov=folder/'private'/'provenance'/(k+'.json')
            if prov.exists():
                require(prov.resolve().is_relative_to(folder.resolve()),'来源记录路径无效')
                record=decode(read_small(prov,128*1024))
                require(type(record) is dict and record.get('reviewed') is True and record.get('sha256')==sha(b),'已审美术图改变，请重新审核')
        total+=len(b)
        require(total<MAX-4*1024*1024,'副本素材超过限制')
        assets[k]=b
    check_portraits(s,assets)
    return m,s,assets


def encode02(pair, *, create_system=0):
    m,s,assets=pair
    payload={STORY:encode(s),**{'media/'+k+'.webp':b for k,b in sorted(assets.items())}}
    head=encode(dict(m,files={k:sha(v) for k,v in payload.items()}))
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_STORED) as z:
        for name,data in [(META,head),*payload.items()]:
            item=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            # Keep the canonical archive identical on Windows, Linux and macOS.
            item.create_system=create_system
            item.external_attr=(stat.S_IFREG|0o600)<<16
            z.writestr(item,data)
    out=buf.getvalue()
    require(len(out)<=MAX,'主持包超过 160 MiB')
    return out


def decode02(z,info,head):
    require(len(info)<=602 and not z.comment and len({f.orig_filename for f in info})==len(info),'容器有重复名称或超限')
    require(sum(f.file_size for f in info)<=MAX,'容器超限')
    for f in info:
        require(f.orig_filename==f.filename and (f.filename in (META,STORY) or re.fullmatch(r'media/[a-z][a-z0-9_-]{0,31}\.webp',f.filename)),
                '容器出现额外文件或非法路径')
        require(f.compress_type==zipfile.ZIP_STORED and f.file_size==f.compress_size<=8*1024*1024
                and not f.flag_bits & 1 and not f.extra and not f.comment
                and stat.S_IFMT(f.external_attr>>16) in (0,stat.S_IFREG),'容器条目不符合规范')
    require(STORY in z.namelist() and z.getinfo(STORY).file_size<=2*1024*1024,'缺少剧情或剧情超限')
    files=head.pop('files',None)
    require(type(files) is dict and set(files)==set(z.namelist())-{META},'文件清单缺失或不匹配')
    data=z.read(STORY)
    require(sha(data)==files[STORY],'剧情摘要不匹配')
    s=decode(data)
    require(type(s) is dict,'剧情格式无效')
    expected=validate02(head,s)
    require(set(files)=={STORY}|{'media/'+k+'.webp' for k in expected},'图片引用与清单不符')
    assets={}
    for k in expected:
        name='media/'+k+'.webp'
        data=z.read(name)
        require(sha(data)==files[name],'图片摘要不匹配')
        picture(data);assets[k]=data
    check_portraits(s,assets)
    return head,s,assets


class Table:
    def __init__(self,pair,n):
        self.meta,self.story,self.assets=pair
        require(n in self.meta['players'],'该作品不支持此人数')
        self.n=n
        self.seats=[[] for _ in range(n)]
        self.roles=self.story['roles']
        self.faces={a['subject']:a['id'] for a in self.story.get('art',[]) if 'subject' in a}
        self.index,self.version,self.hints,self.ballot=0,1,0,0
        self.phase='assign'
        self.answers={}
        self.resolved={}
        self.result=None
        self.seen_hints=[]
        self.found={}
        self.shared=set()
        self.boards={}
        self.last_random=None
        self.cues=None
        if 'stage-cues/1' in self.meta['requires']:
            from cues import Sequence
            self.cues=Sequence(self)
        if n==1:
            self.seats[0]=[x['id'] for x in self.roles]
            self.phase='read'

    @property
    def active(self):
        rule=self.story['acts'][self.index].get('table')
        if not rule or self.phase!='read':return None
        if self.index not in self.boards:
            from mechanics import Board
            self.boards[self.index]=Board(self,rule)
        return self.boards[self.index]

    def available(self,i):
        if self.phase!='assign' or len(self.seats[i])>min(map(len,self.seats)):return []
        used=set(k for seat in self.seats for k in seat)
        return [{'id':r['id'],'name':r['name']} for r in self.roles if r['id'] not in used]

    def search_state(self,i):
        spots=self.story['acts'][self.index].get('search',[])
        if not spots or self.phase!='read':return None
        quota=(len(spots)+self.n-1)//self.n
        locations=[]
        for j,spot in enumerate(spots):
            owner=self.found.get(spot['paper']['id'])
            locations.append({'choice':str(j),'label':spot['label'],'seat':None if owner is None else owner+1})
        return {'spots':locations,'left':quota-sum(x['seat']==i+1 for x in locations),
                'remaining':sum(x['seat'] is None for x in locations)}

    def discoveries(self,i):
        for row in self.story['acts'][:self.index+1]:
            for spot in row.get('search',[]):
                d=spot['paper']
                owner=self.found.get(d['id'])
                if owner is None:continue
                public=d['scope']=='table' or d['id'] in self.shared
                if public or owner==i:
                    yield dict(d,scope='table' if public else 'finder')

    def view(self,i):
        require(type(i) is int and 0<=i<self.n,'未知席位')
        s=self.story
        a=s['acts'][self.index]
        owns=self.seats[i]
        roles=[r for r in self.roles if r['id'] in owns]
        read=self.phase!='assign'
        def hand(row):
            return [dict(d,scope='table') if self.cues and d['id'] in self.cues.opened else d
                    for d in row['handouts'] if d['scope']=='table' or d['scope'] in owns or
                    (self.cues and d['id'] in self.cues.opened)]
        def summary(row):
            return {k:row[k] for k in ('title','text')}
        earlier=[]
        if read:
            for idx,row in enumerate(s['acts'][:self.index]):
                earlier.append({**summary(row),'questions':row['questions'],'hints':self.seen_hints[idx]})
        fin=self.result
        if fin is not None:
            earlier.append({**summary(a),'questions':a['questions'],'hints':a['hints'][:self.hints]})
        v={'title':self.meta['title'],'summary':self.meta['summary'],'version':self.version,
           'round':self.index+1,'total':len(s['acts']),'phase':self.phase,'players':self.n,
           'role':{'name':'、'.join(r['name'] for r in roles) or '选择角色',
                   'brief':'\n'.join(r['brief'] for r in roles) if read else (
                       '本局每人只领一个角色。选好后请等待其他玩家。' if self.n==len(self.roles)
                       else '本局需要兼角。每人先领一个角色，之后再分配剩余角色。')},
           'scene':{**(summary(a) if read else {'title':'领取角色','text':'所有角色分配完毕后，桌面会自动打开第一幕。'}),'private':''},
           'count':len(self.answers),'committed':i in self.answers,'ballot':self.ballot,
           'options':s.get('choices',[]) if self.phase=='vote' else [],'ending':summary(fin) if fin else None,
           'available':self.available(i),'assigned':sum(map(len,self.seats)),'roleCount':len(self.roles),
           'handouts':([d for r in s['acts'][:self.index+1] for d in hand(r)]+(hand(fin) if fin else [])) if read else [],
           'history':earlier,'questions':a['questions'] if read and not fin else [],
           'hints':a['hints'][:self.hints] if read and not fin else [],
           'canHint':self.phase=='read' and self.hints<len(a['hints']),
           'finalReviewNext':self.phase=='read' and 'finale' in s and self.index+1==len(s['acts']),
           'minutes':a['minutes'] if read and not fin else 0}
        if 'search/1' in self.meta['requires']:
            v['search']=self.search_state(i)
            v['handouts'].extend(self.discoveries(i))
        if s.get('art'):
            v['art']=[x for x in s['art'] if x['use']=='cover' or 'subject' in x or (read and x['act']<=self.index+1
                      and (x['scope']=='table' or x['scope'] in owns))]
        if self.cues and read:
            v['cue']=self.cues.status(i)
            v['seatNumber']=i+1
            if v['cue']['accuse']:v['options']=[dict(id=r['id'],label=r['name']) for r in self.roles]
        if read and 'tabletop/1' in self.meta['requires']:
            current=self.active
            v['board']=current.view(self,i,True) if current else None
            v['archive']=[b.view(self,i,False) for j,b in self.boards.items() if b is not current]
        if self.faces or 'tabletop/1' in self.meta['requires']:
            v['seatNumber']=i+1
            v['roster']=[dict(id=r['id'],name=r['name'],seat=next((j+1 for j,x in enumerate(self.seats) if r['id'] in x),None)) for r in self.roles]
            for entry in v['roster']:
                if entry['id'] in self.faces:entry['portrait']=self.faces[entry['id']]
            v['radio']=self.meta['id']=='example.radio'
        if 'ballot' in s and self.phase=='vote':v['voting']=s['ballot']
        if read and 'scene-decision/1' in self.meta['requires']:
            v['trail']=[];v['echo']=[]
            for index,chosen in self.resolved.items():
                d=s['acts'][index]['decision']
                opt=next((item for item in d['options'] if item['id']==chosen),None)
                v['trail'].append(dict(act=index+1,question=d['question'],label=opt['label'] if opt else '票数相同',
                                       text=opt['text'] if opt else d['split'],tied=opt is None))
                later=opt.get('echo') if opt else None
                if later and later['act']<=self.index+1:
                    v['echo'].append(dict(source=index+1,act=later['act'],text=later['text']))
            if self.phase=='read' and 'decision' in a:
                d=a['decision']
                v['decision']=dict(question=d['question'],mine=self.answers.get(i))
                v['options']=[dict(id=x['id'],label=x['label']) for x in d['options']]
        return v

    def media(self,i,k):
        view=self.view(i)
        require(any(k in p['pages'] for p in view['handouts']) or any(x['id']==k for x in view.get('art',[])), '材料尚未解锁')
        return self.assets[k]

    def apply(self,i,action,*,replay=None):
        require(type(i) is int and 0<=i<self.n and type(action) is dict,'无效动作')
        cmd=action.get('action')
        require(type(action.get('version')) is int and action['version']==self.version,'进度已变化')
        require(self.phase!='end','已结案')
        self.last_random=None
        if self.active is not None:
            from mechanics import ACTIONS
            require(isinstance(cmd,str),'动作无效')
            if cmd in ACTIONS:
                board=self.active
                board.play(self,i,action,replay)
                self.last_random=board.last
                self.version+=1
                return self.view(i)
        keys(action,['action','version']+(['choice'] if cmd in ('claim','vote','search','share','present','accuse','inspect','decide') else []),'动作')
        a=self.story['acts'][self.index]
        if self.phase=='assign':
            require(cmd=='claim' and action.get('choice') in [x['id'] for x in self.available(i)],'请选择可用角色')
            self.seats[i].append(action['choice'])
            if sum(map(len,self.seats))==len(self.roles):self.phase='read'
        elif cmd in ('inspect','present'):
            require(self.phase=='read' and self.cues and 'cue' in a,'本幕无此操作')
            self.cues.perform(i,a,cmd,action['choice'])
        elif cmd=='search':
            status=self.search_state(i)
            require(status and status['left']>0 and i not in self.answers,'本轮搜证次数已用完')
            spot=next((x for x in status['spots'] if x['choice']==action['choice']),None)
            require(spot and spot['seat'] is None,'该地点不可搜证')
            self.found[a['search'][int(spot['choice'])]['paper']['id']]=i
        elif cmd=='share':
            require(self.phase=='read' and any(d['scope']=='finder' and d['id']==action['choice']
                    for d in self.discoveries(i)),'不能公开这份材料')
            self.shared.add(action['choice'])
        elif cmd=='hint':
            require(self.phase=='read' and self.hints<len(a['hints']),'暂无更多提示')
            self.hints+=1
        else:
            require(i not in self.answers,'本轮已经确认')
            if self.phase=='read':
                accuse=a.get('cue',{}).get('accuse')
                if self.cues:require(not self.cues.status(i)['blocker'],'请先完成本幕演出')
                if 'decision' in a:
                    require(cmd=='decide' and action.get('choice') in [x['id'] for x in a['decision']['options']],'请先选择本幕行动')
                elif accuse:require(cmd=='accuse' and action.get('choice') in [x['id'] for x in self.roles],'请先选择指认对象')
                else:require(cmd=='ready','请完成本轮阅读')
                status=self.search_state(i)
                require(not status or not status['remaining'],'请先完成全桌搜证')
                if self.active:require(not self.active.blocker(i),'请先完成本幕行动')
                self.answers[i]=action['choice'] if accuse or 'decision' in a else True
            else:
                require(cmd=='vote' and action.get('choice') in [c['id'] for c in self.story['choices']],'投票无效')
                self.answers[i]=action['choice']
            if len(self.answers)==self.n:
                if self.phase=='read':
                    if 'decision' in a:
                        from mechanics import decide
                        self.resolved[self.index]=decide(self.answers,True)
                    if a.get('cue',{}).get('accuse'):self.cues.settle(a,self.answers)
                    if self.index+1<len(self.story['acts']):
                        self.seen_hints.append(a['hints'][:self.hints])
                        self.index+=1
                        self.hints=0
                    elif 'choices' in self.story:self.phase,self.ballot='vote',1
                    else:self.result,self.phase=self.story['finale'],'end'
                else:
                    if self.story.get('ballot')=='plurality':
                        from mechanics import decide
                        chosen=decide(self.answers,True)
                    else:chosen=self.answers[0] if len(set(self.answers.values()))==1 else None
                    if chosen or self.ballot==2:
                        self.result,self.phase=self.story['endings'][chosen or 'split'],'end'
                    else:self.ballot+=1
                self.answers.clear()
        self.version+=1
        return self.view(i)


def exercise_search(room,reverse=False):
    status=room.search_state(0)
    if not status:return
    for turn,x in enumerate(status['spots'][::-1] if reverse else status['spots']):
        i=turn%room.n
        d=room.story['acts'][room.index]['search'][int(x['choice'])]['paper']
        room.apply(i,{'action':'search','choice':x['choice'],'version':room.version})
        for j in range(room.n):
            visible=any(p['id']==d['id'] for p in room.view(j)['handouts'])
            require(visible==(i==j or d['scope']=='table'),'搜证发放错误')
        if reverse and d['scope']=='finder':
            room.apply(i,{'action':'share','choice':d['id'],'version':room.version})
            require(all(any(p['id']==d['id'] and p['scope']=='table' for p in room.view(j)['handouts'])
                        for j in range(room.n)),'公开后不可见')


def decision_routes(d,n):
    labels=[x['id'] for x in d['options']]
    plans=[((k,)*n,k) for k in labels]
    if n>1 and (n%2==0 or len(labels)>=3):
        tie=(labels[0],)*(n//2)+(labels[1],)*(n//2)
        plans.append((tie+((labels[2],) if n%2 else ()),None))
    if n>=3:plans.append(((labels[0],)*(n-1)+(labels[1],),labels[0]))
    return plans


def simulate02(pair):
    m,s,images=pair
    reports=[]
    for n in m['players']:
        choices=[x['id'] for x in s.get('choices',[])]
        paths=[[]] if not choices else [[(c,)*n] for c in choices]
        if choices and n>1:
            split=(choices[0],)*(n-1)+(choices[1],)
            if s.get('ballot')=='plurality':
                if n>2:paths.append([split])
                split=(choices[0],)*(n//2)+(choices[1],)*(n//2)+((choices[2],) if n%2 and len(choices)>2 else ())
            if len(split)==n:paths += [[split,(c,)*n] for c in choices]+[[split,split]]
        branches={i:decision_routes(a['decision'],n) for i,a in enumerate(s['acts']) if 'decision' in a}
        # A decision rejoins the main line. Cover each option, every feasible tie and each ending,
        # without generating a Cartesian product of independent choices.
        route_count=max([len(paths)]+[len(p) for p in branches.values()])
        seen=set();effects=set()
        for trace in range(route_count):
            path=paths[trace%len(paths)]
            for use_hints in (False,True):
                r=Table(pair,n)
                if n>1:
                    for j in range(len(s['roles'])):
                        i=j%n
                        opts=r.available(i)
                        r.apply(i,{'action':'claim','choice':opts[-1 if use_hints else 0]['id'],'version':r.version})
                require(all(r.seats) and sum(map(len,r.seats))==len(r.roles),'存在无人领取的角色')
                for ix,a in enumerate(s['acts']):
                    require(r.phase=='read' and r.index==ix,'幕序异常')
                    if branches:
                        expected_echo=[]
                        for prev,chosen in r.resolved.items():
                            option=next((x for x in s['acts'][prev]['decision']['options'] if x['id']==chosen),{})
                            extra=option.get('echo')
                            if extra and extra['act']<=ix+1:expected_echo.append(dict(source=prev+1,**extra))
                        require(r.view(0)['echo']==expected_echo,'后续线索发放时点错误')
                    if ix in branches:
                        moves,winner=branches[ix][(trace+ix)%len(branches[ix])]
                    exercise_search(r,use_hints)
                    if r.cues:
                        from cues import exercise as play_cues
                        play_cues(r,use_hints)
                    if r.active:
                        from mechanics import exercise
                        exercise(r,use_hints)
                    if use_hints:
                        for _ in a['hints']:r.apply(0,{'action':'hint','version':r.version})
                    for i in reversed(range(n)):
                        v=r.view(i)
                        require(not v['ending'] and (not v['options'] or a.get('cue',{}).get('accuse') or 'decision' in a),'复盘提前出现')
                        expected=[d['id'] for row in s['acts'][:ix+1] for d in row['handouts']
                                  if d['scope']=='table' or d['scope'] in r.seats[i] or (r.cues and d['id'] in r.cues.opened)]
                        expected.extend(d['id'] for d in r.discoveries(i))
                        require([p['id'] for p in v['handouts']]==expected,'跨席资料不符')
                        if ix in branches:
                            require(v['decision']['mine'] is None and all(set(x)=={'id','label'} for x in v['options']),'选项提前公开')
                            r.apply(i,{'action':'decide','choice':moves[i],'version':r.version})
                        elif r.cues:
                            from cues import finish
                            finish(r,i)
                        else:r.apply(i,{'action':'ready','version':r.version})
                    if ix in branches:
                        require(r.resolved[ix]==winner,'幕内选择结算不符')
                        wanted=next((o['text'] for o in a['decision']['options'] if o['id']==winner),a['decision']['split'])
                        require(all(r.view(j)['trail'][-1]['text']==wanted for j in range(n)),'行动结果分发错误')
                        effects.add((ix,winner))
                for vote in path:
                    for i,c in enumerate(vote):
                        r.apply(i,{'action':'vote','choice':c,'version':r.version})
                require(r.phase=='end' and all(r.view(i)['ending'] for i in range(n)),'结案失败')
                for i in range(n):
                    seen.update(x['id'] for x in r.view(i).get('art',[]))
                    for paper in r.view(i)['handouts']:
                        seen.update(paper['pages'])
        require(set(images)==seen,'存在无法到达的材料')
        reports.append({'players':n,'routes':route_count*2,'acts':len(s['acts']),'roles':len(r.roles),
                        'reachableImages':len(seen),'phase':'end'})
        if branches:reports[-1]['decisionOutcomes']=len(effects)
    return reports
