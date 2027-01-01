"""Compare actual game-engine views for fixed play styles, without changing the engine."""
from collections import Counter
from hashlib import sha256

PROFILES = ('newcomer', 'deduction', 'disagreement')


def run(pair, n, strategy, engine, rx, capture=None):
    from cues import exercise as cues_exercise, finish
    from mechanics import exercise as board_exercise

    reverse = strategy == 'disagreement'
    fingerprints = sha256()
    counts = Counter()
    steps = []
    accusations = []
    releases = [[] for _ in range(n)]
    known = [{} for _ in range(n)]

    class Session(engine.Table):
        def apply(self, i, action, *, replay=None):
            # Fixed legal samples make the two rehearsals comparable. Normal engine
            # simulations separately cover random draws and route reachability.
            if action['action'] in ('draw', 'roll', 'skill'):
                replay = 0
            result = super().apply(i, action, replay=replay)
            counts[action['action']] += 1
            fingerprints.update(rx.encode([i, action, self.last_random]))
            return result

    room = Session(pair,n)
    def act(seat, verb, **fields):
        room.apply(seat, dict(action=verb, version=room.version, **fields))

    def observe(moment):
        # Exclude only editable prose. Keep handout and image order, roles, choices,
        # delayed consequences, search ownership, cues and the actual table state.
        for i in range(n):
            view = room.view(i)
            if capture:
                capture(moment,i,view)
            controls = {k:view.get(k) for k in (
                'phase','round','version','options','available','decision','board','archive',
                'cue','art','search','roster','committed','trail','echo','canHint','voting')}
            papers = [[x['id'],x['scope'],x['pages']] for x in view['handouts']]
            for key,scope,_ in papers:
                if known[i].get(key)!=scope:
                    releases[i].append([view['round'],moment,key,scope])
                    known[i][key]=scope
            fingerprints.update(rx.encode([moment,i,room.seats[i],controls,papers,len(view['hints']),
                                           len(view['questions']),bool(view['ending'])]))

    observe('open')
    if n>1:
        for j in range(len(room.roles)):
            i = j % n
            act(i,'claim',choice=room.available(i)[-1 if reverse else 0]['id'])
    for index,scene in enumerate(room.story['acts']):
        rx.require(room.phase=='read' and room.index==index, '重放没有进入预定幕次')
        observe('entry')
        before = sum(counts.values())
        engine.exercise_search(room,reverse)
        if room.cues:
            cues_exercise(room,reverse)
        if room.active:
            board_exercise(room,reverse)
        hints = len(scene['hints']) if strategy=='newcomer' else min(len(scene['hints']),1) if reverse else 0
        for _ in range(hints):
            act(0,'hint')
        observe('discussion')
        decision = scene.get('decision')
        if decision:
            routes = engine.decision_routes(decision,n)
            if reverse:
                moves = next((votes for votes,result in routes if result is None),routes[-1][0])
            else:
                moves = routes[0 if strategy=='newcomer' else 1][0]
        accuse = (scene.get('cue') or {}).get('accuse')
        if accuse:
            votes = [0]*n
            if reverse:
                votes = [i % len(room.roles) for i in range(n)]
            elif strategy=='deduction' and n>1:
                votes[-1]=1
            accusations.append(dict(act=index+1, tally=sorted(Counter(votes).values(),reverse=True)))
        for seat in range(n):
            if decision:
                act(seat,'decide',choice=moves[seat])
            elif accuse:
                act(seat,'accuse',choice=room.roles[votes[seat]]['id'])
            else:
                finish(room,seat)
        steps.append(dict(act=index+1, hints=hints, actions=sum(counts.values())-before))
    if 'choices' in room.story:
        opts = [v['id'] for v in room.story['choices']]
        for _ in range(2):
            if room.phase!='vote':
                break
            observe('vote')
            for i in range(n):
                ix = i % len(opts) if reverse else 0 if strategy=='newcomer' else -1
                act(i,'vote',choice=opts[ix])
    rx.require(room.phase=='end' and all(room.view(i)['ending'] for i in range(n)), '演练未结案')
    observe('end')
    title = room.view(0)['ending']['title']
    result = dict(players=n, profile=strategy, steps=steps, counts=dict(counts), ending=title,
                  seats=[dict(seat=i+1,roles=row,handouts=releases[i]) for i,row in enumerate(room.seats)],
                  trace=fingerprints.hexdigest(), phase=room.phase)
    if accusations:
        result['accusations']=accusations
    return result


def rehearse(pair, engine, rx):
    routes = rx.simulate(pair)
    rx.require([r['players'] for r in routes]==pair[0]['players'] and
               all(x['phase']=='end' and x['routes']>0 for x in routes),'代表路线未通关')
    profiles = [run(pair,n,mode,engine,rx) for n in pair[0]['players'] for mode in PROFILES]
    return dict(routes=routes, profiles=profiles)
