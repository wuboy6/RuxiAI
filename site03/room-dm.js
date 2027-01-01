// Site-only companion. The original desk owns all progression and needs no companion events.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const code = location.pathname.split('/').at(-1);
  const token = localStorage.getItem('rx3.seat.' + code);
  if (!token || !$('secret')) return;
  function el(parent,tag,text='',cls=''){
    const item=document.createElement(tag);
    if(cls)item.className=cls;
    if(text)item.textContent=text;
    if(parent)parent.append(item);
    return item;
  }
  const shared=el(null,'section','','rxHost'), personal=el(null,'section','','rxHost rxPersonal');
  shared.id='dmTable';personal.id='dmMine';
  $('sceneText').after(shared);$('brief').after(personal);
  const stateful=new Map();
  let state=null, busy=false, seq=0, poll=0, disposed=false;
  const phaseKey=v=>v.act+'-'+v.phase;
  function btn(p,label,fn,primary=false){
    const b=el(p,'button',label,primary?'dmPrimary':'dmLink');
    b.type='button';b.onclick=fn;return b;
  }
  function check(p,label){
    const l=el(p,'label','','dmCheck'),field=el(l,'input');
    field.type='checkbox';el(l,'span',label);return field;
  }
  function disclosure(p,label,open=false){
    const d=el(p,'details');d.open=open;el(d,'summary',label);return d;
  }
  function note(p,text){return el(p,'div',text,'dmNote')}
  function status(p){
    const s=el(p,'div','','dmStatus');s.setAttribute('role','status');return s;
  }
  function showPrivate(){
    if($('secret').hidden)$('toggle').click();
    const next=personal.querySelector('details[data-active]');
    if(next)next.open=true;
    (next||personal).scrollIntoView({behavior:'auto',block:'center'});
  }
  function displayShared(v){
    shared.replaceChildren();
    const available=v.mine.filter(x=>!x.saved&&x.act===v.act).length;
    if(!v.table.length&&!v.public.length&&!(v.active&&available)&&!v.meter?.sent)return;
    const band=el(shared,'div','','dmHeading');
    el(band,'span','主持人');
    if(v.active&&available)btn(band,'我的问答 · '+available,showPrivate);
    for(const row of v.table){
      const p=row.trigger==='request'?disclosure(shared,'请主持人提问'):shared;
      if(row.trigger==='before_ready')note(p,'结束这一幕前');
      el(p,'p',row.line,'dmVoice');
      if(v.provider&&v.active&&row.canAsk&&!row.asked&&v.budget){
        const s=status(p);
        btn(p,'请 AI 选一个追问',()=>{
          if(confirm('要请 '+v.provider+' 选一个追问吗？会发送本题、候选追问，以及玩家同意供 AI 使用的公开发言和对应角色。每题只能请求一次，可能产生费用。'))
            send({op:'table',node:row.id,act:v.act,role:'table',consent:true},s);
        });
      }else if(row.asked)note(p,row.selected?'AI 已选好追问。':'继续用剧本里的问题，这一题不会再请求 AI。');
    }
    if(v.public.length){
      const archive=disclosure(shared,'全桌纪要 · '+v.public.length+' 条',$('dmTable').dataset.open==='yes');
      archive.ontoggle=()=>{shared.dataset.open=archive.open?'yes':'no'};
      for(const x of v.public){
        note(archive,'第 '+x.act+' 幕　'+x.name+' · 本人同意公开');
        el(archive,'p',x.text,'dmQuote');
      }
    }
    if(v.meter?.sent){
      const m=v.meter;
      const usage=disclosure(shared,'本局 AI 用量 · '+m.sent+' 次请求');
      note(usage,'本局主持问答最多可调用 AI '+m.limit+' 次。已收到 '+m.reported+' 次用量记录。');
      if(m.reported)note(usage,'输入 '+m.input+' · 输出 '+m.output+' · 共 '+(m.input+m.output)+' Token');
      if(m.reported<m.sent)note(usage,'没有返回用量的请求未计入总数，仍可能产生费用。');
    }
  }
  function displayPrivate(v){
    const previous=new Set([...personal.querySelectorAll('details[open]')].map(x=>x.dataset.key));
    personal.replaceChildren();
    const active=v.mine.filter(x=>!x.saved&&v.active), saved=v.mine.filter(x=>x.saved);
    if(!active.length&&!saved.length)return;
    el(personal,'div',active.length?'与主持人私聊':'我的问答','dmHeading');
    if(active.length)note(personal,'可以跳过。回答会保存在主持设备上，游戏里只有你能看到。');
    for(const [index,x] of active.entries()){
      const key=x.id+'.'+x.role, draft=stateful.get(key)||{note:'',publish:false,ai:false};
      stateful.set(key,draft);
      const label={before_ready:'确认前',request:'展开问答',enter:'本幕'}[x.trigger];
      const d=disclosure(personal,x.name+' · '+label,(x.trigger!=='request'&&index===0)||previous.has(key)||x.asked);
      d.dataset.key=key;d.dataset.active='yes';
      for(const a of x.prior){
        note(d,'第 '+a.act+' 幕 · 你的记录');
        el(d,'p',a.note||'已跳过','dmQuote');
      }
      el(d,'p',x.question,'dmVoice');
      const field=el(d,'textarea');field.rows=3;field.maxLength=400;field.value=draft.note;
      field.setAttribute('aria-label',x.name+'的私密回答');
      field.placeholder='你怎么想？哪条线索让你这么判断？';
      const feedback=status(d);
      const payload={node:x.id,role:x.role,act:v.act};
      const answer=()=>field.value.trim().replace(/[\r\n\t]+/g,' ');
      if(x.pick==='followup')el(d,'p',x.extra,'dmQuote');
      else if(x.asked)note(d,x.pick==='finish'?'这次先记到这里。':'没收到可用的回复。你可以保存回答，也可以跳过。');
      else if(x.extra){
        if(v.provider&&v.budget){
          btn(d,'请 AI 判断是否追问',()=>{
            if(!field.value.trim()){feedback.textContent='先写下你的想法。';field.focus();return}
            const memo=x.prior.length?'，以及上面列出的 '+x.prior.length+' 条个人记录':'';
            if(confirm('要把本题、候选追问、你的回答'+memo+'发给 '+v.provider+' 吗？每题只能请求一次，可能产生费用。失败后不会自动重试。'))
              send({...payload,op:'ask',note:answer(),consent:true},feedback);
          });
        }
        const hint=disclosure(d,'自己看看追问');
        el(hint,'p',x.extra,'dmQuote');
      }
      let publish,allow;
      if(x.release){
        publish=check(d,'用角色名向全桌公开下面这句话');
        el(d,'p',x.release,'dmQuote');
        if(v.provider)allow=check(d,'允许 AI 为全桌选题时使用这句话');
      }
      const controls=el(d,'div','','dmButtons');
      const save=btn(controls,'仅自己保存',()=>{
        if(!field.value.trim()){feedback.textContent='写下回答，或点「跳过」。';field.focus();return}
        send({...payload,op:'record',note:answer(),release:publish?.checked?x.release:null,shareAI:!!allow?.checked},feedback);
      },true);
      btn(controls,'跳过',()=>send({...payload,op:'record',note:'',release:null,shareAI:false},feedback));
      const update=()=>{
        draft.note=field.value;
        draft.publish=!!publish?.checked;
        if(allow){
          allow.disabled=!draft.publish;
          if(allow.disabled)allow.checked=false;
          allow.parentElement.hidden=allow.disabled;
          draft.ai=allow.checked;
        }
        save.textContent=draft.publish?'保存并公开原句':'仅自己保存';
      };
      if(publish){publish.checked=draft.publish;publish.onchange=update}
      if(allow){allow.checked=draft.ai;allow.onchange=update}
      field.oninput=update;update();
    }
    if(saved.length){
      const history=disclosure(personal,'我的记录 · '+saved.length,previous.has('history'));
      history.dataset.key='history';
      for(const x of saved.slice().reverse()){
        stateful.delete(x.id+'.'+x.role);
        note(history,'第 '+x.act+' 幕　'+x.name);
        el(history,'p',x.question,'dmVoice');
        el(history,'p',x.saved.note||'本题已跳过','dmQuote');
        if(x.pick==='followup')note(history,'追问　'+x.extra);
        if(x.saved.release)note(history,'已同意公开　'+x.saved.release);
      }
    }
  }
  function render(v){
    if(disposed||state&&v.revision<state.revision)return;
    const moved=!state||phaseKey(v)!==phaseKey(state);
    if(moved)stateful.clear();
    const changed=moved||v.active!==state.active||v.provider!==state.provider;
    if(changed||JSON.stringify(v.meter)!==JSON.stringify(state.meter)||JSON.stringify(v.table)!==JSON.stringify(state.table)||JSON.stringify(v.public)!==JSON.stringify(state.public)
        ||JSON.stringify(state.mine)!==JSON.stringify(v.mine))displayShared(v);
    if(changed||JSON.stringify(v.mine)!==JSON.stringify(state.mine)||(!v.budget&&state.budget))displayPrivate(v);
    state=v;
  }
  async function request(data){
    const h={Authorization:'Bearer '+token};
    if(data)h['Content-Type']='application/json';
    const c=new AbortController(),timer=setTimeout(()=>c.abort(),data?27000:7000);
    try{
      const r=await fetch('/companion',{method:data?'POST':'GET',headers:h,body:data?JSON.stringify(data):undefined,
        credentials:'omit',redirect:'error',cache:'no-store',signal:c.signal});
      const result=await r.json();
      if(!r.ok)throw Error(result.error||'暂时读不到问答记录，请稍后重试。');
      return result;
    }finally{clearTimeout(timer)}
  }
  async function send(data,message){
    if(busy)return;
    busy=true;const id=++seq;
    const controls=[...document.querySelectorAll('.rxHost button:not(:disabled),.rxHost textarea:not(:disabled),.rxHost input:not(:disabled)')];
    controls.forEach(control=>{control.disabled=true});
    message.closest('.rxHost').setAttribute('aria-busy','true');
    message.textContent=data.op==='record'?'正在保存…':'正在等 AI 回复，你可以继续游戏。';
    try{
      const v=await request(data);
      if(id===seq){message.textContent='';render(v)}
    }catch(e){
      message.textContent=e.name==='AbortError'?'等待超时，未自动重试。':e.message;
    }finally{
      controls.forEach(control=>{control.disabled=false});
      shared.removeAttribute('aria-busy');personal.removeAttribute('aria-busy');
      busy=false;refresh();
    }
  }
  async function refresh(){
    clearTimeout(poll);
    if(disposed)return;
    if(!busy&&!document.hidden&&!$('desk').hidden){
      const id=++seq;
      try{const v=await request();if(id===seq)render(v)}catch{/* The base desk stays usable. */}
    }
    clearTimeout(poll);
    if(!disposed)poll=setTimeout(refresh,4000);
  }
  function reset(){
    ++seq;shared.replaceChildren();personal.replaceChildren();stateful.clear();state=null;
    if(!$('desk').hidden)refresh();
  }
  new MutationObserver(reset).observe($('round'),{subtree:true,characterData:true,childList:true});
  new MutationObserver(reset).observe($('desk'),{attributes:true,attributeFilter:['hidden']});
  document.addEventListener('visibilitychange',refresh);
  window.addEventListener('pagehide',()=>{disposed=true;clearTimeout(poll)});
  window.addEventListener('pageshow',()=>{disposed=false;refresh()});
  refresh();
})();
