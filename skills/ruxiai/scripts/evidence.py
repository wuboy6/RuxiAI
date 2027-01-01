"""Independent source-based acceptance inputs. A green result is not copyright or narrative clearance."""
import io
from pathlib import Path
import itertools
import json
from author import project,render,put,pil,sha
from ruxiai import require,keys,read_small,decode,unpack,simulate
from pack02 import Table,MAX,exercise_search


def sheets(folder):
    root=project(folder)
    Image,_=pil()
    from PIL import ImageDraw
    inventory=decode((root/'private/inventory.json').read_bytes())
    loc=root/'private/sheets'
    loc.mkdir(exist_ok=True)
    refs=[]
    for d in inventory:
        count=d.get('pages',len(d.get('embedded',[])))
        for page in range(1,count+1):
            refs.append((d['id'],page))
    for i in range(0,len(refs),12):
        board=Image.new('RGB',(4*320,3*448),'#dddddd')
        paint=ImageDraw.Draw(board)
        for j,(doc,page) in enumerate(refs[i:i+12]):
            im,_=render(root,doc,page,None,0,520)
            im.thumbnail((306,407))
            x=(j%4)*320;y=(j//4)*448
            board.paste(im,(x+(320-im.width)//2,y+(410-im.height)//2))
            paint.text((x+10,y+414),f'{doc}   p{page}',fill='black')
        board.save(loc/('sheet-%04d.jpg'%(i//12+1)),quality=88)
    put(loc/'index.json',[{'doc':d,'page':p,'sheet':i//12+1,'slot':i%12+1} for i,(d,p) in enumerate(refs)],replace=True)
    return {'pages':len(refs),'sheets':(len(refs)+11)//12,'location':'private/sheets','visualCheck':'manual'}


def audit(path,expected):
    pair=unpack(path)
    require(len(pair)==3,'原件对照验收需要 0.2 主持包')
    m,s,assets=pair
    oracle=decode(read_small(expected,2*1024*1024))
    keys(oracle,['players','roles','stages','endings','sources']+(['art'] if 'art' in oracle else []),'原件预期表')
    artwork=oracle.get('art',[])
    require(artwork==[{k:v[k] for k in ('id','act','scope','use','subject') if k in v} for v in s.get('art',[])],
            '请对照预期表 art 逐项核对美术 ID、首次可见幕次、席位与用途')
    require(oracle['players']==m['players'] and oracle['roles']==[r['id'] for r in s['roles']],'人数或角色与预期不符')
    require(type(oracle['sources']) is list and oracle['sources'] and all(type(t) is str and t.strip() for t in oracle['sources']),'缺少原件依据')
    require(type(oracle['stages']) is list and len(oracle['stages'])==len(s['acts']),'阶段数不符')
    def check_cards(expected_rows,actual):
        require(type(expected_rows) is list,'材料预期须为列表')
        for x in expected_rows:
            keys(x,['id','scope','pages'],'材料预期')
        require(expected_rows==[{k:d[k] for k in ('id','scope','pages')} for d in actual],
                '材料、顺序、发放幕次、可见性或页码与原件预期不符')
    for j,(a,e) in enumerate(zip(s['acts'],oracle['stages'])):
        keys(e,['questions','hints','handouts']+[k for k in ('search','table','cue','decision') if k in a],'幕预期')
        if 'decision' in a:require(e['decision']==a['decision'],'请核对选择、平票规则和延迟线索')
        if 'cue' in a:require(e['cue']==a['cue'],'请核对该幕出示、轮流调查和指认规则')
        if 'table' in a:
            require(e['table']==a['table'],'请核对第 '+str(j+1)+' 幕桌面规则及材料')
        if 'search' in a:
            check_cards(e['search'],[x['paper'] for x in a['search']])
        require(e['questions']==len(a['questions']) and e['hints']==len(a['hints']),f'第 {j+1} 幕问题或提示数不符')
        check_cards(e['handouts'],a['handouts'])
    outcomes=s.get('endings',{'finale':s.get('finale')})
    keys(oracle['endings'],outcomes,'结局预期')
    for k,v in outcomes.items():
        e=oracle['endings'][k]
        keys(e,['title','handouts'],'结局预期')
        require(e['title']==v['title'],'结局名称不符')
        check_cards(e['handouts'],v['handouts'])
    if assets:
        Image,_=pil()
        for name,blob in assets.items():
            with Image.open(io.BytesIO(blob)) as im:
                im.load()
                require(im.format=='WEBP' and im.width>1 and im.height>1,'不可解码素材 '+name)
    portraits={x['subject']:x['id'] for x in artwork if 'subject' in x}
    def cast_view(room):
        if not portraits:return
        for seat in range(room.n):
            v=room.view(seat)
            require({x['id']:x['portrait'] for x in v['roster'] if 'portrait' in x}==portraits,
                    '角色定妆与预期身份不符')
            if room.phase=='assign':
                require(all(x['use']=='cover' or 'subject' in x for x in v['art']), '选角时出现未解锁的美术')
    projections=0
    hint_views=0
    for n in oracle['players']:
        for backwards in (False,True):
            r=Table(pair,n)
            cast_view(r)
            if n>1:
                for j in range(len(r.roles)):
                    i=j%n
                    chosen=r.available(i)[-1 if backwards else 0]
                    r.apply(i,{'version':r.version,'action':'claim','choice':chosen['id']})
            unlocked=[]
            discoveries=[]
            for j,e in enumerate(oracle['stages']):
                cast_view(r)
                unlocked.extend(e['handouts'])
                exercise_search(r,backwards)
                if r.cues:
                    import cues
                    cues.exercise(r,backwards)
                    unlocked=[dict(x,scope='table') if x['id'] in r.cues.opened else x for x in unlocked]
                if r.active:
                    from mechanics import exercise
                    exercise(r,backwards)
                found=e.get('search',[])
                for index,d in enumerate(found):
                    seat=((len(found)-1-index) if backwards else index)%n
                    public=d['scope']=='table' or backwards
                    discoveries.append((None if public else seat,dict(d,scope='table' if public else 'finder')))
                if backwards:
                    for h in range(e['hints']):
                        r.apply(0,{'version':r.version,'action':'hint'})
                        require(all(len(r.view(seat)['hints'])==h+1 for seat in range(n)),'提示顺序不符')
                for i in range(n):
                    v=r.view(i)
                    visible=[x['id'] for x in artwork if x['act']<=j+1 and (x['scope']=='table' or x['scope'] in r.seats[i])]
                    require(visible==[x['id'] for x in v.get('art',[])],'美术提前展示或跨席')
                    should=[x for x in unlocked if x['scope']=='table' or x['scope'] in r.seats[i]]
                    should.extend(d for seat,d in discoveries if seat is None or seat==i)
                    check_cards(should,v['handouts'])
                    require(v['ending'] is None and len(v['hints'])==(e['hints'] if backwards else 0),'提示数量或终局异常')
                    projections+=1
                    if backwards:hint_views+=1
                    if 'decision' in e:
                        r.apply(i,{'version':r.version,'action':'decide','choice':e['decision']['options'][-1 if backwards else 0]['id']})
                    elif r.cues:cues.finish(r,i)
                    else:r.apply(i,{'version':r.version,'action':'ready'})
            if 'choices' in s:
                for i in range(n):
                    r.apply(i,{'version':r.version,'action':'vote','choice':s['choices'][0]['id']})
            require(r.phase=='end','未到达复盘')
            cast_view(r)
    return {'artifact':sha(read_small(path,MAX)),'sourceOracle':sha(expected.read_bytes()),
            'matchedViews':projections,'viewsWithoutHints':projections-hint_views,'viewsAllHints':hint_views,
            'decodedImages':len(assets),'illustrations':len(artwork),'routes':simulate(pair),
            'scope':'仅核对独立预期、阶段与图片解码。仍须核对源稿、实际内容与浏览器体验。'}
