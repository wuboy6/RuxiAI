'use strict';
window.deskUI=(()=>{
  const $=id=>document.getElementById(id);
  function el(p,tag,text,cls){
    const n=document.createElement(tag);
    if(text)n.textContent=text;
    if(cls)n.className=cls;
    p.append(n);return n;
  }
  const btn=(p,label,fn,cls='')=>{
    const b=el(p,'button',label,cls);b.type='button';
    if(fn)b.onclick=fn;else b.disabled=true;
    return b;
  };
  const title=(p,t)=>el(p,'h4',t,'slipHead');
  let state,io,box,content,replying=false;
  const two=n=>String(n).padStart(2,'0');
  const seat=i=>state.members?.[i-1]||i+' 号';
  function action(cmd,params={}){
    const version=state.version;
    return ()=>{box?.close();io.send({action:cmd,version,...params})}
  }
  function slip(kind,t,body){
    if(!box){
      box=el(document.body,'dialog','','slip');
      box.id='slip';
      box.addEventListener('click',e=>{if(e.target===box&&!(e.offsetX>=0&&e.offsetX<box.offsetWidth&&e.offsetY>=0&&e.offsetY<box.offsetHeight))box.close()});
      box.onclose=()=>{if(!box.open)box.replaceChildren()};
    }
    box.replaceChildren();box.dataset.type=kind;
    const base=el(box,'section');btn(base,'×',()=>box.close(),'closeSlip').setAttribute('aria-label','关闭');
    el(base,'div',kind,'slipStamp');el(base,'h2',t);
    content=el(base,'div','','slipBody');
    if(body)el(content,'p',body);
    if(!box.open)box.showModal();box.scrollTop=0;
    return content;
  }
  function conceal(){if(box?.open)box.close()}
  function clear(){
    if(io?.room&&state?.seatNumber){
      try{localStorage.removeItem('rx.cast.'+io.room+'.'+state.seatNumber)}catch{}
    }
    conceal();state=null;io=null;castKey='';
    for(const id of ['seatPortraits','castRoster'])$(id).replaceChildren();
    $('seatPortraits').hidden=true;$('roleName').hidden=false;
    document.body.removeAttribute('data-phase');
    document.body.classList.remove('rolesCovered');
  }
  function showCard(card,live,drawn=false){
    const b=state.board;
    const p=slip(drawn?'新证物':'个人证物',card.title,card.text);
    box.dataset.card=card.id;
    const tools=el(p,'div','','paperActions');
    btn(tools,'收好',()=>box.close(),'inkbtn');
    if(live&&b&&!state.committed&&!b.offer){
      btn(tools,'向全桌公开',()=>{
        if(confirm('要让所有人看到这张牌吗？公开后不能收回。')){box.close();io.send({action:'reveal',choice:card.id,version:state.version})}
      });
      if(b.peers.length){
        const list=el(p,'div','','tradeRow');el(list,'p','用这张牌换对方的一张牌。交换前，谁也看不到对方的牌面。');
        for(const peer of b.peers)btn(list,'与'+seat(peer)+'交换',action('offer',{choice:card.id,target:peer}),'sendTrade');
      }else if(state.players>1)el(p,'small','双方都有私牌、还没确认本幕时，才能交换。');
    }
  }
  function info(p,t,desc,cls=''){
    const d=el(p,'details','',cls);
    el(d,'summary',t);el(d,'p',desc);return d;
  }
  function portrait(p,index){
    const img=el(p,'span','','faceArt');
    img.style.backgroundPosition=(index*100/3)+'% 50%';return img;
  }
  // A card, a roster entry and the viewer all refer to one authorized portrait.
  let castKey='';
  function face(parent,r,opener){
    const surface=el(parent,'span','','castFace');
    const initials=el(surface,'span',Array.from(r.name.trim())[0]||'·','castInitial');
    initials.setAttribute('aria-hidden','true');
    if(!opener)return;
    opener.disabled=true;
    io.portraitURL(r).then(url=>{
      if(!url||!surface.isConnected)return;
      const img=el(surface,'img');
      img.alt=r.name+'的立绘';img.draggable=false;
      img.onload=()=>{
        initials.hidden=true;opener.disabled=false;
        if(opener.classList.contains('castZoom'))opener.hidden=false;
      };
      img.onerror=()=>img.remove();
      img.src=url;
    });
  }
  function castEntry(parent,r,note=''){
    const photo=io.portraits.has(r.id);
    const line=photo?btn(parent,'',()=>io.showPortrait(r),'castPerson'):el(parent,'span','','castPerson');
    if(photo)line.setAttribute('aria-label','查看'+r.name+'的立绘'+(note?' · '+note:''));
    face(line,r,photo?line:null);
    const label=el(line,'span','','castCaption');
    el(label,'strong',r.name);
    if(note)el(label,'small',note);
  }
  function ownRoles(s){return s.roster.filter(r=>r.seat===s.seatNumber)}
  function recallCast(parent,s){
    if(!io.portraits.size)return;
    const row=el(parent,'div','','recallCast');
    for(const r of ownRoles(s))castEntry(row,r);
    return row;
  }
  function seatCast(s){
    const panel=$('seatPortraits'),list=$('castRoster');
    if(!io.portraits.size||s.phase==='assign'){
      if(castKey){castKey='';panel.replaceChildren();list.replaceChildren()}
      panel.hidden=true;$('roleName').hidden=false;return;
    }
    const mine=ownRoles(s);
    const signature=JSON.stringify([s.roster,s.seatNumber,s.members,[...io.portraits]]);
    if(s.phase!=='read'||s.round!==1)panel.classList.remove('unfolded');
    if(signature===castKey)return;
    castKey=signature;panel.replaceChildren();list.replaceChildren();
    const hasOwn=mine.some(r=>io.portraits.has(r.id));
    panel.hidden=!hasOwn;$('roleName').hidden=hasOwn;
    if(hasOwn){
      // The initial card is inline. It never captures focus or blocks play.
      const key='rx.cast.'+(io.room||location.port)+'.'+s.seatNumber;
      let first=s.phase==='read'&&s.round===1&&!$('secret').hidden;
      try{
        const store=io.room?localStorage:sessionStorage;
        first=first&&!store.getItem(key);store.setItem(key,'1');
      }catch{}
      panel.classList.toggle('unfolded',first);
      const faces=el(panel,'div','','seatFaces');
      for(const r of mine)castEntry(faces,r);
      btn(panel,'收起身份卡',()=>panel.classList.remove('unfolded'),'castFold');
      btn(panel,'查看身份卡',()=>{
        const body=slip('仅你可见',state.role.name);
        recallCast(body,state);el(body,'p',state.role.brief);
        btn(body,'收好身份',()=>box.close(),'inkbtn');
      },'castInspect');
    }
    if(s.players>1){
      const roster=el(list,'details');
      el(roster,'summary','角色名册 · '+s.roster.length+' 人');
      for(const r of s.roster){
        const label=r.seat===s.seatNumber?'我':s.members?.[r.seat-1];
        castEntry(roster,r,r.seat+' 号'+(label?' · '+label:''));
      }
    }
    if(s.members)$('members')?.remove();
  }
  function dealRoles(s){
    const root=$('roles');
    if(!s.roster||s.phase!=='assign')return;
    root.replaceChildren();root.classList.add('portraits');
    root.classList.toggle('fixedCast',io.portraits.size>0);
    for(const [i,r] of s.roster.entries()){
      const can=s.available.some(c=>c.id===r.id);
      const mount=io.portraits.size?el(root,'div','','castMount'):root;
      const b=btn(mount,'',can?action('claim',{choice:r.id}):null,'castCard');
      if(!can)b.dataset.taken='1';
      if(r.seat===s.seatNumber)b.classList.add('mine');
      if(io.portraits.has(r.id)){
        const zoom=btn(mount,'↗',()=>io.showPortrait(r),'castZoom');
        zoom.hidden=true;zoom.setAttribute('aria-label','查看'+r.name+'的立绘');
        face(b,r,zoom);
      }else if(s.radio&&i<4)portrait(b,i);else el(b,'span',two(i+1),'castNo');
      const line=el(b,'span','','castLabel');
      const parts=r.name.split(' · ');
      el(line,'b',parts[0]);
      el(line,'small',r.seat?(r.seat===s.seatNumber?'我的角色':seat(r.seat)+' 已选'):(parts.slice(1).join(' · ')||'选择角色'));
      b.setAttribute('aria-label',r.name);
    }
    if(!s.available.length)el(root,'p','等其他玩家选好角色，就可以继续了。','castWait');
  }
  function diceFace(target,number,sides){
    const face=el(target,'span','','dieFace');
    if(sides!==6){face.textContent=number;return}
    const pos=[[4],[0,8],[0,4,8],[0,2,6,8],[0,2,4,6,8],[0,2,3,5,6,8]];
    for(const point of pos[number-1]){
      const dot=el(face,'i');dot.style.gridArea=(Math.floor(point/3)+1)+'/'+(point%3+1);
      if(number===1||number===4)dot.classList.add('redPip');
    }
  }
  function table(s,prev){
    const center=$('tabletop'),hand=$('hand'),tools=$('tableTools');
    for(const p of [center,hand,tools])p.replaceChildren();
    const b=s.board;
    if(b){
      const area=el(center,'div','','playArea');
      if(b.remaining||b.hand.length||b.public.length||b.minimum){
        const tray=el(area,'section','','tray');
        const row=el(tray,'div','','fan');
        const count=Math.min(b.remaining,5);
        for(let j=0;j<count;j++){
          const playable=b.canDraw&&!s.committed;
          const card=btn(row,'',playable?action('draw',{choice:j}):null,'drawCard'+(playable?' tableAction':''));
          const offset=j-(count-1)/2;
          card.setAttribute('aria-label','抽取第 '+(j+1)+' 张证物');
          card.style.setProperty('--r',offset*7+'deg');
          card.style.setProperty('--y',Math.pow(offset,2)*4+'px');
        }
        if(!count)el(row,'span','证物已抽完','emptyStock');
        el(tray,'small',(b.canDraw?'点击抽牌':'证物牌堆')+'　·　余 '+b.remaining+' 张');
      }
      if(b.die){
        const wrap=el(area,'section','','dieTray');
        const previous=prev?.board?.rolls[s.seatNumber-1],value=b.rolls[s.seatNumber-1];
        const enabled=!s.committed&&!value;
        const die=btn(wrap,'',enabled?action('roll'):null,'dieButton'+(enabled?' tableAction':''));
        die.setAttribute('aria-label',value?'掷出了 '+value+' 点':'掷骰');
        const cube=el(die,'span','','cube');
        const top=value||Math.min(5,b.die.sides);
        for(let face=0;face<6;face++)diceFace(cube,((top-1+face)%b.die.sides)+1,b.die.sides);
        if(value&&previous!==value)cube.classList.add('rolling');
        el(wrap,'small',value?('掷出 '+value+' 点 · '+(value>=b.die.target?'命中':'未中')):('掷骰 · '+b.die.target+' 点及以上命中'));
      }
      const live=el(center,'div','','wire');
      el(live,'span','现场','onAir');
      el(live,'span',b.log.at(-1)||'等待第一位调查员行动。');
      btn(live,'记录',()=>{
        const p=slip('桌面记录','本幕动态');
        el(p,'p',b.log.join('\n')||'这一幕还没人行动。');
        if(b.die)el(p,'p',b.rolls.map((x,i)=>seat(i+1)+'　'+(x?x+' 点':'待掷骰')).join('\n'));
      });
      const points=el(hand,'div','','energy');
      el(points,'small','行动点');
      for(let j=0;j<Math.min(12,b.points);j++)el(points,'i');el(points,'strong',String(b.points));
      if(b.skills.length){
        const skills=el(hand,'div','','skillRack');
        const costs={bonus:'补充 1 点',listen:'消耗 1 点',reroll:'消耗 1 点 · 重掷'};
        for(const k of b.skills){
          const c=btn(skills,k.label,k.enabled?action('skill',{choice:k.role}):null,'skillUse'+(k.enabled?' tableAction':''));
          el(c,'small',k.used?'已使用':k.effect==='reroll'&&!b.rolls[s.seatNumber-1]?'先掷骰':costs[k.effect]);
        }
      }
      if(b.offer){
        const o=b.offer,bar=el(hand,'div','','offer');
        el(bar,'strong',o.sent?'等待'+seat(o.peer)+'确认':seat(o.peer)+'想与你交换证物');
        if(!o.sent){
          el(bar,'small','选一张牌交换，换完才能看到对方的牌。');
          for(const x of b.hand)btn(bar,'交出「'+x.title+'」',action('accept',{choice:x.id}),'tableAction acceptTrade');
        }
        btn(bar,o.sent?'撤回交换':'拒绝交换',action('decline'),'tableAction cancelTrade');
      }
      if(b.question)btn(tools,'陈述推理',statement,'toolLink');
    }
    const boards=[...(s.archive||[]),...(b?[b]:[])];
    const owned=boards.flatMap(board=>board.hand.map(x=>({card:x,live:board===b})));
    if(boards.length){
      title(hand,'我的证物  /  '+two(owned.length));
      const stack=el(hand,'div','','myCards');
      if(!owned.length)el(stack,'small','抽到的私牌会收在这里。');
      for(const [idx,item] of owned.entries()){
        const c=btn(stack,'',()=>showCard(item.card,item.live),'myCard');
        el(c,'em',two(idx+1));el(c,'span',item.card.title);el(c,'b','›');
      }
      const rack=el(center,'div','','publicShelf');
      for(const board of boards){
        for(const r of board.rewards)info(hand,r.title,r.text,'noteDetail');
        for(const r of [...board.public,...board.events]){
          const chip=btn(rack,r.title,()=>{
            const p=slip('全桌可见 · 第 '+board.round+' 幕',r.title,r.text);
            btn(p,'放回桌面',()=>box.close(),'inkbtn');
          },'publicNote');
          chip.title='查看公开线索 · '+r.title;
        }
      }
      if(rack.childElementCount)rack.prepend(el(document.createDocumentFragment(),'small','公开线索'));
      else rack.remove();
    }
    $('gameInfo').classList.toggle('compact',Boolean(b&&!s.search&&!s.hints.length&&s.questions.length<=1));
    $('round').parentNode.querySelector('.minute')?.remove();
    if(b&&s.minutes){
      $('gameInfo').querySelector('.rxMark')?.classList.add('boardTime');
      el($('round').parentNode,'span',s.minutes+' 分钟','minute');
    }
    if(s.phase==='vote'){
      const voteRule=s.voting==='plurality'?'票数最高的一项胜出。最高票并列时再投一次。':'所有人选同一项才通过。意见不一时再投一次。';
      el(center,'p','匿名投票 · '+voteRule+'第二轮仍未选出结果，就进入分歧结局。','voteRule');
    }
    if(s.phase==='assign')return;
    if(s.phase!=='end'){
      if(s.decision)btn(tools,'选择行动',()=>$('ballot').scrollIntoView({block:'center'}),'toolLink');
      btn(tools,'我的资料',()=>{
        const privatePane=$('secret');
        if(privatePane.hidden) $('toggle').click();
        if(matchMedia('(max-width:900px)').matches)privatePane.scrollIntoView({block:'start'});
        else{const side=privatePane.closest('aside');side.scrollTop=0;side.classList.remove('lit');void side.offsetWidth;side.classList.add('lit')}
      },'toolLink');
      if(s.history?.length)btn(tools,'回顾',()=>{
        const p=slip('前情回顾','之前的剧情');
        recallCast(p,s);
        s.history.forEach((a,i)=>{
          const outcome=s.trail?.find(x=>x.act===i+1);
          const hints=(s.echo||[]).filter(x=>x.act===i+1).map(x=>'后续线索 · '+x.text);
          info(p,a.title,[a.text,...a.questions,...a.hints,...hints,...(outcome?[outcome.label+' · '+outcome.text]:[])].join('\n'));
        });
      },'toolLink');
    }
    if(s.phase==='read'&&s.roster&&!io.portraits.size&&(!prev||prev.phase==='assign')&&s.round===1){
      const key='rx.intro.'+io.token;
      let seen=false;try{seen=sessionStorage.getItem(key);sessionStorage.setItem(key,'1')}catch{}
      if(!seen){
        const p=slip('仅你可见',s.role.name,s.role.brief);
        const mine=s.roster.findIndex(r=>r.seat===s.seatNumber);
        if(s.radio&&mine>=0)p.prepend(portrait(p,mine));
        btn(p,'收好身份',()=>box.close(),'inkbtn').id='takeRole';return;
      }
    }
    if(!b||!prev?.board||prev.round!==s.round||$('secret').hidden)return;
    const extra=b.hand.find(c=>!prev.board.hand.some(d=>d.id===c.id));
    if(extra){showCard(extra,true,true);return}
    if(b.rewards.length>prev.board.rewards.length){
      const last=b.rewards.at(-1);
      const p=slip('仅你可见',last.title,last.text);
      if(b.rewards.length>prev.board.rewards.length+1)el(p,'p',b.rewards.at(-2).text);
      btn(p,'记下了',()=>box.close(),'inkbtn');
    }
  }
  function statement(){
    const p=slip('推理陈述','你的判断',state.board.question);
    const field=el(p,'textarea');field.maxLength=1200;field.rows=4;field.placeholder='写下你认为最有力的依据…';
    const k='rx.statement.'+io.token+'.'+state.round;
    try{field.value=sessionStorage.getItem(k)||''}catch{}
    field.oninput=()=>{try{sessionStorage.setItem(k,field.value)}catch{}};
    if(!state.dm){
      el(p,'small','陈述只保存在这个标签页里。本局没开 AI 主持，你可以读给同伴听，一起核对。');
      btn(p,'收好陈述',()=>box.close(),'inkbtn');return;
    }
    el(p,'small','请 AI 核对时，问题、本幕公开剧情和你的陈述会发给 '+state.dm+'。这可能产生费用，不会自动推进剧情。');
    const out=el(p,'p');out.setAttribute('role','status');
    const send=btn(p,'请 AI 主持核对',async()=>{
      if(replying||!field.value.trim())return;
      if(!confirm('同意发送以上内容，并接受本次可能产生的费用吗？'))return;
      replying=true;send.disabled=true;out.textContent='正在核对…';
      try{
        const res=await fetch('/advice',{method:'POST',headers:{Authorization:'Bearer '+io.token,'Content-Type':'application/json'},body:JSON.stringify({statement:field.value,version:state.version,consent:true}),credentials:'omit',redirect:'error'});
        const v=await res.json();out.textContent=res.ok?v.advice:v.error;
      }catch{out.textContent='暂时联系不上 AI，未自动重试。你可以继续和同伴讨论。'}
      finally{replying=false;send.disabled=false}
    },'inkbtn');
  }
  function cues(s){
    const data=s.cue;
    if(!data)return;
    const t=$('tabletop');
    if(data.turn!==null){
      const own=data.turn===s.seatNumber;
      title(t,own?'轮到你调查 · 不能查自己的线索':'轮到'+seat(data.turn)+'调查');
      const row=el(t,'div','','rxTools');
      for(const x of data.places){
        const b=btn(row,x.label,x.allowed?action('inspect',{choice:x.choice}):null,'rxSoft'+(x.allowed?' tableAction':''));
        if(!x.allowed)b.title=own?'不能调查自己的线索':'还没轮到你';
      }
    }
    for(const x of data.evidence)info(t,'第 '+x.round+' 幕 · '+x.label+' · '+seat(x.seat)+'调查',x.text,'noteDetail');
    if(data.pending.length)el(t,'p','读到剧本指定的台词时，去「我的材料」出示本轮密证。','voteRule');
    for(const k of data.pending){
      const panel=[...$('privatePapers').querySelectorAll('details')].find(p=>p.dataset.ref===k);
      if(panel)btn(panel,'按台词向全桌出示',()=>{
        if(confirm('已经读到这句台词了吗？出示后，所有人都能看到这份材料。'))action('present',{choice:k})();
      },'rxSoft tableAction');
    }
    if(data.accuse){
      $('ballot').querySelector('legend').textContent=data.accuse.question;
      el(t,'p',data.accuse.named?'等大家都提交后，每个人的指认都会公开。请准备好说说你的理由。':'每人一票，提交后不能改。等大家投完，只公布票数。','voteRule');
    }
    for(const record of data.records){
      title(t,'第 '+record.round+' 幕 · '+record.question);
      el(t,'p',record.totals.map(v=>v.name+' '+v.count+' 票').join('　'),'voteRule');
      if(record.statements.length)el(t,'p',record.statements.map(v=>seat(v.seat)+' → '+v.name).join('　'),'prose');
    }
  }
  function update(s,prev,context){
    state=s;io=context;
    document.body.dataset.phase=s.phase;
    document.body.classList.toggle('stationGame',!!s.radio);
    document.body.classList.toggle('tableGame',!!s.roster);
    if(box?.open&&prev&&s.version!==prev.version&&['个人证物','新证物'].includes(box.dataset.type)){
      const card=s.board?.hand.find(c=>c.id===box.dataset.card);
      if(card&&!$('secret').hidden)showCard(card,true);
      else conceal();
    }
    if(context.transition){conceal();$('reading').querySelector('article').scrollTop=0;document.querySelector('aside').scrollTop=0}
    dealRoles(s);seatCast(s);table(s,prev);cues(s);
    const history=$('past').querySelector('details');
    if(history&&io.portraits.size){
      history.querySelector('summary').after(recallCast(history,s));
    }
    if(s.phase==='vote')$('ballot').querySelector('legend').textContent='请秘密投票';
    if(s.phase==='end')$('actions').hidden=true;
    if(s.role&&s.radio&&!io.portraits.size&&s.phase!=='assign'){
      const idx=s.roster.findIndex(r=>r.seat===s.seatNumber);
      if(idx>=0){
        const name=$('roleName');name.replaceChildren();portrait(name,idx);
        const group=el(name,'span','','roleNames');
        for(const r of s.roster)if(r.seat===s.seatNumber)el(group,'span',r.name);
      }
    }
  }
  return {clear,conceal,update};
})();
