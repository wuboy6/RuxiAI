#!/usr/bin/env node
// Offline installer: only the skill files listed in this package. No postinstall,
// remote downloads, shell commands, global config changes or symbolic links.
import { createHash } from 'node:crypto'
import { closeSync, lstatSync, mkdirSync, mkdtempSync, openSync, readFileSync, readdirSync,
  realpathSync, renameSync, rmSync, unlinkSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { basename, dirname, join, relative, resolve, sep } from 'node:path'
import { createInterface } from 'node:readline/promises'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'))
const skills = {
  'ruxiai': ['skills/ruxiai', '从小说或剧本开始制作，含配图、打包和试玩'],
  'ruxiai-art': ['skills/ruxiai-art', '单独使用配图工具'],
  'ruxiai-dm': ['addons/dm/skills/ruxiai-dm', '给成品添加主持问答，需要主技能'],
  'ruxiai-revise': ['addons/revise/skills/ruxiai-revise', '按反馈改稿并复测，需要主技能']
}
const groups = {
  codex: '.agents', 'claude-code': '.claude', 'antigravity-cli': '.agents',
  antigravity: '.agents', 'qwen-code': '.agents', qoder: '.agents',
  'qoder-cn': '.agents', codebuddy: '.codebuddy', trae: '.trae',
  'trae-cn': '.trae', cursor: '.agents', 'gemini-cli': '.agents', shared: '.agents'
}
const shortcuts = { claude: 'claude-code', agy: 'antigravity-cli', qwen: 'qwen-code', gemini: 'gemini-cli' }
const command = new Set(['install','update','remove','list'])
const addons = ['ruxiai-dm','ruxiai-revise']
const fail = message => { throw new Error(message) }
const assert = (value, message) => { if (!value) fail(message) }
const uniq = list => [...new Set(list)]
const help = `RuxiAI Skills · ${pkg.version}
在创作项目中运行，默认只写入当前项目。Windows、macOS 和 Linux 使用相同的命令。

  npx github:wuboy6/RuxiAI
  npx github:wuboy6/RuxiAI install -a codex --all -y
  npx github:wuboy6/RuxiAI install -a claude-code -s ruxiai-revise -y
  npx github:wuboy6/RuxiAI list -a codex
  npx github:wuboy6/RuxiAI update -a codex -y
  npx github:wuboy6/RuxiAI remove -a codex -s ruxiai-dm -y

  -a, --agent    助手名称，可用逗号分隔多个助手
  -s, --skill    技能名称，可用逗号分隔多个技能
  --all          选择全部四个技能
  -g, --global   安装到当前用户目录，默认安装到项目
  --target PATH  指定创作项目目录
  --dry-run      查看将要写入的位置，不改动文件
  -y, --yes      确认执行，非交互环境需要此项
  -h, --help     显示帮助
  -v, --version  显示安装器版本

可选助手　${Object.keys(groups).join(", ")}
可选技能　${Object.keys(skills).join(", ")}
主技能运行需要 Python 3.11+。本安装器不会替你安装 Python 或调用模型。`

function parse(argv) {
  const opts={ op:'install', agents:[], names:[], home:false, dry:false, yes:false, all:false }
  if (command.has(argv[0])) opts.op=argv.shift()
  if (argv[0]==='uninstall') { opts.op='remove';argv.shift() }
  const next=()=>{
    const val=argv.shift()
    assert(val && !val.startsWith('-'),'缺少选项值，请查看 --help。')
    return val
  }
  while (argv.length) {
    const arg=argv.shift()
    if (arg==='-a'||arg==='--agent') opts.agents.push(...next().split(','))
    else if (arg==='-s'||arg==='--skill') opts.names.push(...next().split(','))
    else if (arg==='--target') opts.target=next()
    else if (arg==='-g'||arg==='--global') opts.home=true
    else if (arg==='-y'||arg==='--yes') opts.yes=true
    else if (arg==='--all') opts.all=true
    else if (arg==='--dry-run') opts.dry=true
    else if (arg==='-h'||arg==='--help') opts.help=true
    else if (arg==='-v'||arg==='--version') opts.version=true
    else fail('未知选项，请查看 --help。')
  }
  assert(!(opts.target && opts.home),'--target 和 --global 只能选一个。')
  assert(!(opts.names.length && opts.all),'请选择 --skill 或 --all。')
  if (opts.all) opts.names=Object.keys(skills)
  return opts
}
function fileStat(path) {
  try {return lstatSync(path)} catch(e) {if (e.code!=='ENOENT') throw e}
}
function regular(path, directory) {
  const s=fileStat(path)
  assert(s && !s.isSymbolicLink() && (directory?s.isDirectory():s.isFile()),
    '路径含链接、文件类型异常或缺少组件：'+path)
}
function inspectPath(base,tail) {
  let cursor=base
  for (const segment of tail.split('/')) {
    assert(/^[a-zA-Z0-9_.-]+$/.test(segment) && segment!=='.' && segment!=='..','文件清单含非法路径。')
    cursor=join(cursor,segment)
    const stat=fileStat(cursor)
    if (stat) assert(!stat.isSymbolicLink(),'不能覆盖链接或目录联接：'+cursor)
  }
  return cursor
}
function payload(name) {
  const prefix=skills[name][0]+'/'
  const set=new Map()
  for (const f of pkg.files.filter(x=>x.startsWith(prefix))) {
    const path=inspectPath(root,f)
    regular(path,false)
    set.set(f.slice(prefix.length),readFileSync(path))
  }
  for(const k of ['SKILL.md','LICENSE','NOTICE.md','SECURITY.md','THIRD_PARTY_NOTICES.md','agents/openai.yaml'])
    assert(set.has(k),'技能包不完整，缺少 '+name+'/'+k)
  const front=set.get('SKILL.md').toString('utf8')
  assert(front.split(/\r?\n/).includes('name: '+name),'技能入口和目录名不一致。')
  const version=front.match(/^\s*version: "([^"]+)"/m)?.[1]
  assert(version,'技能版本缺失。')
  return { set,version,hash:fingerprint(set) }
}
function fingerprint(set) {
  const h=createHash('sha256')
  for(const name of [...set.keys()].sort()){
    const raw=set.get(name)
    h.update(name).update('\0').update(String(raw.length)).update('\0').update(raw)
  }
  return h.digest('hex')
}
function installedHash(dir) {
  const files=new Map()
  let size=0
  function walk(path,depth) {
    assert(depth<=12,'现有技能目录有额外内容，请手动核对。')
    for(const d of readdirSync(path,{withFileTypes:true})){
      const f=join(path,d.name)
      if(d.isDirectory()&&!d.isSymbolicLink()){
        regular(f,true)
        assert(readdirSync(f).length,'现有目录含自建的空目录，请先备份：'+f)
        walk(f,depth+1)
      }else{
        regular(f,false)
        size+=lstatSync(f).size
        assert(size<=16*1024*1024 && files.size<512,'现有目录含额外文件，请先备份。')
        files.set(relative(dir,f).split(sep).join('/'), readFileSync(f))
      }
    }
  }
  regular(dir,true);walk(dir,0)
  return fingerprint(files)
}
function destination(opts,agent) {
  const sub=opts.home&&agent==='antigravity'?'.gemini/config':opts.home&&agent==='trae-cn'?'.trae-cn':groups[agent]
  const user=opts.home && agent==='claude-code' && process.env.CLAUDE_CONFIG_DIR
  const dir=resolve(user || (opts.home?homedir():opts.target||process.cwd()))
  const base=fileStat(dir)?realpathSync(dir):dir
  const path=inspectPath(base,user?'skills':sub+'/skills')
  assert(!Object.values(skills).some(([dir])=>path.startsWith(join(root,dir)+sep)),'请在技能源目录外选择创作项目。')
  return path
}
function state(dir,name){
  const path=join(dir,name), record=join(dir,'.'+name+'.install.json')
  if(!fileStat(path)){
    assert(!fileStat(record),'目录已移走但安装记录仍在，请先核对：'+record)
    return {path,record,status:'未安装'}
  }
  const actual=installedHash(path)
  if(!fileStat(record))return {path,record,actual,status:'其他方式安装'}
  regular(record,false)
  const meta=JSON.parse(readFileSync(record,'utf8'))
  assert(meta.name===name && meta.tool==='ruxiai-skills','无法识别的安装记录。')
  return {path,record,actual,status:meta.hash===actual?'已安装':'本地已修改',version:meta.version}
}
function plan(opts,dir) {
  const names=opts.names.length?opts.names:opts.op==='install'?['ruxiai']:Object.keys(skills)
  if(opts.op==='remove'&&names.includes('ruxiai')){
    for(const addon of addons)assert(names.includes(addon)||!fileStat(join(dir,addon)),
      '请先移除依赖主技能的 '+addon+'，或同时选择它。')
  }
  const items=[]
  for(const name of names){
    const d=state(dir,name), src=payload(name)
    if(opts.op==='list'){
      console.log(name+' · '+d.status+(d.version?' · '+d.version:'')+' · '+d.path)
      continue
    }
    if(opts.op!=='install' && d.status==='未安装')continue
    if(opts.op!=='remove' && src.hash===d.actual){
      console.log('已是相同版本　'+d.path+' · '+d.status)
      continue
    }
    if(opts.op==='install')assert(d.status==='未安装','已有同名目录，未覆盖：'+d.path)
    else assert(d.status==='已安装','只能操作本安装器管理且未经修改的目录：'+d.path)
    items.push({...d,src,name,dir,remove:opts.op==='remove'})
  }
  return items
}
function apply(items) {
  // Stage every copy in a new directory on its target volume before any swap.
  const jobs=[],locks=[]
  try {
    for(const dir of uniq(items.map(x=>x.dir)).sort()){
      mkdirSync(dir,{recursive:true})
      regular(dir,true)
      const lock=join(dir,'.ruxiai-install.lock')
      closeSync(openSync(lock,'wx',0o600));locks.push(lock)
    }
    for(const item of items){
      const temp=mkdtempSync(join(item.dir,'.ruxiai-stage-'))
      const j={...item,temp}
      jobs.push(j)
      if(!j.remove){
        for(const [path,body] of j.src.set){
          const file=join(temp,'new',path)
          mkdirSync(dirname(file),{recursive:true})
          writeFileSync(file,body,{flag:'wx'})
        }
        assert(installedHash(join(temp,'new'))===j.src.hash,'安装文件核对失败。')
        writeFileSync(join(temp,'meta'),JSON.stringify({tool:'ruxiai-skills',name:j.name,version:j.src.version,hash:j.src.hash})+'\n',{flag:'wx'})
      }
    }
    for(const j of jobs){
      const now=state(j.dir,j.name)
      assert(now.status===j.status&&now.actual===j.actual,'安装目录已变化，请重新检查。')
      if(j.actual){
        renameSync(j.path,join(j.temp,'old'));j.old=true
        renameSync(j.record,join(j.temp,'previous'));j.prev=true
      }
      if(!j.remove){
        renameSync(join(j.temp,'new'),j.path);j.created=true
        renameSync(join(j.temp,'meta'),j.record);j.recorded=true
      }
    }
  } catch (error) {
    for(const j of [...jobs].reverse()){
      try{
        if(j.recorded)renameSync(j.record,join(j.temp,'meta'))
        if(j.created)renameSync(j.path,join(j.temp,'new'))
        if(j.prev)renameSync(join(j.temp,'previous'),j.record)
        if(j.old)renameSync(join(j.temp,'old'),j.path)
      } catch {j.recover=true;console.error('保留了恢复副本，请核对 '+j.temp)}
    }
    throw error
  } finally{
    for(const j of jobs)if(!j.recover && dirname(j.temp)===j.dir && basename(j.temp).startsWith('.ruxiai-stage-'))
      rmSync(j.temp,{recursive:true,force:true})
    for(const lock of locks)unlinkSync(lock)
  }
}

function detect() {
  const hosts={'codex':'.codex','claude-code':'.claude','antigravity-cli':'.gemini/antigravity',
    'qwen-code':'.qwen',qoder:'.qoder',trae:'.trae',codebuddy:'.codebuddy',cursor:'.cursor'}
  return Object.keys(hosts).filter(k=>[homedir(),process.cwd()].some(dir=>fileStat(join(dir,hosts[k]))?.isDirectory()))
}
async function start() {
  const opts=parse(process.argv.slice(2))
  if(opts.help)return console.log(help)
  if(opts.version)return console.log(pkg.version)
  const tty=process.stdin.isTTY && process.stdout.isTTY
  const ui=tty&&!opts.yes?createInterface({input:process.stdin,output:process.stdout}):null
  try {
    const found=detect()
    if(!opts.agents.length){
      if(ui&&opts.op!=='list'){
        console.log('入戏 · RuxiAI Skills   '+pkg.version)
        const agents=uniq([...found,...Object.keys(groups)])
        console.log(agents.map((name,i)=>(i+1)+'. '+name+(found.includes(name)?'（检测到）':'')).join('   '))
        const selected=await ui.question('选择助手，可输入多个序号并用逗号隔开，回车选 '+agents[0]+'  ')
        opts.agents=(selected.trim()||'1').split(/[,，]/).map(s=>agents[Number(s.trim())-1]||s.trim())
      }else opts.agents=['shared']
    }
    opts.agents=uniq(opts.agents.map(a=>Object.hasOwn(shortcuts,a)?shortcuts[a]:a))
    for(const a of opts.agents)assert(Object.hasOwn(groups,a),'不认识这个助手，请用 --help 查看支持的名称。')
    if(ui&&!opts.all&&!opts.names.length&&opts.op==='install'){
      console.log('\n'+Object.entries(skills).map(([n,[,desc]],i)=>(i+1)+'. '+n+'　'+desc).join('\n'))
      const typed=(await ui.question('输入序号，回车只装主技能，输入 all 装全部  ')).trim()||'1'
      opts.names=typed==='all'?Object.keys(skills):typed.split(/[,，]/).map(s=>Object.keys(skills)[Number(s.trim())-1]||s.trim())
    }
    if(ui&&!opts.home&&!opts.target&&opts.op==='install'){
      opts.home=(await ui.question('安装到当前项目，还是用户全局目录？[P/g，回车选项目]  ')).trim().toLowerCase()==='g'
    }
    assert(opts.op!=='remove'||opts.names.length,'请指定要移除的技能，或用 --all 明确选择全部。')
    opts.names=uniq(opts.names)
    for(const name of opts.names)assert(Object.hasOwn(skills,name),'未知技能，请用 --help 查看名称。')
    if(opts.op==='install' && opts.names.some(n=>addons.includes(n)) && !opts.names.includes('ruxiai')){
      opts.names.unshift('ruxiai')
      console.log('同时检查并安装主持或改稿所需的主技能 ruxiai。')
    }
    const dirs=uniq(opts.agents.map(agent=>destination(opts,agent)))
    const jobs=dirs.flatMap(dir=>plan(opts,dir))
    if(opts.op==='list')return
    if(!jobs.length)return console.log('没有需要改动的技能。')
    for(const j of jobs)console.log(({install:'安装',remove:'移除',update:'更新'})[opts.op]+'　'+j.path)
    if(opts.dry)return console.log('仅预览，未写入文件。')
    if(!opts.yes){
      assert(ui,'当前终端不能交互。请先用 --dry-run 核对，再加 -y。')
      if(!/^(y|yes)$/i.test((await ui.question('确认执行？[y/N]  ')).trim()))return console.log('已取消。')
    }
    apply(jobs)
    console.log('完成。重新打开项目或新建对话即可加载改动。')
    if(!jobs.every(j=>j.remove))console.log('运行技能需要 Python 3.11+。用 ruxiai 自带的 selftest 可以离线检查。')
  } finally {ui?.close()}
}

start().catch(err=>{console.error('RuxiAI · '+err.message);process.exitCode=1})
