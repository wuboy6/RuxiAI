"""Scripted reveals, rotating investigations and one sealed accusation per seat."""
from collections import Counter
from ruxiai import require, keys, string, identifier


def validate(act,roles,players,context):
    cue=act['cue']
    keys(cue,['turns','show','accuse'],context+'演出规则')
    turns=cue['turns']
    require(type(turns) is list and len(turns)<=60,'轮流搜证最多 60 处')
    if turns:require(min(players)>=2 and len(players)==1,'禁搜本人只支持固定多人本')
    names=set()
    for item in turns:
        keys(item,['label','exclude','text'],context+'调查项')
        string(item['label'],'搜证位置',64)
        string(item['text'],'证物',30000)
        require(item['label'] not in names,'搜证位置不能重名')
        names.add(item['label'])
        require(item['exclude'] is None or item['exclude'] in roles,'禁搜角色不存在')
    show=cue['show']
    require(type(show) is list and len(set(show))==len(show),'出示清单含重复项')
    for key in show:
        identifier(key,'出示材料')
        require(any(p['id']==key and p['scope'] in roles for p in act['handouts']),'只能要求出示本幕的个人材料')
    vote=cue['accuse']
    if vote is not None:
        keys(vote,['question','named'],'指认设置')
        string(vote['question'],'指认问题',360)
        require(type(vote['named']) is bool and min(players)>=2,'指认需多人参与')
    require(vote is not None or show or turns,'演出规则为空')


class Sequence:
    def __init__(self,game):
        self.game=game
        self.opened=set()
        self.order={}
        self.results=[]

    def next_seat(self,act):
        turns=act['cue']['turns']
        already=self.order.get(self.game.index,[])
        left=[j for j in range(len(turns)) if j not in [k for _,k in already]]
        first=already[-1][0]+1 if already else 0
        for offset in range(self.game.n):
            i=(offset+first)%self.game.n
            allowed=[k for k in left if turns[k]['exclude'] not in self.game.seats[i]]
            if allowed:return i,allowed
        require(not left,'剩余证物没有合格的调查席位')
        return None,[]

    def needs(self,a):
        return [k for k in a['cue']['show'] if k not in self.opened]

    def perform(self,i,a,cmd,key):
        require(i not in self.game.answers,'已提交本幕')
        if cmd=='inspect':
            seat,allowed=self.next_seat(a)
            require(i==seat and str(key) in [str(x) for x in allowed] and type(key) is str,'未轮到本席或不得搜查本人')
            self.order.setdefault(self.game.index,[]).append((i,int(key)))
        else:
            require(cmd=='present' and key in self.needs(a) and
                    any(p['id']==key and p['scope'] in self.game.seats[i] for p in a['handouts']),'不能出示该材料')
            self.opened.add(key)

    def status(self,i):
        g=self.game
        result={'evidence':[],'records':list(self.results),'pending':[],'places':[],'blocker':'','accuse':None,'turn':None}
        if g.phase=='assign':return result
        for index,events in self.order.items():
            spots=g.story['acts'][index]['cue']['turns']
            for seat,k in events:
                spot=spots[k]
                result['evidence'].append({'round':index+1,'seat':seat+1,'label':spot['label'],'text':spot['text']})
        a=g.story['acts'][g.index]
        if g.phase!='read' or 'cue' not in a:return result
        seat,allowed=self.next_seat(a)
        needed=self.needs(a)
        result['pending']=[p['id'] for p in a['handouts'] if p['id'] in needed and p['scope'] in g.seats[i]]
        if seat is not None:
            result['turn']=seat+1
            found=[k for _,k in self.order.get(g.index,[])]
            result['places']=[dict(label=x['label'],choice=str(k),allowed=i==seat and k in allowed)
                              for k,x in enumerate(a['cue']['turns']) if k not in found]
            result['blocker']='请先完成轮流搜证'
        elif needed:result['blocker']='还需出示 '+str(len(needed))+' 份材料'
        result['accuse']=a['cue']['accuse']
        return result

    def settle(self,act,answers):
        vote=act['cue']['accuse']
        histogram=Counter(answers.values())
        names={r['id']:r['name'] for r in self.game.roles}
        self.results.append(dict(round=self.game.index+1,question=vote['question'],
          totals=[dict(name=name,count=histogram[k]) for k,name in names.items()],
          statements=[dict(seat=i+1,name=names[answers[i]]) for i in range(self.game.n)] if vote['named'] else []))


def exercise(game,reverse=False):
    if not game.cues:return
    a=game.story['acts'][game.index]
    if 'cue' not in a:return
    def do(i,cmd,k):game.apply(i,dict(action=cmd,version=game.version,choice=k))
    while True:
        seat,allowed=game.cues.next_seat(a)
        if seat is None:break
        do(seat,'inspect',str(allowed[-1 if reverse else 0]))
    for i in range(game.n):
        for k in game.cues.status(i)['pending']:do(i,'present',k)


def finish(game,i,choice=None):
    cue=game.story['acts'][game.index].get('cue')
    d=game.story['acts'][game.index].get('decision')
    data=dict(action='ready',version=game.version)
    if d:data.update(action='decide',choice=d['options'][0]['id'] if choice is None else choice)
    elif cue and cue['accuse']:data.update(action='accuse',choice=game.roles[i]['id'])
    return game.apply(i,data)
