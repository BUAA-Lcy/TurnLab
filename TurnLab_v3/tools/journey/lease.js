// Physical page ownership, outstanding reads and the values in two slots.
// Both readers consume the same PagePool traces and recorded tensor results.
const Lease=(()=>{
  'use strict'
  const pages={'lease-read':'课文',lease:'页表','lease-compare':'对照','lease-run':'实验'}
  const methods={unsafe:'只看请求',held:'读完归还',barrier:'整批归还'}
  const events=['写入 A','分叉 B','登记读取','注销 A','C 到达','X 读完','Y 读完','B 结束','C 结束']
  const key=s=>[s.pages,s.readers,s.need].join('-')
  const label=s=>s.pages+' 页，'+s.readers+' 次读取，C 申请 '+s.need+' 页'
  const dash=x=>x??'—'
  const slots=values=>values.join('，')
  const groups=(data,s)=>data.cases.find(v=>key(v)===key(s))
  function clean(data,raw){
    const out={pages:3,readers:1,need:1,t:4,method:'held',notes:{}}
    for(const k of ['pages','readers','need','t']){
      const [a,b]=k==='t'?[0,8]:k==='pages'?[3,5]:[1,2]
      if(Number.isInteger(raw?.[k])&&a<=raw[k]&&raw[k]<=b)out[k]=raw[k]
    }
    if(typeof raw?.method==='string'&&Object.hasOwn(methods,raw.method))out.method=raw.method
    for(const c of data.cases){
      const note=raw?.notes?.[key(c)]
      if(typeof note==='string'&&note.trim())out.notes[key(c)]=note.slice(0,3000)
    }
    return out
  }
  function report(data,s){
    const lines=[]
    for(const c of data.cases){
      const note=s.notes[key(c)]
      if(note)lines.push('','### '+label(c),'',
        '等待格数　'+Object.keys(methods).map(k=>methods[k]+' '+c[k].wait).join('，')+'。','',note,'')
    }
    return lines.length?['','## 取消请求后，哪一页可以再用',...lines]:[]
  }

  // An old table can outlive its request. A registered hold remains until
  // finish(), even after a reader has completed in the batch-wide policy.
  function reason(s,f){
    const {t,observed:o,admitted:a}=f
    if(t===0)return '每页有两个槽。A 的前三个值为 1、2、3，最后一个值写在页 1 的第一个槽。'
    if(t===1)return 'B 取得 A 的页号表。追加 4 时，先将页 1 的有效值 3 复制到页 2。页 0 仍由 A、B 共享。'
    if(t===2)return (s.readers===1?'X':'X、Y')+' 保存了页号 0、1 和长度 3，没有复制槽内的值。'+
      (s.method==='unsafe'?'本组漏记了读操作的引用。':'每次读取都分别占用这两页。')
    if(t===3)return '撤去 A 的页表，B 仍占用页 0、2。'+(s.method==='unsafe'?
      '页 1 已被列为空闲，但 X 以后还会读它。':'页 1 仍受读取保护，不能分给 C。')
    if(t===4)return a===4?'C 已写入页 '+slots(f.tables.C)+'。请沿 X 保存的页号表，读出前三个值。':
      'C 需要 '+s.need+' 页，此刻只能分配 '+f.free+' 页。必须一次取得所需的全部页，申请暂缓。'
    if(t===6&&!o)return '本组只有一次旧读取。这一格没有新的操作，保留此格以便各组对照。'
    const result=o.name+' 读得 '+slots(o.values)+'，等权均值为 '+o.mean+'。'
    if(t===8)return result+'所有页均已归还。空闲页中即使还留有数值，也不能据此把它当作有效数据。'
    if(t===7)return result+'B 解除引用。'+(s.method==='barrier'?'同时解除本批暂留的读取保护。':'')+
      (a===7?'C 现在取得页 '+slots(f.tables.C)+'。':'')
    if(s.method==='unsafe')return result+(o.mean==='2'?'页 1 恰好还没有被改写。这次读数相同，不能证明回收时机正确。':
      '原来的 3 已被 C 写入的 7 取代。该次读取仅供检验，不能发布为 A 的结果。')
    return result+(s.method==='barrier'?'本组统一等到 B 结束才解除保护。':
      f.holds[1]?'Y 还要使用页 1。':(a===t?'解除最后一份读取保护，C 在同一格取得页 '+slots(f.tables.C)+'。':
        '页 1 已归还。'+(a===null?'所需页数仍未凑齐。':'')))
  }

  const field=(k,title,values)=>`<label>${title}<select id="le-${k}">${values.map(v=>`<option value="${v}">${v}</option>`).join('')}</select></label>`
  function settings(root,s,save,render){
    const el=q=>root.querySelector(q)
    const note=el('#le-note')
    const sync=()=>{
      for(const k of ['pages','readers','need'])el('#le-'+k).value=s[k]
      note.value=s.notes[key(s)]||''
      el('#le-caption').textContent='实验记录　'+label(s)
      render()
    }
    for(const k of ['pages','readers','need'])el('#le-'+k).onchange=e=>{
      s[k]=Number(e.target.value);sync();save()
    }
    note.oninput=()=>{
      if(note.value.trim())s.notes[key(s)]=note.value
      else delete s.notes[key(s)]
      save()
    }
    sync()
    return sync
  }
  function panel(head,template,tail){
    return `<p class="j-intro">${head}</p>
      <div class="le-params">${field('pages','物理页数',[3,4,5])}${field('readers','旧读取数',[1,2])}${field('need','C 所需页数',[1,2])}</div>
      ${template}
      <label class="le-pad"><span id="le-caption"></span><textarea id="le-note" maxlength="3000" rows="3"></textarea></label>
      ${tail}`
  }

  function play(root,data,{state:s,save,table}){
    const el=q=>root.querySelector(q)
    root.innerHTML=panel('注销 A 后，读操作 X 仍保存原页号。新请求 C 到来时，哪一页可以交给它？',`
      <div class="le-tabs">${Object.entries(methods).map(([k,v])=>`<button data-le-method="${k}">${v}</button>`).join('')}</div>
      <div class="le-turn"><button id="le-prev">上一步</button><label for="le-t"></label><button id="le-next">下一步</button></div>
      <input type="range" min="0" max="8" step="1" id="le-t">
      <div class="le-summary">空闲页数 <b id="le-free"></b>　C 准入时刻 <b id="le-admit"></b>　均值 <b id="le-read"></b></div>
      <div id="le-pool"></div><div id="le-logic"></div>
      <div id="le-path"></div>
      <div class="le-message" aria-live="polite"></div>
      <div id="le-readout"></div>
      <details><summary>怎样读这张表</summary>
        <p>总引用数是页池登记的请求引用数与读取保护数之和。蓝色为在用槽，斜线为已归还的页。橙色“!”指出旧读取仍在等待，原页却已被列为空闲或交给 C。短横线表示尚无读数。</p>
        <p>时刻只标明事件先后。每格先执行该格的事件，再受理 C 的申请。分配时从最小的空闲页号取起。旧读取仅作数值检查，不发布到用户端。</p>
        <p>“只看请求”故意省略读取保护。“读完归还”在每次读取结束时解除相应保护。“整批归还”到时刻 7 才把本批登记的保护一同解除。</p>
      </details>`,'<a class="j-next" href="#lease-compare">三种方法会让 C 等几格？ →</a>')
    const slider=el('#le-t')
    function draw(){
      const f=groups(data,s)[s.method].frames[s.t]
      slider.value=s.t
      el('.le-turn label').textContent=s.t+'　'+(s.t===6&&s.readers===1?'空一格':events[s.t])
      el('#le-prev').disabled=s.t===0
      el('#le-next').disabled=s.t===8
      for(const b of root.querySelectorAll('[data-le-method]'))b.setAttribute('aria-pressed',b.dataset.leMethod===s.method)
      el('#le-free').textContent=f.free
      el('#le-admit').textContent=dash(f.admitted)
      el('#le-read').textContent=dash(f.observed?.mean)
      el('#le-pool').innerHTML=table(['页号','槽 0','槽 1','总引用','保护'],
        f.cells.map(([a,b],i)=>[i,dash(a),dash(b),f.refs[i],f.holds[i]]))
      const danger=s.method==='unsafe'&&s.t>=3&&Object.keys(f.pending).length>0
      el('#le-pool').querySelectorAll('tbody tr').forEach((row,i)=>{
        if(!f.refs[i])row.classList.add('le-free')
        if(danger&&i===1)row.classList.add('le-risk')
        if(f.holds[i])row.classList.add('le-hold')
      })
      const paths=obj=>Object.entries(obj).map(([n,a])=>`<span>${n} → [${a.join(', ')}]</span>`).join('')||'—'
      el('#le-logic').innerHTML=`<div>请求页表</div><div>${paths(f.tables)}</div>
        <div>待完成读取</div><div>${paths(f.pending)}</div>`
      // At t=5 the read of 3 can precede replacement by 7 in the very same tick.
      // Map each logical position through the table captured by that read.
      const diagram=el('#le-path')
      diagram.replaceChildren()
      const name=f.observed?.name||(s.t===0?'A':s.t===1?'B':s.t<=4?'X':null)
      if(name){
        const prior=f.observed?groups(data,s)[s.method].frames[f.t-1]:f
        const ids=prior.pending[name]||prior.tables[name]
        const amount=f.observed?.values.length||(name==='B'?4:3)
        const points=Array.from({length:amount},(_,i)=>{
          const page=ids[Math.floor(i/2)],slot=i%2
          return {page,slot,v:prior.cells[page][slot],last:f.cells[page][slot]}
        })
        diagram.innerHTML=`<div class="le-caption">${name} · ${f.observed?'本格读取的值':'按页号查找槽内的值'}　点选一个位置</div>
          <div class="le-slots">${points.map(({v},i)=>`<button data-le-slot="${i}"><small>位置 ${i}</small><b>${v}</b></button>`).join('')}</div>
          <div class="le-explain" aria-live="polite"></div>`
        const highlight=i=>{
          const {page,slot,v,last}=points[i]
          for(const b of diagram.querySelectorAll('button'))b.setAttribute('aria-pressed',i===+b.dataset.leSlot)
          el('#le-pool .le-point')?.classList.remove('le-point')
          el('#le-pool tbody').rows[page].cells[slot+1].classList.add('le-point')
          el('.le-explain').textContent='位置 '+i+' → 页 '+page+'，槽 '+slot+'。'+
            (v!==last?'先读得 '+v+'，随后 C 写入 '+last+'，表中列出格末的值。':
             !f.refs[page]?'表中保留了原值 '+v+'，但此页已被列为空闲。':
             '对应的值为 '+v+'。')
        }
        for(const b of diagram.querySelectorAll('button'))b.onclick=()=>highlight(+b.dataset.leSlot)
        const diff=points.findIndex(a=>a.v!==a.last)
        highlight(diff<0?Math.min(2,amount-1):diff)
      }
      el('.le-message').textContent=reason(s,f)
      const o=f.observed
      el('#le-readout').innerHTML=o?`<div class="j-eq">(${o.values.join(' + ')}) / ${o.values.length} = ${o.mean}</div>`:''
    }
    const move=t=>{s.t=t;draw();save()}
    el('#le-prev').onclick=()=>move(s.t-1)
    el('#le-next').onclick=()=>move(s.t+1)
    slider.oninput=()=>move(slider.valueAsNumber)
    for(const b of root.querySelectorAll('[data-le-method]'))b.onclick=()=>{
      s.method=b.dataset.leMethod;draw();save()
    }
    settings(root,s,save,draw)
  }


  // Validate an imported comparison against the same small, fixed exercise.
  // Only the device name, framework version, synchronization and FP32
  // rounding may vary. A file does not attest to the actual machine used.
  function deviceRecord(text,reference){
    const record=JSON.parse(text)
    const sync={cpu:'cpu',mps:'mps_synchronize',cuda:'cuda_event'}
    if(typeof record.device!=='string'||!Object.hasOwn(sync,record.device)||
       ![record.hardware,record.torch].every(x=>typeof x==='string'&&x.trim()&&x.length<=200))throw Error()
    const ref={...reference,device:record.device,hardware:record.hardware,torch:record.torch,sync:sync[record.device]}
    for(const k of ['held','unsafe']){
      const values=reference[k].values
      const outputs={}
      for(const [name,v] of Object.entries(values)){
        const y=record[k].outputs[name]
        if(!Number.isFinite(y)||Math.abs(y-v.reduce((a,b)=>a+b,0)/v.length)>1e-6)throw Error()
        outputs[name]=y
      }
      ref[k]={...reference[k],outputs}
    }
    LabRecords.checkObject(text,record,ref)
    return record
  }

  function compare(root,data,{table,state:s,save,esc}){
    const el=q=>root.querySelector(q)
    root.innerHTML=panel('设 C 在时刻 4 到达。先估计读完归还时需等几格，再分别改变物理页数和旧读取数。',`
      <div class="le-attempt"><span>先试算</span>${[0,1,2,3].map(n=>`<button data-le-guess="${n}">${n} 格</button>`).join('')}</div>
      <div id="le-answer" aria-live="polite"></div>
      <details id="le-result"><summary>核对三种方法</summary>
        <div id="le-compare-tbl"></div><div class="j-box" id="le-why"></div>
        <a class="j-next" href="#lease">沿用这组条件查看页表 →</a>
      </details>
      <details><summary>十二组对照记录</summary>
        <p>每组各试三种方法。按钮上依次标出物理页数、旧读取数和 C 需要的页数。选择一组，查看上表。时刻间的距离以格为单位。</p>
        <div class="le-presets">${data.cases.map(c=>`<button data-le-case="${key(c)}">${key(c).replaceAll('-',' · ')}</button>`).join('')}</div>
        <p>按次归还和整批归还相比，有 4 组使 C 提前取得页，8 组等候一样久。忽略读取引用的组中，10 组的 X 读到了被改写的值，2 组恰好没有读错。各组是规定条件下的试验，不能将比例当作故障概率。</p>
      </details>`,`<h2>设备上的数值核对</h2>
      <p>下表固定为 3 页、一次旧读取、C 申请 1 页，与上方选项无关。A 已注销，X 仍按原页号读取。每张表的第一行只看请求，第二行在读完后归还。</p>
      <div id="le-devices"></div>
      <p class="j-muted">程序在预先分配的张量中按指定次序读写。所有输出取自 FP32 计算，未测量时延。</p>
      <label class="le-upload">选择本机的实验记录（JSON）<input type="file" id="le-file" accept=".json,application/json"></label>
      <p class="j-muted">文件仅在本页读取。核对页表、引用数、逐项读数和平均值，输出允许的绝对误差为 0.000001。无法由文件确认实际运行设备。</p>
      <div id="le-status" role="status"></div><div id="le-import"></div>
      <a href="#lease-run" class="j-next">运行设备实验和限时编程 →</a><a href="#streams-read">下一节　怎样确认两条执行流都已读完？ →</a>`)
    const summary=c=>table(['回收方法','C 准入','等待','X 均值'],Object.entries(methods).map(([k,method])=>[
      method,c[k].admit,c[k].wait,c[k].frames[5].observed.mean]))
    function show(c){
      el('#le-result').open=true
      const diff=c.need-(c.pages-3)
      const tip=diff<=0?'已有足够的空闲页，C 不需要等待。':diff===1?
        '还差 1 页。最后一次旧读取结束时，页 1 可归还，所需页数恰好凑齐。':
        '还差 2 页。读完也只能归还页 1，须等到 B 结束。'
      el('#le-why').textContent='登记读取后，原有 '+c.pages+' 页中已有 3 页在用。'+tip+
        (c.unsafe.frames[5].observed.mean==='2'?'忽略读取引用时，C 仍须等到时刻 7，旧内容因而侥幸保留。':
          '忽略读取引用时，分配器将最小空闲页 1 先交给 C，旧读取的末项就变成 7。')
    }
    const refresh=()=>{
      const c=groups(data,s)
      el('#le-compare-tbl').innerHTML=summary(c)
      el('#le-answer').textContent=''
      el('#le-result').open=false
      for(const b of root.querySelectorAll('[data-le-guess]'))b.removeAttribute('aria-pressed')
      for(const b of root.querySelectorAll('[data-le-case]'))b.setAttribute('aria-pressed',b.dataset.leCase===key(c))
      el('#le-result').ontoggle=()=>{if(el('#le-result').open)show(groups(data,s))}
    }
    const sync=settings(root,s,save,refresh)
    for(const b of root.querySelectorAll('[data-le-guess]'))b.onclick=()=>{
      const c=groups(data,s)
      for(const other of root.querySelectorAll('[data-le-guess]'))other.setAttribute('aria-pressed',b===other)
      el('#le-answer').textContent=(Number(b.dataset.leGuess)===c.held.wait?'计算正确。':'再核对一次。')+
        '读完归还时，C 等待 '+c.held.admit+' − 4 = '+c.held.wait+' 格。'
      show(c)
    }
    for(const b of root.querySelectorAll('[data-le-case]'))b.onclick=()=>{
      const [pages,readers,need]=b.dataset.leCase.split('-').map(Number)
      Object.assign(s,{pages,readers,need})
      sync();save();show(groups(data,s))
      el('.le-params').scrollIntoView({block:'center'})
    }
    function device(d){
      return `<h3>${esc(d.hardware)} · ${esc(d.device.toUpperCase())}</h3><small>PyTorch ${esc(d.torch)}　${esc(d.sync)}</small>`+
        table(['X 的读数','X 均值','B 均值','C 均值'],['unsafe','held'].map(k=>{
          const r=d[k]
          return [r.values.A.join(', '),...['A','B','C'].map(n=>Number(r.outputs[n].toFixed(6)))]
        }))
    }
    el('#le-devices').innerHTML=data.devices.map(device).join('')
    const upload=el('#le-file'),status=el('#le-status'),box=el('#le-import')
    let version=0
    upload.onchange=async()=>{
      const file=upload.files[0],id=++version
      if(!file)return
      box.replaceChildren()
      status.textContent='正在复核'
      try{
        if(file.size>128*1024)throw Error()
        const record=deviceRecord(await file.text(),data.devices[0])
        if(id!==version)return
        box.innerHTML=device(record)
        status.textContent='核对通过。两组读数与例题相符。'
      }catch{
        if(id===version)status.textContent='核对未通过。请使用本实验生成的完整 JSON 文件。'
      }
    }
  }

  function mount(root,{lease:data},route,ctx){
    const {link,source}=ctx
    root.innerHTML=`<article class="j-book le-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 7、8、15 章　·　物理页</span></div>
      <h1>取消请求后，哪一页可以再用</h1>
      <nav class="j-nav" aria-label="物理页的回收">${Object.entries(pages).map(([k,t])=>`<a href="#${k}" ${k===route?'aria-current="page"':''}>${t}</a>`).join('')}</nav>
      <div class="le-body"></div>
      <div class="j-refs">${['ch7-3','ch8-2','ch15-4','c02s2','c04s3','c06s3','c17s7'].map(link).join('')}</div>
    </article>`
    const body=root.querySelector('.le-body')
    if(route==='lease')play(body,data,ctx)
    else if(route==='lease-compare')compare(body,data,ctx)
    else{
      const files={'turnlab/page_pool.py':'物理页池','turnlab/lease.py':'时刻表','turnlab/lease_device.py':'设备实验',
        'practice/lease_starter.py':'限时题','practice/lease_check.py':'检查程序','practice/lease_solution.py':'参考解法'}
      const reading=route==='lease-read'
      body.innerHTML=`<div class="a-text j-text p-handout">${reading?data.text:data.manual}</div>`+
        (reading?'<a class="j-next" href="#lease">在页表上复算例 2 →</a>':
          `<div class="j-actions">${Object.entries(files).map(([k,t])=>`<button data-le-src="${k}">${t}</button>`).join('')}</div>`)
      for(const b of body.querySelectorAll('[data-le-src]'))b.onclick=()=>source(b.dataset.leSrc)
    }
    return ()=>{}
  }
  return {clean,report,mount,matches:route=>Object.hasOwn(pages,route)}
})()
