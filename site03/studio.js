'use strict';
const $=id=>document.getElementById(id),nav=$('outline'),main=$('editor'),screen=$('screen'),dialog=$('dialog'),box=$('body');
const icons={
  stars:'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9zM19 1v7m-3.5-3.5h7',
  file:'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6M9 16h6',
  layers:'m3 7 9-5 9 5-9 5zM3 12l9 5 9-5M3 17l9 5 9-5',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  add:'M5 12h14M12 5v14',more:'m6 9 6 6 6-6',up:'m5 15 7-7 7 7',next:'m9 5 7 7-7 7',
  eye:'M2 12Q12-3 22 12 12 27 2 12M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  film:'M3 3h18v18H3zM7 3v18M17 3v18M3 9h4M3 15h4M17 9h4M17 15h4M7 12h10',
  role:'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2q0-8 14 0v2M16 4q6 4 0 8M18 15q4 1 4 6',
  art:'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M17 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',play:'M6 3l14 9-14 9z',
  cloud:'M7 18H6a4.5 4.5 0 0 1-1-9 7 7 0 0 1 13.5 1A4 4 0 0 1 18 18h-1M9 16l2 2 4-5',
  check:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M7 12l3 3 7-7',
  out:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  paper:'M3 6h7l2 2h9v12H3zM3 6V4h7l2 2h8v2',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2',
  hint:'M9 18c0-5-4-4-4-9a7 7 0 1 1 14 0c0 5-4 4-4 9zM10 21h4',
  chat:'M4 4h16v13H9l-5 4zM8 9h8M8 13h5', undo:'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  warn:'M12 3 2 21h20zM12 10v4m0 3v.5', close:'M5 5l14 14M19 5 5 19'
};
const icon=name=>{
  const node=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(node.namespaceURI,'path');
  node.setAttribute('viewBox','0 0 24 24');node.setAttribute('aria-hidden','true');p.setAttribute('d',icons[name]);node.append(p);return node;
};
const two=n=>String(n).padStart(2,'0'),id=()=> 'u'+Array.from(crypto.getRandomValues(new Uint8Array(7)),x=>x.toString(16).padStart(2,'0')).join('');
const num=(a,n)=>Math.max(0,Math.min(a.length-1,n));
const newPaper=(scope='table')=>({id:id(),scope,title:'',text:'',pages:[]});
const final=()=>({title:'复盘',text:'',handouts:[]});
let doc,meta,story,details,catalog,tab='acts',act=0,person='',size=0,focusFile='',page=1,picks=[],hints=0;
let dirty=false,saving=null,delay,peek=0,noticeTimer,failed=false,restoreFocus,activeRequest=0;
const current=()=>story.acts[act];
function el(parent,tag,text,cls){
  const n=document.createElement(tag);if(text!==undefined&&text!==null)n.textContent=text;if(cls)n.className=cls;parent.append(n);return n;
}
function row(p,cls=''){return el(p,'div',null,'row '+cls)}
function msg(p,t){return el(p,'p',t,'text')}
function tag(p,t){return el(p,'span',t,'tag')}
function iconText(n,k,t){
  n.replaceChildren();if(k)n.append(icon(k));if(t)el(n,'span',t,'truncate');return n;
}
function report(e){
  const message=e.message||String(e);
  if(dialog.open){$('dialogError').textContent=message;$('dialogError').scrollIntoView({block:'nearest'});return}
  toast(message,6000);
}
function toast(message,duration=2600){
  clearTimeout(noticeTimer);$('toast').textContent=message;$('toast').hidden=false;
  noticeTimer=setTimeout(()=>$('toast').hidden=true,duration);
}
function action(fn){
  return async function(event){
    if(this.dataset.busy)return;
    this.dataset.busy='1';
    try{await fn(event)}catch(e){report(e)}finally{delete this.dataset.busy}
  };
}
function btn(p,t,fn,cls='link',k=''){
  const b=el(p,'button',null,cls);b.type='button';iconText(b,k,t);b.onclick=action(fn);return b;
}
function small(p,k,t,fn){
  const b=btn(p,'',fn,'icon',k);b.title=t;b.setAttribute('aria-label',t);return b;
}
function heading(p,t,k,plus,fn){
  const r=row(p,'heading spaced');iconText(el(r,'h3'),k,t);
  if(fn)btn(r,plus,fn,'link','add');return r;
}
function modal(title,wide=false){
  box.replaceChildren();$('dialogError').textContent='';dialog.classList.toggle('wide',wide);
  el(box,'h2',title);if(!dialog.open)dialog.showModal();dialog.scrollTop=0;
}
function endrow(parent=box){return row(parent,'end')}
function field(p,label,value,on,opts={}){
  const l=label?el(p,'label',label):p,n=el(l,opts.rows?'textarea':'input');
  if(opts.rows)n.rows=opts.rows;else n.type=opts.type||'text';
  if(opts.cls)n.className=opts.cls;if(opts.name)n.id=opts.name;
  n.setAttribute('aria-label',label||opts.aria||opts.placeholder||'输入内容');
  if(opts.max)n.maxLength=opts.max;if(opts.min!==undefined)n.min=opts.min;if(opts.limit)n.max=opts.limit;
  n.value=value??'';n.placeholder=opts.placeholder||'';
  if(on)n.oninput=()=>on(n.type==='number'?Number(n.value):n.value);
  return n;
}
function edit(p,title,obj,key,opts={}){
  return field(p,title,obj[key],v=>{obj[key]=v;mark()},opts);
}
function select(p,label,entries,value,fn,existing){
  const n=existing||el(label?el(p,'label',label):p,'select');
  if(label)n.setAttribute('aria-label',label);
  n.replaceChildren();
  for(const [v,t] of entries){const option=el(n,'option',t);option.value=v}
  n.value=String(value);
  n.onchange=action(()=>fn(n.value));return n;
}
function checkbox(p,t,initial,fn){
  const l=el(p,'label',null,'check'),input=el(l,'input');input.type='checkbox';input.checked=initial;el(l,'span',t);
  if(fn)input.onchange=()=>fn(input.checked);return input;
}
function picker(p,accept,multiple,fn){
  const input=el(p,'input');input.type='file';input.accept=accept;input.multiple=multiple;
  input.onchange=action(async()=>{if(input.files.length)await fn([...input.files])});return input;
}
async function call(op,data={},file=null){
  const payload={op,...(doc?{key:doc.key,etag:doc.etag,review:doc.review}:{}),...data};
  const headers={'X-Ruxi-Studio':'1','Content-Type':file?'application/octet-stream':'application/json'};
  if(file)headers['X-Ruxi-Upload']=encodeURIComponent(JSON.stringify(payload));
  let result;
  try{result=await fetch('/studio/api',{method:'POST',body:file||JSON.stringify(payload),headers,credentials:'omit',cache:'no-store',redirect:'error'})}
  catch{throw Error('暂时连不上创作台。请先别关窗口，等连接恢复后再保存。')}
  if(result.status===409&&op==='save')failed=true;
  if(!result.ok)throw Object.assign(Error((await result.json()).error||'操作未完成'),{status:result.status});
  return result.headers.get('Content-Type').includes('application/json')?result.json():result.blob();
}
function download(blob,name){
  const a=el(document.body,'a');a.href=URL.createObjectURL(blob);a.download=name;a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function saveStatus(t,k='cloud'){iconText($('save'),k,t);$('save').title=t+' · Ctrl + S'}
function mark(){
  dirty=true;saveStatus('待保存');clearTimeout(delay);
  delay=setTimeout(()=>flush().catch(report),600);
}
async function flush(){
  clearTimeout(delay);
  if(saving)await saving;
  if(!dirty)return;
  if(failed)throw Error('作品在别处改过，原文件没有被覆盖。请先复制你还没保存的内容，再刷新页面。');
  dirty=false;saveStatus('正在保存');
  saving=call('save',{meta,story,details}).then(r=>{
    doc.etag=r.etag;doc.issues=r.issues;footer();outline();if(!dirty){saveStatus('已保存');projectTitle()}
  }).catch(e=>{dirty=true;saveStatus('保存失败','warn');throw e}).finally(()=>saving=null);
  await saving;if(dirty)return flush();refreshPreview();
}
let trialMoves=[],trialDecisions={};
function resetView(){picks=[];hints=0;trialMoves=[]}
function view(name){document.body.dataset.view=name;for(const k of ['nav','write','eye'])$(k+'Btn').classList.toggle('selected',name===k)}
async function open(key,review=false,reset=false){
  await flush();
  const data=await call('open',{key,review});
  doc=data;meta=doc.meta;story=doc.story;details=doc.details;
  if(reset){act=0;tab='acts';person='';size=0;focusFile='';page=1;trialDecisions={}}
  if(!review)trialDecisions={};
  act=num(story.acts,act);
  if(!review&&tab==='review')tab='acts';
  resetView();projectTitle();saveStatus('已保存');dialog.close();
  history.replaceState(null,'','/studio#'+key);
  render();view('write');
}
async function mutate(op,data,file){
  await flush();const r=await call(op,data,file);if(r.etag)doc.etag=r.etag;return r;
}
function projectTitle(){
  iconText($('projects'),null,meta.title||'未命名剧本').append(icon('more'));
  document.title=(meta.title||'未命名剧本')+' · RuxiAI Studio';
}
function footer(){
  const count=doc.issues.length;
  const text=failed?'保存冲突，请先复制改动再刷新':count?count+' 项待确认 · '+doc.issues[0].label:'结构检查通过';
  iconText($('problems'),count||failed?'warn':'check',text).classList.toggle('warn',Boolean(count||failed));
  $('progress').textContent=story.roles.length+' 个角色　/　'+story.acts.length+' 幕　/　'+doc.files.length+' 份原件';
}
function outline(){
  nav.replaceChildren();
  function pick(name,label,k,count){
    const b=btn(nav,label,()=>go(name),'',k);
    b.setAttribute('aria-current',String(tab===name));if(count!==undefined)el(b,'small',String(count));
    return b;
  }
  function group(label){return el(nav,'div',label,'group')}
  btn(nav,'整本创作',batchHome,'batchButton','stars');
  btn(nav,'小说改编',novelStudio.open,'','book');
  if(doc.novel)pick('novel','原文核对','book');
  if(doc.auto)pick('auto','编排核对','layers',doc.auto.stats.documents);
  group('作品');
  pick('info','剧本设定','book');pick('source','原始资料','paper',doc.files.length);
  pick('roles','角色管理','role',story.roles.length);
  const g=group('分幕编排');small(g,'add','新增一幕',addAct);
  story.acts.forEach((a,i)=>{
    const b=btn(nav,a.title||'未命名',()=>go('acts',i),'');
    b.prepend(Object.assign(document.createElement('em'),{textContent:two(i+1)}));
    b.setAttribute('aria-current',String(['acts','papers','rules','cue','decision'].includes(tab)&&i===act));
  });
  el(nav,'div',null,'break');pick('art','封面与插画','art',story.art?.length||0);
  pick('feedback','玩家反馈','chat');
  const review=btn(nav,doc.review?'退出审稿':'审稿模式',toggleReview,'','lock');
  if(doc.review){review.classList.add('danger');pick('review','投票与结局','layers')}
  const tip=el(nav,'div',null,'bottom');iconText(tip,'cloud','作品保存在本机');
}
function render(keep=false){
  const pos=keep?main.scrollTop:0;activeRequest++;
  outline();footer();main.replaceChildren();main.classList.remove('arrive');
  ({info:infoEditor,roles:roleEditor,acts:actEditor,papers:actEditor,rules:actEditor,cue:actEditor,decision:actEditor,review:endingEditor,source:sourceEditor,art:artEditor,auto:autoEditor,novel:novelStudio.editor,feedback:feedbackEditor})[tab]();
  if(!keep){main.classList.add('arrive');$('preview').scrollTop=0}
  main.scrollTop=pos;refreshPreview();
}
async function go(next,index=act){
  if(next==='review'&&!doc.review)return toggleReview();
  if(index!==act)resetView();act=num(story.acts,index);tab=next;render();view('write');await flush();
}
function changed(keep=true){resetView();mark();render(keep)}
function headingPage(t,description){
  el(main,'h1',t);if(description)msg(main,description);
}
async function toggleReview(){
  if(!doc.review&&!confirm('审稿模式会显示主持手册和结局。请确认玩家看不到这块屏幕。'))return;
  const panel=document.querySelector('.layout');panel.inert=true;
  try{await flush();tab=doc.review?'acts':'review';await open(doc.key,!doc.review)}
  finally{panel.inert=false}
}
function problems(){
  modal('作品检查');
  if(!doc.issues.length)msg(box,'必填项都填好了。导出前再模拟一遍，检查每位玩家收到的线索和最后看到的结局。');
  for(const x of doc.issues)btn(box,x.label,async()=>{dialog.close();await go(x.tab,x.index)},'history','warn');
  btn(endrow(),'模拟通关',()=>verify(false),'accent','play');
}
async function projects(){
  await flush();catalog=await call('list');modal('本机作品');
  const tools=row(box);btn(tools,'新建作品',()=>newProject(),'accent','add');btn(tools,'导入 RuxiPack',()=>importPack(),'quiet','out');
  btn(tools,'整本创作',batchHome,'quiet','stars');
  btn(tools,'小说改编',novelStudio.open,'quiet','book');
  heading(box,'最近编辑','book');
  for(const x of catalog.projects){
    const n=btn(box,x.title||'未命名剧本',()=>open(x.key,false,true),'history');
    el(n,'small',(x.key===doc?.key?'当前 · ':'')+'r'+x.revision+'　'+new Date(x.updated*1000).toLocaleDateString('zh-CN'),'subtle');
  }
  msg(box,'用 Skill 做过剧本？把 0.2 版工程整个复制到存档目录下的 studio 文件夹里，就能接着编辑。');
}
function newProject(){
  modal('新建作品');
  const name=field(box,'剧本名称','',null,{name:'newTitle',placeholder:'给你的故事起个名字',max:60});
  const template=select(box,'起点',[['blank','空白剧本'],['radio','教学本 · 午夜电台'],['post','教学本 · 潮汐邮局'],['signal-room','教学本 · 三号灯台的交接单']],'blank',()=>{});
  btn(endrow(),'开始创作',async()=>{
    const item=await call('new',{title:name.value.trim(),template:template.value});
    await open(item.key,false,true);
    if(name.value.trim()&&meta.title!==name.value.trim()){meta.title=name.value.trim();mark()}
    if(template.value==='blank')await go('info');
  },'accent','add');name.focus();
}
function importPack(){
  modal('导入 RuxiPack 剧本包');
  msg(box,'请选择 RuxiPack 0.2 剧本包（.ruxipack）。创作台会新建可编辑的副本，保留原文件。');
  const file=picker(box,'.ruxipack',false,()=>{}),consent=checkbox(box,'我有权使用和修改这个剧本',false);
  btn(endrow(),'导入作品',async()=>{
    if(!file.files.length||!consent.checked)throw Error('请选择 RuxiPack 剧本包，并确认你有权使用和修改它');
    const r=await call('import',{authorized:true},file.files[0]);await open(r.key,false,true);
  },'accent');
}
function infoEditor(){
  headingPage('剧本设定','玩家选剧本时会先看到名称、简介和人数。');
  edit(main,'剧本名称',meta,'title',{name:'bookTitle',max:60});edit(main,'公开简介',meta,'summary',{name:'bookSummary',rows:4,placeholder:'故事从哪里开始？留个悬念，别提前揭晓线索或结局。'});
  edit(main,'作者与素材来源',meta.rights,'credit',{name:'credit',placeholder:'填写署名或许可来源'});
  const r=el(main,'div',null,'fields equal');
  field(r,'作品修订号',meta.revision,v=>{if(Number.isInteger(v)&&v>0){meta.revision=v;mark()}},{type:'number',min:1});
  const mode=el(r,'div','结案方式','label');mode.style.marginTop='16px';
  btn(mode,(doc.voting?'秘密投票':'合作复盘')+' · 审稿时修改',()=>go('review'),'quiet','lock').style.cssText='display:flex;margin-top:7px;min-height:47px;width:100%';
  heading(main,'允许的玩家人数','role');
  const nums=row(main);
  for(let i=1;i<=story.roles.length;i++){
    const b=checkbox(nums,i+' 人',meta.players.includes(i),v=>{
      meta.players=v?[...meta.players,i].sort((a,b)=>a-b):meta.players.filter(k=>k!==i);mark();resetView();
    });b.disabled=i===story.roles.length;
  }
  msg(main,'最多 '+story.roles.length+' 人。人数少于角色数时，有人需要分饰多角。请确认这些角色可以共享秘密，立场也不冲突。');
  heading(main,'作品授权','file');
  const rights=row(main);
  for(const [k,name] of [['redistribute','转载'],['adapt','改编'],['commercial','商用']]){
    select(rights,name,[['ask','需另行同意'],['no','不允许'],['yes','允许']],meta.rights[k],v=>{meta.rights[k]=v;mark()});
  }
  el(main,'p','工程目录 · studio/'+doc.key,'text hline');
  btn(main,'管理角色',()=>go('roles'),'link','next');
}
function roleEditor(){
  headingPage('角色管理','选角时，所有人都能看到角色名和你确认过的定妆图。身份和任务只有扮演者能看到。');
  const pins=(story.art||[]).filter(x=>x.subject);
  msg(main,'已定妆 '+pins.length+' / '+story.roles.length+' 人。没配图的角色仍可用文字展示。');
  story.roles.forEach((r,i)=>{
    const group=el(main,'section',null,'groupBox'),bar=row(group,'spaced');el(bar,'h3','角色 '+two(i+1));
    const pin=pins.find(x=>x.subject===r.id),fixed=doc.fixedRoles.includes(r.id);
    const del=small(bar,'trash','移除角色',()=>{
      if(!doc.review)throw Error('请先进入审稿模式，检查各个结局里有没有发给这个角色的材料。');
      const related=[...story.acts,...Object.values(story.endings||{finale:story.finale})].some(a=>a.handouts.some(p=>p.scope===r.id))||story.art?.some(x=>x.scope===r.id||x.subject===r.id);
      if(related||story.acts.some(a=>a.table?.skills.some(x=>x.role===r.id)||a.cue?.turns.some(x=>x.exclude===r.id)))throw Error('这个角色仍在使用中。请检查相关材料、插画、技能和搜证限制，再移除角色。');
      if(!confirm('移除这个角色及其身份任务？'))return;
      story.roles.splice(i,1);const n=story.roles.length;meta.players=[...meta.players.filter(x=>x<n),n];changed();
    });del.disabled=story.roles.length===1||fixed;
    const identity=el(group,'div',null,'castIdentity');
    if(pin)image(identity,pin.id);
    else el(identity,'span','未配图','castBlank');
    const info=el(identity,'div');
    edit(info,'角色名',r,'name',{max:48}).readOnly=fixed;
    const tools=row(info,'castActions');
    if(pin)tag(tools,'已固定 · 全桌可见');
    else if(fixed)tag(tools,'待绑定 · 仅审稿时可见');
    if(catalog.cast)btn(tools,pin?'查看定妆':'设置定妆',()=>openCast(r.id),'link',pin?'lock':'art');
    btn(tools,'预览本席',async()=>{person=r.id;resetView();await flush();await refreshPreview();view('eye')},'link','eye');
    edit(group,'身份与任务',r,'brief',{rows:3,placeholder:'仅本人可见的经历、任务或行动限制'});
  });
  if(story.roles.length<10)btn(main,'添加角色',()=>{
    const n=story.roles.length;story.roles.push({id:id(),name:'新角色 '+(n+1),brief:''});
    meta.players=meta.players.length===1?[n+1]:[...meta.players,n+1];changed();main.scrollTop=main.scrollHeight;
  },'quiet','add');
}

async function openCast(role){
  await flush();
  if(!doc.review){
    if(!confirm('设置定妆会打开审稿模式，其中可能有原文和未公开的设定。请确认玩家看不到这块屏幕。'))return;
    await open(doc.key,true);
  }
  const {character}=await mutate('castPrepare',{role});
  castDialog(character);
}
function castDialog(c){
  const role=c.id,locked=c.status==='locked';
  modal(c.name+' · 角色定妆');
  msg(box,'图片只在本机处理。导入后不能改角色名，锁定后不能换图。请先确认这张图适合在选角时公开。');
  const state=row(box,'castActions');
  tag(state,locked?'已锁定':c.status==='review'?'待确认图片':'尚未导入图片');
  if(c.bound)tag(state,'已绑定到作品');
  const setting=el(box,'details',null,'castSetting');
  el(setting,'summary','人物外貌与绘图描述');
  const appearance=field(setting,'外貌设定',c.appearance,null,{rows:3,placeholder:'只写可公开的长相与服装，避免透露身份和关键线索。'});
  appearance.readOnly=locked;
  if(!locked)btn(setting,'保存外貌设定',async()=>{
    const result=await mutate('castDescribe',{role,appearance:appearance.value.trim()});
    castDialog(result.character);
  },'link','check');
  if(c.prompt)field(setting,'绘图描述 · 仅供作者复制',c.prompt,null,{rows:5}).readOnly=true;
  if(c.sha256){
    const img=image(box,role,false,{role,sha256:c.sha256});
    if(locked&&c.bound){
      msg(box,'角色已定妆。其他作品里的同一个角色，只要编号和姓名一致，就能沿用这张图。');
      btn(endrow(),'完成',()=>dialog.close(),'accent');
      return;
    }
    castConfirm(img,locked?'绑定已锁定的定妆':'确认并固定',async()=>{
      const result=await mutate('castApprove',{role,sha256:c.sha256,authorized:true,reviewed:true});
      await finishCast(role,result);
    });
  }
  if(locked||c.bound)return;
  heading(box,c.sha256?'换一张图':'导入本地定妆图','art');
  if(catalog.images){
    const pick=picker(box,'.png,.jpg,.jpeg,.webp',false,()=>{});
    pick.setAttribute('aria-label','选择定妆图');
    const rights=checkbox(box,'我有权使用这张图片',false);
    btn(endrow(),'导入并预览',async()=>{
      if(!pick.files.length||!rights.checked)throw Error('请选择图片并确认使用授权。');
      if(c.sha256&&!confirm('这张图还没锁定，要换成新图吗？'))return;
      const result=await mutate('castReceive',{role,authorized:true},pick.files[0]);
      if(!doc.fixedRoles.includes(role)){doc.fixedRoles.push(role);render(true)}
      castDialog(result.character);
    },'quiet','eye');
  }else msg(box,'导入新图片需要在本机安装 Pillow。');
  if(!c.sha256)btn(box,'沿用本机其他作品的定妆图',()=>castReuse(c),'link','layers');
}
function castConfirm(img,title,apply,reuse=false){
  const host=img.parentElement;
  const rights=checkbox(host,'我有权使用此图，并允许在选角时公开给所有玩家',false);
  const checked=checkbox(host,'已核对人物，画面不含关键线索、私密身份或误导文字',false);
  const same=reuse&&checkbox(host,'已核对两部作品中是同一人物',false);
  const submit=btn(endrow(host),title,async()=>{
    if(!rights.checked||!checked.checked||same&&!same.checked)throw Error('请先核对图片并确认使用权限，再锁定这张图。');
    await apply();
  },'accent','lock');
  submit.disabled=true;
  img.addEventListener('load',()=>{submit.disabled=false},{once:true});
}
async function castReuse(c){
  const role=c.id,projects=(await call('list')).projects.filter(x=>x.key!==doc.key);
  modal(c.name+' · 复用定妆');
  msg(box,'只能沿用已锁定的定妆图，角色编号和姓名都要一致。请先查看原图。');
  if(projects.length){
    const choices=[['','选择来源作品'],...projects.map(x=>[x.key,x.title+' · r'+x.revision])];
    const picker=select(box,'来源作品',choices,'',async prior=>{
      panel.replaceChildren();$('dialogError').textContent='';
      if(!prior)return;
      const {sha256}=await call('castSource',{role,prior});
      if(!panel.isConnected||prior!==picker.value)return;
      const img=image(panel,role,false,{role,prior,sha256});
      castConfirm(img,'确认复用并固定',async()=>{
        const result=await mutate('castReuse',{role,prior,sha256,samePerson:true,authorized:true,reviewed:true});
        await finishCast(role,result);
      },true);
    });
    const panel=el(box,'div');
  }else msg(box,'还没有其他本机作品。');
  btn(box,'返回角色定妆',()=>castDialog(c),'link','undo');
}
async function finishCast(role,result){
  person=role;tab='roles';
  await open(doc.key,true);
  if(result.deferred){
    modal('图片已锁定，暂未绑定');
    msg(box,result.deferred);
    msg(box,'请先完成作品检查，再回到“角色管理”绑定这张图。未绑定的图片不会放进主持包。');
    btn(endrow(),'继续编辑',()=>dialog.close(),'accent');
  }else toast('定妆图已锁定，可在“玩家预览”里查看。');
}

async function addAct(){
  if(story.acts.length>=48)throw Error('最多支持 48 幕');
  await flush();
  story.acts.push({title:'新一幕',text:'',minutes:5,questions:[],hints:[],handouts:[]});
  act=story.acts.length-1;tab='acts';changed(false);view('write');$('actTitle').select();
}
function orderAct(to){
  const before=story.acts.slice();
  if(!doc.review&&before.some(x=>x.decision))throw Error('请先进入审稿模式，核对选择和后续线索。');
  const ordered=before.slice(),source=ordered.splice(act,1)[0];
  if(to!==null)ordered.splice(to,0,source);
  const echoes=[];
  for(const [at,a] of ordered.entries())if(a.decision){
    if(at===ordered.length-1)throw Error('最后一幕不能放剧情选择。请把选择移到前面，或在后面再加一幕。');
    for(const option of a.decision.options)if(option.echo){
      const next=ordered.indexOf(before[option.echo.act-1]);
      if(next<at+2)throw Error('这样改会漏发线索，或让玩家提前看到线索。请先调整线索出现的幕次。');
      echoes.push([option.echo,next+1]);
    }
  }
  if(to===null){
    if(story.art?.some(x=>x.act===act+1))throw Error('请先把这一幕的插画移到别处，或移除插画。');
    if(!confirm('删除本幕及关联材料？已导入的原件会保留。'))return;
    story.acts.splice(act,1);act=num(story.acts,act);
  }else{
    const [selected]=story.acts.splice(act,1);story.acts.splice(to,0,selected);act=to;
  }
  for(const x of story.art||[])if(x.act)x.act=story.acts.indexOf(before[x.act-1])+1;
  for(const [echo,n] of echoes)echo.act=n;
  trialDecisions={};
  changed(false);
}
function actEditor(){
  const a=current(),top=row(main,'head spaced'),crumb=el(top,'div',null,'eyebrow');
  el(crumb,'b','ACT '+two(act+1));el(crumb,'span','　/　分幕编排');
  const tools=row(top);
  small(tools,'up','本幕前移',()=>orderAct(act-1)).disabled=act===0;
  small(tools,'more','本幕后移',()=>orderAct(act+1)).disabled=act===story.acts.length-1;
  small(tools,'trash','删除本幕',()=>orderAct(null)).disabled=story.acts.length===1;
  edit(main,'',a,'title',{name:'actTitle',cls:'headline',aria:'幕名',placeholder:'输入幕名',max:100});
  const tabs=el(main,'div',null,'tabs');
  btn(tabs,'剧情与引导',()=>go('acts'),tab==='acts'?'active':'');
  tag(btn(tabs,'线索与搜证',()=>go('papers'),tab==='papers'?'active':''),a.handouts.length+(a.search?.length||0));
  btn(tabs,'桌面机制',()=>go('rules'),tab==='rules'?'active':'');
  btn(tabs,'演出与指认',()=>go('cue'),tab==='cue'?'active':'');
  btn(tabs,'剧情选择',()=>go('decision'),tab==='decision'?'active':'');
  if(tab==='decision'){decisionEditor(a);return}
  if(tab==='cue'){cueEditor(a);return}
  if(tab==='rules'){rulesEditor(a);return}
  if(tab==='papers'){
    papers(main,a);
    heading(main,'现场搜证','layers','新增地点',()=>{
      (a.search??=[]).push({label:'',paper:newPaper('finder')});changed();main.scrollTop=main.scrollHeight;
    });
    msg(main,'每个地点只能查一次。系统按玩家人数分配搜证次数。查完所有地点、全员确认后才能继续。');
    for(const [j,spot] of (a.search||[]).entries()){
      const wrap=el(main,'div',null,'paper');
      const head=row(wrap,'spaced');el(head,'h4','地点 '+two(j+1));
      small(head,'trash','移除搜证点',()=>{
        if(!confirm('删除这个地点和关联的搜证内容？'))return;
        a.search.splice(j,1);if(!a.search.length)delete a.search;changed();
      });
      edit(wrap,'公开地点名称',spot,'label',{max:40});paperFields(wrap,spot.paper,true);
    }
    return;
  }
  const intro=row(main,'spaced');el(intro,'h3','本幕引导');tag(intro,'全桌可见');
  edit(main,'',a,'text',{name:'narration',rows:4,aria:'本幕引导',placeholder:'写下开场叙述、行动目标和本幕规则。'});
  const time=row(main,'duration');time.append(icon('time'));el(time,'span','建议用时');
  field(time,'',a.minutes,v=>{a.minutes=v;mark()},{aria:'用时',type:'number',min:0,limit:480});el(time,'span','分钟');
  el(time,'span',null,'grow');el(time,'span',a.decision?'全员选定行动后推进':a.search?.length?'搜证完成后全员确认':'全员确认后推进');
  for(const [key,title,k,what] of [['questions','讨论问题','chat','问题'],['hints','渐进提示','hint','提示']]){
    heading(main,title,k,'添加'+what,()=>{a[key].push('');changed();main.querySelectorAll('[data-kind="'+key+'"]')[a[key].length-1]?.focus()});
    if(!a[key].length)msg(main,'本幕暂无'+what+'。');
    a[key].forEach((t,j)=>{
      const r=row(main,'promptrow');el(r,'span',two(j+1),'n');
      const input=field(r,'',t,v=>{a[key][j]=v;mark()},{aria:what+(j+1),rows:t.length>34?2:1,placeholder:'填写'+what,max:4000});
      input.dataset.kind=key;input.style.flex='1';input.style.minWidth=0;
      small(r,'close','删除'+what+(j+1),()=>{a[key].splice(j,1);changed()});
    });
    if(key==='hints'&&a.hints.length)el(main,'p','每点一次，所有玩家都会看到下一条提示。','subtle');
  }
  const next=row(main,'hline spaced');
  btn(next,'从原始资料引用',()=>go('source'),'link','paper');
  btn(next,'编辑本幕线索',()=>go('papers'),'quiet','next');
}
function decisionEditor(a){
  const d=a.decision;
  heading(main,'让玩家决定下一步','next');
  msg(main,'每位玩家秘密投一票。下一幕揭晓得票最多的行动会带来什么结果。平票另有结果，之后各条路线都会回到主线。');
  if(!doc.review){
    if(d){
      el(main,'h3',d.question);
      for(const o of d.options)msg(main,o.label);
    }
    btn(main,'审稿并编辑选择',async()=>{await toggleReview();if(doc.review)await go('decision')},'quiet','lock');
    return;
  }
  if(!d){
    if(act===story.acts.length-1){msg(main,'这里是最后一幕。要决定结局，请打开“投票与结局”。要让玩家在中途做选择，请先在后面再加一幕。');return}
    if(a.cue?.accuse){msg(main,'这幕已有指认。请把剧情选择安排在另一幕。');return}
    btn(main,'添加剧情选择',()=>{
      a.decision={question:'接下来怎么做？',options:[1,2].map(()=>({id:id(),label:'',text:''})),split:''};
      changed();
    },'accent','add');return;
  }
  edit(main,'向所有人提问',d,'question',{max:360});
  d.options.forEach((o,i)=>{
    const part=el(main,'section',null,'groupBox'),top=row(part,'spaced');
    el(top,'h3','行动 '+two(i+1));
    small(top,'trash','移除行动 '+(i+1),()=>{
      if(confirm('同时删除这项行动与专属线索？')){d.options.splice(i,1);delete trialDecisions[act+1];changed()}
    }).disabled=d.options.length<=2;
    edit(part,'玩家选项',o,'label',{max:90,placeholder:'如：听门外的脚步'});
    edit(part,'下一幕才揭示的后果',o,'text',{rows:3,max:4000});
    if(act+2<story.acts.length||o.echo){
      const options=[['','无后续线索'],...story.acts.map((x,j)=>[String(j+1),'第 '+(j+1)+' 幕 · '+x.title]).slice(act+2)];
      select(part,'后续线索在哪一幕出现',options,o.echo?.act||'',v=>{
        if(v)o.echo={act:Number(v),text:o.echo?.text||''};
        else delete o.echo;
        changed();
      });
      if(o.echo)edit(part,'后续线索（只有选中这条路线时才向全桌公开）',o.echo,'text',{rows:3,max:4000});
    }
  });
  if(d.options.length<6)btn(main,'增加一个行动',()=>{d.options.push({id:id(),label:'',text:''});changed()},'quiet','add');
  edit(main,'平票时的后果',d,'split',{rows:2,max:4000});
  btn(endrow(main),'移除整组选择',()=>{
    if(confirm('删除这组选择与全部后果？')){delete a.decision;delete trialDecisions[act+1];changed()}
  },'link','trash');
}
function papers(parent,a){
  heading(parent,'直接发放','file','新增材料',()=>{a.handouts.push(newPaper());changed()});
  if(!a.handouts.length)msg(parent,'材料可以发给全桌，也可以只发给某个角色。');
  for(const [i,p] of a.handouts.entries()){
    const wrap=el(parent,'section',null,'paper'),r=row(wrap,'spaced');
    el(r,'h4','材料 '+two(i+1));small(r,'trash','移除材料',()=>{
      if(confirm('从剧本中移除这份材料？原件会保留。')){a.handouts.splice(i,1);changed()}
    });
    paperFields(wrap,p,false);
  }
}
function scopes(){return [['table','全桌可见'],...story.roles.map(x=>[x.id,x.name+' · 私有'])]}
function paperFields(wrap,p,spot){
  const pair=el(wrap,'div',null,'fields');
  edit(pair,'材料标题',p,'title',{max:80});
  select(pair,'发放范围',spot?[['finder','仅发现者'],['table','全桌可见']]:scopes(),p.scope,v=>{p.scope=v;mark()});
  edit(wrap,'材料正文',p,'text',{rows:2,placeholder:'可以直接写线索，也可以附上原件中的图片。'});
  const source=details.links[p.id];
  if(source)msg(wrap,'来源 · '+source);
  const gallery=el(wrap,'div',null,'gallery');
  p.pages.forEach((k,j)=>{
    const g=el(gallery,'div');image(g,k);el(g,'p',details.links[k]||'第 '+(j+1)+' 页','subtle');
    const bar=row(g);btn(bar,'替换',()=>attach(p,j));small(bar,'close','移除图页',()=>{p.pages.splice(j,1);changed()});
  });
  btn(wrap,'添加原件图页',()=>attach(p),'link','add');
}
function image(parent,key,candidate=false,castRequest=null){
  const img=el(parent,'img',null,'media');img.alt='正在载入图片';img.loading='lazy';
  const request=async()=>{if(dirty||saving)await flush();return castRequest?call('castImage',castRequest):call('image',{id:key,candidate})};
  request().then(blob=>{
    if(!img.isConnected)return;
    const src=URL.createObjectURL(blob);img.src=src;
    img.onload=()=>{img.alt='查看大图';URL.revokeObjectURL(src)};
    img.onclick=action(async()=>{
      const b=await request(),url=URL.createObjectURL(b);
      const zoom=el(document.body,'dialog',null,'wide');btn(zoom,'关闭',()=>zoom.close(),'quiet');
      const full=el(zoom,'img',null,'media');full.src=url;full.onclick=()=>{full.style.maxHeight=full.style.maxHeight?'':'none'};
      zoom.onclose=()=>{URL.revokeObjectURL(url);zoom.remove()};zoom.showModal();
    });
  }).catch(()=>{img.alt='图片不可用，请重新关联'});return img;
}
function endingEditor(){
  if(!doc.review)return;
  headingPage('投票与结局','只有审稿时能看到结局。退出审稿模式后，结局会自动隐藏。');
  const isVote=!!story.choices;
  select(main,'结案方式',[['final','合作复盘'],['vote','匿名投票 · 全员一致'],['plurality','匿名投票 · 最高票胜出']],isVote?story.ballot||'vote':'final',v=>{
    if(isVote&&v!=='final'){
      if(v==='plurality')story.ballot=v;else delete story.ballot;
      changed();return;
    }
    if(!confirm('切换结案方式会改动现有结局。切回合作复盘时，只保留第一个结局。要继续吗？')){render();return}
    if(v!=='final'){
      if(v==='plurality')story.ballot=v;
      story.choices=[{id:'v1',label:'选项一'},{id:'v2',label:'选项二'}];story.endings={v1:story.finale,v2:final(),split:final()};delete story.finale;
    }else{
      story.finale=story.endings[story.choices[0].id];delete story.choices;delete story.endings;delete story.ballot;
    }
    doc.voting=!!story.choices;changed();
  });
  const outcomes=isVote?[...story.choices,{id:'split'}]:[{id:'finale'}];
  for(const [j,c] of outcomes.entries()){
    const panel=el(main,'section',null,'groupBox'),r=row(panel,'spaced'),split=c.id==='split';
    const result=isVote?story.endings[c.id]:story.finale;
    el(r,'h2',!isVote?'结案复盘':split?(story.ballot?'重投后仍然平票':'两轮仍有分歧'):'投票分支 '+two(j+1));
    if(isVote&&!split){
      if(story.choices.length>2)small(r,'trash','删除分支',()=>{if(confirm('移除本分支和对应结局？')){story.choices.splice(j,1);delete story.endings[c.id];changed()}});
      edit(panel,'玩家投票选项',c,'label',{max:90});
    }
    edit(panel,'结局标题',result,'title',{max:100});edit(panel,'真相与推理依据',result,'text',{rows:5,max:64000});
    papers(panel,result);
  }
  if(isVote&&story.choices.length<6)btn(main,'新增投票分支',()=>{
    const key=id();story.choices.push({id:key,label:''});story.endings[key]=final();changed();
  },'quiet','add');
}
const kinds=[['unclassified','待分类'],['role','角色资料'],['clues','线索证物'],['host','主持手册与答案'],['art','美术参考'],['skip','不采用']];
function fileInfo(file){return details.docs[file.id]??={kind:'unclassified',confirmed:false,note:''}}
function canImage(f){return f.pages||f.embedded?.length}
function pages(f){return Math.max(1,canImage(f)||1)}
function sourceName(f,n){return f.sources[0]+(pages(f)>1?' · 第 '+n+' 页':'')}
async function importSources(files){
  const errors=[];let total=0;
  for(const f of files){
    try{
      const result=await mutate('upload',{name:f.name},f);
      focusFile=result.doc;page=1;total++;
    }catch(e){errors.push(f.name+' · '+e.message)}
  }
  await open(doc.key,doc.review);
  if(errors.length){modal('部分资料未导入');msg(box,errors.join('\n'))}
  else toast('已处理 '+total+' 份资料，相同内容已自动合并。');
}
function sourceEditor(){
  headingPage('原始资料','从本机选取文件，逐份标明用途，再决定哪些内容发给谁。');
  picker(main,'.txt,.md,.docx,.pdf,.png,.jpg,.jpeg,.webp,.bmp',true,importSources).id='sourceUpload';
  el(main,'p','支持 TXT、Markdown、DOCX、PDF、图片 · 每份最多 64 MiB','subtle');
  if(!catalog.images||!catalog.pdf)el(main,'p','部分文件暂时无法处理。'+(!catalog.images?'处理图片和图页需要 Pillow。':'')+(!catalog.pdf?'PDF 解析需要 pypdfium2 5.x。':'')+'请在装有这些组件的 Python 环境里重启创作台。','notice');
  if(!doc.files.length)return;
  const f=doc.files.find(x=>x.id===focusFile)||doc.files[0],info=fileInfo(f);
  focusFile=f.id;page=Math.min(pages(f),page);
  const pair=el(main,'div',null,'fields');
  select(pair,'原件',doc.files.map(x=>[x.id,(fileInfo(x).confirmed?'✓ ':'○ ')+x.sources[0]]),f.id,v=>{focusFile=v;page=1;render(true)});
  select(pair,'用途',kinds,info.kind,k=>{info.kind=k;info.confirmed=false;changed()}).id='docKind';
  edit(main,'核对备注',info,'note',{placeholder:'例如第 3 页起属于第二幕，封面不发放'});
  checkbox(main,'已核对用途、分页和可见范围',info.confirmed,v=>{info.confirmed=v;mark()}).disabled=info.kind==='unclassified';
  if(info.kind==='skip')return;
  if(info.kind==='unclassified'){msg(main,'选好用途后，才能查看这份资料。');return}
  if(info.kind==='host'&&!doc.review){
    btn(main,'进入审稿后查看主持资料',async()=>{await toggleReview();if(doc.review)await go('source')},'link','lock');return;
  }
  const panel=el(main,'section',null,'groupBox'),bar=row(panel,'spaced');
  el(bar,'h3',pages(f)>1?(f.ext==='.docx'?'内嵌图 ':'原件页 ')+page+' / '+pages(f):'原件内容');
  if(pages(f)>1){
    const r=row(bar);btn(r,'上一页',()=>{page--;render(true)}).disabled=page<=1;
    btn(r,'下一页',()=>{page++;render(true)}).disabled=page>=pages(f);
    const jump=field(r,'',page,null,{type:'number',min:1,limit:pages(f),aria:'跳至页码'});jump.style.width='84px';
    jump.onchange=()=>{page=Math.max(1,Math.min(pages(f),parseInt(jump.value)||1));render(true)};
  }
  if(f.scanPages?.includes(page))el(panel,'p','这一页可能是扫描件，请对照原图核对。','notice');
  if(canImage(f))sourceImage(panel,f,page);
  const excerpt=field(panel,'摘录内容','',null,{rows:6,placeholder:'正在读取…'});
  const version=activeRequest;
  call('text',{doc:f.id,page}).then(result=>{
    if(version!==activeRequest)return;
    excerpt.value=result.text;excerpt.placeholder='未提取到正文，可以对照原件手动录入。';
    if(result.ocr)msg(panel,'这段文字由 OCR 识别，请对照原图逐字核实。');
    if(result.truncated)msg(panel,'仅展示前 10 万字，请对照原件。');
  }).catch(report);
  if(info.kind==='host'){
    msg(panel,'主持手册只供审稿，玩家不会直接收到。');return;
  }
  const dest=el(panel,'div',null,'fields');
  const stage=select(dest,'发放幕次',story.acts.map((a,i)=>[i,two(i+1)+' '+a.title]),act,()=>{});
  const target=select(dest,'发放范围',scopes(),info.kind==='role'?story.roles[0].id:'table',()=>{});
  const actions=row(panel,'heading');
  async function add(useImage){
    const fragment=excerpt.value.substring(excerpt.selectionStart,excerpt.selectionEnd)||excerpt.value;
    if(!useImage&&(!fragment.trim()||fragment.length>30000))throw Error('请选取 1 至 30000 字内容');
    const title=f.sources[0].replace(/\.[^.]+$/,'').slice(0,65);
    const p=newPaper(target.value);p.title=title||'材料';p.text=useImage?'':fragment;
    if(useImage){
      const result=await mutate('asset',{doc:f.id,page});
      p.pages=[result.asset];details.links[result.asset]=sourceName(f,page);
    }
    details.links[p.id]=sourceName(f,page);
    act=Number(stage.value);current().handouts.push(p);tab='papers';changed(false);toast('已添加到第 '+(act+1)+' 幕');
  }
  btn(actions,'摘录为材料',()=>add(false),'quiet','file');
  if(canImage(f))btn(actions,'整页作为证物',()=>add(true),'accent','add');
  btn(actions,'追加到本幕引导',()=>{
    const snippet=excerpt.value.substring(excerpt.selectionStart,excerpt.selectionEnd)||excerpt.value;
    if(!snippet.trim()||snippet.length>30000)throw Error('请选择 1 至 30000 字的内容。');
    if(!confirm('此段将对全桌公开，确认已排除私密信息？'))return;
    act=Number(stage.value);current().text=[current().text,snippet].filter(Boolean).join('\n');tab='acts';changed(false);
  });
}
function sourceImage(panel,f,n){
  const img=el(panel,'img',null,'media');img.alt='正在读取原页';
  call('page',{doc:f.id,page:n}).then(blob=>{
    if(!img.isConnected)return;
    const url=URL.createObjectURL(blob);img.onload=()=>{img.alt='原件';URL.revokeObjectURL(url)};img.src=url;
    img.onclick=()=>{img.style.maxHeight=img.style.maxHeight?'':'none'};
  }).catch(e=>img.alt=e.message);return img;
}
function attach(p,replace=null){
  modal(replace===null?'添加原件图页':'替换原件图页');
  const files=doc.files.filter(f=>canImage(f)&&['role','clues','art'].includes(fileInfo(f).kind));
  if(!files.length){
    msg(box,'请先到“原始资料”里导入 PDF、图片或含图片的文档，再确认文件用途。');
    btn(endrow(),'导入资料',async()=>{dialog.close();await go('source')},'accent');return;
  }
  const picker=select(box,'原件',files.map(f=>[f.id,f.sources[0]]),files[0].id,()=>{pickPage.value='1';draw()});
  const pickPage=field(box,'页码或内嵌图序号',1,null,{type:'number',min:1});pickPage.oninput=draw;
  const pane=el(box,'div',null,'scan');
  function draw(){
    pane.replaceChildren();const f=files.find(f=>f.id===picker.value);pickPage.max=pages(f);
    sourceImage(pane,f,Number(pickPage.value));
  }
  draw();
  const rotate=select(box,'顺时针旋转',[0,90,180,270].map(v=>[v,v+'°']),0,()=>{});
  btn(endrow(),'使用这一页',async()=>{
    const n=Number(pickPage.value);
    const result=await mutate('asset',{doc:picker.value,page:n,rotate:Number(rotate.value)});
    if(replace===null)p.pages.push(result.asset);else p.pages[replace]=result.asset;
    if(p.pages.length===1)details.links[p.id]=sourceName(files.find(f=>f.id===picker.value),n);
    else delete details.links[p.id];
    details.links[result.asset]=sourceName(files.find(f=>f.id===picker.value),n);dialog.close();changed();
  },'accent');
}

const uses={cover:'封面',scene:'场景',portrait:'人物立绘',illustration:'插画',back:'牌背'};
function locationOf(x){return uses[x.use]+' · '+(x.act?'第 '+x.act+' 幕':'开局')+' · '+(x.scope==='table'?'全桌':story.roles.find(r=>r.id===x.scope)?.name||'待核对角色')}
function artEditor(){
  headingPage('封面与插画','封面和场景可以用 AI 绘制。证物、密码和需要精确定位的地图，请直接用原件。');
  const group=row(main,'heading');btn(group,'新建美术任务',()=>artTask(),'accent','add');
  if(!catalog.images)el(main,'p','请在本机安装 Pillow 后再处理图片。','notice');
  const tasks=doc.tasks.filter(t=>t.status!=='approved'||!story.art?.some(k=>k.id===t.id));
  if(tasks.length)heading(main,'待处理任务','art');
  for(const t of tasks){
    const wrap=el(main,'section',null,'paper');const head=row(wrap,'spaced');el(head,'h3',t.label);tag(head,locationOf(t));
    msg(wrap,t.prompt);
    if(['review','approved'].includes(t.status)){
      image(wrap,t.id,true);if(t.warning)msg(wrap,t.warning);
      const taken=story.art?.find(x=>x.use===t.use&&x.act===t.act&&['cover','scene'].includes(t.use));
      const list=(story.art||[]).filter(x=>x.use===t.use&&!x.subject);
      const existing=select(wrap,'绑定位置',[['','作为新图'],...list.map(x=>[x.id,'替换 · '+x.label+' · '+locationOf(x)])],taken?.id||list.find(x=>x.id===details.links['replace_'+t.id])?.id||'',()=>{});
      const ok=checkbox(wrap,'我已看过原图，确认画面和文字不会误导玩家，也没有提前透露线索',false);
      btn(endrow(wrap),'确认并绑定',async()=>{
        if(!ok.checked)throw Error('请先查看原图，确认没有剧透或误导信息');
        if(existing.value&&!confirm('用审核通过的新图替换原图吗？原图仍会保留在工程目录里。'))return;
        await mutate('approve',{id:t.id,reviewed:true,replace:existing.value});await open(doc.key,doc.review);toast('图片已绑定');
      },'accent','check');
    }else{
      msg(wrap,t.provider==='host'?'下载任务单，交给能画图的 AI 助手。画好后，把图片导入这里。':'请选择要导入的图片。');
      btn(wrap,'下载提示词任务单',async()=>{
        const request=await call('request',{id:t.id});download(new Blob([JSON.stringify(request,null,2)],{type:'application/json'}),t.id+'.json');
      },'link','out');
      picker(wrap,'.webp,.png,.jpg,.jpeg',false,async files=>{
        await mutate('receive',{id:t.id},files[0]);await open(doc.key,doc.review);
      });
    }
  }
  heading(main,'作品里的图片','layers');
  if(!story.art?.length)msg(main,'暂无插画。纯文字作品也可以试玩和导出。');
  for(const [i,x] of (story.art||[]).entries()){
    const g=el(main,'section',null,'groupBox');
    const r=row(g,'spaced');el(r,'h3',x.label);tag(r,locationOf(x));
    if(x.subject){btn(g,'定妆已固定 · 前往角色管理',()=>go('roles'),'link','lock');continue}
    image(g,x.id);
    const tools=row(g);
    btn(tools,'更换画面',()=>artTask(x),'quiet','art');
    btn(tools,'移除绑定',()=>{
      if(confirm('不再把这张图放入主持包？本机素材会保留。')){story.art.splice(i,1);changed()}
    },'link danger');
  }
}
function artTask(old){
  modal(old?'更换画面':'新建美术任务');
  const use=select(box,'用途',Object.entries(uses),old?.use||'cover',update);
  const label=field(box,'图片名称',old?.label||'',null,{placeholder:'例如，雨夜码头',max:70});
  const stage=select(box,'首次展示',story.acts.map((a,i)=>[i+1,two(i+1)+' '+a.title]),old?.act||act+1,()=>{});
  const scope=select(box,'发放范围',scopes(),old?.scope||'table',()=>{});
  function update(){
    stage.parentElement.hidden=use.value==='cover';
    scope.parentElement.hidden=['cover','scene'].includes(use.value);
    if(scope.parentElement.hidden)scope.value='table';
  }
  update();
  const mode=select(box,'制作方式',[['host','下载任务单，交给 AI 画图'],['manual','使用已有图片']],'host',()=>{});
  const t=field(box,'画面描述','',null,{rows:3,placeholder:'只描述场景、构图与光线，不填写谜底或私人信息。'});
  msg(box,'这个页面不会自动调用外部模型或产生费用。要通过 API 或 ComfyUI 生图，请用本机命令行。');
  btn(endrow(),'创建任务',async()=>{
    if(!label.value.trim()||(!t.value.trim()&&mode.value==='host'))throw Error('请填写图片名称。交给 AI 画图时还要填写画面描述');
    const task=await mutate('task',{use:use.value,act:use.value==='cover'?0:Number(stage.value),scope:scope.value,
      label:label.value.trim(),mode:mode.value,prompt:t.value.trim()||'作者提供的现有图片'});
    if(old&&old.use===use.value){details.links['replace_'+task.id]=old.id;mark()}
    await open(doc.key,doc.review);
  },'accent','add');
}
async function refreshPreview(){
  if(!doc)return;
  const check=++peek;
  if(!meta.players.includes(size))size=meta.players.at(-1);
  if(!story.roles.some(r=>r.id===person))person=story.roles[0].id;
  select(null,'',story.roles.map(r=>[r.id,r.name||'未命名']),person,async v=>{person=v;resetView();await flush();refreshPreview()},$('person'));
  select(null,'',meta.players.map(n=>[n,n+' 人']),size,async v=>{size=Number(v);resetView();await flush();refreshPreview()},$('size'));
  if(dirty||saving)return;
  try{
    const r=await call('preview',{players:size,role:person,act:act+1,hints,picks,moves:trialMoves,decisions:trialDecisions});
    if(check!==peek)return;
    screen.replaceChildren();
    const banner=el(screen,'section',null,'banner');
    const cover=r.art?.filter(x=>['cover','scene'].includes(x.use)).sort((a,b)=>b.act-a.act)[0];
    if(cover)image(banner,cover.id).className='';
    el(banner,'span','第 '+two(r.round)+' 幕　/　'+two(r.total));
    el(banner,'h2',r.scene.title||'未命名');
    if(doc.review&&r.trail?.length){
      const wrap=el(screen,'details',null,'trialPaths');
      wrap.open=true;el(wrap,'summary','试走其他路线');
      for(const event of r.trail){
        const d=story.acts[event.act-1].decision;
        select(wrap,'第 '+event.act+' 幕',d.options.map(o=>[o.id,o.label]),trialDecisions[event.act]||d.options[0].id,
          choice=>{trialDecisions[event.act]=choice;refreshPreview()});
        if(event.act+1===r.round)el(wrap,'p',event.text);
      }
      for(const extra of r.echo||[])if(extra.act===r.round)el(wrap,'p','后续线索 · '+extra.text);
    }
    el(screen,'p',r.scene.text||'写好“本幕引导”后，就能在这里看到开场文字。');
    if(r.board)trialDesk(r.board);
    if(r.decision){
      iconText(el(screen,'h3'),'next',r.decision.question);
      const buttons=row(screen);
      for(const option of r.options)btn(buttons,option.label||'待命名行动',async()=>{
        if(!doc.review)throw Error('想看行动结果，请先进入审稿模式。');
        trialDecisions[act+1]=option.id;
        await go('acts',act+1);
      },'choice');
    }
    if(r.cue){
      if(r.cue.accuse)el(screen,'p','封存指认 · '+r.cue.accuse.question,'subtle');
      if(r.cue.pending.length)el(screen,'p','你需要出示 '+r.cue.pending.length+' 份私密材料','subtle');
      if(r.cue.turn)el(screen,'p','轮流调查 · 第 '+r.cue.turn+' 席先查','subtle');
    }
    const info=el(screen,'section',null,'secret');
    iconText(el(info,'h3'),'lock','我的角色 · '+r.role.name);
    if(r.roster?.some(x=>x.portrait)){
      const strip=el(info,'div',null,'castStrip');
      for(const member of r.roster.filter(x=>x.seat===r.seatNumber)){
        const figure=el(strip,'figure');
        if(member.portrait)image(figure,member.portrait);
        else el(figure,'span','未配图','castBlank');
        el(figure,'figcaption',member.name);
      }
    }
    el(info,'p',r.role.brief||'尚未填写角色任务。');
    for(const x of r.art||[])if(!x.subject&&!['cover','scene'].includes(x.use)){image(info,x.id);el(info,'p',x.label)}
    for(const [pub,title] of [[false,'我的材料'],[true,'全桌材料']]){
      const list=r.handouts.filter(x=>(x.scope==='table')===pub);
      if(list.length)iconText(el(screen,'h3'),'file',title);
      for(const item of list){
        const wrap=el(screen,'details');el(wrap,'summary',item.title||'未命名材料');el(wrap,'p',item.text);
        for(const k of item.pages)image(wrap,k);
      }
    }
    if(r.search){
      iconText(el(screen,'h3'),'layers','现场搜证 · 剩余 '+r.search.left+' 次');
      const spots=row(screen);
      for(const spot of r.search.spots){
        const b=btn(spots,(spot.label||'地点')+(spot.seat?' · 已查':''),async()=>{
          await flush();picks.push(spot.choice);await refreshPreview();
        },'choice');
        b.disabled=!!spot.seat||!r.search.left;
      }
    }
    if(r.questions.length)iconText(el(screen,'h3'),'chat','讨论问题');
    for(const q of r.questions)el(screen,'p',q);
    for(const h of r.hints)el(screen,'p','提示 · '+h);
    if(r.canHint)btn(screen,'揭示下一条提示',async()=>{await flush();hints++;await refreshPreview()},'link','hint');
    if(story.acts.slice(0,act).some(x=>x.search))el(screen,'p','预览前几幕时，系统按座次轮流搜证，保留了各自的私密线索。','subtle');
  }catch(e){
    if(check===peek){screen.replaceChildren();el(screen,'p','暂时无法预览。'+e.message)}
  }
}
async function verify(offer){
  await flush();
  if(doc.issues.length){problems();return}
  modal(offer?'导出作品':'模拟通关');
  msg(box,'系统会按你选的每种人数模拟游戏，检查图片和材料发给了谁，并测试有代表性的结局。');
  if(offer){
    const check=checkbox(box,'我已核对角色、原件、线索发放与结局，并有权使用这些素材。',false);
    btn(endrow(),'检查并准备导出',async()=>{
      if(!check.checked)throw Error('请先确认内容与授权。');
      await simulate(true);
    },'accent','play');
  }else await simulate(false);
}
async function simulate(offer){
  const target=doc.key;
  modal('正在模拟');msg(box,'正在检查每位玩家的流程和材料…');
  const result=await call('verify',{confirmed:true});
  if(!dialog.open||doc.key!==target)return;
  modal(offer?'导出作品':'模拟通关完成');
  const total=result.routes.reduce((s,r)=>s+r.routes,0);
  msg(box,'通过 '+total+' 条模拟路线，共 '+result.media+' 张图片，RuxiPack '+(result.size/1024).toFixed(1)+' KiB。');
  for(const r of result.routes){
    const line=row(box,'spaced hline');el(line,'span',r.players+' 人 · '+r.acts+' 幕 · '+r.routes+' 条路线');tag(line,'已结案');
  }
  msg(box,'模拟可以检查流程能否走完。故事是否合理、线索是否够用、难度是否合适，还得靠实际试玩。');
  if(!offer){btn(endrow(),'准备导出',()=>verify(true),'accent','out');return}
  const transfer=async op=>{
    const b=await call(op,{confirmed:true,sha:result.sha});
    if(op==='install'){
      dialog.close();toast('已加入本机剧本库，可从大厅开房。');return;
    }
    const safe=meta.title.replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').slice(0,60);
    download(b,safe+'-r'+meta.revision+(op==='export'?'.ruxipack':'-工程.zip'));
  };
  el(box,'p','RuxiPack 剧本包和工程都含完整答案，只交给你信任的主持人。工程 ZIP 包含编辑文件和已用素材，不含原件、提示词或工作记录。','notice');
  const r=row(box);
  btn(r,'下载 RuxiPack',()=>transfer('export'),'accent','out');
  btn(r,'加入剧本库',()=>transfer('install'),'quiet','book');
  btn(box,'下载可编辑工程',()=>transfer('editable'),'link','file');
  const invite=el(box,'details',null,'creatorOffer');
  el(invite,'summary','想请更多人试玩？了解入戏投稿');
  msg(invite,'成品已导出到本机。你可以将有权分发的作品提交到入戏作者中心。作品审核上架后，达到匿名汇总条件的反馈会按版本提供给你。');
  msg(invite,'可把成品交给创作助手，要求“帮我做入戏投稿预检，先不要上传”。请勿提交原始小说、任务单或工程。');
  if(meta.rights.redistribute!=='yes')msg(invite,'这部作品还没有分发许可，请保留在本机。');
}
function showChanges(parent,report,links=false){
  msg(parent,'修订 '+report.base.revision+' → '+report.revision+'　·　'+report.autoChanges+' 处自动调整　·　'+report.routes+' 条模拟路线');
  for(const item of report.actions){
    const part=el(parent,'section',null,'feedbackItem');
    const top=row(part,'spaced');
    el(top,'strong',(item.act?'第 '+item.act+' 幕':'整部作品')+' · '+item.label);
    tag(top,item.countBand+' 人反馈');
    msg(part,item.summary);
    if(item.change){
      el(part,'p',(links?'修订稿已加入':'建议加入')+(item.change.field==='hints'?'首条提示':'本幕引导')+'　'+item.change.added,'revisionLine');
    }else msg(part,'请手动处理　'+item.reason);
    if(links&&item.act)btn(part,'核对这一幕',()=>go('acts',item.act-1),'link','next');
  }
}
function feedbackEditor(){
  headingPage('玩家反馈','导入某一版的匿名反馈后，你可以在本机生成修订稿。原稿和已发布的版本都不会改动。');
  if(doc.feedback){
    heading(main,'本次修订','layers');
    if(doc.review){
      showChanges(main,doc.feedback,true);
      checkbox(main,'已检查调整内容、待处理事项和剧透风险。',details.feedbackChecked===true,checked=>{
        details.feedbackChecked=checked;mark();
      });
    }else{
      msg(main,'自动调整 '+doc.feedback.autoChanges+' 处。反馈和改动可能剧透，请在审稿模式下查看。');
      btn(main,'进入反馈审稿',async()=>{
        if(confirm('请确认同桌玩家无法看到审稿内容。')){await flush();tab='feedback';await open(doc.key,true)}
      },'quiet','lock');
    }
  }
  const section=el(main,'section',null,'groupBox');
  heading(section,'从已发布版本开始','paper');
  msg(section,'文件只在本机读取。还没有发布回执？可以先用灯台示例试一遍。');
  const r=row(section);btn(r,'导入回执与反馈',()=>feedbackFiles(),'accent','file');
  btn(r,'用灯台示例试一遍',()=>feedbackPreview({source:'sample'}),'quiet','play');
}
function feedbackFiles(){
  modal('选择反馈文件');
  msg(box,'请选择同一版本的发布回执和匿名反馈。如果你已经改过作品，先把当初发布的主持包导入剧本库，再选“剧本库中的原包”。');
  const source=select(box,'选择基准版本',[['current','当前作品'],['library','剧本库中的原包']],'current',()=>{});
  function selectFile(name){
    const label=el(box,'label',name);
    return picker(label,'.json',false,async()=>{});
  }
  const receipt=selectFile('发布回执'),feedback=selectFile('匿名反馈');
  async function read(field){
    const file=field.files[0];
    if(!file||file.size>524288)throw Error('请选择两个 JSON 文件，每个不超过 512 KiB。');
    try{return JSON.parse(await file.text())}catch{throw Error('无法读取 JSON，请检查文件。')}
  }
  btn(endrow(),'核对改动',async()=>feedbackPreview({source:source.value,receipt:await read(receipt),feedback:await read(feedback)}),'accent','eye');
}
async function feedbackPreview(payload){
  await flush();
  const report=await call('feedbackPreview',payload);
  modal(payload.source==='sample'?'灯台教学示例 · 模拟反馈':'核对修订建议',true);
  msg(box,report.title+'　·　仅本机预览，不会上传或自动上架。');
  showChanges(box,report);
  const ok=checkbox(box,'我已核对这一版的反馈，允许另存一个可编辑副本。',false);
  btn(endrow(),'生成修订稿',async()=>{
    if(!ok.checked)throw Error('请先核对这次建议的改动。');
    const result=await call('feedbackDraft',{...payload,confirmed:true,ticket:report.ticket});
    await open(result.key,false,true);await go('feedback');
    toast(result.existing?'已打开上次根据这批反馈生成的修订稿。':'已另存为修订稿，原作品仍保留。');
  },'accent','add');
}
function bind(name,fn){$(name).onclick=action(fn)}
async function start(){
  iconText($('check'),'play','模拟通关');iconText($('release'),'out','导出作品');
  iconText($('reset'),'undo','重置');$('preview').querySelector('h2').prepend(icon('eye'));
  for(const [k,t,i] of [['nav','目录','layers'],['write','编辑','file'],['eye','预览','eye'],['test','模拟','play']])iconText($(k+'Btn'),i,t);
  bind('navBtn',()=>view('nav'));bind('writeBtn',()=>view('write'));bind('eyeBtn',async()=>{await flush();view('eye');refreshPreview()});
  bind('testBtn',()=>verify(false));bind('check',()=>verify(false));bind('release',()=>verify(true));
  bind('dismiss',()=>dialog.close());bind('problems',async()=>{await flush();problems()});
  bind('projects',projects);bind('reset',async()=>{await flush();trialDecisions={};resetView();refreshPreview()});
  bind('save',async()=>{await flush();toast('已保存到本机')});
  window.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();$('save').click()}});
  window.addEventListener('beforeunload',e=>{if(dirty||saving){e.preventDefault();e.returnValue=true}});
  catalog=await call('list');
  const key=catalog.projects.find(x=>x.key===location.hash.slice(1))?.key||catalog.projects[0]?.key;
  await open(key||(await call('new',{template:'post'})).key,false,true);
}
start().catch(e=>{modal('创作台暂时无法打开');msg(box,e.message);btn(endrow(),'重新载入',()=>location.reload(),'accent')});

function rulesEditor(a){
  const r=a.table;
  if(!r){
    heading(main,'本幕未设置桌面行动','layers');
    msg(main,'可以让玩家私下抽牌、掷骰、发动技能，或满足条件后解锁线索。每人能做多少次行动取决于人数和行动点。');
    btn(main,'添加桌面机制',()=>{
      a.table={points:2,minimum:0,exchange:true,deck:[],skills:[],triggers:[],die:null,question:''};
      changed();
    },'accent','add');return;
  }
  const bar=row(main,'spaced');
  el(bar,'h3','行动规则');
  btn(bar,'移除本幕机制',()=>{if(confirm('移除本幕牌堆、技能、骰子与触发条件？')){delete a.table;changed()}},'link danger');
  const count=(p,label,obj,k,lo,hi)=>field(p,label,obj[k],v=>{obj[k]=v;trialMoves=[];mark()},{type:'number',min:lo,limit:hi});
  const f=el(main,'div',null,'fields equal');
  count(f,'每席初始行动点',r,'points',1,12);count(f,'每席至少抽几张',r,'minimum',0,6);
  checkbox(main,'允许双方确认后交换证物',r.exchange,v=>{r.exchange=v;mark()});
  msg(main,'抽一张牌或使用一次普通技能消耗 1 点。系统会为其他玩家留足必须抽的牌。');
  const die=row(main,'heading spaced');
  el(die,'h3','骰子判定');
  btn(die,r.die?'取消骰子':'添加骰子',()=>{
    if(r.die&& !confirm('移除骰子和本幕掷骰结果设置？'))return;
    r.die=r.die?null:{sides:6,target:4,required:true,hit:'',miss:''};changed();
  },'link');
  if(r.die){
    const s=el(main,'div',null,'fields equal');
    select(s,'骰面',[4,6,8,10,12,20].map(n=>[n,'D'+n]),r.die.sides,v=>{r.die.sides=Number(v);changed()});
    count(s,'命中所需的最小点数',r.die,'target',1,r.die.sides);
    checkbox(main,'全员都掷骰后才能结束本幕',r.die.required,v=>{r.die.required=v;mark()});
    edit(main,'命中后的提示（仅本人可见）',r.die,'hit',{rows:2,max:1000});
    edit(main,'未命中时的提示（仅本人可见）',r.die,'miss',{rows:2,max:1000});
  }
  function entry(section,list,index,caption,what){
    const panel=el(section,'details',null,'ruleEntry'),top=el(panel,'summary');
    el(top,'i',two(index+1));el(top,'span',caption||'未命名'+what);
    if(!caption)panel.open=true;
    const cut=()=>btn(endrow(panel),'删除'+what,()=>{
      if(confirm('删除此项？')){list.splice(index,1);changed()}
    },'link danger','trash');
    return [panel,cut];
  }
  function append(list,item){list.push(item);changed();main.querySelector('details[open] input,details[open] select')?.focus()}
  heading(main,'证物牌堆 · '+r.deck.length+' 张','layers','添加证物',()=>{
    if(r.deck.length>=60)throw Error('每幕最多 60 张证物');
    append(r.deck,{title:'',text:''});
  });
  r.deck.forEach((card,j)=>{
    const [panel,cut]=entry(main,r.deck,j,card.title,'证物');
    edit(panel,'牌名',card,'title',{max:60});edit(panel,'持牌人可见的线索',card,'text',{rows:3,max:3000});cut();
  });
  heading(main,'角色技能','stars','添加技能',()=>{
    const role=story.roles.find(x=>!r.skills.some(y=>y.role===x.id));
    if(!role)throw Error('本幕每名角色最多设置一个技能');
    append(r.skills,{role:role.id,label:'',effect:'listen',text:''});
  });
  const effects=[['listen','获取专属线索 · 消耗 1 点'],['reroll','重掷 · 消耗 1 点'],['bonus','增加 1 行动点']];
  r.skills.forEach((sk,j)=>{
    const [p,cut]=entry(main,r.skills,j,sk.label&&sk.label+'　/　'+story.roles.find(x=>x.id===sk.role)?.name,'技能');
    edit(p,'技能名称',sk,'label',{max:30});
    select(p,'所属角色',story.roles.map(x=>[x.id,x.name]),sk.role,v=>{sk.role=v;changed()});
    select(p,'效果',effects,sk.effect,v=>{sk.effect=v;changed()});
    edit(p,'技能提示（仅本人可见）',sk,'text',{rows:2,max:1500});cut();
  });
  const events=[['draw','累计抽牌'],['roll','掷骰人数'],['hit','当前命中人数'],['skill','累计发动技能'],['trade','完成交换'],['reveal','公开证物']];
  heading(main,'条件线索','hint','添加条件',()=>{
    if(r.triggers.length>=20)throw Error('每幕最多 20 条触发事件');
    append(r.triggers,{event:'draw',at:1,title:'',text:''});
  });
  r.triggers.forEach((t,j)=>{
    const [p,cut]=entry(main,r.triggers,j,t.title,'条件');
    const line=el(p,'div',null,'fields');
    select(line,'全桌条件',events,t.event,v=>{t.event=v;changed()});count(line,'达到',t,'at',1,60);
    edit(p,'解锁标题',t,'title',{max:65});edit(p,'触发后全桌可见',t,'text',{rows:2,max:1500});cut();
  });
  heading(main,'陈述与主持','chat');
  edit(main,'玩家陈述问题（选填）',r,'question',{rows:3,max:500,placeholder:'留空将隐藏陈述入口'});
  msg(main,'玩家可以自行核对推理。主持人配置并启用 AI 后，玩家也可以向 AI 请求建议。');
}
function trialDesk(b){
  const stage=el(screen,'section',null,'trial');
  iconText(el(stage,'h3'),'layers','桌面试演 · 行动点 '+b.points);
  const actions=row(stage);
  async function move(data){await flush();trialMoves.push(data);await refreshPreview()}
  if(b.remaining)btn(actions,'抽牌 · '+b.remaining,()=>move({action:'draw',choice:0,sample:Math.floor(Math.random()*b.remaining)}),'choice').disabled=!b.canDraw;
  if(b.die){
    const v=b.rolls[0];
    btn(actions,v?'已掷出 '+v+' 点':'掷骰 D'+b.die.sides,()=>move({action:'roll',sample:Math.floor(Math.random()*b.die.sides)}),'choice').disabled=!!v;
  }
  for(const skill of b.skills)btn(actions,skill.label||'技能',()=>move({action:'skill',choice:skill.role,sample:skill.effect==='reroll'?Math.floor(Math.random()*b.die.sides):0}),'choice').disabled=!skill.enabled;
  for(const card of b.hand){
    const d=el(stage,'details');el(d,'summary',card.title);el(d,'p',card.text);
    btn(d,'模拟公开',()=>move({action:'reveal',choice:card.id}),'link');
  }
  for(const card of [...b.public,...b.events,...b.rewards]){const d=el(stage,'details');el(d,'summary',card.title);el(d,'p',card.text)}
  el(stage,'p',b.blocker||'你已经完成本幕的必做行动。','subtle');
}
function cueEditor(a){
  const c=a.cue||{turns:[],show:[],accuse:null};
  function update(){
    if(c.show.length||c.turns.length||c.accuse)a.cue=c;else delete a.cue;
    changed();
  }
  heading(main,'按台词出示','file');
  msg(main,'勾选本幕需由持有人出示的材料。全部出示后才能推进。');
  const own=a.handouts.filter(x=>x.scope!=='table');
  for(const x of own)checkbox(main,(story.roles.find(r=>r.id===x.scope)?.name||'待分配')+' · '+x.title,c.show.includes(x.id),flag=>{
    c.show=c.show.filter(k=>k!==x.id);if(flag)c.show.push(x.id);update();
  });
  if(!own.length)msg(main,'请先到“线索与搜证”里添加一份只发给某个角色的材料。');
  if(c.show.some(k=>!own.some(x=>x.id===k)))btn(main,'清理已删除的引用',()=>{c.show=c.show.filter(k=>own.some(x=>x.id===k));update()});
  heading(main,'轮流搜证','layers','新增调查项',()=>{c.turns.push({label:'',exclude:null,text:''});update()});
  msg(main,'只适用于人数固定的多人剧本。玩家按座次轮流选一项调查，结果全桌可见。你可以指定哪个角色不能调查这一项。');
  for(const [i,x] of c.turns.entries()){
    const p=el(main,'section',null,'paper'),f=el(p,'div',null,'fields');
    edit(f,'调查地点',x,'label',{max:64});
    select(f,'禁止调查的角色',[['','无限制'],...story.roles.map(r=>[r.id,r.name])],x.exclude||'',v=>{x.exclude=v||null;mark()});
    edit(p,'查到后向全桌展示',x,'text',{rows:3,max:30000});
    btn(p,'移除调查项',()=>{c.turns.splice(i,1);update()},'link danger');
  }
  heading(main,'封存指认','lock');
  checkbox(main,'每席独立提交，收齐后公布票数，平票不强制重投',!!c.accuse,v=>{c.accuse=v?{question:'请指认你认为的凶手。',named:false}:null;update()});
  if(c.accuse){
    edit(main,'指认问题',c.accuse,'question',{max:360});
    checkbox(main,'全部提交后公布每席的选择，轮流口述理由',c.accuse.named,v=>{c.accuse.named=v;mark()});
  }
}
