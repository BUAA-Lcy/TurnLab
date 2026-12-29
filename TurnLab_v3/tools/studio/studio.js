(() => {
  'use strict'
  const {catalog, roadmap, prep, questions, replay, cpu, journey} = JSON.parse($('#study').textContent)
  const lessons = Object.fromEntries(catalog.lessons.map(q=>[q.id,q]))
  const s = key => document.getElementById('s-'+key)
  const put = (k, t) => { s(k).textContent=t }
  const activeLink = (links, match) => all(links).forEach(a=>a.toggleAttribute('aria-current',a.hash===match))
  const mark = (box, selected) => all('button',box).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===selected)))
  const notes = recall('v3.notes',{}), talks = recall('v3.talks',{}), picks = recall('v3.picks',{})
  const machines = []
  let currentStudy = replay, pickedSeed = 108, path = recall('v3.path','main'), mode='home', qid='17'
  let handle, deadline, left=90
  const trim = ()=>mode==='trim'
  function remember(k,data) {
    store(k,data)
    if(JSON.stringify(recall(k,null))!==JSON.stringify(data))say('浏览器存储不可用，请导出复盘。')
  }
  function local() {
    put('local',recall('v3.notes',{})[mode]===notes[mode] && notes[mode]?'已保存在本机':'可导出 Markdown')
  }
  s('log').oninput = e=>{notes[mode]=e.target.value;remember('v3.notes',notes);local()}
  s('theme').onclick = ()=>$('#theme').click()
  s('copy').onclick = e=>copy(e.currentTarget,s('command').textContent)
  put('count',catalog.lessons.length+' 课　·　'+questions+' 道习题　/　选学习路线 ↗')
  function buttons(key, values, fn, initial) {
    const box=s(key)
    box.replaceChildren()
    values.forEach((v,i)=>button(box,v,()=>{mark(box,i);fn(i)}))
    mark(box,initial)
    if(initial>=0)fn(initial)
  }
  function label(id,text) {
    const link=node(s('links'),'a','',text)
    link.href='#'+id
  }
  function file(name,txt) {button(s('links'),txt,()=>source(name))}
  // Coordinates refer to the final logical page. No device time is synthesized.
  function pageDrawing(i) {
    const n=511+i, count=Math.ceil(n/32), used=n-32*(count-1)
    const face='<path d="M-155 0 4 -69 155 -3 -4 67Z" fill="#1455c3" stroke="#a0cdff" stroke-width="1.2"/>'
    let drawing=''
    for(let k=0;k<4;k++){
      drawing+='<g transform="translate(231 '+(168-k*11)+')">'+face+'</g>'
    }
    drawing+='<path d="M76 85v48M386 82v48M227 151v49" stroke="#bfdeff" stroke-dasharray="3 5"/>'
    drawing+='<g transform="matrix(1 -.435 1 .435 76 85)">'
    for(let k=0;k<32;k++){
      const color=k>=used?'#0e41a6':k===used-1?'#85ffdd':'#7bbeff'
      drawing+='<rect x="'+(k%8*20)+'" y="'+(Math.floor(k/8)*38)+'" width="18" height="36" rx="1" fill="'+color+'" stroke="#dbf5ff" stroke-width=".9"/>'
    }
    drawing+='</g><g fill="none" stroke="#b8d7ff"><path d="M340 61 375 36h95M118 187 78 213H4"/></g>'
    drawing+='<g font-size="13" fill="white"><text x="468" y="28" text-anchor="end">末页 '+used+' / 32</text><text x="5" y="230">前 '+(count-1)+' 页已满</text></g>'
    s('plot').innerHTML=drawing
    put('index',n+' TOKENS')
    put('figtext','薄荷色为最后写入的位置')
    s('plot').setAttribute('aria-label',n+' 个位置，共 '+count+' 页，末页 '+used+' 个有效位置')
  }
  function poolDrawing(i) {
    const c=replay.case
    const original=c.residents.find(r=>r.id===c.victim).pages
    const rows=[['准入前',original,0],['整段淘汰',c.whole.remaining,c.pages],['裁掉尾页',c.trim.remaining,c.pages]]
    let svg=''
    rows.forEach(([title,keep,add],j)=>{
      let x=9
      svg+='<g transform="translate(0 '+(j*82+20)+')" opacity="'+(j===i?1:0.58)+'"><text x="9" y="0" fill="white" font-size="14">'+title+'</text>'
      for(const [size,color,title] of [[keep,'#8dceff','22'],[c.occupied-original,'#5583df','19 + 21'],[add,'#89ffe0','14'],[c.capacity-(c.occupied-original)-keep-add,'#0e3c93','空闲']]){
        if(!size)continue
        const w=462*size/c.capacity
        svg+='<rect x="'+x+'" y="12" width="'+(w-3)+'" height="39" rx="4" fill="'+color+'" stroke="#bbdbff"/><text x="'+(x+(w-3)/2)+'" y="37" fill="'+(title==='22'||title==='14'?'#002d72':'white')+'" font-size="13" text-anchor="middle">'+title+(size===32?'·':' · ')+size+'</text>'
        x+=w
      }
      svg+='</g>'
    })
    s('plot').innerHTML=svg
    put('index','STEP 35 · 288 PAGES')
    put('figtext','任务号 · 页数')
    s('plot').setAttribute('aria-label','满池 288 页，整淘后占用 128 页，裁尾后占用 288 页')
  }
  const labContent={
    home:{
      label:'实验篇　·　第 17 课',title:['序列长度与','缓存容量'],
      intro:'设某层有 2 个键值头，每头 64 维，各分量采用 FP16 格式，每页可容纳 32 个词元。若按所需最少页数分配，序列从 512 个词元增至 513 个时，键值张量的容量增加多少？',
      opts:['512 B','16 KiB','32 KiB'], correct:1,
      wrong:['512 B 是新增有效数据的大小。要给它单独分配一整页。','','32 KiB 对应每个数存 4 字节。这里的 FP16 只占 2 字节。'],
      answer:'每个位置的 K 和 V 共 2 × 2 × 64 × 2 = 512 B。第 17 页只写入了 1 个位置，分配量增加 32 × 512 B = 16 KiB，其中 15.5 KiB 尚未使用。预分配池的进程显存可能完全不变。',
      figtitle:'末页写入　/　8 × 4 槽',toggle:['511','512','513'],draw:pageDrawing,
      exp:'不同序列长度下的数值检验与计时',lead:'在工程根目录检查运行环境，依次测量长度为 511、512、513 时的数值误差与用时。各设备的结果分别保存。',
      probe:'增加一页能否推知时延的变化？',tip:'以 500 为中心长度，使三种长度所需页数相同，再按相反次序测量。试从长度、输入内容、页的排布和测量误差等方面，分析哪些因素仍可能影响结果。',
      commands:[['CUDA 实测','python -m turnlab.boundary doctor\npython -m turnlab.boundary run --backend cuda --out runs/gpu17'],['页内对照','python -m turnlab.boundary run --backend cuda --length 500 --out runs/inside17'],['逆序复测','python -m turnlab.boundary run --backend cuda --order desc --out runs/reverse17'],['CPU 对照','python -m turnlab.boundary run --backend cpu --out runs/cpu17'],['写时复制','python -m practice.page_check --hint 1\npython -m practice.page_check']],
      id:'17',proof:'实验记录与分析',load:'载入 summary.json'
    },
    trim:{
      label:'实验篇　·　第 18 课',title:['缓存淘汰与','任务完成时间'],
      intro:'考察种子 101 的第 35 次调用。页池已满，任务 22 占 192 页，任务 14 尚需 32 页。若只淘汰任务 22 末尾的 32 页，与淘汰其全部缓存相比，整批任务的按时完成率将怎样变化？',
      opts:['一定上升','保持不变','无法断定'],correct:2,
      wrong:['保留的前缀可能在恢复前失效，还会改变后续排队。','任务清单不变，服务时长和后续的排队顺序仍然可能变化。',''],
      answer:'整段淘汰后占用 288 − 192 + 32 = 128 页，部分淘汰后占用 288 页。保留下来的 160 页能否提高按时完成率，还取决于后续请求的到达与执行情况。本实验每页可容纳 16 个词元。',
      figtitle:'暂停池　/　冻结现场',toggle:['准入前','整淘','裁尾'],draw:poolDrawing,
      exp:'固定估计与派发方法，比较淘汰粒度',lead:'两组实验使用相同的任务清单，分别模拟任务的全部执行过程。所用的 32 个种子在第二版中已经考察过，故本次结果只用于探索。',
      probe:'复用量增加时，任务为何仍可能超时？',tip:'在下方选择种子 108。再打开第 18 课，追踪任务 35 的排队时间。用一句话解释为什么单个请求的少重算，不保证全局按时率更好。',
      commands:[['默认重放','python -m turnlab.retention --out runs/retention.json'],['容量充足','python -m turnlab.retention --preset roomy --out runs/roomy.json'],['改变负载','python -m turnlab.retention --preset mixed --out runs/mixed.json']],
      id:'18',proof:'各批次的配对结果',load:'载入 retention.json'
    }
  }
  function pickAnswer(i){
    const lab=labContent[mode], ok=i===lab.correct
    if(!picks[mode])picks[mode]={first:lab.opts[i]}
    picks[mode].last=i
    remember('v3.picks',picks)
    const result=s('answer')
    result.hidden=false
    result.replaceChildren()
    node(result,'b','',ok?'判断正确。　':lab.wrong[i]+'　')
    result.append(lab.answer)
  }
  function labPage(){
    const lab=labContent[mode]
    activeLink('.s-switch a','#'+mode)
    for(const k of ['label','intro','probe','figtitle','lead','tip','proof','load'])put(k,lab[k])
    put('exp-title',lab.exp)
    put('title',lab.title[0]);s('title').append(el('br'),lab.title[1])
    s('answer').hidden=true
    buttons('options',lab.opts,pickAnswer,picks[mode]?.last??-1)
    all('button',s('options')).forEach((b,i)=>b.prepend(el('span','','ABC'[i])))
    buttons('toggle',lab.toggle,lab.draw,trim()?0:1)
    buttons('actions',lab.commands.map(c=>c[0]), i=>put('command',lab.commands[i][1]), 0)
    s('links').replaceChildren()
    if(trim()){file('turnlab/sim.py','看 Pool.admit ↗');file('turnlab/retention.py','查看实验源码 ↗');label('c13','先修 · 在线估计')}
    else{file('docs/gpu.md','GPU 环境说明 ↗');file('turnlab/gpu_attention.py','Triton 源码 ↗');label('c02','先修 · 页表')}
    put('read','阅读第 '+lab.id+' 课 ↗')
    s('read').href='#c'+lab.id
    s('speak').href='#talk-'+lab.id
    label('join-'+lab.id,'原理篇与联读练习 ↗')
    s('log').value=notes[mode]||'';local()
    put('error','');showData()
  }

  const finite=x=>Number.isFinite(x)&&x>=0, int=x=>Number.isSafeInteger(x)&&x>0
  function check(ok){if(!ok)throw Error('文件类型不符、数据不全或校验失败。请使用本实验成功完成后生成的原始 JSON。')}
  function boundary(d){
    check(d?.schema==='turnlab/boundary/1'&&d.status==='ok'&&['cpu','cuda'].includes(d.backend)&&typeof d.device==='string')
    const c=d.config, width=d.backend==='cpu'?4:2
    check(typeof d.dtype==='string'&&d.dtype.startsWith(width===4?'fp32':'fp16')&&['asc','desc'].includes(c.order)&&['identity','shuffle'].includes(c.layout))
    check([c.length,c.page,c.kv_heads,c.heads,c.repeat,c.dim].every(int)&&c.repeat<=10000&&Array.isArray(d.rows)&&d.rows.length===3)
    const stride=2*c.kv_heads*c.dim*width
    d.rows.forEach((r,i)=>{
      check(r.passed===true&&r.length===c.length+i-1&&int(r.length)&&r.pages===Math.ceil(r.length/c.page)&&r.tail_tokens===r.pages*c.page-r.length)
      check(r.allocated_bytes===r.pages*c.page*stride&&r.valid_bytes===r.length*stride)
      check([r.median_ms,r.p95_ms,r.max_abs_error].every(finite)&&r.p95_ms>=r.median_ms)
      check(Array.isArray(r.samples_ms)&&r.samples_ms.length===c.repeat&&r.samples_ms.every(finite))
      const xs=r.samples_ms.slice().sort((a,b)=>a-b)
      for(const [q,value] of [[.5,r.median_ms],[.95,r.p95_ms]]){
        const t=(xs.length-1)*q, j=Math.floor(t)
        const result=xs[j]+(t-j)*(xs[Math.ceil(t)]-xs[j])
        check(Math.abs(result-value)<=1e-9*Math.max(1,result))
      }
    })
    return d
  }
  function retention(d){
    check(d?.schema==='turnlab/retention/1'&&d.kind==='simulation'&&Array.isArray(d.records)&&d.records.length===d.seeds&&d.seeds>=2&&d.seeds<=5000)
    check(int(d.config.count)&&Number.isSafeInteger(d.config.seed)&&typeof d.config.preset==='string')
    let sum=0,positive=0,negative=0
    d.records.forEach((r,i)=>{
      check(r.seed===d.config.seed+i)
      for(const a of [r.whole,r.trim]){
        check(Number.isSafeInteger(a.ontime)&&a.ontime>=0&&a.ontime<=d.config.count&&a.ontime_rate===a.ontime/d.config.count)
        check(Number.isSafeInteger(a.saved_tokens)&&finite(a.saved_tokens)&&finite(a.p95_ms))
      }
      const delta=r.trim.ontime-r.whole.ontime
      if(r.changes!==undefined){
        check(Array.isArray(r.changes)&&r.changes.length<=d.config.count&&new Set(r.changes.map(t=>t.id)).size===r.changes.length)
        let net=0
        for(const t of r.changes){
          check(Number.isSafeInteger(t.id)&&t.id>=0&&t.id<d.config.count&&finite(t.arrival_ms)&&finite(t.deadline_ms)&&t.deadline_ms>t.arrival_ms)
          for(const c of [t.whole,t.trim]){
            check([c.ready_ms,c.start_ms,c.end_ms,c.cached_tokens].every(finite)&&c.ready_ms>=t.arrival_ms&&c.ready_ms<=c.start_ms&&c.start_ms<c.end_ms)
          }
          const flip=(t.trim.end_ms<=t.deadline_ms)-(t.whole.end_ms<=t.deadline_ms)
          check(flip!==0);net+=flip
        }
        check(net===delta)
      }
      sum+=delta;positive+=Number(delta>0);negative+=Number(delta<0)
    })
    const e=d.effects.ontime_rate
    check([e.delta,e.lo,e.hi].every(Number.isFinite)&&e.lo>=-1&&e.lo<=e.hi&&e.hi<=1&&Math.abs(sum/d.seeds/d.config.count-e.delta)<1e-10)
    check(e.positive===positive&&e.negative===negative&&e.ties===d.seeds-positive-negative)
    if(d.first_difference)check(int(d.first_difference.step))
    return d
  }
  s('load').onclick=()=>s('file').click()
  s('file').onchange=async e=>{
    const f=e.target.files[0], requested=mode
    e.target.value=''
    if(!f)return
    try{
      if(f.size>8*1024**2)throw Error('文件超过 8 MiB，请载入较小的实验摘要。')
      const d=JSON.parse(await f.text())
      if(requested!==mode)return
      if(trim()){currentStudy=retention(d);pickedSeed=d.config.seed}
      else{if(machines.length===2)throw Error('已有两组记录，请先移除一组。');machines.push(boundary(d))}
      put('error','');showData()
    }catch(err){put('error',err instanceof SyntaxError||err instanceof TypeError?'无法解析这份实验记录。请检查文件类型和版本。':err.message)}
  }
  s('clear').onclick=()=>{if(trim()){currentStudy=replay;pickedSeed=108}else machines.length=0;put('error','');showData()}
  const ms = x=>Number(x.toPrecision(5))+' ms'
  function showData(){
    const box=s('evidence');box.replaceChildren()
    s('clear').hidden=trim()?currentStudy===replay:!machines.length
    if(trim()){drawPairs(box,currentStudy);return}
    if(!machines.length){
      text(box,'直接选择 runs/gpu17/summary.json。可先后导入两台机器的记录，也可以对比同一台机器的正序和逆序。文件只在当前页面读取。')
      button(box,'试读随书的两组 CPU 实测',()=>{
        machines.push(...cpu.map(boundary));put('error','');showData()
      })
      const fold=node(box,'details')
      node(fold,'summary','','还没上机？先看默认 CUDA 形状的理论值')
      table(fold,['序列长度','物理页','空槽','有效 K/V','分配 K/V'],[511,512,513].map(n=>[n,Math.ceil(n/32),Math.ceil(n/32)*32-n,n/2+' KiB',Math.ceil(n/32)*16+' KiB']))
      text(fold,'仅按 FP16 张量大小计算。运行时间与数值误差需要实测。')
      return
    }
    machines.forEach((d,i)=>{
      const c=d.config, row=control(box)
      node(row,'b','',String.fromCharCode(65+i)+(cpu.includes(d)?'　随书样本　':'　')+d.device+'　·　'+d.backend.toUpperCase())
      button(row,'移除',()=>{machines.splice(i,1);put('error','');showData()})
      text(box,[d.dtype,'页长 '+c.page,c.layout,c.order,'各 '+c.repeat+' 次',d.started_utc].join('　/　'))
      table(box,['长度','页数','尾部空槽','分配 KiB','中位数','P95','最大绝对误差'],d.rows.map(r=>[r.length,r.pages,r.tail_tokens,r.allocated_bytes/1024,ms(r.median_ms),ms(r.p95_ms),r.max_abs_error.toExponential(2)]))
    })
    if(machines.length===2){
      const [a,b]=machines, keys=['page','length','kv_heads','heads','dim','seed','layout','order','repeat']
      const diff=keys.filter(k=>a.config[k]!==b.config[k])
      for(const key of ['backend','dtype','device','version'])if(a[key]!==b[key])diff.push(key)
      if(JSON.stringify(a.runtime)!==JSON.stringify(b.runtime))diff.push('runtime')
      text(box,(diff.length?'两组差异项　'+diff.join('、')+'。':'已记录的配置相同。')+'分别检查组内重复与顺序效应。两个摘要无法单独分离硬件、编译和运行状态的影响。','s-note')
    }
    if(machines.length===2&&machines.every(d=>cpu.includes(d))){
      const diffs=machines.map(d=>ms(d.rows[2].median_ms-d.rows[1].median_ms))
      text(box,'看 513 减 512 的中位数差。两轮分别为 '+diffs.join(' 和 ')+'。同一台 Mac、同样的字节增量，差值却很不一样。只有一对次序相反的记录，能把差异归因给测量顺序吗？','s-note')
    }
    text(box,'CPU 为 FP32 主机墙钟，CUDA 为 FP16 存储、同流事件间隔。只在本页保留导入记录，换机前请导出复盘并保留原始 JSON。')
  }
  function showTimeline(out, row){
    const list=row.changes
    if(!list)return
    if(!list.length){
      text(out,'这一批没有任务跨过截止线。换一批看按时状态发生变化的任务。')
      if(currentStudy===replay)node(out,'a','j-entry','查看这一批的派发记录 →').href='#dispatch-'+row.seed+'-0'
      return
    }
    const menu=control(out)
    node(menu,'b','','逐任务对照')
    const chart=node(out,'div','s-chart')
    const options=list.map((t,i)=>[i,'任务 '+t.id+'　'+(t.trim.end_ms<=t.deadline_ms?'转为按时':'转为超时')])
    selector(menu,'按时状态发生变化的任务',options,draw)
    function draw(i) {
      const t=list[i]
      const end=Math.max(t.deadline_ms,t.whole.end_ms,t.trim.end_ms)
      const pct=ms=>100*ms/(end-t.arrival_ms)+'%'
      chart.replaceChildren()
      text(chart,'灰色为第二轮就绪前的时间，浅蓝为排队，深蓝为推理。竖线是截止点，距任务到达 '+(t.deadline_ms-t.arrival_ms).toFixed(3)+' ms。')
      const details=[]
      for(const [name,key] of [['整淘','whole'],['裁尾','trim']]){
        const call=t[key]
        const queue=call.start_ms-call.ready_ms, run=call.end_ms-call.start_ms, slack=t.deadline_ms-call.end_ms
        const line=node(chart,'div','s-line')
        node(line,'b','',name)
        const bar=node(line,'div','s-duration')
        bar.setAttribute('aria-hidden','true')
        for(const amount of [call.ready_ms-t.arrival_ms,queue,run])node(bar,'i').style.width=pct(amount)
        node(bar,'span').style.left=pct(t.deadline_ms-t.arrival_ms)
        node(line,'b',slack<0?'s-late':'',(slack<0?'晚 ':'余 ')+Math.abs(slack).toFixed(3)+' ms')
        details.push([name,(call.ready_ms-t.arrival_ms).toFixed(3),queue.toFixed(3),run.toFixed(3),call.cached_tokens,(call.end_ms-t.arrival_ms).toFixed(3)])
      }
      table(chart,['策略','就绪前 ms','排队 ms','推理 ms','复用 Token','总时长 ms'],details)
      text(chart,'先比较三段时长，再尝试解释差异。就绪前包括首轮排队、首轮推理和工具等待。只列出按时状态不同的任务。')
      if(currentStudy===replay){
        const link=node(chart,'a','j-entry','逐次核对本任务的排队时间 →')
        link.href='#dispatch-'+row.seed+'-'+t.id+'-queue'
      }
    }
    draw(0)
  }
  function drawPairs(box,d){
    const e=d.effects.ontime_rate
    node(box,'b','',(d===replay?'随书仿真':'载入的仿真')+'　/　'+d.config.preset+'　/　'+d.seeds+' 批 × '+d.config.count+' 个任务')
    text(box,'裁尾减整淘，平均按时率变化 '+signed(e.delta)+' 个百分点。按种子配对的 95% 区间为 ['+signed(e.lo)+', '+signed(e.hi)+'] 个百分点。'+e.positive+' 批上升，'+e.ties+' 批持平，'+e.negative+' 批下降。')
    text(box,'上方始终是随书第 35 次调用的冻结现场。当前从头重放，首个种子 '+d.config.seed+(d.first_difference?' 在第 '+d.first_difference.step+' 次调用就有差异。':' 没有发现决策差异。')+' 下方每格显示种子和按时任务数之差，点选查看原始值。')
    const grid=node(box,'div','s-seeds'), out=node(box,'div','s-sample')
    function selectRow(i){
      const r=d.records[i];pickedSeed=r.seed;mark(grid,i)
      out.replaceChildren()
      node(out,'b','','SEED '+r.seed+'　·　'+(r.trim.saved_tokens>r.whole.saved_tokens && r.trim.ontime<r.whole.ontime?'复用增加，按时数下降':'同一批初始任务')+(r.capacity!=null?'　·　实际池容量 '+r.capacity+' 页':''))
      table(out,['策略','复用 Token','按时任务','任务 P95'],['whole','trim'].map((k,j)=>[j?'裁尾':'整淘',r[k].saved_tokens,r[k].ontime+' / '+d.config.count,ms(r[k].p95_ms)]))
      showTimeline(out,r)
    }
    d.records.forEach((r,i)=>{
      const n=r.trim.ontime-r.whole.ontime
      const b=button(grid,r.seed,()=>selectRow(i))
      b.dataset.diff=n>0?'up':n<0?'down':'same'
      node(b,'b','',(n>0?'+':'')+n)
    })
    selectRow(Math.max(0,d.records.findIndex(r=>r.seed===pickedSeed)))
    text(box,'探索性离散事件仿真。没有计入真实 GPU 页管理与裁尾开销。已观察过的种子不能重复当作新留出集。')
  }
  function drawPaths(){
    const idx=Math.max(0,catalog.paths.findIndex(x=>x.id===path))
    buttons('tracks',catalog.paths.map(p=>p.name),i=>{
      const p=catalog.paths[i]
      path=p.id;remember('v3.path',path)
      const pending=p.order.filter(k=>!done['c'+k])
      const note=s('plan-note')
      note.replaceChildren()
      node(note,'b','',p.name+'　/　已标记 '+(p.order.length-pending.length)+' / '+p.order.length+' 课')
      text(note,p.intro)
      node(note,'small','','课内安排 '+p.minutes+' 分钟，已补齐先修课。独立实现、上机与复盘另计。')
      put('next',pending.length?'去第 '+pending[0]+' 课 →':'抽题复盘 →')
      s('next').href=pending.length?'#c'+pending[0]:'#talk-'+p.order.at(-1)
      const list=s('plan');list.replaceChildren()
      for(const id of p.order){
        const c=lessons[id],row=node(list,'div','s-lesson')
        node(row,'span','',id)
        const head=node(row,'div')
        node(node(head,'a'),'b','',c.title).parentElement.href='#c'+id
        node(head,'small','',(done['c'+id]?'已标记完成 · ':'')+c.minutes+' 分钟　先修 '+(c.needs.join('、')||'无'))
        node(row,'div','',c.deliver)
        const count=passed(id)
        node(row,'a','',count?'自评 '+count+'/3':'口试 ↗').href='#talk-'+id
      }
    },idx)
  }
  function passed(id) {return talks[id]?.scores?.filter(Boolean).length||0}
  for(const lesson of catalog.lessons)s('question').add(new Option(lesson.id+'　'+lesson.title,lesson.id))
  s('question').onchange=e=>{location.hash='talk-'+e.target.value}
  s('weaker').onclick=()=>{
    const other=catalog.lessons.map(x=>x.id).filter(x=>x!==qid)
    const candidates=other.filter(id=>passed(id)<3)
    const options=candidates.length?candidates:other
    location.hash='talk-'+options[Math.floor(Math.random()*options.length)]
  }
  function resetTimer(){
    clearInterval(handle);handle=null;left=90
    put('timer','01:30');put('start','开始计时')
  }
  function tick(){
    left=Math.max(0,Math.ceil((deadline-Date.now())/1000))
    put('timer',String(Math.floor(left/60)).padStart(2,'0')+':'+String(left%60).padStart(2,'0'))
    if(!left){clearInterval(handle);handle=null;put('start','再练一次');say('90 秒已到，核对证据再看追问。')}
  }
  s('start').onclick=()=>{
    if(handle){tick();clearInterval(handle);handle=null;put('start','继续');return}
    if(!left)resetTimer()
    deadline=Date.now()+1000*left
    handle=setInterval(tick,200)
    put('start','暂停')
  }
  s('reset').onclick=resetTimer
  function talkPage(id){
    qid=id;s('question').value=id
    const c=lessons[id], row=talks[id]??={draft:'',scores:[false,false,false]}
    put('ask',c.question)
    s('back').href='#c'+id
    s('draft').value=row.draft
    s('draft').oninput=e=>{row.draft=e.target.value;remember('v3.talks',talks)}
    s('review').hidden=true
    put('follow','追问　'+c.follow)
    put('reveal','查看追问与评分依据')
    s('reveal').onclick=()=>{
      s('review').hidden=!s('review').hidden
      put('reveal',s('review').hidden?'查看追问与评分依据':'收起评分依据')
      if(!s('review').hidden)s('review').scrollIntoView({block:'nearest'})
    }
    const box=s('rubric')
    box.replaceChildren()
    const grade=()=>put('grade','自评 '+passed(id)+' / 3　·　'+(passed(id)===3?'明天换一个条件再讲一遍。':'回看第 '+id+' 课，再补上遗漏的依据。'))
    c.rubric.forEach((r,i)=>{
      const line=node(box,'label'), cb=node(line,'input')
      cb.type='checkbox';cb.checked=row.scores[i];line.append(r)
      cb.onchange=()=>{row.scores[i]=cb.checked;remember('v3.talks',talks);grade()}
    })
    grade()
  }
  const stageState=Roadmap.clean(roadmap,recall('v3.roadmap',{}))
  const selfCheck=Prestudy.clean(prep,recall('v3.prep',{}))
  const journeyState=Journey.clean(journey,recall('v3.journey',{}))
  let closeJourney=()=>{}
  const reading=studyReader({lessons, prep, remember})
  s('export').onclick=()=>{
    const lines=['# TurnLab 3.0 · 学习复盘','',new Date().toISOString(),'']
    for(const [key,lab] of Object.entries(labContent)){
      lines.push('## '+lab.title.join(''),'','首次判断　'+(picks[key]?.first??'尚未作答'),'',
                 '最近判断　'+(lab.opts[picks[key]?.last]??'尚未作答'),'',notes[key]||'暂无实验记录。','')
    }
    for(const d of machines){
      lines.push('### '+(cpu.includes(d)?'随书样本 · ':'导入数据 · ')+d.device+' · '+d.backend,'',d.started_utc+' '+d.dtype,JSON.stringify(d.config),JSON.stringify(d.runtime),'')
      for(const r of d.rows)lines.push('- 长度 '+r.length+'，分配 '+r.allocated_bytes+' B，中位数 '+ms(r.median_ms)+'，P95 '+ms(r.p95_ms))
    }
    lines.push('','### 探索性仿真　'+(currentStudy===replay?'随书数据':'本次导入'),'',
      JSON.stringify(currentStudy.config),'按时率差值与配对区间（比例） '+JSON.stringify(currentStudy.effects.ontime_rate),
      '所选种子 '+JSON.stringify(currentStudy.records.find(r=>r.seed===pickedSeed)),'')
    for(const c of catalog.lessons){
      const row=talks[c.id], ch='c'+c.id
      const again=all('details.exercise',$('#'+ch)).filter(q=>ratings[q.dataset.qid]==='again')
      if(!row?.draft&&!passed(c.id)&&!journal[ch]&&!done[ch]&&!again.length)continue
      lines.push('## '+c.id+' '+c.title+(done[ch]?'　已标记完成':''),'',c.deliver,'',journal[ch]||'')
      for(const q of again)lines.push('再练　'+$('summary span',q).textContent)
      if(row)lines.push('',c.question,'',row.draft||'','',...c.rubric.map((r,i)=>'- ['+(row.scores[i]?'x':' ')+'] '+r),'','追问　'+c.follow,'')
    }
    lines.push(...Roadmap.report(roadmap,stageState))
    lines.push(...Prestudy.report(prep,selfCheck))
    lines.push(...Journey.report(journey,journeyState))
    reading.exportTo(lines)
    const a=el('a')
    a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/markdown;charset=utf-8'}))
    a.download='TurnLab-review.md';document.body.append(a);a.click();a.remove()
    setTimeout(()=>URL.revokeObjectURL(a.href),2500)
  }
  function route(){
    const hash=location.hash.slice(1)||'home'
    closeJourney();closeJourney=()=>{}
    s('journey').replaceChildren()
    s('roadmap').replaceChildren()
    Prestudy.backlink(prep,s('prep').dataset.route,hash)
    s('prep').replaceChildren()
    s('prep').dataset.route=Prestudy.matches(prep,hash)?hash:''
    const resolved=reading.route(hash)
    const name=Roadmap.matches(hash)?'roadmap':s('prep').dataset.route?'prep':Journey.accepts(hash)?'journey':resolved.startsWith('talk-')?'talk':resolved
    const desk=['home','trim','paths','talk','design','reader','reading','journey','prep','roadmap'].includes(name)
    const wasDesk=document.body.classList.contains('desk')
    if(D.open)D.close()
    hideNav();resetTimer()
    document.body.classList.toggle('desk',desk)
    if(!desk){
      if(wasDesk){
        const target=document.getElementById(hash)
        if(target)target.scrollIntoView({block:'start'})
        scroll()
      }
      return
    }
    mode=name
    activeLink('.s-nav a','#'+(trim()?'home':name))
    for(const id of ['lab','paths','talk','design','reading','journey','prep','roadmap'])s(id).hidden=id!==(name==='home'||trim()?'lab':name)
    if(name==='roadmap')Roadmap.mount(s('roadmap'),roadmap,stageState,lessons,hash,()=>remember('v3.roadmap',stageState))
    if(name==='prep')Prestudy.mount(s('prep'),prep,selfCheck,hash,()=>remember('v3.prep',selfCheck))
    if(name==='journey')closeJourney=Journey.mount(s('journey'),journey,journeyState,
        ()=>remember('v3.journey',journeyState),hash,{source})
    if(name==='paths')drawPaths()
    if(name==='talk')talkPage(Object.hasOwn(lessons,hash.slice(5))?hash.slice(5):qid)
    if(name==='home'||trim()){
      const n=Object.keys(selfCheck).length
      put('stage-count',Roadmap.progress(stageState))
      put('prep-count',n?'已答 '+n+' / '+(prep.length*2)+' 问　→':'基础题与变式　→')
      labPage()
    }
    window.scrollTo(0,0)
  }
  $('#studio').addEventListener('click',e=>{
    const link=e.target.closest('a')
    if(link&&link.hash===location.hash&&link.hash)window.scrollTo(0,0)
  })
  addEventListener('hashchange',route)
  route()
})()
