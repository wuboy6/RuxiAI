'use strict';
const $=id=>document.getElementById(id);
const key=code=>'rx3.seat.'+code;
const base=code=>'rx3.room.'+code;
const two=i=>String(i).padStart(2,'0');
const set=(id,value)=>{if($(id).textContent!==value)$(id).textContent=value};
const show=(id,on)=>$(id).hidden=!on;
const modal=$('modal'),content=$('content');
let items=[],at=0,host=false,lan=false,skipped=0,qr='',toastTimer,tick,access='',last='';
function el(parent,tag,text,cls){
  const node=document.createElement(tag);
  if(text)node.textContent=text;
  if(cls)node.className=cls;
  parent.append(node);return node;
}
function button(parent,text,fn,cls){
  const b=el(parent,'button',text,cls);b.type='button';b.onclick=fn;return b;
}
function move(hash=''){if(location.hash===hash)location.reload();else location.assign('/'+hash)}
function toast(message){set('toast',message);show('toast',true);clearTimeout(toastTimer);toastTimer=setTimeout(()=>show('toast',false),3300)}
function warn(e){if(modal.open)set('error',e.message);else toast(e.message)}
async function api(url,data,token){
  const options={cache:'no-store',credentials:'omit',redirect:'error',headers:{}};
  if(token)options.headers.Authorization='Bearer '+token;
  if(data){
    options.method='POST';
    options.headers['Content-Type']=data instanceof File?'application/octet-stream':'application/json';
    options.body=data instanceof File?data:JSON.stringify(data);
  }
  const c=new AbortController(),timer=setTimeout(()=>c.abort(),data instanceof File?120000:8500);
  try{
    const r=await fetch(url,{...options,signal:c.signal});
    if(r.ok&&url==='/invite')return await r.blob();
    const body=await r.json();
    if(!r.ok)throw Object.assign(new Error(body.error),{status:r.status});
    return body;
  }catch(e){if(e.status)throw e;throw new Error('连不上房主的设备。请检查网络，确认剧本库还开着。')}
  finally{clearTimeout(timer)}
}
function panel(title){
  content.replaceChildren();set('error','');el(content,'h2',title);
  if(!modal.open)modal.showModal();
}
function formPanel(title,desc,caption,fn){
  panel(title);el(content,'p',desc);
  const form=el(content,'form'),ok=el(content,'button',caption,'main');
  ok.onclick=()=>form.requestSubmit();
  form.onsubmit=async event=>{
    event.preventDefault();if(ok.disabled)return;
    ok.disabled=true;set('error','');
    try{await fn()}catch(e){warn(e)}finally{ok.disabled=false}
  };
  return form;
}
function field(form,caption,name,value,max){
  const input=el(el(form,'label',caption),'input');
  input.name=name;input.id=name;input.required=true;input.maxLength=max;input.value=value;
  input.autocomplete='off';return input;
}
function remember(code,token,title){
  localStorage.setItem(key(code),token);
  localStorage.setItem(base(code),JSON.stringify({title,time:Date.now()}));
}
function forget(code){
  localStorage.removeItem('ruxi-notes-'+localStorage.getItem(key(code)));
  localStorage.removeItem(key(code));localStorage.removeItem(base(code));
}
function saved(){
  return Object.keys(localStorage).filter(k=>/^rx3\.seat\.[A-Z2-9]{10}$/.test(k)).map(k=>{
    const code=k.slice(-10);
    try{return {code,...JSON.parse(localStorage.getItem(base(code))||'{}')}}catch{return {code}}
  }).sort((a,b)=>(b.time||0)-(a.time||0));
}
async function rooms(){
  panel('我的房间');
  const list=saved();el(content,'p',list.length?'选一个房间，回到你上次的位置。':'这个浏览器里还没有房间记录。');
  for(const {code,title} of list){
    const row=button(content,'',()=>move('#room='+code),'roomLink');
    const body=el(row,'div',title||'游戏房间');const caption=el(body,'small',code);
    el(row,'span','→');
    api('/lobby',null,localStorage.getItem(key(code))).then(d=>{
      caption.textContent=code+' · '+(d.phase==='end'?'已结案':d.started?'第 '+d.round+' 幕':'等待开局');
    }).catch(e=>{
      if(e.status===401||e.status===410){forget(code);row.remove();set('number',saved().length||'');if(!content.querySelector('.roomLink'))content.querySelector('p').textContent='暂时没有可以继续的房间。'}
    });
  }
  button(content,'加入房间',()=>join(),'main');
}
function nickname(form){return field(form,'你的昵称','name',localStorage.getItem('rx3.name')||'',18)}
function arrive(d,title,name){
  remember(d.code,d.token,title);
  localStorage.setItem('rx3.name',name.trim());
  modal.close();move('#room='+d.code);
}
let availableModel='';
function create(){
  if(!items.length)return tools();
  const book=items[at];
  const form=formPanel('创建房间',book.title,'确认开房',async()=>{
    const d=await api('/create',{digest:book.digest,players:Number(sel.value),name:input.value,
      hosting:mode?.value||'off',companion:book.companion});
    arrive(d,book.title,input.value);
  });
  const input=nickname(form);
  const sel=el(el(form,'label','玩家人数（含你自己）'),'select');sel.id='capacity';
  for(const n of book.players){const option=el(sel,'option',n+' 人');option.value=n;if(n===2)option.selected=true}
  let mode;
  if(book.companion){
    mode=el(el(form,'label','主持方式'),'select');mode.id='hosting';
    el(mode,'option','原版 · 按剧本进行').value='off';
    el(mode,'option','本地主持 · 无需联网').value='local';
    if(availableModel)el(mode,'option','AI 辅助 · 每次先确认').value='ai';
    const info=el(form,'p','','hostingInfo');
    mode.onchange=()=>{info.textContent=mode.value==='ai'?'可以请 '+availableModel+' 挑选追问。每次发送前都要先确认，可能产生费用。':
      mode.value==='local'?'你可以回答主持人的问题，也可以跳过。只有你同意公开的台词才会出现在全桌纪要里。':'按原剧本玩，跳过主持问答。'};
    mode.onchange();
  }
  el(form,'p',lan?'开房后，同一局域网里的朋友可以扫码加入。':'这局只能在本机玩。多人试玩请用不同的浏览器。普通标签页会共用同一个座位。').style.marginTop='12px';
  input.focus();
}
function join(code=''){
  const form=formPanel('加入房间','请输入房主发来的 10 位邀请码。','确认入座',async()=>{
    const id=entry.value.toUpperCase().replace(/[-\s]/g,'');
    if(!/^[A-HJ-NP-Z2-9]{10}$/.test(id))throw new Error('邀请码应为 10 位，请检查字母和数字。');
    if(localStorage.getItem(key(id)))return move('#room='+id);
    const pending='rx3.pending.'+id;
    const nonce=sessionStorage.getItem(pending)||Array.from(crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,'0')).join('');
    sessionStorage.setItem(pending,nonce);
    const d=await api('/join',{code:id,name:input.value,nonce});
    sessionStorage.removeItem(pending);
    sessionStorage.setItem('rx3.arriving.'+d.code,'1');
    arrive(d,'游戏房间',input.value);
  });
  const entry=field(form,'邀请码','inviteCode',code,14);entry.autocapitalize='characters';
  const input=nickname(form);(code?input:entry).focus();
}
function tools(){
  if(!host)return;
  panel('导入剧本');
  el(content,'p','选择一个或多个 RuxiPack 剧本包（.ruxipack）。如果有主持方案（.ruxidm），可以一起选，剧本库会自动配对。请只导入有权使用的作品。');
  const upload=el(content,'input');upload.type='file';upload.accept='.ruxipack,.ruxidm';upload.id='file';upload.multiple=true;
  const feedback=el(content,'p','','importResult');feedback.setAttribute('role','status');
  upload.onchange=()=>{feedback.textContent=upload.files.length?'已选择 '+upload.files.length+' 个文件':''};
  const ok=button(content,'导入剧本',async()=>{
    const isPlan=f=>f.name.toLowerCase().endsWith('.ruxidm');
    const files=Array.from(upload.files).sort((a,b)=>Number(isPlan(a))-Number(isPlan(b)));
    if(!files.length)return set('error','请先选择剧本包或主持方案。');
    const known=new Set(items.map(x=>x.digest)),failed=[];
    let added=0,dupes=0,plans=0,selected;
    upload.disabled=ok.disabled=true;set('error','');
    try{
      for(const [i,f] of files.entries()){
        feedback.textContent='正在检查 '+(i+1)+' / '+files.length+' · '+f.name;
        if(isPlan(f)){
          if(!f.size||f.size>1024*1024){failed.push(f.name+' · 请选择不超过 1 MiB 的主持方案');continue}
          try{
            const d=await api('/install-dm',f);selected??=d.digest;
            if(d.existing)dupes++;else plans++;
          }catch(e){failed.push(f.name+' · '+e.message)}
          continue;
        }
        if(!f.name.toLowerCase().endsWith('.ruxipack')||f.size>160*1024*1024||!f.size){failed.push(f.name+' · 请选择不超过 160 MiB 的 .ruxipack 文件');continue}
        try{
          const item=await api('/install',f);
          if(known.has(item.digest)){dupes++;continue}
          known.add(item.digest);selected??=item.digest;added++;
        }catch(e){failed.push(f.name+' · '+e.message)}
      }
      if(selected)await load(selected);
      const unit=files.some(isPlan)?' 份':' 本';
      const report='新增 '+added+' 本'+(plans?' · 配对 '+plans+' 份主持方案':'')+' · 已有 '+dupes+unit+' · 失败 '+failed.length+unit;
      feedback.textContent=report;
      if(failed.length)set('error',failed.join('\n'));else{modal.close();toast(report)}
    }catch(e){warn(e)}finally{upload.disabled=ok.disabled=false}
  },'main');
  el(content,'div','','line');
  button(content,'重新扫描本机剧本目录',async()=>{
    try{const d=await api('/rescan',{});await load();modal.close();if(!d.skippedPlans&&!skipped)toast('剧本库已刷新')}
    catch(e){warn(e)}
  },'link');
  if(skipped)el(content,'p','有 '+skipped+' 个文件打不开。请用命令行工具检查原始剧本包。');
}
const art=book=>book?.cover?'/cover/'+book.digest:'/'+(book?.theme||'post')+'.webp';
function people(p){return (p.length>1&&p.at(-1)-p[0]===p.length-1?p[0]+'–'+p.at(-1):p.join('、'))+' 人'}
function showArt(src){
  if($('art').getAttribute('src')===src)return;
  $('art').classList.remove('fade');$('art').onload=()=>$('art').classList.add('fade');$('art').src=src;
}
function pick(i){
  if(!items.length)return;
  at=(i+items.length)%items.length;
  const book=items[at];
  showArt(art(book));
  const title=$('title'),parts=book.title.split(' · ');
  title.replaceChildren();
  if(parts.length===2&&parts.every(Boolean)&&book.title.length>8){
    title.append(parts[0]);el(title,'small',parts[1],'partName');
  }else title.textContent=book.title;
  title.classList.toggle('long',book.title.length>6);
  const radio=book.theme==='radio'&&book.title==='午夜电台'&&book.cover;
  document.body.classList.toggle('station',radio);
  $('title').classList.toggle('lettered',radio);show('lettering',radio);
  set('edition',radio?'MIDNIGHT  RADIO　 ·　 1937':'入 戏 剧 场　 /　 NO. '+two(at+1));set('counter',two(at+1)+'  /  '+two(items.length));
  const p=book.players;
  set('players',people(p));show('duration',!!book.minutes);set('minutes','约 '+book.minutes+' 分钟');
  set('acts',book.acts+' 幕');set('mode',book.play);set('summary',book.summary);
  const list=$('books');
  Array.from(list.children).forEach((b,j)=>b.setAttribute('aria-current',String(at===j)));
  const b=list.children[at];
  if(b)list.scrollTo({left:b.offsetLeft-list.offsetLeft-(list.clientWidth-b.offsetWidth)/2,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  $('intro').classList.remove('arrive');void $('intro').offsetWidth;$('intro').classList.add('arrive');
}
async function load(digest){
  const d=await api('/library');
  host=d.host;items=d.items;skipped=d.skipped;lan=d.network;
  availableModel=d.ai||'';
  set('network',lan?'局域网':'仅本机');show('toolsBtn',host);show('libraryLink',host);
  show('studioLink',host);
  set('number',saved().length||'');
  const populated=host&&items.length;
  show('shelf',populated);show('meta',populated);show('create',host);
  $('books').replaceChildren();show('library',true);
  show('prev',items.length>1);show('next',items.length>1);
  $('create').querySelector('span').textContent=populated?'创建房间':'导入剧本';
  if(!populated){
    show('lettering',false);$('title').classList.remove('lettered');document.body.classList.remove('station');
    showArt('/post.webp');set('edition',host?'剧本库':'局域网组局');
    set('title',host?'添加第一部剧本':'入戏');
    set('summary',host?'导入 RuxiPack 剧本包（.ruxipack），就可以开房邀请朋友了。':'输入房主发来的邀请码。已经加入过？去「我的房间」继续。');
  }else{
    items.forEach((book,i)=>{
      const tile=button($('books'),'',()=>pick(i),'book');
      const sleeve=el(tile,'span','','sleeve');
      const img=el(sleeve,'img');img.alt='';img.loading='lazy';img.src=art(book);
      const copy=el(tile,'span','','bookCopy');
      const index=el(copy,'small','Nº '+two(i+1));el(index,'i','','bars');
      el(copy,'strong',book.title);el(copy,'span',people(book.players)+'　·　'+book.play);
      tile.title=book.title+' · 修订 '+book.revision;tile.setAttribute('aria-label',book.title);
    });
    pick(Math.max(0,items.findIndex(x=>x.digest===digest)));
  }
  if(skipped||d.skippedPlans)toast('已跳过 '+skipped+' 个无法读取的剧本包和 '+(d.skippedPlans||0)+' 份无法使用的主持方案。');
}
async function copy(value){
  try{await navigator.clipboard.writeText(value);toast('已复制')}
  catch{
    const input=el(document.body,'textarea');input.value=value;input.select();
    const done=document.execCommand('copy');input.remove();
    if(done)toast('已复制');else prompt('请复制邀请信息',value);
  }
}
function play(code){location.assign('/play/'+code)}
function manage(d,command){
  const close=command==='close';
  formPanel(close?'确定关闭房间？':'确定退出房间？',close?'所有人都会退出，本局存档将被删除。剧本仍保留在库里。':'开局前，你还可以用邀请码重新加入。',close?'确认关闭':'确认退出',async()=>{
    await api('/manage',{command},access);
    forget(d.code);location.replace('/');
  });
}
async function lobby(code){
  access=localStorage.getItem(key(code));
  if(!access){join(code);return}
  // The host can start between the join response and the first lobby fetch.
  const arriving='rx3.arriving.'+code;
  let wasWaiting=sessionStorage.getItem(arriving)==='1';
  sessionStorage.removeItem(arriving);
  const refresh=async()=>{
    try{
      const d=await api('/lobby',null,access);
      if(wasWaiting&&d.started){location.replace('/play/'+code);return}
      wasWaiting=!d.started;
      const status=JSON.stringify(d);
      if(status!==last){
        remember(code,access,d.title);
        last=status;
        document.body.classList.add('inroom');show('library',false);show('toolsBtn',false);show('lobby',true);
        const localBook=items.find(item=>item.title===d.title);if(localBook)showArt(art(localBook));
        show('studioLink',false);
        document.title=d.title+' · RuxiAI';
        $('libraryLink').classList.remove('here');
        set('roomTitle',d.title);set('roomKicker',d.started?'游戏房间':'等待入座');
        set('seatHeading','房间成员');
        const full=d.seats.every(Boolean),owner=d.me===0;
        set('occupied',d.seats.filter(Boolean).length+' / '+d.seats.length);
        $('seats').replaceChildren();
        d.seats.forEach((name,i)=>{
          const li=el($('seats'),'li');el(li,'b',two(i+1));el(li,'span',name||'等待入座',name?'':'muted');
          el(li,'small',[i===0?'房主':'',i===d.me?'我':''].filter(Boolean).join(' · '));
        });
        show('share',!!d.url);
        if(d.url){
          set('code',code.slice(0,5)+' '+code.slice(5));$('copyCode').onclick=()=>copy(code);
          $('copyLink').onclick=()=>copy(d.url);show('qr',lan);
          set('inviteTip',lan?'连上同一局域网，扫码加入。请勿公开分享邀请信息。':'仅限本机。请用另一个浏览器或独立的隐私窗口打开邀请链接。');
        }
        set('start',d.started?(d.phase==='end'?'查看复盘':'继续游戏'):owner?'开始游戏':'等待房主开局');
        $('start').disabled=!d.started&&(!owner||!full);
        $('start').onclick=async()=>{
          try{
            if(!d.started)await api('/manage',{command:'start'},access);
            play(code);
          }catch(e){warn(e)}
        };
        show('exit',owner||!d.started);
        set('exit',owner?'关闭房间':'退出房间');$('exit').onclick=()=>manage(d,owner?'close':'leave');
        set('roomTip',d.started?'进度会自动保存。下次请用这台设备上的同一个浏览器继续。':full?'人到齐了，房主可以点「开始游戏」。':'每人用自己的设备或浏览器加入。开局后不能换座。');
      }
      if(d.url&&lan&&!qr){
        qr=URL.createObjectURL(await api('/invite',null,access));$('qr').src=qr;
      }
      set('network',lan?'局域网':'仅本机');
    }catch(e){
      if([401,410].includes(e.status)){
        forget(code);sessionStorage.setItem('rx3.message',e.message);location.replace('/');return;
      }
      set('network','正在重连');
    }
    tick=setTimeout(refresh,1350);
  };
  refresh();
}
async function boot(){
  $('cancel').onclick=()=>modal.close();$('roomsBtn').onclick=rooms;$('joinBtn').onclick=()=>join();
  $('toolsBtn').onclick=tools;$('create').onclick=create;
  $('prev').onclick=()=>pick(at-1);$('next').onclick=()=>pick(at+1);
  window.addEventListener('keydown',e=>{
    if(modal.open||$('library').hidden)return;
    if(e.key==='ArrowRight'||e.key==='ArrowLeft')pick(at+(e.key==='ArrowRight'?1:-1));
  });
  window.addEventListener('hashchange',()=>location.reload());
  window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
  try{
    localStorage.setItem('rx3.ok','1');localStorage.removeItem('rx3.ok');
    await load();
    const message=sessionStorage.getItem('rx3.message');
    if(message){sessionStorage.removeItem('rx3.message');toast(message)}
    const hash=location.hash.match(/^#(room|join)=([A-Z2-9]{10})$/);
    if(hash){
      const code=hash[2];
      if(localStorage.getItem(key(code)))lobby(code);
      else join(code);
    }
  }catch(e){
    panel('暂时无法加载');el(content,'p',e.status?e.message:'请确认剧本库正在运行，并允许浏览器保存网站数据。');button(content,'重试',()=>location.reload(),'main');
  }
}
boot();
