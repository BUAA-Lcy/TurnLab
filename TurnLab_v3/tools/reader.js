const src=JSON.parse($('#files').textContent), D=$('#dialog'),hits=$('#hits'),filter=$('#filters')
const chapters=all('article'),ques=all('details.exercise')
let ratings=recall('v3.ratings',{}),done=recall('done',{})
// Preserve old self-evaluations when only the wording changes.
if(Object.keys(ratings).length){
 const legacy=JSON.parse($('#study').textContent).legacy
 for(const [key,value] of Object.entries(ratings)){
  const id=legacy[key]
  if(id&&!Object.hasOwn(ratings,id))ratings[id]=value
 }
}
function hideNav(){document.body.classList.remove('showNav')}
$('#menu').onclick=()=>{document.body.classList.toggle(matchMedia('(max-width:950px)').matches?'showNav':'hideRail')}
$('#shade').onclick=hideNav
all('aside a').forEach(a=>a.onclick=hideNav)
function openDialog(title){$('#dt').textContent=title;hits.replaceChildren();filter.replaceChildren();if(!D.open)D.showModal();hits.scrollTop=0}
$('#close').onclick=()=>D.close()
let printing
addEventListener('beforeprint',()=>{printing=ques.filter(q=>!q.open);printing.forEach(q=>q.open=true)})
addEventListener('afterprint',()=>printing?.forEach(q=>q.open=false))
function jump(e,answer=false){
 if(D.open)D.close();hideNav()
 let q=e.closest('details');if(q)q.open=answer
 const target=q||e
 if(location.hash!=='#'+target.id)location.hash=target.id
 target.scrollIntoView({block:'start'})
}
let last=recall('last','')
if(last&&document.getElementById(last)){
 const l=$('#last');l.hidden=false;l.href='#'+last;l.textContent='上次读到　'+$('#'+last+' h1').textContent.slice(0,7)+' ↗'
}
function rate(q){
 q.dataset.rate=ratings[q.dataset.qid]||''
 all('button[data-action]',q).forEach(b=>b.setAttribute('aria-pressed',b.dataset.action===q.dataset.rate))
}
ques.forEach(q=>{
 rate(q); all('button[data-action]',q).forEach(b=>b.onclick=()=>{
 ratings[q.dataset.qid]=q.dataset.rate===b.dataset.action?'':b.dataset.action;rate(q);store('v3.ratings',ratings)
 say(({ok:'已标记掌握',again:'已加入再练列表'})[ratings[q.dataset.qid]]||'已取消标记')
 })
})
function readProgress(){
 const count=chapters.filter(c=>done[c.id]).length
 $('#count').textContent=count+' / '+chapters.length
 $('#meter').style.width=100*count/chapters.length+'%'
 chapters.forEach(c=>{
  const b=$('button.finish',c);b.setAttribute('aria-pressed',!!done[c.id]);b.textContent=done[c.id]?'✓　已完成':'标记完成'
  $('nav a[href="#'+c.id+'"]').classList.toggle('done',!!done[c.id])
 })
}
chapters.forEach(c=>$('.finish',c).onclick=()=>{done[c.id]=!done[c.id];store('done',done);readProgress()})
readProgress()
let active='',raf=0
function scroll(){
 if(document.body.classList.contains("desk")){raf=0;return}
 let c=$('#lab').getBoundingClientRect().top<=170?'lab':''
 for(let a of chapters){if(a.getBoundingClientRect().top>170)break;c=a.id}
 $('#progress').style.width=Math.min(100,100*scrollY/Math.max(1,root.scrollHeight-innerHeight))+'%'
 if(active!==c){
  active=c;if(c.startsWith('c'))store('last',c)
  all('aside nav a').forEach(a=>a.classList.toggle('curr',a.hash==='#'+c))
  const here=$('aside nav .curr')
  if(here){const r=here.getBoundingClientRect();if(r.top<70||r.bottom>innerHeight-12)$('aside').scrollTop+=r.top-innerHeight*.45}
 }
 raf=0
}
addEventListener('scroll',()=>{if(!raf)raf=requestAnimationFrame(scroll)},{passive:true});scroll()
async function copy(b,s){
 let yes=false
 try{await navigator.clipboard.writeText(s);yes=true}catch{
 const t=node(b.parentElement,'textarea');t.value=s;t.style.cssText='position:fixed;opacity:0';t.select();try{yes=document.execCommand('copy')}catch{};t.remove()
 }
 const old=b.textContent;b.textContent=yes?'已复制':'请选中复制';setTimeout(()=>b.textContent=old,1600)
}
all('.snippet button').forEach(b=>b.onclick=()=>copy(b,$('pre',b.closest('.snippet')).textContent))
function source(name){
 openDialog('项目源码')
 const files=Object.keys(src);let ind=Math.max(0,files.indexOf(name))
 const s=selector(filter,'源码文件',files.map(f=>[f,f]),draw,ind)
 const b=button(filter,'复制文件',()=>copy(b,src[s.value]))
 const note=node(filter,'span','fine')
 function draw(){hits.replaceChildren();const code=src[s.value];const pre=node(hits,'pre','',code);pre.tabIndex=0;note.textContent=code.trimEnd().split('\n').length+' 行　·　仓库快照';hits.scrollTop=hits.scrollLeft=0}
 draw()
}
$('#source').onclick=()=>source('turnlab/sim.py')
all('article code').forEach(c=>{
 if(!c.closest('pre,summary')&&Object.hasOwn(src,c.textContent)){
  c.dataset.file=c.textContent;c.tabIndex=0;c.role='button';c.title='打开源码';c.onclick=()=>source(c.dataset.file)
  c.onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();c.click()}}
 }
})
function entry(target,phrase,sub,ans=false){
 let b=button(hits,'',()=>jump(target,ans),'row')
 node(b,'span','nrow',sub);b.append(document.createTextNode(phrase))
}
const label=e=>e.closest('article').id.slice(1)+'　'+$('h1',e.closest('article')).textContent
function search(){
 openDialog('全书检索')
 const q=node(filter,'input');q.placeholder='搜索页表、回执、预填充、EDF…';q.type='search'
 function draw(){
 hits.replaceChildren()
 const t=q.value.trim().toLowerCase()
 let n=0
 for(let a of all(t?'article .anchor,article h2,article .exercise':'article h2')){
  if(a.closest('.answer'))continue
  const content=a.textContent.replace(/\s+/g,' ').trim()
  const i=content.toLowerCase().indexOf(t)
  if(i<0)continue
  entry(a,(i>20?'…':'')+content.slice(Math.max(0,i-20),i+90),label(a),true)
  if(++n>=100)break
 }
 if(!n)text(hits,'未找到匹配段落。')
 hits.scrollTop=0
 }
 q.oninput=draw;q.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('button',hits)?.click()}
 q.focus();draw()
}
$('#find').onclick=search
addEventListener('keydown',e=>{if(e.key==='Escape')hideNav();if(e.key==='/'&&!D.open&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)){e.preventDefault();search()}})
$('#quiz').onclick=()=>{
 openDialog('课后习题与口试')
 const section=selector(filter,'课次',[['all','全部课程'],...chapters.map(c=>[c.id,label(c)])],draw)
 const level=selector(filter,'习题层次',[['all','全部层次'],['基础','基础'],['应用','应用'],['探究','探究']],draw)
 let tag='all',pool=[]
 const opts={all:'全部',again:'再练',fresh:'未标记',ok:'已掌握'},controls={}
 for(let k of Object.keys(opts))controls[k]=button(filter,opts[k],()=>{tag=k;draw()})
 const rand=button(filter,'随机抽题',()=>jump(pool[Math.floor(Math.random()*pool.length)]),'major')
 function draw(){
  hits.replaceChildren()
  const list=ques.filter(q=>(section.value==='all'||q.closest('article').id===section.value) && (level.value==='all'||q.parentElement.dataset.level===level.value))
  const match=(q,k)=>k==='all'||k===(ratings[q.dataset.qid]||'fresh')
  for(let k in controls){controls[k].textContent=opts[k]+' '+list.filter(q=>match(q,k)).length;controls[k].setAttribute('aria-pressed',tag===k)}
  pool=list.filter(q=>match(q,tag));rand.disabled=!pool.length
  pool.forEach(q=>entry(q,$('summary span',q).textContent,label(q)+'　/　'+q.parentElement.dataset.level+'　/　'+opts[ratings[q.dataset.qid]||'fresh']))
  if(!pool.length)text(hits,'此条件下暂时没有习题。')
  hits.scrollTop=0
 }
 draw()
}


const journal=recall('journal',{})
const draft=(id)=>journal[id]||''
function exportNotes(){
 const rows=['# TurnLab · 实验记录','',new Date().toISOString().slice(0,10),'']
 for(const c of chapters){
  rows.push('## '+label(c)+(done[c.id]?'　✓':''),'',draft(c.id)||'尚未记录。','')
  const again=all('details',c).filter(q=>ratings[q.dataset.qid]==='again')
  if(again.length)rows.push('### 再练','',...again.map(q=>'- '+$('summary span',q).textContent),'')
 }
 const a=el('a');a.href=URL.createObjectURL(new Blob([rows.join('\n')],{type:'text/markdown;charset=utf-8'}))
 a.download='TurnLab-notes.md';document.body.append(a);a.click();a.remove()
 setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
for(const c of chapters){
 const note=el('details','journal');node(note,'summary','','本课实验记录')
 const body=node(note,'div','answer');text(body,'记录保存在此浏览器，导出文件包含全书笔记和标为再练的题目。')
 const input=node(body,'textarea');input.setAttribute('aria-label',label(c)+'的记录');input.placeholder='实验条件与命令\n运行结果和原始文件\n反例与原因\n下一步验证';input.value=draft(c.id)
 const row=control(body);button(row,'导出全部笔记',exportNotes);const status=node(row,'span','fine')
 input.oninput=()=>{journal[c.id]=input.value;store('journal',journal)
 status.textContent=recall('journal',{})[c.id]===input.value?'已在本机保存':'仅本次有效，请导出'}
 c.insertBefore(note,$('.foot',c))
}
function installClock(id,choices){
const clock=el('div','clock')
$(id+' .subnav').after(clock)
const val=selector(clock,'训练时长',choices,reset)
const watch=node(clock,'b','mono')
let remain=0,timeout=0,until=0
function update(){const n=Math.ceil(remain/1000);watch.textContent=String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')}
function tick(){
 remain=Math.max(0,until-Date.now());update()
 if(!remain){clearInterval(timeout);timeout=0;play.textContent='重新开始';say('限时结束，请记录通过用例与未解决的问题。')}
}
const play=button(clock,'计时',()=>{
 if(timeout){tick();clearInterval(timeout);timeout=0;play.textContent='继续';return}
 if(!remain)reset();until=Date.now()+remain;timeout=setInterval(tick,300);play.textContent='暂停'
},'major')
function reset(){clearInterval(timeout);timeout=0;play.textContent='计时';remain=+val.value*60000;update()}
button(clock,'重置',reset);reset()


}
installClock('#c11',[['40','40 分钟'],['15','15 分钟'],['3','3 分钟']])
installClock('#c16',[['45','45 分钟'],['20','20 分钟'],['5','5 分钟']])
const action=control($('#c13 .subnav').parentElement)
$('#c13 .subnav').after(action)
button(action,'打开在线估计回放',()=>{display(5);jump($('#lab'))},'major')
button(action,'查看估计器源码',()=>source('turnlab/online.py'))
