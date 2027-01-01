"""Server-owned tabletop actions. No player-supplied randomness or executable rules."""
import secrets
from collections import Counter
from ruxiai import keys,require,string,identifier

ACTIONS={'draw','roll','skill','offer','accept','decline','reveal'}
EFFECTS=('listen','reroll','bonus')
EVENTS=('draw','roll','hit','skill','trade','reveal')


def integer(n,low,high,label):
    require(type(n) is int and low<=n<=high,label+' 超出允许范围')


def validate(rule,roles,players,name):
    keys(rule,['points','minimum','deck','skills','triggers','die','exchange','question'],name+'桌面')
    integer(rule['points'],1,12,'行动点')
    integer(rule['minimum'],0,6,'必抽数')
    require(type(rule['exchange']) is bool,'交换设置须为开或关')
    require(type(rule['question']) is str,'陈述问题应为文字')
    if rule['question']:string(rule['question'],'陈述问题',500)
    cards=rule['deck']
    require(type(cards) is list and len(cards)<=60,'牌堆最多 60 张')
    require(rule['minimum']<=rule['points'] and len(cards)>=max(players)*rule['minimum'],
            name+'牌数或行动点不足以保证每人完成必抽')
    for c in cards:
        keys(c,['title','text'],name+'证物牌')
        string(c['title'],'证物牌标题',60);string(c['text'],'证物内容',3000)
    die=rule['die']
    if die is not None:
        keys(die,['sides','target','required','hit','miss'],name+'骰子')
        require(type(die['sides']) is int and die['sides'] in (4,6,8,10,12,20),'骰子面数不支持')
        integer(die['target'],1,die['sides'],'骰点门槛')
        require(type(die['required']) is bool,'是否必掷需要开关')
        for k in ('hit','miss'):string(die[k],'骰子判定',1000)
    skills=rule['skills']
    require(type(skills) is list and len(skills)<=len(roles),'每名角色每幕最多一个技能')
    seen=set()
    for sk in skills:
        keys(sk,['role','label','effect','text'],name+'技能')
        identifier(sk['role'],'技能角色')
        require(sk['role'] in roles and sk['role'] not in seen,'技能角色重复或不存在')
        seen.add(sk['role'])
        require(sk['effect'] in EFFECTS,'不支持的技能')
        require(sk['effect']!='reroll' or die is not None,'重掷技能需要骰子')
        require(sk['effect']=='bonus' or rule['points']>rule['minimum'],'必抽后至少需给技能预留一点行动点')
        string(sk['label'],'技能名',30);string(sk['text'],'技能结果',1500)
    require(type(rule['triggers']) is list and len(rule['triggers'])<=20,'触发事件数量无效')
    for t in rule['triggers']:
        keys(t,['event','at','title','text'],name+'事件')
        require(t['event'] in EVENTS,'不支持的触发条件')
        bound={'draw':min(len(cards),min(players)*rule['points']+len(skills)),
               'skill':len(skills),'reveal':len(cards),'trade':20 if rule['exchange'] and len(cards)>=2 and min(players)>=2 else 0,
               'hit':min(players) if die else 0,'roll':min(players) if die else 0}
        integer(t['at'],1,bound[t['event']],'触发次数')
        string(t['title'],'触发标题',65);string(t['text'],'触发内容',1500)


def decide(answers,plurality):
    counts=Counter(answers.values())
    if len(counts)==1:return next(iter(counts))
    if plurality:
        first,second=counts.most_common(2)
        if first[1]>second[1]:return first[0]
    return None


class Board:
    def __init__(self,game,rule):
        self.rule=rule
        self.n=game.n
        self.step=game.index+1
        self.stock=list(range(len(rule['deck'])))
        self.cards={}
        self.points=[rule['points']]*self.n
        self.draws=[0]*self.n
        self.rolls=[None]*self.n
        self.used=set()
        self.offers=[]
        self.rewards=[[] for _ in range(self.n)]
        self.events=[]
        self.tallies=Counter()
        self.log=[]

    def needed(self,i):
        return max(0,self.rule['minimum']-self.draws[i])

    def can_draw(self,i):
        return bool(self.points[i] and len(self.stock)>sum(self.needed(j) for j in range(self.n) if j!=i))

    def offer(self,i):
        return next((o for o in self.offers if i in o[:2]),None)

    def blocker(self,i):
        if self.offer(i):return '先处理交换请求'
        if self.needed(i):return '还需抽取 '+str(self.needed(i))+' 张牌'
        if self.rule['die'] and self.rule['die']['required'] and self.rolls[i] is None:return '请先掷骰'
        return ''

    def can_use(self,i,s):
        return (s['role'] not in self.used and
                (s['effect']=='bonus' or self.points[i]>self.needed(i)) and
                (s['effect']!='reroll' or self.rolls[i] is not None))

    def private(self,i):
        return [k for k,v in self.cards.items() if v==i]

    def card(self,k):
        return dict(self.rule['deck'][k],id=str(k))

    def view(self,game,i,live):
        # Never include the stock, other hands, locked effects, or future conditional text.
        out=dict(round=self.step,hand=[self.card(k) for k in self.private(i)],
                 public=[self.card(k) for k,v in self.cards.items() if v is None],
                 rewards=self.rewards[i][:],events=[dict(title=self.rule['triggers'][j]['title'],
                      text=self.rule['triggers'][j]['text']) for j in self.events],
                 rolls=self.rolls[:],log=self.log[-10:])
        if not live:return out
        die=self.rule['die']
        unlocked=i not in game.answers
        skills=[dict(role=s['role'],label=s['label'],effect=s['effect'],used=s['role'] in self.used,
                     enabled=unlocked and self.can_use(i,s)) for s in self.rule['skills'] if s['role'] in game.seats[i]]
        offer=self.offer(i)
        pending=None
        if offer:
            sender,peer,k=offer
            pending=dict(sent=sender==i,peer=(peer if sender==i else sender)+1,
                         card=str(k) if sender==i else None)
        targets=[j+1 for j in range(self.n) if j!=i and j not in game.answers and self.private(j)
                 and not self.offer(j)] if self.rule['exchange'] and not offer and unlocked else []
        return dict(out,remaining=len(self.stock),points=self.points[i],minimum=self.needed(i),
                    canDraw=unlocked and self.can_draw(i),skills=skills,blocker=self.blocker(i),
                    die=None if not die else dict(sides=die['sides'],target=die['target'],required=die['required']),
                    peers=targets,offer=pending,question=self.rule['question'])

    def play(self,game,i,action,replay=None):
        cmd=action['action']
        fields={'draw':['choice'],'skill':['choice'],'offer':['choice','target'],
                'accept':['choice'],'reveal':['choice']}.get(cmd,[])
        keys(action,['version','action']+fields,'桌面动作')
        require(i not in game.answers,'已经确认，不能再变更手牌')
        val=action.get('choice')
        t=self.rule
        dice=t['die']
        self.last=None
        who=str(i+1)+' 号'
        event=cmd
        def sample(count):
            x=secrets.randbelow(count) if replay is None else replay
            integer(x,0,count-1,'存档结果')
            self.last=x
            return x
        def roll():
            number=sample(dice['sides'])+1
            self.rolls[i]=number
            hit=number>=dice['target']
            self.rewards[i].append({'title':'掷出 '+str(number)+' 点','text':dice['hit' if hit else 'miss']})
            return number
        if cmd=='draw':
            require(self.can_draw(i) and type(val) is int and 0<=val<len(self.stock),'这张牌已被抽走或已无行动点')
            # The selected face-down slot is assigned a card lazily, without replacement.
            k=self.stock.pop(sample(len(self.stock)))
            self.cards[k]=i
            self.draws[i]+=1;self.points[i]-=1
            line=who+'抽取了一张证物'
        elif cmd=='roll':
            require(dice and self.rolls[i] is None,'本幕不能再掷骰')
            line=who+'掷出 '+str(roll())+' 点'
        elif cmd=='skill':
            skill=next((x for x in t['skills'] if x['role']==val),None)
            require(skill and val in game.seats[i] and self.can_use(i,skill),'本次不能发动技能')
            line=who+'使用了「'+skill['label']+'」'
            if skill['effect']=='reroll':line+='，掷出 '+str(roll())+' 点'
            self.points[i]+=1 if skill['effect']=='bonus' else -1
            self.used.add(val)
            self.rewards[i].append(dict(title=skill['label'],text=skill['text']))
        elif cmd in ('offer','reveal'):
            require(type(val) is str and val in [str(k) for k in self.private(i)] and not self.offer(i),'这张牌不在可用手牌中')
            k=int(val)
            if cmd=='offer':
                target=action['target']
                require(t['exchange'] and type(target) is int and 1<=target<=self.n and
                        target!=i+1 and target-1 not in game.answers and self.private(target-1)
                        and not self.offer(target-1),'对方暂时无法交换')
                self.offers.append((i,target-1,k))
                return
            self.cards[k]=None
            line=who+'公开了「'+t['deck'][k]['title']+'」'
        else:
            pending=self.offer(i)
            require(pending,'交换请求已失效')
            if cmd=='decline':
                self.offers.remove(pending);return
            sender,recipient,k=pending
            require(cmd=='accept' and i==recipient and val in [str(x) for x in self.private(i)]
                    and self.cards.get(k)==sender,'无法完成交换')
            self.cards[k],self.cards[int(val)]=i,sender
            self.offers.remove(pending)
            line=str(sender+1)+' 号与'+who+'交换了证物'
            event='trade'
        self.tallies[event]+=1
        self.tallies['hit']=sum(x is not None and x>=dice['target'] for x in self.rolls) if dice else 0
        self.log.append(line)
        for j,trigger in enumerate(t['triggers']):
            if j not in self.events and self.tallies[trigger['event']]>=trigger['at']:
                self.events.append(j)
                self.log.append('解锁 · '+trigger['title'])


def exercise(game,alternate=False):
    b=game.active
    if b is None:return
    def move(i,action,**fields):
        game.apply(i,dict(version=game.version,action=action,**fields))
    for i in range(game.n):
        if b.rule['die']:move(i,'roll')
        while b.needed(i):move(i,'draw',choice=0)
        if alternate:
            for sk in b.rule['skills']:
                if sk['role'] in game.seats[i] and b.can_use(i,sk):move(i,'skill',choice=sk['role'])
            if not b.private(i) and b.can_draw(i):move(i,'draw',choice=0)
    if alternate and b.rule['exchange'] and game.n>=2 and b.private(0) and b.private(1):
        move(0,'offer',choice=str(b.private(0)[0]),target=2)
        move(1,'accept',choice=str(b.private(1)[0]))
    if alternate:
        for i in range(game.n):
            for k in b.private(i):move(i,'reveal',choice=str(k))
    require(all(not b.blocker(i) for i in range(game.n)),'必做行动无法完成')
