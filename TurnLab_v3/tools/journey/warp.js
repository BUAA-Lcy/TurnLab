// One scalar instruction per warp. Offsets and bank numbers are relative.
const Warp=(()=>{
  'use strict'
  const {check:require,equal,text,fmt,median,summarize}=LabRecords
  const pages={'warp-read':'课文与练习',warp:'逐束演算','warp-run':'上机实验'}
  const matches=k=>Object.hasOwn(pages,k)
  const range=n=>Array.from({length:n},(_,i)=>i)
  const ids=range(32)
  const shapes=[[64,96],[35,37],[2,3]]
  const presets=[
    ['例 1 至 3　连续读，跨行写',0,1,0,2,1,7],
    ['例 4　右下角的第 0 束',1,1,1,0,0,0],
    ['例 4　右下角的第 3 束',1,1,1,3,0,0],
    ['练习 2　错位的一行',1,0,0,1,0,0],
    ['课文开头　两行三列',2,0,0,0,0,1]
  ]
  const fields=['shape','bx','by','w','k','j']
  const preset=i=>Object.fromEntries(fields.map((key,n)=>[key,presets[i][n+1]]))
  const fits=(v,n)=>Number.isInteger(v)&&v>=0&&v<n
  function clean(raw){
    const s={...preset(0),notes:{}}
    if(fits(raw?.shape,shapes.length)){
      const [m,n]=shapes[raw.shape]
      const limits=[shapes.length,Math.ceil(n/32),Math.ceil(m/32),8,4,32]
      if(fields.every((key,i)=>fits(raw[key],limits[i])))for(const key of fields)s[key]=raw[key]
    }
    for(const key of ['0','1','2','lab']){
      const note=raw?.notes?.[key]
      if(typeof note==='string'&&note.trim())s.notes[key]=note.slice(0,3000)
    }
    return s
  }
  function report({notes}){
    const lines=[]
    for(const [key,value] of Object.entries(notes))
      lines.push('','### '+(key==='lab'?'上机实验':'矩阵 '+shapes[key].join(' × ')),'',value)
    return lines.length?['','## 从矩阵转置到合并访存',...lines,'']:[]
  }
  function instruction(name,letter,rows,cols,y,x){
    const coords=ids.map(j=>[y(j),x(j)])
    const words=coords.map(([a,b])=>a<rows&&b<cols?a*cols+b:null)
    const live=words.filter(p=>p!==null)
    return {name,letter,coords,words,lanes:live.length,sectors:[...new Set(live.map(p=>Math.floor(p/8)))]}
  }
  function trace({shape,bx,by,w,k}){
    const [m,n]=shapes[shape],r=w+8*k
    const row=()=>32*by+r,col=j=>32*bx+j
    const load=instruction('全局读','A',m,n,row,col)
    const direct=instruction('直接写','B',n,m,col,row)
    const tiled=instruction('分块写','B',n,m,()=>32*bx+r,j=>32*by+j)
    return {m,n,r,load,direct,tiled}
  }
  function banks(pitch,{r,tiled},j){
    const words=tiled.words.map((v,i)=>v===null?null:i*pitch+r)
    const counts=ids.map(()=>0)
    for(const p of new Set(words))if(p!==null)counts[p%32]++
    const selected=words[j]===null?-1:words[j]%32
    return `<div data-pitch="${pitch}"><h3>行跨度 ${pitch}　同一存储体最多提供 <b>${Math.max(...counts)}</b> 个字</h3>
      <div class="w-banks" aria-label="上行为相对存储体编号，下行为不同字的个数">${counts.map((v,i)=>
      `<span class="${v>1?'w-busy':v?'w-one':''}" ${selected===i?'aria-current="true"':''}><small>${i}</small><b>${v||'·'}</b></span>`).join('')}</div>
      <p class="j-muted">${selected<0?'当前线程在本轮不从共享内存取数。':
      `S(${j}, ${r}) 的字编号为 ${j} × ${pitch} + ${r} = ${words[j]}，除以 32 余 ${selected}。`}</p></div>`
  }
  const code=s=>`python -m turnlab.transpose trace --rows ${shapes[s.shape][0]} --cols ${shapes[s.shape][1]} --bx ${s.bx} --by ${s.by} --warp ${s.w} --step ${s.k} --lane ${s.j}`
  const options=xs=>xs.map((v,i)=>`<option value="${i}">${v}</option>`).join('')
  const select=(key,name,xs)=>`<label>${name}<select data-warp="${key}">${options(xs)}</select></label>`
  const notebook=(title,hint)=>`<div class="j-panel"><h2>${title}</h2>
    <label for="w-note" data-caption></label><p class="j-muted">${hint}</p>
    <textarea id="w-note" maxlength="3000" rows="4"></textarea></div>`
  function exercise(){
    return `<p class="j-intro">将一个数从 A 移到 B，哪一个线程读它，哪一个线程写它？先在纸上标出行和列，再选一束核对。</p>
      <div class="j-panel"><h2>一　确定各线程的工作</h2>
        <div class="w-choose">${select('preset','选择例题',presets.map(p=>p[0]))}
          ${select('shape','矩阵 A',shapes.map(d=>d.join(' × ')))}
          ${select('block','块 (bx, by)',[])}${select('w','束号 w',range(8))}${select('k','轮号 k',range(4))}
        </div>
        <p data-equation></p>
        <div class="w-lanes" role="group" aria-label="选择束内编号">${ids.map(i=>
          `<button data-lane="${i}">${i}<small></small></button>`).join('')}</div>
        <p class="j-muted">点选束内编号。每格下行表示分块转置时是否读 A、写 B，短横线表示该次不参与。读写之间有一次块内同步。</p>
        <div data-lane-info aria-live="polite"></div>
        <button data-follow class="j-primary">转到交换数据的线程</button>
      </div>
      <div class="j-panel"><h2>二　按指令数分段</h2>
        <p>两个数组的起点各自对齐。一个 FP32 元素占 4 字节。元素编号除以 8 取整数商，得到相对于本数组起点的 32 字节段号。</p>
        <div data-global></div>
        <details><summary>核对所有段号</summary><div data-sectors></div></details>
      </div>
      <div class="j-panel"><h2>三　每个存储体要提供几个字</h2>
        <p>分块写出前，一束沿列读取 S(j, r)。每格上行为存储体编号，下行为读出的不同字数，圆点表示 0。方框标出所选线程的读数位置。</p>
        <div data-banks></div>
        <details><summary>练习 3　每行再多留一格会怎样？</summary>
          <p>先选择例 1 至 3。将行跨度分别改为 34、36、40，数一数存储体编号经过几步回到起点。再选例 4，检查第 25.5 节的推导是否仍适用。</p>
          <label>行跨度（字）　<select data-stride><option>34</option><option>36</option><option>40</option></select></label>
          <div data-extra></div><p data-cycle></p>
          <p class="j-muted">这里的变化只用于推算。实际测量的两个分块程序仍取 32 和 33。</p></details>
        <p class="j-box">行跨度从 32 增至 33，每块多用 128 字节共享内存。两种分块方法写入 B 的地址相同。由存储体的分布还不能确定程序用时。</p>
      </div>
      <details class="j-panel"><summary>用程序核对本次演算</summary><pre tabindex="0"><code data-command></code></pre>
        <button data-w-src="turnlab/transpose.py">阅读下标计算程序</button></details>
      ${notebook('观察记录','每种尺寸分别保存一份记录。写下块号、束号、轮号和束内编号。改变其中一个量，比较分段数。')}
      <a class="j-next" href="#warp-run">在电脑上检验三种转置方法 →</a>`
  }
  function drill(root,s,save,table){
    const get=q=>root.querySelector(q)
    const field=k=>get('[data-warp='+k+']')
    const buttons=Array.from(root.querySelectorAll('[data-lane]'))
    const pos=(x,j)=>x.letter+'('+x.coords[j].join(', ')+')'
    const custom=document.createElement('option')
    custom.textContent='自行选择'
    custom.disabled=true
    custom.value='-1'
    field('preset').append(custom)
    const examples=presets.map((_,i)=>preset(i))
    let atWriter=false
    function draw(){
      const {shape,bx,by,w,k,j}=s
      const a=trace(s),{m,n,r,load,direct,tiled}=a
      const gx=Math.ceil(n/32),gy=Math.ceil(m/32)
      const series=[load,direct,tiled]
      field('preset').value=examples.findIndex(e=>fields.every(f=>s[f]===e[f]))
      field('block').innerHTML=options(range(gx*gy).map(i=>'('+i%gx+', '+Math.floor(i/gx)+')'))
      field('block').value=by*gx+bx
      for(const f of ['shape','w','k'])field(f).value=s[f]
      get('[data-equation]').innerHTML=`网格有 ${gx} 列、${gy} 行。每块 8 束，每束有 4 轮读入机会。<br>块内行号 <b>r = ${w} + 8 × ${k} = ${r}</b>。`
      for(const [i,b] of buttons.entries()){
        const read=load.words[i]!==null,write=tiled.words[i]!==null
        b.setAttribute('aria-pressed',String(i===j))
        b.setAttribute('aria-label',`编号 ${i}，${read?'读':'不读'}，${write?'写':'不写'}`)
        b.classList.toggle('w-idle',!read&&!write)
        b.querySelector('small').textContent=(read?'读':'–')+(write?'写':'–')
      }
      const read=load.words[j]!==null,write=tiled.words[j]!==null
      // The previous reader becomes the writer, never change the tracked
      // element until the student selects a different lane or setting.
      atWriter=write&&(atWriter||!read)
      const input=atWriter?'A('+tiled.coords[j].slice().reverse().join(', ')+')':pos(load,j)
      const shared=atWriter?'S('+j+', '+r+')':'S('+r+', '+j+')'
      const output=pos(atWriter?tiled:direct,j)
      const note=r===j?'r 与 j 相等，同一线程负责这个数的读写。':
        `交换 r 与 j，可找到${atWriter?'读入':'写出'}这个数的线程。它在第 ${j%8} 束、第 ${Math.floor(j/8)} 轮，束内编号为 ${r}。`
      get('[data-lane-info]').innerHTML=`<h3>束内编号 ${j}　块内编号 ${w*32+j}</h3>
        <p>读入　${read?pos(load,j)+' → S('+r+', '+j+')':'本轮不读'}<br>
        写出　${write?'S('+j+', '+r+') → '+pos(tiled,j):'本轮不写'}</p>
        <div class="j-box">${read||write?`<strong>追踪同一个数</strong><br><span class="w-path">${input} → ${shared} → ${output}</span><br>${note}`:
          '两次都不参与。该线程仍要经过块内屏障。'}</div>`
      const follow=get('[data-follow]')
      follow.hidden=!(read||write)||r===j
      follow.textContent=atWriter?'转到读入 '+input+' 的线程':'转到写入 '+output+' 的线程'
      get('[data-global]').innerHTML=`<h3>同一束在不同方法中的读写</h3>`+
        table(['指令','参与线程数','段数'],series.map(x=>[x.name,x.lanes,x.sectors.length]))+
        `<h3>只看编号 ${j} 的线程</h3>`+table(['指令','位置','字节偏移','段号'],series.map(x=>{
          const p=x.words[j]
          return [x.name,...(p===null?['—','—','—']:[pos(x,j),4*p,Math.floor(p/8)])]
        }))
      get('[data-sectors]').innerHTML=series.map(x=>`<p><b>${x.name}</b>　${x.sectors.join('、')||'无'}</p>`).join('')
      get('[data-banks]').innerHTML=banks(32,a,j)+banks(33,a,j)
      const pitch=Number(get('[data-stride]').value)
      get('[data-extra]').innerHTML=banks(pitch,a,j)
      const count=new Set(tiled.words.flatMap((v,i)=>v===null?[]:[(i*pitch+r)%32])).size
      get('[data-cycle]').textContent=tiled.lanes===32?
        `每走一步，编号增加 ${pitch-32}，满 32 后从头计数。走 ${count} 步回到起点，32 个线程遍历 ${32/count} 次。`:
        `当前只有 ${tiled.lanes} 个线程取数，共用到 ${count} 个存储体。不能直接用全部 32 个线程参与时的结果。`
      get('[data-caption]').textContent='矩阵 '+m+' × '+n
      get('#w-note').value=s.notes[shape]||''
      get('[data-command]').textContent=code(s)
    }
    get('[data-stride]').onchange=draw
    const change=(v,writer=false)=>{atWriter=writer;Object.assign(s,v);save();draw()}
    for(const select of root.querySelectorAll('[data-warp]'))select.onchange=()=>{
      const f=select.dataset.warp,n=Number(select.value)
      const gx=Math.ceil(shapes[s.shape][1]/32)
      if(f==='preset')change(preset(n))
      else if(f==='shape')change({shape:n,bx:0,by:0,w:0,k:0,j:0})
      else if(f==='block')change({bx:n%gx,by:Math.floor(n/gx)})
      else change({[f]:n})
    }
    for(const [j,b] of buttons.entries())b.onclick=()=>change({j})
    get('[data-follow]').onclick=()=>{
      change({w:s.j%8,k:Math.floor(s.j/8),j:s.w+8*s.k},!atWriter)
      buttons[s.j].focus()
      get('[data-equation]').scrollIntoView({block:'start'})
    }
    draw()
  }


  // Validate before displaying a value. The raw ms entries already represent
  // the mean of 'inner' launches. Restore method order before computing deltas.
  function read(d,cfg){
    require(d?.schema===cfg.schema,'请选择本实验生成的 summary.json。')
    const {rows,cols,backend,repeat,inner,checks,device,rounds}=d
    const {methods}=cfg
    require(d.source_sha256===cfg.version,'源码版本不符。请用生成这份记录时的教材和程序复核。')
    require(fits(rows,8193)&&rows&&fits(cols,8193)&&cols&&fits(repeat,301)&&repeat&&repeat%6===0
      &&fits(inner,101)&&inner&&['host','cuda'].includes(backend),'请核对矩阵大小、后端和计时参数。')
    require([d.compiler,d.system,d.utc].every(text)&&equal(d.flags,cfg.flags[backend]),'系统、编译器、时间或编译参数不符。')
    require(checks&&Object.keys(checks).length===3&&methods.every(k=>checks[k]===rows*cols),'三种方法均须通过全部元素的检查。')
    require(Array.isArray(rounds),'缺少轮次记录。')
    if(backend==='host'){
      require(device===null&&rounds.length===0&&d.warmup===0,'主机对照不能含 GPU 信息或计时。')
      return []
    }
    require(text(device?.name)&&['major','minor','driver','runtime'].every(k=>fits(device[k],1e7))
      &&device.major>=6&&device.driver&&device.runtime,'设备信息不完整或不满足本课的假设。')
    require(d.warmup===6&&rounds.length===repeat,'预热或计时轮数不符。')
    return rounds.map((s,i)=>{
      require(equal(s?.order,cfg.orders[i%6]),'请检查第 '+(i+1)+' 轮的顺序。')
      require(Array.isArray(s.ms)&&s.ms.length===3&&s.ms.every(t=>Number.isFinite(t)&&t>=1e-12&&t<=1e9),
        '请检查第 '+(i+1)+' 轮的读数。')
      return methods.map(k=>s.ms[s.order.indexOf(k)])
    })
  }
  function output(d,cfg,table,esc){
    const samples=read(d,cfg)
    const info=`<p><b>${d.rows} × ${d.cols}</b>　每种方法均核对了 ${d.rows*d.cols} 个元素。</p>
      <p class="j-muted">${esc(d.system)}　${esc(d.compiler)}<br>${esc(d.utc)}</p>`
    if(!samples.length)return info+'<p>主机对照通过。此项仅检验下标，无设备计时。</p>'
    const rows=summarize(samples,cfg.methods,8*d.rows*d.cols/1e6)
    const {device:g}=d
    return info+`<p>${esc(g.name)}　计算能力 ${g.major}.${g.minor}<br>驱动 API ${g.driver}，运行时 ${g.runtime}。共 ${d.repeat} 轮，每次计时含 ${d.inner} 次调用。</p>`+
      table(['方法','中位数/ms','P95/ms','有效 GB/s'],rows)+
      `<p>同一轮中两种方法的用时相减，再取各轮差值的中位数。负值表示前一项较快。</p>
      ${[1,2].map(i=>`<div>${cfg.methods[i]} − ${cfg.methods[i-1]}　<b data-delta>${fmt(median(samples.map(r=>r[i]-r[i-1])))}</b> ms</div>`).join('')}
      <details><summary>逐轮核对单次平均用时（ms）</summary>${table(['轮次',...cfg.methods],samples.map((r,i)=>[i+1,...r.map(fmt)]))}</details>`
  }
  function experiment(root,cfg,table,esc){
    const sources={'infra/transpose.cu':'三种转置程序','turnlab/transpose.py':'检查与统计',
      'practice/warp_starter.py':'编程题','practice/warp_solution.py':'参考实现','practice/warp_check.py':'判题程序'}
    root.innerHTML=`<div class="j-panel j-text a-text">${cfg.manual}</div>
      <div class="j-panel"><h2>阅读随书程序</h2><div class="j-actions">${Object.entries(sources).map(([path,name])=>
        `<button data-w-src="${path}">${name}</button>`).join('')}</div></div>
      ${LabRecords.panel}
      ${notebook('实验记录','分别写出设备、矩阵大小、用时和判断依据。哪些解释还需要硬件计数器才能检验？')}
      <a class="j-next" href="#c17s3">第 17 课　并行计算与地址映射 →</a>`
    LabRecords.attach(root,d=>output(d,cfg,table,esc),(a,b)=>
      a.backend!=='cuda'||b.backend!=='cuda'?'主机对照只检验下标，不能比较设备用时。':
        ['rows','cols','inner','repeat'].some(k=>a[k]!==b[k])?'两份记录的实验条件不同。统一矩阵形状、轮数和每轮调用次数后，重新测量。':
        '两份记录的矩阵形状和计时参数相同。请先比较各自同轮的时差，再考察结论是否一致。不同机器的记录分别统计。')
  }
  function mount(root,cfg,page,{state:s,save,table,link,source,esc}){
    root.innerHTML=`<div class="j-book w-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>并行计算　 /　 实验 17</span></div>
      <h1>从矩阵转置到合并访存</h1>
      <nav class="j-nav" aria-label="矩阵转置">${Object.entries(pages).map(([k,label])=>
        `<a href="#${k}" ${page===k?'aria-current="page"':''}>${label}</a>`).join('')}</nav>
      <div data-work></div>
      <div class="j-refs">${['ch2-2','ch2-4','ch2-5','ch25-5','c17s3'].map(link).join('')}<a href="#axes-read">点积与转置</a></div>
      </div>`
    const work=root.querySelector('[data-work]')
    if(page==='warp-read'){
      work.innerHTML=`<div class="j-panel j-text a-text">${cfg.text}</div><a href="#warp" class="j-next">追踪例 1 中的一个数 →</a>`
      return ()=>{}
    }
    const run=page==='warp-run'
    if(run)experiment(work,cfg,table,esc)
    else{
      work.innerHTML=exercise()
      drill(work,s,save,table)
    }
    const note=work.querySelector('#w-note')
    if(run){
      work.querySelector('[data-caption]').textContent='三种方法的对照'
      note.value=s.notes.lab||''
    }
    note.oninput=()=>{
      const key=run?'lab':s.shape
      if(note.value.trim())s.notes[key]=note.value
      else delete s.notes[key]
      save()
    }
    for(const b of work.querySelectorAll('[data-w-src]'))b.onclick=()=>source(b.dataset.wSrc)
    return ()=>{}
  }
  return {matches,clean,report,mount}
})();
