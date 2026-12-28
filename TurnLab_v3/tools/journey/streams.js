// Each node denotes a completed operation. Only prefixes of legal orders can
// be selected; reading a value and making the slot available are separate.
const Streams=(()=>{
  'use strict'
  const title=['两次读取，','应该等哪一个事件']
  const tabs={'streams-read':'课文',streams:'排次序','streams-check':'对照','streams-run':'实验','streams-time':'计时'}
  const ids=['X','E','Y','F','W']
  const key=c=>[c.early?'early':'late',c.join?'join':'direct',c.wait].join(':')
  const label=c=>(c.early?'E 在 X 前':'E 在 X 后')+'，'+(c.join?'F 等 E':'F 不等 E')+'，'+
    (c.wait==='-'?'W 不等事件':'W 等 '+[...c.wait].join(' 和 '))
  const group=(data,s)=>data.cases.find(c=>key(c)===s.key)||data.cases[0]
  const arrows=seq=>[...seq].join(' → ')
  const count=c=>c.orders.filter(o=>early(c,o)).length
  const early=(c,o)=>/[XY]/.test(o.slice(c.release[o]))
  const wrong=o=>/W.*[XY]/.test(o)
  function clean(data,raw){
    const c=group(data,{key:raw?.key})
    const order=typeof raw?.order==='string'&&c.orders.some(o=>o.startsWith(raw.order))?raw.order:''
    const notes={}
    for(const row of data.cases){
      const n=raw?.notes?.[key(row)]
      if(typeof n==='string'&&n.trim())notes[key(row)]=n.slice(0,3000)
    }
    return {key:key(c),order,notes}
  }
  function report(data,s){
    const lines=[]
    for(const c of data.cases){
      const note=s.notes[key(c)]
      if(note)lines.push('','### '+label(c),'',
        '允许 '+c.orders.length+' 种次序，提前归还 '+count(c)+' 种，实际读错 '+c.wrong+' 种。','',note,'')
    }
    return lines.length?['','## '+title.join(''),...lines]:[]
  }

  const controls=`<div class="st-picks">
      <label>E 的位置<select id="st-early"><option value="0">X 之后</option><option value="1">X 之前</option></select></label>
      <label>F 等 E 吗<select id="st-join"><option value="0">不等</option><option value="1">等待</option></select></label>
      <label>W 等什么<select id="st-wait"><option value="F">只等 F</option><option value="EF">E 和 F</option><option value="E">只等 E</option><option value="-">不等</option></select></label>
    </div>`
  const memo=`<label class="st-pad">实验记录　<span id="st-caption"></span><textarea maxlength="3000" rows="3" id="st-note"></textarea></label>`
  function bind(root,data,{state:s,save},draw){
    const q=t=>root.querySelector('#st-'+t)
    const note=q('note')
    note.oninput=()=>{
      if(note.value.trim())s.notes[s.key]=note.value
      else delete s.notes[s.key]
      save()
    }
    const update=c=>{
      for(const k of ['early','join','wait'])q(k).value=k==='wait'?c.wait:+c[k]
      q('caption').textContent=label(c)
      note.value=s.notes[s.key]||''
      draw(c)
    }
    const select=c=>{
      if(key(c)!==s.key){s.key=key(c);s.order='';save()}
      update(c)
    }
    for(const k of ['early','join','wait'])q(k).onchange=()=>select(data.cases.find(c=>
      +c.early===+q('early').value&&+c.join===+q('join').value&&c.wait===q('wait').value))
    for(const b of root.querySelectorAll('[data-st-case]'))b.onclick=()=>select(data.cases[+b.dataset.stCase])
    update(group(data,s))
  }

  // Coordinates are relative to the centre of each of the five buttons.
  const layout={X:[44,38,'读取'],E:[164,38,'事件'],Y:[44,138,'读取'],F:[164,138,'事件'],W:[284,88,'改写']}
  const lines={XE:'M80 38H124',EX:'M128 38H84',YF:'M80 138H124',EF:'M164 67V105',
               EW:'M200 38L244 67',FW:'M200 138L244 109'}
  function puzzle(root,data,ctx){
    const {state:s,save}=ctx
    const q=t=>root.querySelector('#st-'+t)
    root.innerHTML=`<p class="j-intro">X、Y 都要读出原值 3，W 将它改成 7。按箭头的方向排一排，能使其中一次读错吗？</p>`+
      controls+`<div class="st-board">
        <svg viewBox="0 0 328 176" aria-hidden="true"><defs>
        <marker id="st-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10Z" fill="currentColor"/></marker>
        </defs><g id="st-lines"></g></svg>
        ${ids.map(k=>`<button data-st-node="${k}" style="left:${layout[k][0]/328*100}%;top:${layout[k][1]/176*100}%"><b>${k}</b><small>${layout[k][2]}</small></button>`).join('')}
      </div>
      <div class="st-guide" id="st-path"></div>
      <div class="st-seq"><span>已排次序</span><strong id="st-order"></strong><button id="st-back">退一步</button></div>
      <div class="st-out"><div>页 1 左槽<b id="st-slot"></b></div><div>X 读得<b id="st-x"></b></div><div>Y 读得<b id="st-y"></b></div></div>
      <div class="st-response" id="st-msg" aria-live="polite"></div>
      <div class="st-tools"><button id="st-reset">重新排</button><button id="st-witness">看反例</button><a href="#streams-check">查所有次序 →</a></div>
      <details><summary>怎样读图</summary>
        <p>点选蓝色边框的动作。实心方框内有步号的动作已经完成，虚线框还要等前面的动作。E、F 表示执行流到达标记处。箭头表示必须先完成，图上距离不表示时间。</p>
        <p>每步结束就检查一次。等到所选事件全部完成便归还页 1，W 可以随后写入。选择“不等”时一开始就归还。若页已归还但还没有改写，原值暂时留在槽里。</p>
        <p>本图用五张纸片排列先后。不要在设备上并发争写同一格。只有依赖完备的两种方案进入设备实验。</p>
      </details>`+memo+`<a class="j-next" href="#streams-read">阅读例题与证明 →</a><a href="#lease">回到上节的三张物理页 →</a>`
    const buttons=Array.from(root.querySelectorAll('[data-st-node]'))
    function draw(c){
      const o=s.order
      const done=k=>o.includes(k)
      const value=k=>!done(k)?'—':done('W')&&o.indexOf('W')<o.indexOf(k)?7:3
      q('lines').innerHTML=c.edges.map(k=>`<path d="${lines[k]}" stroke="currentColor" stroke-width="2.3" marker-end="url(#st-head)"/>`).join('')
      q('path').textContent='先后条件　'+c.edges.map(arrows).join('，')
      for(const b of buttons){
        const k=b.dataset.stNode
        const waiting=c.edges.filter(e=>e[1]===k&&!done(e[0])).map(e=>e[0])
        b.disabled=done(k)||!!waiting.length
        b.classList.toggle('st-done',done(k))
        const state=done(k)?'第 '+(o.indexOf(k)+1)+' 步':layout[k][2]
        b.querySelector('small').textContent=state
        b.setAttribute('aria-label',k+' '+state+(waiting.length?'，等待 '+waiting.join(' 和 '):''))
      }
      q('order').textContent=o||'—'
      q('x').textContent=value('X')
      q('y').textContent=value('Y')
      q('slot').textContent=done('W')?'7':'3'
      q('back').disabled=!o
      q('witness').disabled=!c.witness
      const sample=c.orders.find(x=>x.startsWith(o))
      const n=c.release[sample],released=o.length>=n
      const risk=released&&early(c,sample)
      const missing=[...'XY'].filter(k=>!done(k))
      let note
      if(wrong(o))note='已经读错。'+[...'XY'].filter(k=>value(k)===7).join('、')+' 在 W 之后读到 7，等权输出为 10/3。'
      else if(released&&missing.length)note='页 1 已归还。'+missing.join('、')+' 尚未读完。'+(done('W')?'原值已被改成 7。':'若此刻选择 W，谁会读错？')
      else if(risk)note='两次都读到了 3，但'+(n?'第 '+n+' 步结束时':'第一步以前')+'已经归还。试把 W 移到尚未完成的读取之前。'
      else if(!missing.length)note='两次都读到了 3。'+(released?'此时页 1 已归还。':'仍需等到指定的事件。')+(c.wrong?'换个次序，还能保证读对吗？':'两次读取都有通向 W 的路径。')
      else note=o?'还需等待 '+missing.join('、')+' 读完。点选蓝框，继续排列。':'先选一个蓝框。X、Y 的先后尚未确定。'
      q('msg').classList.toggle('st-risk',risk)
      q('msg').textContent=note
    }
    const move=o=>{s.order=o;draw(group(data,s));save()}
    for(const b of buttons)b.onclick=()=>{if(!b.disabled)move(s.order+b.dataset.stNode)}
    q('back').onclick=()=>move(s.order.slice(0,-1))
    q('reset').onclick=()=>move('')
    q('witness').onclick=()=>move(group(data,s).witness)
    bind(root,data,ctx,draw)
  }


  function record(text,devices){
    const d=JSON.parse(text)
    if(!['cpu','cuda','mps'].includes(d.device))throw Error()
    const cpu=d.device==='cpu'
    for(const value of [d.hardware,d.python,...cpu?[]:[d.torch],...d.device==='cuda'?[d.cuda]:[]])
      if(typeof value!=='string'||!value.trim()||value.length>200)throw Error()
    const reference={...devices[cpu?0:1],device:d.device,hardware:d.hardware,python:d.python,
      torch:cpu?null:d.torch,cuda:d.device==='cuda'?d.cuda:null}
    LabRecords.checkObject(text,d,reference)
    return d
  }
  function compare(root,data,ctx){
    const {table,esc,state:s,save}=ctx
    const q=t=>root.querySelector('#st-'+t)
    const device=d=>`<p><b>${esc(d.device.toUpperCase())}　${esc(d.hardware)}</b>
       <br><small>Python ${esc(d.python)} ${d.torch?' · PyTorch '+esc(d.torch):' · 两个工作线程'}${d.cuda?' · CUDA '+esc(d.cuda):''}</small></p>`+
       table(['等候事件','X 读得','Y 读得','空闲页数'],['direct','join'].map(k=>{
         const r=d[k]
         return [r.required.join('、'),r.values.X.join('，'),r.values.Y.join('，'),r.after_drop.free+' → '+r.after_poll.free]
       }))
    root.innerHTML=`<p class="j-intro">先数一数满足箭头要求的次序有几种。只要有一种会让旧读取拿到 7，便不能保证安全。</p>`+controls+
      `<div class="st-out"><div>允许的次序<b id="st-total"></b></div><div>提前归还<b id="st-risk"></b></div><div>读到新值<b id="st-wrong"></b></div></div>
       <div class="st-response" id="st-proof"></div>
       <p class="st-guide">点选一种次序回到图中。每步后立即查询。标有“早还”的组在两次读取全部结束前已归还，却恰好没读错。“读错”组也计入提前归还。</p>
       <div class="st-orders"></div>
       <details><summary>比较十六种条件</summary><p>选择一行查看。右侧三数依次为允许、提前归还、读到新值的次序数。不能据此推算故障概率。</p>
         <div class="st-all">${data.cases.map((c,i)=>`<button data-st-case="${i}">${label(c)}<b>${c.orders.length}　${count(c)}　${c.wrong}</b></button>`).join('')}</div></details>`+
      memo+`<h2>同一张页表，两条执行流</h2>
       <p>以下固定比较“分别等待”和“汇合后只等 F”，与上方的排序条件无关。两种方法都在 X 之后记录 E。</p>
       ${data.devices.map(device).join('')}
       <p class="j-muted">线程实验安排 Y 先读完，X 暂缓。第一种方法中 F 已完成，第二种方法中 F 还在等 E。此时两组都没有归还页 1。设备实验不规定 X、Y 谁先完成。</p>
       <label class="st-pad">核对本机的实验记录（JSON）<input id="st-file" type="file" accept=".json,application/json"></label>
       <div id="st-status" role="status"></div><div id="st-import"></div>
       <p class="j-muted">在本页核对事件、页表和读数，文件不会上传。记录不能证明设备来源。浏览器按数值核对，整数与浮点记法的区别请用手册中的 --read 命令检查。</p>
       <a href="#streams-run" class="j-next">按手册复现实验 →</a><a class="j-next" href="#streams-time">测一测页能提前多久归还 →</a>`
    bind(root,data,ctx,c=>{
      q('total').textContent=c.orders.length
      q('wrong').textContent=c.wrong
      q('risk').textContent=count(c)
      q('proof').innerHTML=['X','Y'].map(k=>c.paths[k]?arrows(c.paths[k]):k+' 没有通向 W 的路径。').join('<br>')+
        '<br>'+(c.wrong?'反例　'+c.witness:'两次读取都必须早于 W。')
      const listing=root.querySelector('.st-orders')
      listing.innerHTML=c.orders.map(o=>`<button data-st-order="${o}" class="${wrong(o)?'st-risk':''}">
         <b>${o}</b><small>${wrong(o)?'读错':early(c,o)?'早还':'读对'}</small></button>`).join('')
      for(const b of listing.children)b.onclick=()=>{
        s.order=b.dataset.stOrder
        save()
        location.hash='streams'
      }
      for(const b of root.querySelectorAll('[data-st-case]'))b.setAttribute('aria-pressed',data.cases[+b.dataset.stCase]===c)
    })
    const upload=q('file'),status=q('status'),area=q('import')
    let version=0
    upload.onchange=async()=>{
      const file=upload.files[0],id=++version
      area.replaceChildren()
      status.textContent=''
      if(!file)return
      try{
        if(file.size>128*1024)throw Error()
        const d=record(await file.text(),data.devices)
        if(version!==id)return
        area.innerHTML=device(d)
        status.textContent='核对通过。两组均在两次读取完成后才归还。'
      }catch{
        if(version===id)status.textContent='核对未通过。请选择本节实验生成的完整记录。'
      }
    }
  }

  function mount(root,{streams:data},route,ctx){
    const {link,source}=ctx
    const timing=route==='streams-time'
    const refs=timing?['ch9-1','ch14-2','ch16-4','c07s3','c09s1','c17s6']:['ch14-2','ch15-4','ch27-7','c04s1','c11s5','c17s6']
    root.innerHTML=`<article class="j-book st-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>${timing?"第 9、14、16 章　·　计时":"第 14、15、27 章　·　执行流"}</span></div>
      <h1>${timing?'完成、发现与归还':`${title[0]}<span class="st-title-tail">${title[1]}</span>`}</h1>
      <nav class="j-nav" aria-label="执行流与事件">${Object.entries(tabs).map(([k,t])=>`<a href="#${k}" ${k===route?'aria-current="page"':''}>${t}</a>`).join('')}</nav>
      <div class="st-body"></div>
      <div class="j-refs">${refs.map(link).join('')}</div>
    </article>`
    const body=root.querySelector('.st-body')
    if(timing)SyncLab.mount(body,data.timing,ctx)
    else if(route==='streams')puzzle(body,data,ctx)
    else if(route==='streams-check')compare(body,data,ctx)
    else{
      const files={'turnlab/streams.py':'枚举次序','turnlab/completion.py':'完成队列','turnlab/stream_device.py':'设备实验',
        'practice/dependency_starter.py':'限时题','practice/dependency_check.py':'判题程序','practice/dependency_solution.py':'参考实现'}
      const reading=route==='streams-read'
      body.innerHTML=`<div class="a-text j-text p-handout">${reading?data.text:data.manual}</div>`+
        (reading?'<a class="j-next" href="#streams">亲手排出例 1 的反例 →</a>':
        `<div class="j-actions">${Object.entries(files).map(([k,t])=>`<button data-st-src="${k}">${t}</button>`).join('')}</div>`)
      for(const b of body.querySelectorAll('[data-st-src]'))b.onclick=()=>source(b.dataset.stSrc)
    }
    return ()=>{}
  }
  return {clean,report,mount,matches:route=>Object.hasOwn(tabs,route)}
})()
