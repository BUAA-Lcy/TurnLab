const $=(s,root=document)=>root.querySelector(s), many=(s,root=document)=>Array.from(root.querySelectorAll(s))
const by=id=>document.getElementById(id), own=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key)
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const data=JSON.parse(by('pack').textContent), sources=JSON.parse(by('sources').textContent)
const feed=by('feed'), head=by('head'), sheet=by('sheet'), box=by('sheetbody'), page=document.documentElement
const nodes=many('#content .chapter'), chapters=nodes.filter(c=>c.id.startsWith('ch')), courses=nodes.filter(c=>!c.id.startsWith('ch'))
const nodeMap=new Map(nodes.map(c=>[c.id,c])), bookQ=many('#content .quiz').filter(q=>q.id.startsWith('q')), classQ=many('#content .quiz').filter(q=>!q.id.startsWith('q'))
const info=Object.fromEntries(data.lessons.map(item=>[item.id,item]))
const caption=c=>c.id.startsWith('ch')?'第 '+c.id.slice(2)+' 章':'实验课 '+c.id.slice(1)
const nameOf=c=>$('h1',c).textContent
const titleOf=id=>by(id)?.textContent.trim().replace(/^\d+\.\d+\s*/,'')||''
const anchors=c=>many('h2,.quiz,figure.lab',c)
const cards=new Map()
for(const q of [...bookQ,...classQ]){
  cards.set(q.id,{key:q.id,level:q.parentElement.dataset.level,kind:q.id.startsWith('q')?'book':'course',c:q.closest('.chapter'),q:$('.qname',q).textContent})
}
data.lessons.forEach((item,i)=>{
  const c=courses[i], id=item.id
  for(const [kind,q] of [['test',data.quick[i].prompt],['link',data.cards[id]?.prompt],['talk',item.question]]){
    if(q)cards.set(kind+'-'+id,{key:kind+'-'+id,kind,c,q})
  }
})
const KEY='turnlab.phone.v1'
const defaults=()=>({roadmap:Roadmap.clean(data.roadmap),prep:{},journey:Journey.clean(data.journey),theme:'auto',size:18,done:{},marks:{},notes:{},scores:{},pos:{},last:'',pick:1})
const validPlace=id=>!!by(id)?.closest('.chapter')&&/^(ch\d+(-\d+)?|c\d+(s\d+)?|cq\d+-\d+|q\d+|lab-[\w-]+)$/.test(id)
function clean(obj){
  if(!obj||typeof obj!=='object'||Array.isArray(obj))throw Error('文件格式有误')
  const clean=defaults()
  clean.roadmap=Roadmap.clean(data.roadmap,obj.roadmap)
  clean.prep=Prestudy.clean(data.prep,obj.prep)
  clean.journey=Journey.clean(data.journey,obj.journey)
  if(['light','warm','dark','auto'].includes(obj.theme))clean.theme=obj.theme
  if([16,18,20,22].includes(obj.size))clean.size=obj.size
  if(nodeMap.has(obj.last))clean.last=obj.last
  if(Number.isInteger(obj.pick)&&data.quick[obj.pick])clean.pick=obj.pick
  for(const [k,v] of Object.entries(obj.done||{}))if(nodeMap.has(k)&&v===true)clean.done[k]=true
  for(const [k,v] of Object.entries(obj.scores||{}))if(cards.has(k)&&['again','ok'].includes(v))clean.scores[k]=v
  for(const [k,v] of Object.entries(obj.marks||{}))if(validPlace(k)&&v===true)clean.marks[k]=true
  for(const [k,v] of Object.entries(obj.notes||{}))if(validPlace(k)&&typeof v==='string'&&v.trim())clean.notes[k]=v
  for(const [k,v] of Object.entries(obj.pos||{})){
    if(nodeMap.has(k)&&v&&validPlace(v.id)&&by(v.id).closest('.chapter').id===k&&Number.isFinite(v.offset)&&Number.isFinite(v.percent))
      clean.pos[k]={id:v.id,offset:Math.max(0,Math.min(1,v.offset)),percent:Math.max(0,Math.min(100,Math.round(v.percent)))}
  }
  return clean
}
let state=defaults(), noticeId
try{state=clean(JSON.parse(localStorage.getItem(KEY)||'{}'))}catch{by('volatile').hidden=false}
function save(){
  try{localStorage.setItem(KEY,JSON.stringify(state))}catch{by('volatile').hidden=false}
}
function toast(message){
  const t=by('toast')
  t.textContent=message;t.hidden=false;clearTimeout(noticeId)
  noticeId=setTimeout(()=>t.hidden=true,2100)
}
const scheme=matchMedia('(prefers-color-scheme: dark)')
function applyTheme(){
  page.dataset.theme=state.theme==='auto'?(scheme.matches?'dark':'light'):state.theme
  page.style.setProperty('--read',state.size+'px')
  $('meta[name=theme-color]').content=getComputedStyle(page).getPropertyValue('--bg').trim()
}
scheme.addEventListener?.('change',applyTheme)
applyTheme()
const iconButton=(action,key,text,more='')=>`<button class="iconbtn" data-action="${action}" aria-label="${text}" ${more}>${icon(key)}</button>`
const link=(id,title,style='btn')=>`<a href="#${id}" class="${style}">${title}</a>`
const btn=(key,title,style='btn',extra='')=>`<button data-action="${key}" class="${style}" ${extra}>${title}</button>`
const heading=(title,note='')=>`<h1>${esc(title)}</h1><p class="subtitle">${note}</p>`
const line=(title,end='')=>`<div class="line"><h2>${title}</h2>${end}</div>`
const tile=(key,color)=>`<span class="tile ${color}">${icon(key)}</span>`
const row=(route,title,sub='',prefix='',end=icon('next'))=>link(route,`${prefix}<div class="grow"><strong>${title}</strong>${sub?'<small>'+sub+'</small>':''}</div>${end}`,'row')
const tpRow=(id,badge='')=>row(id,'两台设备怎样合算一层','张量并行 · 分列演算 · 两进程实验',badge)
const list=html=>`<div class="list">${html}</div>`
const amount=obj=>Object.keys(obj).length
const scoreCount=(value,kind)=>[...cards.values()].filter(c=>(!kind||c.kind===kind)&&state.scores[c.key]===value).length
const settingsIcon=()=>iconButton('settings','sliders','阅读设置')
let route='', active=null, marks=[], current='', searchValue='', backDepth=0
let scrollTask=0, saveTask, timer=null, run=null
const label=id=>nodeMap.has(id)?nameOf(by(id)):by(id)?.matches('.lab')?data.figures[id.slice(4)]:cards.get(id)?.q||titleOf(id)
const at=id=>caption(by(id).closest('.chapter'))+' · '+label(id)
function bottom(items,selected=''){
  by('nav').innerHTML='<div class="navin">'+items.map(([dest,k,t])=>{
    const attr=dest===selected?'class="on" aria-current="page"':''
    return dest.startsWith('!')?`<button data-action="${dest.slice(1)}">${icon(k)}${t}</button>`:
      `<a href="#${dest}" ${attr}>${icon(k)}${t}</a>`
  }).join('')+'</div>'
}
function topbar(tab,sub=''){
  if(active){
    head.innerHTML=iconButton('back','back','返回')+`<strong class="grow ellip">${caption(active)} · ${esc(nameOf(active))}</strong>`+
      iconButton('mark','save','收藏本节','id="save-place"')+btn('settings','Aa','iconbtn','aria-label="阅读设置"')
    bottom([['!toc','list','目录'],['!pair','link','联读'],['!note','pencil','笔记'],['!next','more','下一节']])
  }else{
    head.innerHTML=(sub?iconButton('back','back','返回')+`<strong class="grow ellip">${sub}</strong>`:brand+'<span class="grow"></span>')+
      (route==='find'?'':link('find',icon('search')+'<span hidden>搜索</span>','iconbtn'))+settingsIcon()
    const glass=$('#head a[href="#find"]');if(glass)glass.setAttribute('aria-label','搜索')
    bottom([['home','home','首页'],['book','book','书架'],['practice','pencil','练习'],['self','user','我的']],tab)
  }
}
function openBox(title,html){
  $('#sheetbar strong').textContent=title
  box.innerHTML=html
  if(!sheet.open)sheet.showModal()
  sheet.scrollTop=0
}
function settings(){
  const themeLabels={auto:'跟随系统',light:'白色',warm:'暖纸',dark:'夜间'}
  const setting=(key,value,t)=>btn(key,t,'btn'+(state[key]===value?' picked':''),`data-value="${value}" aria-pressed="${state[key]===value}"`)
  openBox('阅读设置',`<h3>正文字号</h3><div class="count actions">${[16,18,20,22].map(v=>setting('size',v,v+'')).join('')}</div>
    <div class="spacer"></div><h3>阅读背景</h3><div class="actions">${Object.entries(themeLabels).map(([v,t])=>setting('theme',v,t)).join('')}</div>
    <div class="spacer"></div><div class="panel study-answer">一次工具调用，改变了哪些任务的完成时间？</div>
    <div class="actions">${btn('close','完成','btn primary')}</div>`)
}
const mini=[['page','跨页分配','512 → 513，新增多少字节？','grid','azure'],['trim','任务 59 的时间线','复用量增加时，任务为何仍可能超时？','clock','orange'],['recovery','跨卡恢复','传输带宽与迁移条件。','link','green']]
function miniList(){
  return list(mini.map(([k,t,s,i,color])=>row('mini-'+k,t,s,tile(i,color))).join(''))
}
function home(){
  const c=nodeMap.get(state.last), status=state.pos[state.last], n=status?.percent||0
  const title=c?esc(nameOf(c)):'人工智能基础设施<br>与智能体原理'
  const hero=`<a href="#${c?'resume-'+c.id:'ch1'}" class="hero">
    ${by('art').innerHTML}<div class="eyebrow">${icon('book')} ${c?caption(c)+' · 已读 '+n+'%':'上册　·　原理篇'}</div>
    <h1>${title}</h1><span class="pill">${c?'继续阅读':'第一章'}${icon('arrow')}</span>
    <span class="percent" style="width:${n}%"></span></a>`
  const shortcuts=[['book','book','原理篇','azure'],['course','labs','实验篇','green'],['figs','play','动态图','orange'],['talk','mic','模拟面试','purple']]
  const again=scoreCount('again')
  feed.innerHTML=hero+`<div class="shortcuts">${shortcuts.map(([k,i,t,color])=>link(k,tile(i,color)+t,'')).join('')}</div>`+
    list(row('roadmap','12 周主线',Roadmap.progress(state.roadmap),tile('clock','azure'))+
      row('diagnose','首周实验 · 两个服务都慢了，先查什么？','对照测量 · 现场推演',tile('labs','green'))+
      row('project','结课项目 · 诊断智能体','复算记录，比较同预算下的决策',tile('grid','purple'))+
      row('extensions','进阶选修','KV 量化 · 投机解码 · RL 采样 · AI 提案',tile('book','orange')))+
    list(row('prep','课前自测',Prestudy.brief(data.prep,state.prep),tile('pencil','azure')))+
    line('计算基础')+list(row('axes-read','从点积到分组查询','矩阵演算 · 程序辨误 · 分块注意力',tile('grid','green'))+
      row('warp-read','从矩阵转置到合并访存','并行计算 · 逐束演算 · 上机实验',tile('grid','azure'))+
      row('gemm-read','从内积到分块矩阵乘法','分轮求和 · 屋顶线 · 设备对照',tile('grid','orange')))+
    line('模型推理')+list(row('position','从平面旋转到相对位置','单位圆 · 前缀复用 · 双层模型检验',tile('labs','azure'))+
      row('weights','从词元编号到模型输出','权重与缓存 · 逐词元生成 · 留出检验',tile('labs','green'))+
      tpRow('tp',tile('labs','orange'))+
      row('prefix','留下两页，能少算多少','逐格演算 · 两层解码 · 设备实测',tile('labs','green')))+
    line('智能体与调度')+list(row('receipts','从工具回执到结论发布','回执核对 · 观测更新 · 条件提交',tile('labs','azure'))+
      row('lease','取消请求后，哪一页可以再用','共享页 · 读取保护 · 设备核对',tile('labs','azure'))+
      row('streams','两次读取，应该等哪一个事件','执行流 · 排次序 · 同步计时',tile('labs','azure'))+
      row('batch','从一批请求到每一轮计算','连续批处理 · 分块预填充 · 工具返回',tile('clock','purple'))+
      row('journey','综合实验　两次推理之间','数学准备 · 对照实验 · 阶段测验',tile('labs','azure')))+
    line('随堂练习',btn('refresh',icon('refresh')+' 换一题','more'))+'<div class="panel" id="quick"></div>'+
    (again?line('错题回顾')+list(row('drill-again','还有 '+again+' 道待复习','按作答记录复习',tile('undo','orange'))):'')+
    line('演示实验',link('figs','看全部图解 '+icon('next'),'more'))+miniList()+
    list(row('dispatch','逐次派发实验','排队时间 · 单次裁尾 · 全批统计',tile('clock','azure')))+
    line('按目标学习')+list(data.paths.filter(p=>!['main','all'].includes(p.id)).map(p=>row('path-'+p.id,esc(p.name),p.order.length+' 课 · '+p.minutes+' 分钟')).join(''))
  quick($('#quick'),data.quick[state.pick],true)
}
function quick(root,item,onHome){
  const key='test-'+item.id
  root.innerHTML=`<div class="decktag"><span class="tagname">${esc(info[item.id].title)}</span><span>单选</span></div>
     <p class="prompt">${esc(item.prompt)}</p>`+item.options.map((s,i)=>`<button class="choice"><b>${'ABC'[i]}</b>${esc(s)}</button>`).join('')+'<div aria-live="polite"></div>'
  const choices=many('.choice',root)
  choices.forEach((option,i)=>option.onclick=()=>{
    const correct=i===item.answer
    choices.forEach(x=>x.disabled=true)
    if(!correct){option.classList.add('wrong');option.insertAdjacentHTML('beforeend',icon('cross'))}
    choices[item.answer].classList.add('right')
    choices[item.answer].insertAdjacentHTML('beforeend',icon('tick'))
    grade(key,correct?'ok':'again')
    if(!onHome)$('#feed .more[data-action=next-card]').hidden=true
    const footer=onHome?btn('refresh','下一题','btn primary'):continueButton()
    root.lastElementChild.innerHTML=`<div class="explain"><strong>${correct?'答对了':'已加入再练 · 正确选项 '+'ABC'[item.answer]}</strong><p>${esc(item.why)}</p></div>
      <div class="actions">${link('c'+item.id,'看第 '+item.id+' 课')+footer}</div>`
    if(onHome)requestAnimationFrame(()=>{
      if(root.isConnected&&root.getBoundingClientRect().bottom>innerHeight-by('nav').offsetHeight)
        window.scrollBy(0,root.getBoundingClientRect().bottom-innerHeight+by('nav').offsetHeight+12)
    })
  })
}
function unitRow(c){
  const isBook=c.id.startsWith('ch'), pos=state.pos[c.id], unit=isBook?c.id.slice(2):c.id.slice(1)
  const text=many('h2',c).length+' 节　'+many('.quiz',c).length+' 题'+(pos?'　读至 '+pos.percent+'%':'')
  return row(pos?'resume-'+c.id:c.id,esc(nameOf(c)),text,`<span class="num">${unit.padStart(2,'0')}</span>`,state.done[c.id]?'<span class="done-mark">已读</span>':icon('next'))
}
function shelf(kind){
  const tabs=[['book','原理篇'],['course','实验篇'],['figs','图解'],['paths','路线']]
  feed.innerHTML='<div class="tabs">'+tabs.map(([id,t])=>link(id,t,'tab'+(kind===id?' on':''))).join('')+'</div>'
  if(kind==='paths'){
    feed.innerHTML+=list(data.paths.map(p=>row(p.id==='main'?'roadmap':'path-'+p.id,esc(p.name),p.order.length+' 课 · '+esc(p.intro))).join(''))
    return
  }
  if(kind==='figs'){
    feed.innerHTML+=line('演示实验')+miniList()+line('原理篇动态图 · 27 幅')+
      list(many('#content .lab').map(fig=>row(fig.id,esc(label(fig.id)),caption(fig.closest('.chapter')),tile('play','azure'))).join(''))
    return
  }
  const isBook=kind==='book'
  feed.innerHTML+=line(isBook?'人工智能基础设施与智能体原理':'TurnLab 实验课')+
    `<p class="subtitle">${isBook?'第三版 · 27 章 · 123 道习题':'Agent × AI Infra · 19 课 · 94 道习题'}</p>`+
    list((isBook?chapters:courses).map(unitRow).join(''))+(isBook?by('intro').innerHTML:'')
}
function find(){
  feed.innerHTML=`<input type="search" id="query" placeholder="搜索章节、公式、代码或题目" aria-label="全文搜索" value="${esc(searchValue)}"><div id="results"></div>`
  const query=by('query'), out=by('results')
  function update(){
    searchValue=query.value
    const term=searchValue.trim().toLowerCase()
    if(!term){
      out.innerHTML=line('常查主题')+'<div class="pair">'+['KV Cache','GQA','前缀','TTFT','页表','工具调用','vLLM','EMA'].map(t=>btn('term',t,'')).join('')+'</div>'
      return
    }
    const results=[]
    for(const c of nodes){
      let id=c.id
      for(const el of c.children){
        if(el.matches('h2,.lab'))id=el.id
        if(el.matches('.ed-problem'))id=$('.quiz',el).id
        if(el.matches('.pair,.pre,.tocline,.tail,.kicker,.desk-tip'))continue
        const text=(el.matches('.lab')?label(id):el.textContent).replace(/\s+/g,' ')
        const i=text.toLowerCase().indexOf(term)
        if(i<0||results[results.length-1]?.id===id)continue
        const snippet=(i>24?'…':'')+esc(text.slice(Math.max(0,i-24),i))+'<mark>'+esc(text.slice(i,i+term.length))+'</mark>'+esc(text.slice(i+term.length,i+term.length+35))+(text.length>i+term.length+35?'…':'')
        results.push({id,html:row(id,caption(c)+' · '+esc(nameOf(c)),snippet)})
      }
    }
    out.innerHTML=line(results.length+' 处匹配')+(results.length?list(results.map(x=>x.html).join('')):'<p class="subtitle">换一个关键词试试。</p>')
  }
  out.onclick=e=>{const b=e.target.closest('[data-action=term]');if(b){query.value=b.textContent;update()}}
  query.oninput=update
  update()
  if(!searchValue)query.focus({preventScroll:true})
}

// The exam timer lives in the header, so it can keep running across chapters.
let exam=null
function closeExam(){
  if(exam)exam.stop()
  exam=null;by('exambar').hidden=true;by('exambar').replaceChildren()
}
function openExam(total){
  const bar=by('exambar')
  if(exam){toast('已有编程计时。关闭后可重新设置。');return}
  bar.hidden=false
  exam=countdown(total,bar,closeExam)
}
function countdown(total,root,close=null){
  let left=total,until=0,task
  root.innerHTML='<div class="clock"><span class="time"></span><button>开始计时</button><button>重置</button>'+
    (close?'<button aria-label="关闭编程计时">×</button>':'')+'</div>'
  const [toggle,reset,dismiss]=many('button',root)
  const z=n=>String(n).padStart(2,'0')
  const stop=()=>{clearInterval(task);until=0}
  function tick(){
    if(until)left=Math.max(0,Math.ceil((until-Date.now())/1000))
    if(!left)stop()
    $('.time',root).textContent=z(Math.floor(left/60))+':'+z(left%60)
    toggle.textContent=until?'暂停':left===total?'开始计时':left?'继续':'重新开始'
  }
  toggle.onclick=()=>{
    if(until){tick();stop()}
    else{until=Date.now()+(left||total)*1000;task=setInterval(tick,250)}
    tick()
  }
  reset.onclick=()=>{stop();left=total;tick()}
  if(dismiss)dismiss.onclick=close
  tick()
  return {stop}
}
// A single grading record is shared by the reader, the decks and the retry queue.
const levelNames={basic:'基础',apply:'应用',inquiry:'探究'}
const names={basic:'基础练习',apply:'应用练习',inquiry:'探究练习',test:'随堂练习',book:'原理篇习题',course:'实验课习题',link:'联读迁移题',talk:'模拟面试',again:'需要再练'}
function grade(key,result){
  state.scores[key]=result
  updateGrade(by(key))
  save()
}
function updateGrade(q){
  if(!q?.matches('.quiz'))return
  const value=state.scores[q.id]
  q.classList.toggle('right',value==='ok')
  q.classList.toggle('wrong',value==='again')
  many('[data-rate]',q).forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.rate===value)))
}
function matching(kind){
  if(own(levelNames,kind))return [...cards.values()].filter(item=>item.level===levelNames[kind])
  return [...cards.values()].filter(item=>kind==='again'?state.scores[item.key]==='again':item.kind===kind)
}
function practice(){
  const n=scoreCount('again')
  feed.innerHTML=heading('练习','先独立作答。遇到困难时，可以查看提示或复习相应小节，再展开解答核对。')+
    list(row('drill-again','需要再练',n?'还有 '+n+' 道题':'选错或标记的题会收在这里',tile('undo','orange')))+
    list(row('prep','课前自测',Prestudy.brief(data.prep,state.prep),tile('pencil','azure')))+
    list(row('journey-exam','阶段测验','注意力、分页与任务调度 · 12 题',tile('clock','green')))+
    line('分层练习')+list(Object.keys(levelNames).map((key,i)=>{
      const group=matching(key), ok=group.filter(item=>state.scores[item.key]==='ok').length
      return row('drill-'+key,names[key],['概念与基本计算','条件分析与推导','反例、实验与论证'][i]+'　已掌握 '+ok+' / '+group.length,tile(['book','labs','link'][i],['azure','green','purple'][i]))
    }).join(''))+
    line('分组练习')+list(['test','book','course','link','talk'].map((k,i)=>{
      const count=matching(k).length, ok=scoreCount('ok',k)
      return row(k==='talk'?'talk':'drill-'+k,names[k],(k==='test'?'答对 ':k==='talk'?'90 秒口述 · 已掌握 ':'已掌握 ')+ok+' / '+count,tile(['bolt','book','labs','link','mic'][i],['azure','purple','green','azure','orange'][i]))
    }).join(''))+line('限时编程')+list(row('join-coding','原书业务三选二','40 分钟 · 对账、接纳与回放')+
      row('c11','实验课工程三选二','40 分钟 · 独立编程与算子加试')+row('c16','乱序回执处理器','45 分钟 · 在线估计与乱序事件'))
}
function talk(){
  feed.innerHTML=heading('模拟面试','选一道题，先口述 90 秒。对照三个要点自评，再接一道追问。计时器不录音。')+
    link('drill-talk','顺序练习 · 19 题','btn primary block')+
    list(matching('talk').map(item=>row(item.key,esc(item.q),caption(item.c)+' · '+esc(info[item.c.id.slice(1)].title))).join(''))
}
function continueButton(){
  return btn('next-card',run.index===run.items.length-1?'本轮小结':'下一题 '+icon('arrow'),'btn primary')
}
function startDeck(kind,focus){
  const items=matching(kind)
  if(!items.length){
    run=null
    feed.innerHTML=heading('需要再练','目前没有待复习的题目。')+link('practice','选一组练习')
    return
  }
  const at=focus?items.findIndex(x=>x.key===focus):items.findIndex(x=>state.scores[x.key]!=='ok')
  const i=Math.max(0,at)
  run={kind,index:0,items:[...items.slice(i),...items.slice(0,i)],route}
  drawCard()
}
function drawCard(){
  stopClock()
  const {items,index,kind}=run
  if(index>=items.length){
    const count=key=>items.filter(i=>state.scores[i.key]===key).length
    feed.innerHTML=heading('本轮小结',names[kind]+' · 共 '+items.length+' 题')+`<div class="panel count"><span><b>${count('ok')}</b>答对或掌握</span><span><b>${count('again')}</b>需要再练</span><span><b>${items.length-count('ok')-count('again')}</b>未评</span></div>`+
      '<div class="actions">'+btn('restart','再练一轮')+link('practice','返回练习','btn primary')+'</div>'
    window.scrollTo(0,0)
    return
  }
  const item=items[index],key=item.key,k=item.kind,id=item.c.id.slice(1)
  const from=k==='book'||k==='course'?key:item.c.id
  feed.innerHTML=line(names[kind]+'　'+(index+1)+' / '+items.length,btn('choose','选题 '+icon('list'),'more'))+
    '<div class="panel" id="card"></div><div class="actions">'+btn('prev-card','上一题','link',index?'':'disabled')+
    '<span class="grow"></span>'+link(from,'看原文','link')+btn('next-card','跳过','more')+'</div>'
  const panel=by('card')
  if(k==='test')quick(panel,data.quick.find(x=>x.id===id),false)
  else{
    const oral=k==='talk', learning=k==='link'
    const guide=item.level?$('.ed-guide',by(key).parentElement).outerHTML:''
    panel.innerHTML=`<div class="decktag">${caption(item.c)} · ${esc(nameOf(item.c))}</div><div class="prompt">${esc(item.q)}</div>`+
      (oral?'<div id="quick-clock"></div>':guide)+btn('reveal',oral?'查看评分要点与追问':'展开解析','btn primary block')+
      '<div id="solution" hidden></div>'
    if(oral)timer=countdown(90,by('quick-clock'))
    by('solution').innerHTML=(oral?`<div class="explain">对照口述内容，给自己打分</div>${info[id].rubric.map(x=>`<label class="row"><input type="checkbox"> ${esc(x)}</label>`).join('')}<div class="explain"><b id="points">0 / 3</b>　追问<p>${esc(info[id].follow)}</p></div>`:
      learning?`<div class="study-answer">${esc(data.cards[id].verify)}</div><div class="actions">${btn('source','读对应源码','link','data-src="'+data.cards[id].source+'"')}</div>`:
      `<div class="study-answer">${$('.ans',by(key)).innerHTML}</div>`)+
      '<div class="actions">'+btn('miss','需要再练','btn')+btn('pass','已掌握','btn primary')+'</div>'
    by('solution').querySelector('.act')?.remove()
    if(oral)by('solution').onchange=()=>by('points').textContent=many('#solution input:checked').length+' / 3'
  }
  window.scrollTo(0,0)
}
function stopClock(){
  if(timer)timer.stop()
  timer=null
}
function coding(){
  feed.innerHTML=heading('原书三选二','2 分钟选题，每题 16 分钟，最后 6 分钟复查。可先在手机上口述算法和边界，再在工程里独立编写。')+
    btn('timer','开启限时练习 · 40 分钟','btn block')+list([['21-2','A · 供需运营对账','audit'],['22-2','B · 候选动作接纳','accept'],['23-2','C · 历史数据回放','replay']].map(([n,t,s])=>row('ch'+n,t,s+' · 读背景')).join(''))+
    link('ch24-2','查看三道完整题面','btn primary block')+line('在电脑上判题')+
    '<p class="subtitle">编辑 practice/book_starter.py，以下命令在工程根目录运行，A 可换成 B 或 C。</p>'+
    codePanel('BASH','python -m practice.book_check --task A\npython -m practice.book_check --task A --hint 1')+
    '<div class="actions">'+btn('source','作答区','btn','data-src="practice/book_starter.py"')+btn('source','参考解','btn','data-src="practice/book_solution.py"')+'</div>'
}
function lab(key){
  const i=mini.findIndex(m=>m[0]===key)
  if(i<0)return home()
  const details=[['c17','ch7-3','turnlab/gpu_attention.py'],['c18','ch14-3','turnlab/retention.py'],['c12','ch27-7','turnlab/recovery.py']][i]
  feed.innerHTML=heading(mini[i][1],mini[i][2])+'<div id="demo"></div>'+
    '<div class="actions">'+link(details[1],'读原理')+link(details[0],'实验课 '+details[0].slice(1))+btn('source','读源码','btn','data-src="'+details[2]+'"')+'</div>'
  window.phoneLab(by('demo'),key,data)
  if(key==='trim')feed.insertAdjacentHTML('beforeend',link('dispatch-101-59-queue','逐次核对排队时间 →','btn primary block'))
}
function mine(){
  const done=arr=>arr.filter(x=>state.done[x.id]).length
  feed.innerHTML=heading('我的学习','只保存在当前浏览器。换设备或移动文件前，建议先导出备份。')+
    `<div class="panel count"><span><b>${done(chapters)}<small> / 27</small></b>原书已读</span><span><b>${done(courses)}<small> / 19</small></b>实验课已读</span><span><b>${scoreCount('again')}</b>需要再练</span></div>`+
    line('学习记录')+list(row('saved','我的收藏',amount(state.marks)+' 个位置',tile('save','azure'))+
       row('notes','读书笔记',amount(state.notes)+' 条',tile('pencil','green'))+row('drill-again','需要再练',scoreCount('again')+' 道题',tile('undo','orange')))+
    line('资料与设置')+list(row('files','实验源码',amount(sources)+' 个工程文件',tile('code','purple')))+
    '<div class="actions">'+btn('settings','阅读设置')+btn('markdown','导出笔记')+'</div>'+line('学习备份')+
    '<div class="panel"><p>JSON 备份包含阅读位置、章节完成状态、做题记录、收藏、字号与笔记。可导入其他设备上的同版手机教材。</p><div class="actions">'+btn('backup','导出备份','btn primary')+btn('import','导入备份')+'</div></div>'+
    '<p class="small center" style="margin-top:22px">TurnLab 3.0 · 手机学习版<br>电脑联读版与手机版分别记录进度。</p>'
}
function records(notes){
  const ids=Object.keys(notes?state.notes:state.marks).reverse()
  feed.innerHTML=heading(notes?'读书笔记':'我的收藏',ids.length?'选择位置回到原文。':(notes?'阅读时点底部「笔记」记录想法。':'阅读时点右上角的书签，收藏当前小节。'))+
    ids.map(id=>`<div class="panel">${link(id,esc(at(id)),'link')}${notes?'<p class="savednote">'+esc(state.notes[id])+'</p>':''}<div class="actions">${btn(notes?'edit':'unsave',notes?'编辑笔记':'取消收藏','more','data-id="'+id+'"')}</div></div><div class="spacer"></div>`).join('')
}
function codePanel(label,code){
  return `<div class="src"><div class="cap"><span>${esc(label)}</span><button class="copy">复制代码</button></div><pre tabindex="0"><code>${esc(code)}</code></pre></div>`
}
function openFile(name){
  if(own(sources,name))openBox('工程源码',codePanel(name,sources[name]))
}
function exportState(asText){
  const lines=['# TurnLab 自学教材','',...Object.entries(state.notes).map(([id,n])=>'## '+at(id)+'\n\n'+n+'\n'),
    '## 收藏',...Object.keys(state.marks).map(id=>'- '+at(id)),'','## 需要再练',...matching('again').map(x=>'- '+caption(x.c)+' · '+x.q)]
  lines.push(...Roadmap.report(data.roadmap,state.roadmap))
  lines.push(...Prestudy.report(data.prep,state.prep))
  lines.push(...Journey.report(data.journey,state.journey))
  const value=asText?lines.join('\n'):JSON.stringify({format:'turnlab/phone/1',state},null,2)
  const blob=new Blob([value],{type:asText?'text/markdown;charset=utf-8':'application/json'})
  const a=document.createElement('a')
  a.href=URL.createObjectURL(blob)
  a.download='TurnLab_'+(asText?'学习笔记.md':'学习备份.json')
  document.body.append(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(a.href),60000)
  openBox('保存'+(asText?'笔记':'学习备份'),'<p>若浏览器未下载文件，可以复制下面的内容。备份请保存为 UTF-8 的 .json 文件。</p>'+codePanel(asText?'Markdown':'JSON',value))
}
by('import').onchange=async e=>{
  const file=e.target.files[0]
  if(!file)return
  e.target.value=''
  try{
    if(file.size>12000000)throw Error()
    const pack=JSON.parse(await file.text())
    if(pack?.format!=='turnlab/phone/1'||!pack.state?.pos||!pack.state?.scores||!pack.state?.notes)throw Error()
    const incoming=clean(pack.state)
    const parts=['axes','warp','gemm','batch','weights','position','receipts','lease','streams','sync','prefix','tp']
    const records=parts.reduce((n,k)=>n+amount(incoming.journey[k].notes),0)
    openBox('导入学习备份',`<p>包含 ${amount(incoming.notes)} 条课文笔记、${amount(incoming.journey.notes)+amount(incoming.journey.dispatch)+records} 条实验记录、${amount(incoming.marks)} 个收藏和 ${amount(incoming.scores)} 条做题记录，另有 ${amount(incoming.prep)} 问课前自测。导入时保留本机独有的内容，同一位置以备份为准。备份中有阶段测验记录时，将替换本机这份测验的作答。</p><div class="actions">${btn('close','取消')}<button class="btn primary" id="confirm-import">合并记录</button></div>`)
    by('confirm-import').onclick=()=>{
      for(const k of ['marks','done','pos','scores','notes','prep'])incoming[k]={...state[k],...incoming[k]}
      if(!pack.state.roadmap)incoming.roadmap.mode=state.roadmap.mode
      for(const mode of ['local','gpu'])
        incoming.roadmap[mode]={...state.roadmap[mode],...incoming.roadmap[mode]}
      if(!pack.state.journey)incoming.journey=state.journey
      else{
        incoming.journey.notes={...state.journey.notes,...incoming.journey.notes}
        for(const part of parts){
          if(!pack.state.journey[part])incoming.journey[part]=state.journey[part]
          else incoming.journey[part].notes={...state.journey[part].notes,...incoming.journey[part].notes}
        }
        incoming.journey.dispatch={...state.journey.dispatch,...incoming.journey.dispatch}
        const test=incoming.journey.exam
        if(!test.graded&&!test.startedAt&&!test.elapsedMs&&!Object.keys(test.answers).length)
          incoming.journey.exam=state.journey.exam
      }
      if(!incoming.last)incoming.last=state.last
      state=incoming;applyTheme();save();sheet.close();mine();toast('已合并学习记录')
    }
  }catch{toast('未能读取手机版 JSON 备份，原记录保留。')}
}

// Anchor the reading position to a section and its fractional offset, not screen pixels.
function updateReading(){
  if(!active)return
  const y=by('bar').getBoundingClientRect().height+18
  let previous=active, next=null
  for(const el of marks){
    if(el.getBoundingClientRect().top<=y)previous=el
    else{next=el;break}
  }
  current=previous.id
  const t=previous.getBoundingClientRect().top
  const end=next?next.getBoundingClientRect().top:active.getBoundingClientRect().bottom
  const max=Math.max(1,page.scrollHeight-window.innerHeight)
  const ratio=Math.min(1,Math.max(0,window.scrollY/max))
  state.pos[active.id]={id:current,offset:Math.max(0,Math.min(1,(y-t)/Math.max(1,end-t))),percent:Math.round(ratio*100)}
  state.last=active.id
  by('line').style.width=ratio*100+'%'
  const star=by('save-place')
  star.classList.toggle('chosen',!!state.marks[current])
  star.setAttribute('aria-pressed',String(!!state.marks[current]))
  star.setAttribute('aria-label',state.marks[current]?'取消收藏':'收藏本节')
}
function flush(){
  clearTimeout(saveTask)
  if(active){updateReading();save()}
}
window.addEventListener('scroll',()=>{
  if(!active||scrollTask)return
  scrollTask=requestAnimationFrame(()=>{
    scrollTask=0
    if(!active)return
    updateReading();clearTimeout(saveTask);saveTask=setTimeout(save,220)
  })
},{passive:true})
window.addEventListener('pagehide',flush)
document.addEventListener('visibilitychange',()=>{if(document.hidden)flush()})
function locate(el,offset=0){
  const i=marks.indexOf(el)
  const bottom=marks[i+1]?.getBoundingClientRect().top??active.getBoundingClientRect().bottom
  const t=el.getBoundingClientRect().top
  window.scrollTo(0,Math.max(0,window.scrollY+t-by('bar').offsetHeight-12+offset*Math.max(0,bottom-t)-(offset?6:0)))
}
function doneButton(){
  const b=$('.done',active), ok=!!state.done[active.id]
  b.setAttribute('aria-pressed',String(ok))
  b.textContent=ok?'✓ 已读完':(active.id.startsWith('ch')?'读完本章':'读完本课')
}
function openChapter(target,resume,fromReview){
  active=target.closest('.chapter')
  active.classList.add('active')
  document.body.classList.add('inbook')
  feed.hidden=true
  topbar()
  doneButton()
  many('.quiz',active).forEach(updateGrade)
  window.showFigures(active)
  marks=anchors(active)
  const pos=resume&&state.pos[active.id]
  if(pos)target=by(pos.id)||target
  if(target.matches('details.quiz')&&!resume&&!fromReview)target.open=true
  if(target===active&&!pos)window.scrollTo(0,0)
  else locate(target,pos?.offset||0)
  updateReading()
  save()
}
function note(id){
  openBox('学习笔记',`<p>${esc(at(id))}</p><textarea maxlength="18000" id="write" aria-label="笔记" placeholder="记录推导过程、实验结果或疑问……">${esc(state.notes[id]||'')}</textarea><p class="small">输入会自动保存，清空文字可移除这条笔记。</p><div class="actions">${btn('close','完成','btn primary')}</div>`)
  by('write').oninput=e=>{
    const v=e.target.value
    if(v.trim())state.notes[id]=v
    else delete state.notes[id]
    save()
    if(route==='notes')records(true)
  }
  by('write').focus()
}
function chapterMenu(){
  const targets=[active,...many('h2',active)]
  let here=targets[0]
  for(const el of targets)if(el.getBoundingClientRect().top<=by('bar').offsetHeight+20)here=el
  openBox(caption(active)+' · 目录',targets.map(el=>link(el.id,esc(el===active?nameOf(el):el.innerText.replace('\n','　')),el===here?'row here':'row')).join('')+
    '<div class="actions">'+link(active.id.startsWith('ch')?'book':'course','全部章节')+link('home','首页')+'</div>')
}
function pairs(){
  let links=''
  const tpLink=many('a[href^="#"]',active).find(a=>TensorParallel.matches(a.hash.slice(1)))
  if(tpLink)links+=tpRow(tpLink.hash.slice(1))
  if(active.id.startsWith('ch')){
    for(const r of Object.values(data.cards)){
      const refs=r.refs.filter(x=>x.startsWith(active.id+'-'))
      if(refs.length)links+=row('c'+r.id,'实验 '+r.id+' · '+esc(info[r.id].title),refs.map(x=>esc(titleOf(x))).join(' / '))
    }
    if(active.id==='ch24')links+=row('join-coding','原书三选二')
    if(active.id==='ch27')links+=row('join-recovery','试算跨卡恢复')
    if(!links)links='<p class="subtitle">本章是拓展阅读，目前没有直接对应的实验课。</p>'
    links+=link('course','全部实验课','btn block')
  }else{
    const id=active.id.slice(1), r=data.cards[id]
    if(r)links+=r.refs.map(ref=>row(ref,esc(titleOf(ref)),caption(by(ref).closest('.chapter')))).join('')+
      row('link-'+id,'联读练习',esc(r.prompt))
    links+=row('talk-'+id,'模拟面试',esc(info[id].question))
    if(r)links+=btn('source','读源码 · '+esc(r.source),'btn block','data-src="'+esc(r.source)+'"')
    if(id==='17'||id==='18')links+=link('mini-'+(id==='17'?'page':'trim'),'演示实验','btn block')
  }
  openBox('书与实验',links)
}
function goNext(){
  const next=many('h2',active).find(el=>el.getBoundingClientRect().top>by('bar').offsetHeight+20)
  if(next)go(next.id)
  else{
    const group=active.id.startsWith('ch')?chapters:courses
    go(group[group.indexOf(active)+1]?.id||'home')
  }
}
let closeJourney=()=>{}
function display(unit,restore=false,fromReview=false){
  closeJourney();closeJourney=()=>{}
  const back=document.querySelector('.ed-return')
  if(back&&back.previousElementSibling?.id!==unit)back.remove()
  Prestudy.backlink(data.prep,route,unit)
  route=unit==='top'||!unit?'home':unit
  if(sheet.open)sheet.close()
  if(active)active.classList.remove('active')
  active=null;marks=[];current='';stopClock()
  document.body.classList.remove('inbook')
  by('line').style.width='0'
  feed.innerHTML='';feed.hidden=false
  const resume=route.startsWith('resume-')
  const slug=resume?route.slice(7):route
  const el=by(slug)
  if(el?.closest('#content .chapter')){
    openChapter(el,resume,fromReview)
  }else{
    let tab='home',sub=''
    if(Roadmap.matches(route)){
      sub=Roadmap.titles[route]
      Roadmap.mount(feed,data.roadmap,state.roadmap,info,route,save,true)
    }else if(Prestudy.matches(data.prep,route)){
      sub='课前自测';tab='practice'
      Prestudy.mount(feed,data.prep,state.prep,route,save,true)
    }else if(Journey.accepts(route)){
      sub=TensorParallel.matches(route)?'张量并行':PrefixLesson.matches(route)?'前缀续算':route==='streams-time'?'完成、发现与归还':Streams.matches(route)?'执行流与事件':Lease.matches(route)?'物理页回收':Receipts.matches(route)?'工具回执':Position.matches(route)?'旋转位置':route==='weights'?'模型演算':route==='batch'?'连续批处理':Gemm.matches(route)?'矩阵乘法':Warp.matches(route)?'转置实验':Dispatch.matches(route)?'调度实验':route==='axes-tiles'?'分块注意力':Axes.matches(route)?'数学准备':'综合学习';tab=route==='journey-exam'?'practice':'home'
      closeJourney=Journey.mount(feed,data.journey,state.journey,save,route,
        {phone:true,source:openFile})
    }else if(route==='find'){sub='搜索';find()}
    else if(['book','course','figs','paths'].includes(route)){tab='book';shelf(route)}
    else if(route.startsWith('path-')&&data.paths.some(p=>p.id===route.slice(5))){
      tab='book';sub='学习路线'
      const path=data.paths.find(p=>p.id===route.slice(5))
      feed.innerHTML=heading(path.name,esc(path.intro))+list(path.order.map(id=>unitRow(by('c'+id))).join(''))
    }else if(route==='practice'){tab='practice';practice()}
    else if(route==='talk'){tab='practice';sub='口述自测';talk()}
    else if(route==='self'){tab='self';mine()}
    else if(route==='saved'||route==='notes'){tab='self';sub='学习记录';records(route==='notes')}
    else if(route==='files'){
      tab='self';sub='工程文件'
      feed.innerHTML=heading('实验源码','当前工程的离线快照。代码与命令请在电脑上运行。')+
        list(Object.keys(sources).sort().map(k=>btn('source',icon('code')+esc(k),'row','data-src="'+esc(k)+'"')).join(''))
    }else if(route==='join-coding'){sub='限时编程';tab='practice';coding()}
    else if(route.startsWith('mini-')||route==='join-recovery'){sub='演示实验';tab='book';lab(route==='join-recovery'?'recovery':route.slice(5))}
    else if(route.startsWith('drill-')||cards.has(route)){
      const kind=cards.get(route)?.kind||route.slice(6)
      tab='practice';sub=names[kind]||'练习'
      if(restore&&run?.route===route){
        drawCard()
        const last=run.fromReview
        if(last&&run.index===last.index&&by('card')){
          $('.ed-hint',by('card')).open=last.hint
          if(last.open)action('reveal',$('[data-action="reveal"]',by('card')))
        }
        delete run.fromReview
      }
      else startDeck(kind,cards.has(route)?route:null)
    }else{route='home';home()}
    topbar(tab,sub)
    window.scrollTo(0,0)
  }
  if(restore&&history.state?.phone===unit&&typeof history.state.y==='number'){
    window.scrollTo(0,history.state.y)
    if(active)updateReading()
  }
  document.title=(active?nameOf(active):'TurnLab 自学教材')+' · Agent × AI Infra'
}
function go(unit,fromReview=false){
  if(sheet.open)sheet.close()
  flush()
  if(unit===route){
    if(active&&by(unit))display(unit,false,fromReview)
    else window.scrollTo(0,0)
    return
  }
  try{
    history.replaceState({phone:route,y:window.scrollY,depth:backDepth},'')
    history.pushState({phone:unit,depth:backDepth+1},'','#'+unit)
    backDepth++
  }catch{location.hash=unit;return}
  display(unit,false,fromReview)
}
function onURL(){
  const id=location.hash.slice(1)||'home'
  if(route===id)return
  clearTimeout(saveTask)
  if(active)save()
  backDepth=history.state?.depth||0
  display(id,true)
}
if('scrollRestoration' in history)history.scrollRestoration='manual'
window.addEventListener('hashchange',onURL)
window.addEventListener('popstate',onURL)
function copyCode(b){
  const pre=$('pre',b.closest('.src,.snippet'))
  function manual(){
    const range=document.createRange()
    range.selectNodeContents(pre)
    const sel=getSelection()
    sel.removeAllRanges();sel.addRange(range)
    b.textContent='长按复制'
  }
  if(!navigator.clipboard?.writeText){manual();return}
  navigator.clipboard.writeText(pre.textContent).then(()=>{b.textContent='已复制'},manual)
}
function action(key,b){
  switch(key){
    case 'back': flush();if(backDepth>0)history.back();else go(active?(active.id.startsWith('ch')?'book':'course'):'home');break
    case 'close': sheet.close();break
    case 'settings':settings();break
    case 'theme':case 'size':{
      const pos=active?state.pos[active.id]:null
      state[key]=key==='size'?+b.dataset.value:b.dataset.value
      applyTheme();save();settings()
      if(pos)locate(by(pos.id),pos.offset)
      break
    }
    case 'mark':
      updateReading()
      if(state.marks[current])delete state.marks[current]
      else state.marks[current]=true
      save();updateReading();toast(state.marks[current]?'已收藏 · '+label(current).slice(0,18):'已取消收藏');break
    case 'unsave':delete state.marks[b.dataset.id];save();records(false);break
    case 'note':updateReading();note(current);break
    case 'edit':note(b.dataset.id);break
    case 'pair':pairs();break
    case 'toc':chapterMenu();break
    case 'next':goNext();break
    case 'refresh':{
      state.pick=(state.pick+1)%data.quick.length;save()
      const quickBox=by('quick')
      quick(quickBox,data.quick[state.pick],true)
      if(quickBox.getBoundingClientRect().top<70)quickBox.scrollIntoView({block:'start'})
      break
    }
    case 'reveal':
      stopClock();b.hidden=true
      if(by('quick-clock'))by('quick-clock').hidden=true
      by('solution').hidden=false
      break
    case 'choose':
      openBox('选题 · '+names[run.kind],run.items.map((item,i)=>btn('question',`<div><small>${caption(item.c)} · ${i+1}</small><div>${esc(item.q)}</div></div>`,'row'+(i===run.index?' here':''),'data-idx="'+i+'"')).join(''))
      break
    case 'question':sheet.close();run.index=+b.dataset.idx;drawCard();break
    case 'miss':case 'pass':grade(run.items[run.index].key,key==='miss'?'again':'ok');run.index++;drawCard();break
    case 'prev-card':if(run.index>0){run.index--;drawCard()}break
    case 'next-card':run.index++;drawCard();break
    case 'restart':run.index=0;drawCard();break
    case 'source':openFile(b.dataset.src);break
    case 'backup':case 'markdown':exportState(key==='markdown');break
    case 'import':by('import').click();break
    case 'timer':openExam(active?.id==='c16'?2700:2400);break
  }
}
document.addEventListener('click',e=>{
  if(e.defaultPrevented)return
  if(e.target===sheet){const r=sheet.getBoundingClientRect();if(e.clientY<r.top||e.clientX<r.left||e.clientX>r.right)sheet.close();return}
  const a=e.target.closest('a[href^="#"]')
  if(a&&!e.metaKey&&!e.ctrlKey&&!e.shiftKey){
    e.preventDefault()
    if(a.matches('.ed-review')&&a.closest('#card')&&run){
      run.fromReview={index:run.index,open:!by('solution').hidden,hint:$('.ed-hint',by('card')).open}
    }
    go(a.hash.slice(1),a.matches('.ed-return'));return
  }
  const b=e.target.closest('button,code[data-src]')
  if(!b)return
  if(b.dataset.action)action(b.dataset.action,b)
  else if(b.matches('code[data-src]'))openFile(b.dataset.src)
  else if(b.matches('.copy,.snippet button'))copyCode(b)
  else if(b.matches('.done')&&active){
    if(state.done[active.id])delete state.done[active.id]
    else state.done[active.id]=true
    save();doneButton()
  }else if(b.dataset.rate){
    const id=b.closest('.quiz').id
    if(state.scores[id]===b.dataset.rate){delete state.scores[id];save();updateGrade(by(id));toast('已取消标记')}
    else{grade(id,b.dataset.rate);toast(b.dataset.rate==='ok'?'已标记掌握':'已加入再练')}
  }
})
many('#content code').forEach(code=>{
  const k=code.textContent
  if(code.closest('pre,summary')||!own(sources,k))return
  code.dataset.src=k;code.tabIndex=0;code.setAttribute('role','button')
  code.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openFile(k)}}
})
document.body.classList.add('enhanced')
try{
  backDepth=history.state?.depth||0
  const initial=location.hash.slice(1)||'home'
  const reloading=performance.getEntriesByType('navigation')[0]?.type==='reload'||performance.navigation?.type===1
  const last=state.last
  const position=reloading&&by(initial)?.closest('.chapter')?.id===last&&state.pos[last]
  display(position?'resume-'+last:initial)
  // WebKit can perform native fragment scrolling after the startup script.
  if(position)window.addEventListener('pageshow',()=>{
    requestAnimationFrame(()=>{
      if(active?.id!==last||route!=='resume-'+last)return
      locate(by(position.id),position.offset)
      flush()
    })
  },{once:true})
  save()
}catch(e){
  document.body.classList.remove('enhanced')
  throw e
}
