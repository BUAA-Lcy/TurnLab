// One offline file with an isolated reader, a shared progress summary and two source-backed labs.
function studyReader({lessons, prep, remember}){
  const {book,titles,rows,problems,figures,labRefs}=JSON.parse($('#companion').textContent)
  const r=id=>document.getElementById('r-'+id)
  const ids=Object.keys(titles).filter(k=>!k.includes('-'))
  const capstones={
    coding:{title:'原书的业务三选二',refs:labRefs.coding,
      prompt:'候选动作没有变，只把时钟从 50 拨到 51，为什么总收益能从 11 变到 18？',
      verify:'到期时刻仍有效。50 时先拿 10 分，排斥了两条 9 分动作，只能再拿 1 分。51 时高分动作已过期，两条 9 分动作都能入选。这个反例检验的是贪心规则，不保证收益全局最大。',
      source:'practice/book_starter.py',lesson:'11',deliver:'按书中节奏，选题 2 分钟，独立写两题各 16 分钟，最后 6 分钟跑测试并讲边界。'},
    recovery:{title:'恢复路径的选择',refs:labRefs.recovery,
      prompt:'A 正在排队，B 可以重算或迁移。哪条路先恢复？两份请求平分带宽时，原判断还能成立吗？',
      verify:'默认把 1 GiB 按 25 GiB/s 搬运需 40 ms，串行总耗时 20 + 8 + 40 = 68 ms。若两路均分，迁移变成 108 ms，B 重算为 85 ms，比 A 排队 90 ms 还快。这里的终点是能继续处理新增内容的时刻。',
      source:'turnlab/recovery.py',lesson:'12',deliver:'手推迁移胜过重算的带宽阈值，改变竞争或重叠条件，再说明哪些量必须在真实机器上测。'}
  }
  const cautions={
    '01':'先标清轴。书 §20.5 的 causal_mha 从输入和权重投影开始。项目 masked_mha 接收已拆头的 Q、K、V 和有效位掩码，全掩码行也要处理。',
    '04':'项目丢弃过期的只读结果。换成会写入外部系统的工具，本地取消无法证明写入失败。按 §12.4 说明如何用原操作标识查证结果。',
    '06':'书 §8.2 的动态批处理属于背景。当前 simulate 是单服务台、非抢占，保留池与活跃工作区分开计算。',
    '08':'书 §9.3 与项目给出的引擎版本及服务参数不同。沿用同一套环境和接口完成一轮，再对照另一套。用项目脚本前先 dry-run。',
    '09':'书 §9.1 讨论最后词元，bench.e2e_ms 对成功请求计到 [DONE]。itl_ms 是文本帧间隔。书 §9.3 的请求到达率与项目固定并发数也不是同一变量。',
    '10':'§24.4 给定的是 8 GiB 纯缓存空间。--card 8 表示整卡 8 GiB，还会扣除权重和工作区。',
    '11':'这里是 latest_evidence、busy_ms、dispatch。书 §24.2 的 audit、accept、replay 另有作答区和判题器。',
    '12':'书 §27.7 与本课白板题比较恢复路线。turnlab.resume 只做模型数值核验，路径选择另用 turnlab.recovery。',
    '14':'书的配对思路在这里以一批种子为重采样单位。同一批的任务共享队列，不能当作独立样本。',
    '17':'书 §7.2 的容量公式需要层数。本课只测一层。实机计时不包含分配动作。按 §3.3 算强度时需说明统计哪一级的传输量，空槽容量不能当作实际读取量。',
    '18':'书 §27.5 的版本回归可用四格表复核。本次只有淘汰粒度变化，不能把这批已看过的种子算作新留出集。',
    coding:'这三道题对应自学书 §24.2，作答文件是 practice/book_starter.py。第 11 课的 practice/starter.py 保留给另一套工程题。',
    recovery:'此处是给定条件下的推算。第 05 课检查前缀能否正确复用，第 18 课决定保留多少页。这三个问题要分开验证。'
  }
  const allCards={...rows,...capstones}
  const progress=recall('reading.v1',{}), state=recall('reading.book',{})
  let key='17', target='top', ready=false, last='reading'
  const checks=['不看书也能手算或画出过程','独立复现，并记录原始数据或测试','隔天换一个条件，能解释结论是否成立']
  const titleFor=k=>capstones[k]?.title||k+'　'+lessons[k].title
  const link=(box,url,label,css='')=>{const a=node(box,'a',css,label);a.href='#'+url;return a}
  const count=()=>Object.keys(allCards).filter(id=>progress[id]?.checks?.filter(Boolean).length===3).length
  const saved=()=>{
    r('state').textContent='自评三项通过 '+count()+' / '+Object.keys(allCards).length
    r('state').textContent+='　·　原书已读 '+ids.filter(id=>state.done?.[id]).length+' / '+ids.length
    const stored=recall('reading.v1',{})[key]
    r('saved').textContent=stored&&JSON.stringify(stored)===JSON.stringify(progress[key])?'记录已存到本机，可在顶部导出复盘。':'勾选属于自评。读完原书和通过实验分别记录。'
  }
  function budget(){
    const h=+r('hours').value, box=r('ranges')
    r('week').textContent=h
    box.replaceChildren()
    for(const [title,a,b] of [['面试重点复习',30,45],['独立掌握当前工程',100,150],['再学完原书其余内容',135,205]]){
      const line=node(box,'div')
      node(line,'span','',title+' · '+a+'–'+b+' h')
      node(line,'b','',Math.ceil(a/h)+'–'+Math.ceil(b/h)+' 周')
    }
  }
  r('hours').value=recall('reading.hours',10)
  r('hours').oninput=()=>{budget();remember('reading.hours',+r('hours').value)}
  budget()
  r('explain').textContent='三行是各自的总量，不能相加。假定已能用 Python 和命令行，能使用一台 NVIDIA 机器。工程 100–150 小时包括原理与手算 18–24、实验复现 20–30、独立编程 20–30、GPU 对照 12–20、独立改策略 20–30、隔天复测与答辩 10–16。覆盖全书另加 35–55。先做一周再按实耗校准。当前尚无完整多卡引擎实训。'
  const shelf=r('shelf')
  r('guide').onclick=()=>{
    const manual=r('manual')
    manual.hidden=!manual.hidden
    r('guide').setAttribute('aria-expanded',String(!manual.hidden))
    r('guide').textContent=manual.hidden?'分阶段学习指南':'收起指南'
  }
  r('manual').onclick=e=>{
    const a=e.target.closest('a')
    if(!a)return
    if(a.dataset.source){
      e.preventDefault()
      source(a.dataset.source)
    }else r('guide').click()
  }
  node(shelf,'span','',ids.length+' 章　·　'+problems+' 道原书习题　·　'+figures+' 幅动态图。带实验链接的小节可直接跳回实训，其他内容作为扩展阅读。')
  for(const id of ids){
    const a=link(shelf,'read-'+id,titles[id])
    a.prepend(el('b','',id.slice(2).padStart(2,'0')))
    r('chapters').add(new Option(id.slice(2)+'　'+titles[id],id))
  }
  r('index').onclick=()=>{shelf.hidden=!shelf.hidden;r('index').textContent=shelf.hidden?'全书目录':'收起目录'}
  r('chapters').onchange=e=>location.hash='read-'+e.target.value
  for(const k of [...Object.keys(capstones),...Object.keys(rows).sort()])r('pick').add(new Option(titleFor(k),k))
  r('pick').onchange=e=>location.hash='join-'+e.target.value
  function snippet(box,command){
    const area=node(box,'div','s-code')
    const b=button(area,'复制',()=>copy(b,command))
    node(area,'pre','',command)
  }
  function recovery(box){
    const area=node(box,'div','r-challenge')
    node(area,'b','','改一项条件，复算三条路径')
    text(area,'A 等 90 ms，B 等 20 ms，迁移固定开销 8 ms。默认 32 层，8 个 KV 头，头维 128，BF16。每位置共 128 KiB，只传可复用的有效数据。')
    const inputs=node(area,'div','r-table'), values={}
    for(const [name,title,def] of [['tokens','可用前缀长度',8192],['bw','独占带宽 GiB/s',25],['prefill','重算成本 ms',65]]){
      const label=node(inputs,'label','',title), ip=node(label,'input')
      ip.id='r-'+name;ip.type='number';ip.min=name==='tokens'?1:0;ip.step=name==='tokens'?1:'any';ip.value=def
      values[name]=ip
    }
    const dest=node(area,'div')
    function render(){
      dest.replaceChildren()
      const n=values.tokens.valueAsNumber, bw=values.bw.valueAsNumber, cost=values.prefill.valueAsNumber
      if(!Number.isSafeInteger(n)||n<1||![bw,cost].every(x=>Number.isFinite(x)&&x>=0)){text(dest,'请填正整数长度，以及非负的带宽和重算时间。');return}
      const gib=n/8192
      const rows=[]
      for(const [title,speed,overlap,space] of [['独占串行',bw,false,true],['允许重叠',bw,true,true],['两路均分',bw/2,false,true],['B 无空间',bw,false,false]]){
        const transfer=speed>0?8+1000*gib/speed:Infinity
        const times=[90,space?20+cost:Infinity,space?(overlap?Math.max(20,transfer):20+transfer):Infinity]
        rows.push([title,...times.map(v=>Number.isFinite(v)?+v.toFixed(3):'不可用'),['留在 A','B 重算','迁移'][times.indexOf(Math.min(...times))]])
      }
      table(dest,['条件','A 等待 ms','B 重算 ms','迁移 ms','先恢复'],rows)
      text(dest,'迁移量 '+Number(gib.toPrecision(6))+' GiB。改前缀长度后请单独调整重算成本。相同耗时依次优先本地、重算、迁移。')
      snippet(dest,'python -m turnlab.recovery --tokens '+n+' --bw '+bw+' --prefill-ms '+cost)
    }
    inputs.oninput=render;render()
    button(area,'看实验讲义与手算步骤',()=>source('docs/recovery.md'))
  }
  function coding(box){
    const area=node(box,'div','r-challenge')
    node(area,'b','','40 分钟 · 原书 §24.2')
    table(area,['选题','独立实现','必须解释的边界'],[['A　供需运营','audit','取回缺失和展示缺失的分母一样吗？'],['B　Robotaxi','accept','时钟恰好等于截止时刻，还能选吗？'],['C　鲁班','replay','事件已发生但尚未入库，预测能看到吗？']])
    text(area,'先在 practice/book_starter.py 写解答。把 A 换成 B 或 C 可单独测试。没写时判题会失败，卡住再读提示。')
    snippet(area,'python -m practice.book_check --task A\npython -m practice.book_check --task A --hint 1')
    const fold=node(area,'details')
    node(fold,'summary','','做完以后 · 核对参考实现')
    const answer=node(fold,'div','r-answer')
    snippet(answer,'python -m practice.book_check --solution --trials 2000')
    button(answer,'读参考代码',()=>source('practice/book_solution.py'))
  }
  function card(id){
    key=Object.hasOwn(allCards,id)?id:key
    const c=allCards[key], lab=c.lesson||key
    const topic=r('topic'), extra=r('extra'), ratings=r('checks')
    r('pick').value=key
    all('.r-quick a').forEach(a=>a.toggleAttribute('aria-current',a.hash==='#join-'+key))
    topic.replaceChildren();extra.replaceChildren();ratings.replaceChildren()
    node(topic,'div','s-meta',titleFor(key))
    node(topic,'h2','',c.prompt)
    for(const ref of c.refs)link(topic,'read-'+ref,'§ '+titles[ref]+' ↗','r-ref')
    text(topic,c.deliver||lessons[key].deliver)
    if(cautions[key])text(topic,cautions[key],'s-note')
    const answer=node(topic,'details')
    node(answer,'summary','','先独立判断，再核对解释')
    node(answer,'div','r-answer',c.verify)
    const controls=node(topic,'div','r-actions')
    if(capstones[key])link(controls,'r-extra','开始原书练习 ↓','s-cta').onclick=e=>{e.preventDefault();extra.scrollIntoView()}
    else link(controls,'c'+lab,'去第 '+lab+' 课实验 →','s-cta')
    button(controls,capstones[key]?'看作答区或实现':'读对应源码',()=>source(c.source))
    link(controls,'talk-'+lab,'第 '+lab+' 课口试 ↗')
    if(['05','09','18'].includes(key))link(controls,'prefix','前缀续算 ↗')
    if(['04','11','17'].includes(key))link(controls,'streams','执行流与事件 ↗')
    if(['07','09','17'].includes(key))link(controls,'streams-time','同步计时 ↗')
    if(['02','04','06','17'].includes(key))link(controls,'lease','物理页回收 ↗')
    if(key==='03'||key==='04')link(controls,'receipts','回执与条件提交 ↗')
    if(key==='05'||key==='11')link(controls,'position','旋转位置与续算 ↗')
    if(['05','10'].includes(key))link(controls,'tp','张量并行 ↗')
    if(key==='05')link(controls,'weights','从词元到输出 ↗')
    if(key==='06'||key==='09')link(controls,'batch','逐轮安排请求 ↗')
    if(key==='01'||key==='05')link(controls,'axes-tiles','因果分块演算 ↗')
    if(key==='01'||key==='11')link(controls,'axes','逐项演算分组查询 ↗')
    if(key==='17')link(controls,'warp','逐束演算转置 ↗')
    if(key==='05')link(controls,'gemm-scale','矩阵乘法与投影 ↗')
    if(key==='coding')coding(extra)
    if(key==='recovery')recovery(extra)
    const record=progress[key]??={note:'',checks:[false,false,false]}
    const save=()=>{remember('reading.v1',progress);saved()}
    r('note').value=record.note
    r('note').oninput=e=>{record.note=e.target.value;save()}
    checks.forEach((name,i)=>{
      const line=node(ratings,'label'), cb=node(line,'input')
      cb.type='checkbox';cb.checked=record.checks[i];line.append(name)
      cb.onchange=()=>{record.checks[i]=cb.checked;save()}
    })
    saved()
    const resume=r('resume')
    resume.hidden=!state.place
    resume.href='#read-continue'
  }
  const frame=r('frame')
  const goto=()=>frame.contentWindow.postMessage({book:'turnlab/reading/1',event:'goto',value:target},'*')
  const anchor=id=>id==='top'||Object.hasOwn(titles,id)||/^(?:(?:place|q)\d+|lab-[a-z\d-]+)$/.test(id)
  function open(id){
    target=id==='continue'?state.place:id
    if(!anchor(target))target='top'
    r('chapters').value=target.split('-')[0]
    r('return').href='#'+last
    r('return').textContent=Prestudy.matches(prep,last)?'← 回课前自测':TensorParallel.matches(last)?'← 回张量并行':PrefixLesson.matches(last)?'← 回前缀续算':Streams.matches(last)?'← 回执行流与事件':Lease.matches(last)?'← 回物理页回收':Receipts.matches(last)?'← 回工具回执':Position.matches(last)?'← 回旋转位置':last==='weights'?'← 回模型演算':last==='batch'?'← 回连续批处理':Gemm.matches(last)?'← 回矩阵乘法':Warp.matches(last)?'← 回转置实验':Axes.matches(last)?'← 回数学准备':last==='journey'?'← 回综合实验':last.startsWith('c')?'← 回实验课':'← 回联读'
    if(ready)goto()
    else if(!frame.hasAttribute('srcdoc')){
      const initial=JSON.stringify(state).replace(/</g,'\\u003c')
      frame.srcdoc=book.replace('/* initial-reading-state */null',()=>initial)
    }
  }
  window.addEventListener('message',e=>{
    if(e.source!==frame.contentWindow||e.data?.book!=='turnlab/reading/1')return
    const {event,value}=e.data
    if(event==='ready'){ready=true;goto()}
    if(event==='progress'&&value&&typeof value==='object'){
      const {done,rated,font,dark,place}=value
      Object.assign(state,{done,rated,font,dark,place})
      remember('reading.book',state)
    }
    if(!document.body.classList.contains('reading'))return
    if(event==='join'&&Object.hasOwn(allCards,value))location.hash='join-'+value
    if(event==='supplement'&&typeof value==='string'&&Journey.accepts(value))location.hash=value
    if(event==='chapter'&&anchor(value))r('chapters').value=value
    if(event==='position'&&anchor(value)){
      target=value
      r('chapters').value=value.split('-')[0]
      history.replaceState(null,'','#read-'+target)
    }
  })
  function route(hash){
    const reading=hash.startsWith('read-')
    document.body.classList.toggle('reading',reading)
    if(reading){
      open(hash.slice(5));return 'reader'
    }
    if(hash==='reading'||hash.startsWith('join-')){
      card(hash.slice(5));last='join-'+key;return 'reading'
    }
    if(Prestudy.matches(prep,hash)||TensorParallel.matches(hash)||PrefixLesson.matches(hash)||Streams.matches(hash)||Lease.matches(hash)||Receipts.matches(hash)||Position.matches(hash)||hash==='weights'||hash==='batch'||hash==='journey'||Axes.matches(hash)||Warp.matches(hash)||Gemm.matches(hash)||/^c\d+/.test(hash))last=hash
    if(hash==='home'||hash==='paths')last='join-'+key
    return hash
  }
  function exportTo(lines){
    lines.push('## 自学书与实验','', '原书已读章节　'+(ids.filter(id=>state.done?.[id]).map(id=>titles[id]).join('、')||'尚未标记'),'')
    for(const [k,item] of Object.entries(progress)){
      if(!Object.hasOwn(allCards,k)||!item.note&&!item.checks.some(Boolean))continue
      lines.push('### '+titleFor(k),'',allCards[k].refs.map(x=>titles[x]).join(' / '),'',allCards[k].prompt,'',item.note,'',...checks.map((x,i)=>'- ['+(item.checks[i]?'x':' ')+'] '+x),'')
    }
  }
  return {route,exportTo}
}
