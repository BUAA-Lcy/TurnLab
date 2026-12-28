// Continuation of the two-stream lesson. No wall-clock reading in the browser.
const SyncLab=(()=>{
  'use strict'
  const tabs={model:'画时间线',data:'查实测',read:'读课文'}
  const names={all:'全局等待',direct:'分别等待',join:'汇合等待',poll:'定期查询'}
  const fields={submit_ns:'提交完',release_ns:'归还页',reuse_ns:'C 写完',drain_ns:'整批结束'}
  const defaults={x:8,y:3,z:12,c:2,period:3,phase:0}
  const list=(n,from=1)=>Array.from({length:n},(_,i)=>i+from)
  const median=v=>LabRecords.median(v)
  const ms=x=>(x/1e6).toFixed(x&&x<50?7:4)
  const signed=x=>(x>0?'+':x<0?'−':'')+ms(Math.abs(x))
  const select=(k,label,values)=>`<label>${label}<select id="sy-${k}">${values.map(v=>{
    const [id,text]=Array.isArray(v)?v:[v,v]
    return `<option value="${id}">${text}</option>`
  }).join('')}</select></label>`

  function clean(raw){
    const s={...defaults,view:'model',device:'mps',load:32,field:'release_ns',method:'direct',round:1,notes:{}}
    if(!raw)return s
    for(const k of Object.keys(defaults)){
      const v=raw[k]
      if(Number.isInteger(v)&&(k==='phase'?v>=0&&v<s.period:v>=1&&v<=16))s[k]=v
    }
    if(Number.isInteger(raw.round)&&raw.round>=1&&raw.round<=24)s.round=raw.round
    if([0,32].includes(raw.load))s.load=raw.load
    if(['cpu','mps'].includes(raw.device))s.device=raw.device
    for(const [k,choices] of [['field',fields],['method',names],['view',tabs]]){
      if(typeof raw[k]==='string'&&Object.hasOwn(choices,raw[k])&&raw[k]!=='all')s[k]=raw[k]
    }
    for(const k of Object.keys(tabs)){
      const v=raw.notes?.[k]
      if(typeof v==='string'&&v.trim())s.notes[k]=v.slice(0,3000)
    }
    return s
  }
  function report(s){
    const rows=[]
    for(const [k,label] of Object.entries(tabs))if(s.notes[k])rows.push('','### '+label,'',s.notes[k],'')
    return rows.length?['','## 完成、发现与归还',...rows]:[]
  }
  function clock(root,{sync:s,table,save}){
    const q=k=>root.querySelector('#sy-'+k)
    const fields={x:'读取 X',y:'读取 Y',z:'无关工作 Z',c:'改写 C',period:'查询周期',phase:'首次查询'}
    root.innerHTML=`<p class="j-intro">X、Y 读完后，页就可以归还。早归还 4 格，整批工作也能早结束 4 格吗？</p>
      <div class="sy-params">${Object.entries(fields).map(([k,t])=>select(k,t,k==='phase'?[]:list(16))).join('')}</div>
      <div class="sy-chart" id="sy-chart"></div>
      <p class="sy-legend">横轴每格为一个时间单位。各行的蓝段到归还为止，橙段是 C 写入，斜线表示写完后还要等 Z。圆点是查询时刻。</p>
      <div class="sy-hint">查询时刻　<b id="sy-checks"></b></div>
      <div id="sy-grid"></div><div id="sy-why" class="st-response" aria-live="polite"></div>
      <div class="sy-presets"><button data-sy-params="3,0">恢复例题</button><button data-sy-params="3,2">恰好赶上</button><button data-sy-params="6,0">晚查四格</button></div>
      <p class="j-muted">假定三项工作同时开始，完成和查询在同一时刻时先完成，忽略查询、通知和分配的开销。真实设备没有这些固定时间条件。</p>`
    function draw(){
      q('phase').innerHTML=list(s.period,0).map(n=>`<option>${n}</option>`).join('')
      for(const k of Object.keys(fields))q(k).value=s[k]
      const r=Math.max(s.x,s.y),z=s.z,c=s.c
      const checks=[s.phase]
      while(checks.at(-1)<r)checks.push(checks.at(-1)+s.period)
      const releases={all:Math.max(r,z),direct:r,join:r,poll:checks.at(-1)}
      const end=Math.max(...Object.values(releases))+c
      const pc=x=>100*x/end+'%'
      const bar=(a,b,kind)=>`<i class="sy-${kind}" style="left:${pc(a)};width:${pc(b-a)}"></i>`
      const lane=(name,html,attr='')=>`<div class="sy-lane" ${attr}><span>${name}</span><div>${html}</div></div>`
      const track=(k,t)=>lane(k,bar(0,t,'work')+`<b style="left:${pc(t)}">${t}</b>`)
      const ticks=new Set([0,Math.round(end/4),Math.round(end/2),Math.round(end*3/4),end])
      const axis=lane('时刻',[...ticks].map(t=>`<b style="left:${pc(t)}">${t}</b>`).join(''))
      const rows=[],chart=[axis,track('读 X',s.x),track('读 Y',s.y),track('工作 Z',z)]
      for(const [k,t] of Object.entries(releases)){
        const u=t+c,d=Math.max(u,z)
        const marks=k==='poll'?checks.map(n=>`<em style="left:${pc(n)}"></em>`).join(''):''
        rows.push([names[k],t,u,d])
        chart.push(lane(names[k],bar(0,t,'wait')+bar(t,u,'write')+bar(u,d,'rest')+marks,
          `data-sy-row="${k}" data-release="${t}" data-reuse="${u}" data-drain="${d}"`))
      }
      q('chart').style.setProperty('--sy-step',pc(1))
      q('chart').innerHTML=chart.join('')
      q('grid').innerHTML=table(['办法','归还','C 写完','整批结束'],rows)
      q('checks').textContent=checks.join('、')
      const gap=Math.max(0,z-r),lag=checks.at(-1)-r
      q('why').textContent=`最后一次读取在第 ${r} 格结束。分别等待比全局等待早归还 ${gap} 格，整批早结束 ${Math.min(c,gap)} 格。定期查询比读完即归还晚 ${lag} 格发现，整批晚 ${Math.max(z,r+lag+c)-Math.max(z,r+c)} 格结束。`
    }
    for(const k of Object.keys(fields))q(k).onchange=e=>{
      s[k]=Number(e.target.value)
      s.phase=Math.min(s.phase,s.period-1)
      draw();save()
    }
    for(const b of root.querySelectorAll('[data-sy-params]'))b.onclick=()=>{
      const [period,phase]=b.dataset.syParams.split(',').map(Number)
      Object.assign(s,defaults,{period,phase})
      draw();save()
    }
    draw()
  }


  // Infer the required ordering from the verified archive. Never accept file-provided markup.
  function checked(text,ref){
    const d=JSON.parse(text),test=ok=>{if(!ok)throw Error()}
    const integer=(v,max,min=1)=>test(Number.isInteger(v)&&v>=min&&v<=max)
    test(['mps','cuda','cpu'].includes(d.device))
    // JSON.parse alone accepts exponents and rounded fractions in integer columns.
    test(!/[.eE]/.test(text.replace(/"(?:[^"\\]|\\.)*"|true|false|null/g,'')))
    const env={device:d.device,poll_us:d.poll_us}
    integer(d.poll_us,10000)
    for(const key of ['system','hardware','python','cuda','torch']){
      const v=d[key]
      if(key==='cuda'&&d.device!=='cuda'||key==='torch'&&d.device==='cpu')test(v===null)
      else test(LabRecords.text(v)&&Array.from(v).length<=200)
      env[key]=v
    }
    const blocks=ref.blocks.map(({z_steps,runs},i)=>({z_steps,runs:runs.map(({method},j)=>{
      const v=d.blocks[i].runs[j]
      const row={method,checks:v.checks,z_done:v.z_done}
      test(typeof v.z_done==='boolean'&&(method!=='all'||v.z_done))
      integer(v.checks,method==='poll'?1e9:1)
      let prev=1
      for(const k of Object.keys(fields)){
        integer(v[k],1e14,prev)
        prev=row[k]=v[k]
      }
      return row
    })}))
    LabRecords.checkObject(text,d,{...ref,...env,blocks})
    return d
  }

  function dataset(root,{devices},{sync:s,table,save}){
    const q=k=>root.querySelector('#sy-'+k)
    const choices=devices.map(d=>[d.device,d.device==='cpu'?'CPU 线程':'MPS 设备'])
    let local=null,token=0
    root.innerHTML=`<p class="j-intro">在同一轮内，用全局等待的时刻减去另一种方法的时刻。正号表示另一种方法较早。改选「C 写完」，第 1 轮的差还为正吗？</p>
      <div class="sy-params sy-options">
        ${select('device','记录',choices)}${select('load','工作 Z',[[0,'空载'],[32,'有负载']])}
        ${select('method','比较方法',Object.entries(names).slice(1))}${select('field','观察时刻',Object.entries(fields))}
      </div>
      <p class="sy-legend" id="sy-env"></p>
      <div id="sy-results" aria-live="polite"></div>
      <div id="sy-plot"></div>
      <div class="sy-turn"><button id="sy-back">上一轮</button>${select('round','轮次',list(24))}<button id="sy-next">下一轮</button></div>
      <div id="sy-pair" aria-live="polite"></div>
      <details class="sy-import"><summary>复核本机记录</summary>
        <label class="st-pad">选择 sync_bench 输出的 JSON 文件<input id="sy-file" type="file" accept=".json,application/json"></label>
        <p role="status" id="sy-status"></p><button id="sy-clear" hidden>移除记录</button>
        <p class="j-muted">只核对格式、实验顺序和计时关系。文件留在本页内存，离开后清除。请另存原始文件。</p>
      </details>`
    const value=(k,n,fmt=signed)=>`<b id="sy-${k}" data-ns="${n}" title="${n} ns">${fmt(n)}</b>`
    function draw(){
      for(const k of ['load','method','field','round'])q(k).value=s[k]
      const d=q('device').value==='local'?local:devices.find(x=>x.device===s.device)
      const work=s.load?d.device==='cpu'?'请求休眠 3.2 ms':'32 次矩阵乘法':'不附加工作'
      q('env').textContent=[d.device.toUpperCase(),d.hardware,d.system,'Python '+d.python,d.torch&&'PyTorch '+d.torch,d.cuda&&'CUDA '+d.cuda,
        'Z '+work,'查询未完成时请求休眠 '+d.poll_us+' μs'].filter(Boolean).join(' · ')
      const rows=d.blocks.filter(b=>b.z_steps===s.load).map(b=>b.runs)
      const pick=k=>rows.map(rs=>rs.find(v=>v.method===k))
      const a=pick('all'),b=pick(s.method),field=s.field,other=names[s.method]
      const diffs=a.map((v,i)=>v[field]-b[i][field])
      const marginal=median(a.map(v=>v[field]))-median(b.map(v=>v[field]))
      const wins=diffs.filter(n=>n>0).length,loss=diffs.filter(n=>n<0).length
      const i=s.round-1,mid=[...diffs].sort((x,y)=>x-y).slice(11,13)
      q('results').innerHTML=`<div class="sy-pairing">
        <span>配对差的中位数 ${value('paired',median(diffs))}</span>
        <span>两个中位数之差 ${value('marginal',marginal)}</span></div>
        <p class="sy-legend">单位为 ms。${other}较早 <b id="sy-wins">${wins}</b> 轮，较晚 ${loss} 轮，同时 ${24-wins-loss} 轮。</p>
        <details><summary>怎样求配对差的中位数？</summary>
        <p>把 24 个差从小到大排列，取第 12、13 个数的平均数。用原始纳秒数计算，得 (${mid[0]} + ${mid[1]}) ÷ 2 = ${median(diffs)} ns。右栏则是先分别排序、取中位数，再相减，得 ${marginal} ns。</p></details>`
      const max=Math.max(...diffs.map(Math.abs),1)
      const bar=(v,j)=>{
        const h=52*Math.abs(v)/max
        return `<rect x="${j*12+2}" width="8" y="${v>0?60-h:60}" height="${h}" fill="var(--${v<0?'st-warn':'j-accent'})"><title>第 ${j+1} 轮　${v} ns</title></rect>`
      }
      q('plot').innerHTML=`<div class="sy-legend">各轮时刻差（ms）　上方为正，下方为负</div>
        <svg viewBox="0 0 288 140" role="img" aria-label="第 1 到 24 轮的时刻差，选中第 ${s.round} 轮">
          <rect x="${i*12+.5}" y="2" width="11" height="116" fill="none" stroke="currentColor"/>
          <path d="M0 60H288" stroke="currentColor" stroke-opacity=".6"/>
          ${diffs.map(bar).join('')}
          ${[1,6,12,18,24].map(n=>`<text x="${n*12-6}" y="135" text-anchor="middle" fill="currentColor" font-size="12">${n}</text>`).join('')}
        </svg><div class="sy-legend">点按图中任一列可选取该轮。纵轴范围 ±${ms(max)} ms，换组后随数据调整。</div>`
      q('plot').querySelector('svg').onclick=e=>{
        const rect=e.currentTarget.getBoundingClientRect()
        s.round=Math.max(1,Math.min(24,1+Math.floor(24*(e.clientX-rect.left)/rect.width)))
        draw();save()
      }
      q('back').disabled=i===0
      q('next').disabled=i===23
      const diff=diffs[i]
      q('pair').innerHTML=`<div class="st-response">第 ${s.round} 轮　${fields[field]}（ms）<br>
        ${value('base',a[i][field],ms)} − ${value('other',b[i][field],ms)} ≈ ${value('diff',diff)}
        <br>${other}${diff>0?'早于全局等待':diff<0?'晚于全局等待':'与全局等待同时'}。差值由原始纳秒数计算。</div>
        <p class="sy-legend">本组顺序　${rows[i].map(v=>names[v.method]).join(' → ')}</p>`+
        table(['主机计时','全局等待',other],
          [...Object.entries(fields).map(([k,v])=>[v+' / ns',a[i][k],b[i][k]]),
           ['查询次数',a[i].checks,b[i].checks],
           ['归还后查 Z',...[a[i],b[i]].map(v=>v.z_done?'已完成':'未完成')]])+
        `<p class="j-muted">每个时刻都从主机登记读取前算起。要算提交后又等了多久，应在同一次运行中用归还时刻减提交时刻。</p>`
    }
    q('device').value=s.device
    q('device').onchange=()=>{
      if(q('device').value!=='local')s.device=q('device').value
      draw();save()
    }
    for(const k of ['load','method','field','round'])q(k).onchange=e=>{
      s[k]=['method','field'].includes(k)?e.target.value:Number(e.target.value)
      draw();save()
    }
    for(const k of ['back','next'])q(k).onclick=()=>{
      s.round+=k==='back'?-1:1
      draw();save()
    }
    function reset(){
      token++
      local=null
      q('device').querySelector('[value="local"]')?.remove()
      q('device').value=s.device
      q('clear').hidden=true
      q('status').textContent=''
      draw()
    }
    q('clear').onclick=()=>{q('file').value='';reset()}
    q('file').onchange=async()=>{
      reset()
      const input=q('file'),file=input.files[0],id=token
      if(!file)return
      try{
        if(file.size>512*1024)throw Error()
        const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
        if(id!==token||!root.contains(input))return
        local=checked(text,devices[0])
        q('device').add(new Option('本机 '+local.device.toUpperCase(),'local'))
        q('device').value='local'
        q('clear').hidden=false
        q('status').textContent='核对通过。上方已切换到所选记录。'
        draw()
      }catch{
        if(id===token&&root.contains(input))q('status').textContent='核对未通过。请检查文件大小（至多 512 KiB）、24 轮顺序和各项读数。上方仍为书中记录。'
      }
    }
    draw()
  }
  function mount(root,data,ctx){
    const s=ctx.sync
    const prompts={model:'把 C 改为 5 格。早归还的时间能全部节省下来吗？',data:'写出设备、负载、轮次、观察时刻与相减顺序。',read:'根据例题，说明归还和整批结束有何区别。'}
    root.innerHTML=`<div class="sy-tabs">${Object.entries(tabs).map(([k,label])=>`<button data-sy-tab="${k}">${label}</button>`).join('')}</div>
      <div class="sy-body"></div><label class="st-pad">学习记录　<span id="sy-prompt"></span>
      <textarea id="sy-note" rows="3" maxlength="3000"></textarea></label>`
    const body=root.querySelector('.sy-body'),note=root.querySelector('#sy-note')
    const buttons=root.querySelectorAll('[data-sy-tab]')
    note.oninput=()=>{s.notes[s.view]=note.value;ctx.save()}
    function show(){
      for(const b of buttons)b.setAttribute('aria-pressed',String(s.view===b.dataset.syTab))
      note.value=s.notes[s.view]||''
      root.querySelector('#sy-prompt').textContent=prompts[s.view]
      if(s.view==='model')clock(body,ctx)
      else if(s.view==='data')dataset(body,data,ctx)
      else{
        const sources={model:'时间模型',bench:'配对统计',cpu:'线程计时',device:'设备计时'}
        body.innerHTML=`<div class="a-text j-text p-handout">${data.text}</div>
          <div class="j-actions">${Object.entries(sources).map(([k,t])=>`<button data-sy-src="turnlab/sync_${k}.py">${t}</button>`).join('')}</div>`
        for(const b of body.querySelectorAll('[data-sy-src]'))b.onclick=()=>ctx.source(b.dataset.sySrc)
      }
    }
    for(const b of buttons)b.onclick=()=>{
      if(b.dataset.syTab===s.view)return
      s.view=b.dataset.syTab
      show();ctx.save()
    }
    show()
  }
  return {clean,report,mount}
})()

