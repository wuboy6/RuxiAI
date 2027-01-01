"""Bounded local reading notes for an author. Candidates are never emitted as facts or player cards."""
from collections import Counter, defaultdict
import re

# A frequent name followed by speech or action is a lead, not proof of identity.
_FAMILY = set("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元顾孟平黄穆萧尹姚邵汪祁毛狄米贝明臧计伏成戴宋茅庞熊舒屈项祝董梁杜阮蓝闵席季麻路强贾江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡霍虞万柯管卢莫房裘缪丁凌洪包左石崔程陆荣翁甄曲封靳段富巫焦侯窦古易廖向白廖谭申叶司楚肖文印冷辛陆郁江霍黎唐洛凌闻康卓段叶温")
_COMPOUND = ('欧阳','慕容','司马','诸葛','上官','夏侯','独孤','南宫','长孙')
_SKIP = set('时间 时候 当时 方才 方向 个人 刚才 现在 明白 昨天 房间 房子 房门 桌子 地上 正在 在场 门外 这里 之前 之后 高兴 明明 唐突 作为 平时 时钟 什么 还有 时间里 直到 不过 大家 替代 时光 现场 我们 下次 所有 只要 有人 大门 安全 一切 母亲 如果 等待 没人 其他 现在 大概 先生 老人 孩子 可能 忽然 不能 身上 余光 房屋 小心 吃饭 时候的 曾经 发现 房内 黑暗 门口 外面 怎么 原来 里面 最后 还是 回忆 动作 记忆 小时 夏天 白天 白色 地方 上面 碰到 刚刚 世界 常常 清楚 过去 正常 只有 巫师 所以 四周'.split())
_VERB = re.compile('道|问|看|把|跟|和|从|向|朝|将|拉|伸|的|想|被|突然|正|指|把|说|接|替|与|猛|听|是|在|站|跑|笑|转|记|伸|点|对|答|擦|低|让|也|似乎|愣|走|叫|立刻|坐|推|抬|发现|已经|没|有|皱|一|停|还|并|摇|反|只|给|刚|闭|表|拿|带|脸|心|来|用|开|回|喊|怕|赶紧|冲|沉|凑|强|靠|紧|似|[，。！？、：；…“”\\s]|$')
_NAME = re.compile(r'(?:^|[，“”「」！？。；：、（）\s]|叫做|名字是|名叫|喊道|对着|冲着|看见|身旁的|面前的|还有|听见|拉住|拽住|拉着|旁边的|看着|看向|的|和|替|跟|向|与|被|给|把|对|将|叫)(?=([\u4e00-\u9fff]{2,4}))')
_NICK = re.compile(r'(?:^|[，。！？、：“”\s]|叫他|叫她|叫作|叫做|都叫|称呼)([阿老小][\u4e00-\u9fff]|[\u4e00-\u9fff](?:叔|姨|爷|姐|嫂|伯|哥|婶|婆))(?=[，。！？、：…“”\s]|的|在|说|问|看|听|和|$)')
_WESTERN = re.compile(r'(?<![A-Za-z])([A-Z][a-z]{2,18})(?=\s+(?:said|told|asked|saw|heard|whispered|replied|ran|watched|gave|helped|remembered)\b)')
_ACT = re.compile(r'母亲|父亲|兄妹|同学|好友|搭档|队友|同事|老师|同伴|姐姐|哥哥|女儿|儿子|丈夫|妻子|师父|曾是|欠了|欠下|垫过|归还|还给|答应|委托|结盟|背叛|保护|隐瞒|撒谎|救下|救了|救过|一起逃|认出|说服|跟踪|交给|阻止|拽进|拉住|摁住|唤醒|掩护|提醒|搀扶|抱住|推开|救出|挡住|拦住|帮助|托付|告知|交代|told|helped|owed|saved|promised|betrayed',re.I)
_UNCERTAIN = re.compile('据说|仿佛|好像|可能|猜|似乎|并非|不是|没有|并未|否认|难道|如果|也许|听说|梦里|传言|假如|不曾|[?？]')
_SKIP.update('卫生间 计划 冷静 周围 蓝黑色 左手边 右手边 房门口 老头 老太太 老板 少年 小心 门边 房里 里面 想法 个人 任务'.split())
_BEATS = [
    ('循环',re.compile('第[二三四五六七八九十百0-9]+次醒|重新醒|再次醒|又回到了|重来一次|循环|时间倒回|时间重置|time loop|woke up again',re.I)),
    ('回忆',re.compile('回想起|想起了|回忆起|记忆中|记忆里|[一二三四五六七八九十几0-9]+年前|那年|曾经|当年|years? earlier|remembered',re.I)),
    ('选择',re.compile('要么|抉择|只能选|该不该|如何选择|选择了|还是.{1,12}[？?]|either|decided',re.I)),
    ('发现',re.compile('意识到|发现|认出|原来如此|这才明白|恍然|证实|揭开|查明|找到了|突然明白|realized|noticed|discovered',re.I)),
    ('转折',re.compile('突然|就在这时|忽然|与此同时|不见了|却发现|然而|suddenly',re.I)),
]


def _excerpt(s, pos, size=72):
    left=max(0,pos-16)
    return s[left:left+size].strip()


def _names(chunks):
    score=Counter()
    for _,line in chunks:
        for m in _NAME.finditer(line):
            word=m[1]
            compound=word.startswith(_COMPOUND)
            if word[0] not in _FAMILY and not compound:
                continue
            for length in ((3,4) if compound else (2,3)):
                if length>len(word):continue
                name=word[:length]
                if name in _SKIP or any(c in '着了一在也是那这有没就把跟的与和被从向' for c in name[1:]):continue
                tail=line[m.start(1)+length:m.start(1)+length+5]
                if not _VERB.match(tail):continue
                if length==3 and _VERB.match(name[-1]):continue
                score[name]+=1
        for rx in (_WESTERN,_NICK):
            for m in rx.finditer(line):
                if m[1] not in _SKIP:score[m[1]]+=1
        for alias in re.findall(r'(?:叫|用过|称为|绰号)[“「]([一-鿿]{2,4})[”」]',line):
            score[alias]+=2
    # Keep candidates stable across runs; avoid a one-off substring at the end of a sentence.
    return [name for name,n in score.most_common(60)
            if n>=2 and not (len(name)>2 and score[name[:2]]>=n*3)][:24]


def guide(selected, lines, coverage):
    """Read only the selected paragraphs. Preserve original 1-based paragraph IDs in every excerpt."""
    opening=coverage.get('openingP',selected[0]['start'])
    selected=[dict(c,start=max(c['start'],opening)) for c in selected if c['end']>=opening]
    def paragraphs():
        for chapter in selected:
            for p in range(chapter['start'],chapter['end']+1):
                s=lines[p-1]
                if s!=chapter['title']:yield p,s

    names=_names(paragraphs())
    matches=re.compile('|'.join(map(re.escape,sorted(names,key=len,reverse=True)))) if names else None
    counts=Counter()
    refs=defaultdict(list)
    rels=[];seen=set()
    beats=[];outline=[]
    # Bound the report sent to Studio even when an author intentionally selects an entire book.
    for c in selected:
        per_chapter={}
        for p in range(c['start'],c['end']+1):
            s=lines[p-1]
            if s==c['title']:continue
            for kind,pattern in _BEATS:
                if kind not in per_chapter:
                    m=pattern.search(s)
                    if m:per_chapter[kind]=dict(p=p,kind=kind,quote=_excerpt(s,m.start()))
            if not matches:continue
            prior=None
            for m in matches.finditer(s):
                name=m[0];counts[name]+=1
                if len(refs[name])<3 and (not refs[name] or refs[name][-1]['p']!=p):
                    refs[name].append(dict(p=p,quote=_excerpt(s,m.start())))
                if prior and prior[0]!=name and len(rels)<60 and m.start()-prior.end()<=30:
                    left=max(0,prior.start()-8)
                    right=m.end()+16
                    span=s[left:right]
                    between=s[prior.end():m.start()]
                    link=_ACT.search(between)
                    if not link and re.search('把|替|给|将|被|让|向|对|由|是|和|跟',between):
                        link=_ACT.search(s[m.end():m.end()+12])
                    if link and not _UNCERTAIN.search(span) and not re.search('[。！？\n]',between):
                        first,last=(name,prior[0]) if '被' in between else (prior[0],name)
                        key=first,last,link[0]
                        if key not in seen:
                            seen.add(key)
                            rels.append(dict(left=first,right=last,basis=link[0],
                                             refs=[dict(p=p,quote=span.strip())]))
                prior=m
        events=sorted(per_chapter.values(),key=lambda item:item['p'])
        beats.extend(events[:max(0,120-len(beats))])
        if len(outline)<128:
            focus=next((label for kind,label in (('循环','对照本轮与上轮的变化'),('回忆','标明当时发生和后来得知的事'),
                                                  ('选择','列出两种行动及可见后果'),('发现','为发现标出谁能提供依据'))
                        if kind in per_chapter),'确认本章目标和下一处停读点')
            if not outline and coverage.get('kind')=='opening':focus='从第一次出场写起，交代处境和眼前可选的行动'
            outline.append(dict(chapter=c['number'],fromParagraph=c['start'],toParagraph=c['end'],focus=focus))
    people=[dict(name=k,count=n,refs=refs[k]) for k,n in counts.most_common() if n>=2]
    return dict(people=people,relations=rels,beats=beats,outline=outline,
                warnings=['候选来自字面线索。姓名、关系方向、时间与因果须对照原段核实，不能直接作为玩家事实。',
                          '导读最多显示 24 个人物、60 条关系、120 个事件和 128 个章节提示。'])
