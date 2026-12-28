// The tables and traces are built with the Python engine in turnlab.batching.
const Batch=(()=>{
  'use strict'
  const lessons={
    mixed:['例 1　空出的席位','静态批处理','连续批处理','四条请求同时到达，分别要生成 6、2、3、1 个词元。各自的输入都只有一个词元。B 完成后的第一轮，哪条请求可以补入？',
        '连续批处理中，C 首次参加第几轮计算？',3,'第 2 轮末 B 完成。到第 3 轮开始时，C 才能接替 B。'],
    equal:['反例　同组同时结束','静态批处理','连续批处理','四条请求的输出数改为 5、5、4、4。先圈出批次内提前空出的席位，再比较两幅图。',
        '连续批处理能少用几轮？',0,'每一组的两个席位同时空出。两种安排都需要 5 + 4 = 9 轮。'],
    chunk:['例 2　分配的先后','先预填充','先解码','A 在时刻 0 到达，需输出 5 个词元。B 在时刻 1 到达，输入 24 个词元，输出 1 个。每轮只能计算 8 个输入位置。',
        '先预填充时，A 最长的相邻词元间隔是多少？',4,'A 的前两个输出分别在时刻 1 和 5 出现。两者相差 4 个时间单位，其中有 3 轮只计算 B。'],
    small:['例 3　预填充块长','每块至多 4 项','每块至多 8 项','仍用例 2 的请求，两组都先安排解码。把预填充块长上限减半，观察前四次解码还能不能提前。',
        '块长上限为 4 时，B 的首词元时延是多少？',6,'B 自时刻 1 起，连续 6 轮各读 4 项。时刻 7 刚好读完 24 项，时延为 7 − 1。'],
    solo:['例 4　工具返回','全部释放','保留两页','A 输入 3 个词元，输出 2 个。等候工具 2 个时间单位，追加 2 个观察词元，再输出 2 个。每页容纳 2 项。',
        '保留两页时，第二次预填充需要计算几个位置？',3,'工具返回时有 7 个输入位置，已有 4 项缓存。余下的是末个输出和两个观察词元。'],
    agent:['实验　等待与排队','全部释放','保留暂停缓存','A 的条件同例 4。B 同时到达，输入 4 项，输出 5 项。C 在时刻 1 到达，输入、输出各 3 项。共有 9 页。',
        '保留缓存时，A 从工具返回到第二次入批还要等几个时间单位？',1,'时刻 4 工具返回。B、C 都有席位。C 在时刻 5 完成，A 随后入批。保留缓存可以少算，不能消除这段排队。'],
    tight:['实验　暂停缓存的去留','共 8 页','共 9 页','沿用上组的 A、B、C。两组都尽量保留暂停缓存。给每个在批的请求按本次调用的最大需要量预留页数。',
        'C 入批时，若要留下 A 的两页，合计至少要预备几页？',9,'B 最多写 8 项，C 最多写 5 项，各需 4、3 页。A 另占 2 页。预备 9 页才够。页数不足时整份收回 A 的缓存。'],
    fork:['实验　共享同一前缀','分别计算','共享前缀','A 的输入是 1、2、3，要求输出 4 项。B 晚一轮到达，输入是 1、2、3、9，要求输出 3 项。每页容纳 2 项。',
        '共享后，第 2 轮写入完毕、释放之前共占几张物理页？',3,'两张页表都指向第 0 页。原第 1 页只有一项。A 写入前复制这一项，单独使用第 2 页。B 继续使用第 1 页。'],
    cancel:['实验　取消一个请求','分别计算','共享前缀','沿用上一组输入，到时刻 2 取消 B。观察 B 在取消前有无输出，再检查 A 所用的页。',
        '共享时，第 3 轮开始取消 B 后，第 0 页的引用数是多少？',1,'取消只解除 B 的引用，A 仍指向第 0 页。两组中 B 已输出的词元数分别为 0 和 1。A 在两组中都输出 4 项。']
  }
  const files={
    'turnlab/batching.py':'逐轮调度','turnlab/page_pool.py':'物理页池','turnlab/batch_model.py':'两层模型',
    'practice/batch_starter.py':'作答模板','practice/batch_check.py':'判题程序','practice/batch_solution.py':'参考解'
  }
  function clean(raw){
    const s={key:'mixed',step:0,notes:{}}
    if(typeof raw?.key==='string'&&Object.hasOwn(lessons,raw.key))s.key=raw.key
    if(Number.isSafeInteger(raw?.step)&&raw.step>=0)s.step=raw.step
    for(const key in lessons){
      const v=raw?.notes?.[key]
      if(typeof v==='string'&&v.trim())s.notes[key]=v.slice(0,3000)
    }
    return s
  }
  function report(state){
    const lines=[]
    for(const [k,n] of Object.entries(state.notes))
      lines.push('','### '+lessons[k][0],'',lessons[k][4],'',n)
    return lines.length?['','## 从一批请求到每一轮计算',...lines,'']:[]
  }
  const join=xs=>xs.length?xs.join('、'):'无'
  function chart(r,current,width){
    const cells=[]
    for(let t=0;t<width;t++)cells.push(r.frames.find(f=>f.start<=t&&t<f.end))
    const row=(label,items)=>`<div class="b-line"><b>${label}</b>${items.join('')}</div>`
    return `<div class="b-chart" style="--b-width:${width}">`+
      row('轮次',cells.map((f,i)=>`<span class="${f&&f===current?'b-focus':''}">${i+1}</span>`))+
      Array.from({length:r.config.slots},(_,i)=>row('席位'+(i+1),cells.map(f=>{
        const n=f?.slots[i],w=f?.work.find(x=>x.name===n)
        const label=w?`${n} ${w.phase==='decode'?'解码':'预填充'} ${w.n}`:n?`${n} 等待预算`:f?'空席':'全部结束'
        return `<span title="${label}" class="${w?w.phase==='decode'?'b-dec':'b-pre':n?'b-hold':''} ${f&&f===current?'b-focus':''}">${n||(f?'·':'')}</span>`
      }))).join('')+'</div>'
  }
  function view(r,label,index,width){
    const f=r.frames[index], cfg=r.config
    let detail='<p>任务均已结束，所占物理页全部归还。</p>'
    if(f){
      const units=f.work.flatMap(w=>Array(w.n).fill(w.name))
      const entries=Object.entries(f.tables)
      const used=entries.map(([n,t])=>`${n} [${t.join(', ')}]`).join('　')
      const shared=f.refs.flatMap((k,i)=>k>1?[`第 ${i} 页有 ${k} 个引用`]:[])
      const before=f.events.join('，'),after=f.after.join('，')
      detail=`<div class="b-time">时刻 ${f.start} 至 ${f.end}　${f.work.length?'计算':'等待工具'}</div>
        <div class="b-work">${f.work.map(w=>`${w.name} ${w.phase==='decode'?'解码':'预填充'} ${w.n}${w.emit?' ↑':''}`).join('　')||'无计算'}</div>
        <div class="b-budget" aria-label="已安排 ${units.length} 个输入位置，共 ${cfg.budget} 个">${Array.from({length:cfg.budget},(_,i)=>`<span class="${units[i]?'b-filled':''}">${units[i]||'·'}</span>`).join('')}</div>
        <div>就绪队列　${join(f.ready)}　等工具　${join(f.waiting)}</div>
        <div>已用 <b class="b-used">${f.used}</b> 页　含预留 ${f.reserved} 页　共 ${cfg.pages} 页</div>
        <div class="b-tables">${used||'页表为空'}</div>${shared.length?`<div class="b-share">${join(shared)}</div>`:''}
        <div class="b-events">${before?'轮初　'+before:''}${before&&after?'<br>':''}${after?'轮末　'+after:''}</div>`
    }
    return `<section class="b-run"><h3>${label}</h3>${chart(r,f,width)}
      <div class="b-sum">结束时刻 <b class="b-end">${r.end}</b>　共计算 <b class="b-rows">${r.rows}</b> 项　峰值 ${r.peak} 页</div>${detail}</section>`
  }
  function mount(root,d,{table,source,link,state:s,save}){
    root.innerHTML=`<article class="j-book b-lab">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 8 章　·　连续批处理</span></div>
      <h1>从一批请求到每一轮计算</h1>
      <details id="b-text" class="j-panel j-text a-text t-reading"><summary>课文　席位、输入预算与缓存</summary>${d.text}</details>
      <div class="b-control"><label for="b-case">对照实验</label>
      <select id="b-case">${Object.entries(lessons).map(([k,v])=>`<option value="${k}">${v[0]}</option>`).join('')}</select></div>
      <p class="j-intro b-given"></p>
      <div class="b-figure"><div class="b-buttons"><button class="b-reset">回起点</button><button class="b-prev">上一步</button>
        <output for="b-step" aria-live="polite"></output><button class="b-next j-primary">下一步</button></div>
      <input id="b-step" type="range" aria-label="观察步骤" min="0" step="1">
      <div class="b-key"><i class="b-pre"></i>预填充　<i class="b-dec"></i>解码　<i class="b-hold"></i>等预算　· 空席　↑ 有输出</div>
      <div class="b-pair"></div></div>
      <p class="j-muted">图中每列表示一轮。下方小格表示本轮的输入预算。页表记录在本轮写入以后、释放以前，页号从 0 起算。连续空闲的轮次合为一步。图中时间以轮为单位。</p>
      <details class="b-calls"><summary>逐次核对输出时刻和首词元时延</summary><div></div></details>
      <section class="j-panel"><h2>想一想</h2><form><label for="b-answer"></label>
        <div class="j-actions"><input id="b-answer" type="text" inputmode="numeric" placeholder="填整数" maxlength="4" autocomplete="off">
        <button class="j-primary">核对</button></div>
        <div role="status"></div></form>
        <details><summary>查看解题过程</summary><div class="b-answer"></div></details>
        <label for="b-note">实验记录</label>
        <textarea rows="3" id="b-note" placeholder="写下第一次出现差别的轮次及其原因。" maxlength="3000"></textarea>
      </section>
      <details id="b-manual" class="j-panel j-text a-text t-manual"><summary>实验指导　连续批处理实验</summary>${d.manual}</details>
      <div class="j-actions">${Object.entries(files).map(([file,name])=>`<button data-b-src="${file}">${name}</button>`).join('')}</div>
      <div class="j-refs">${link('ch8-2')}${link('ch8-3')}${link('c06s1')}${link('c09s1')}</div></article>`
    const get=sel=>root.querySelector(sel)
    const bar=get('#b-step'),choice=get('#b-case'),note=get('#b-note'),answer=get('#b-answer')
    function draw(){
      const pair=d.runs[s.key],labels=lessons[s.key],max=Math.max(...pair.map(r=>r.frames.length))-1
      s.step=Math.max(0,Math.min(s.step,max))
      get('.b-prev').disabled=s.step===0
      get('.b-next').disabled=s.step===max
      bar.max=max;bar.value=s.step
      get('.b-buttons output').textContent=`${s.step+1} / ${max+1}`
      get('.b-pair').innerHTML=pair.map((r,i)=>view(r,labels[i+1],s.step,Math.max(...pair.map(x=>x.end)))).join('')
    }
    function setup(){
      choice.value=s.key
      const a=lessons[s.key]
      get('.b-given').textContent=a[3]
      get('form label').textContent=a[4]
      get('.b-answer').textContent=a[6]
      get('.b-answer').parentNode.open=false
      get('form [role=status]').textContent=''
      answer.value=''
      note.value=s.notes[s.key]||''
      get('.b-calls div').innerHTML=d.runs[s.key].map((r,i)=>`<h3>${a[i+1]}</h3>`+
        table(['请求','输出时刻','首词元时延','最大间隔'],r.calls.map(c=>[
          c.name+(c.turn>1?' ②':'')+(c.cancel===null?'':'（取消）'),join(c.emits),c.ttft??'—',c.max_gap??'—']))).join('')+
        '<p class="j-muted">② 表示第二次调用。时延从本次就绪算起。没有首个输出或不足两个输出时，相应的时延或间隔记作短横线。</p>'
      draw()
    }
    const move=step=>{s.step=step;draw();save()}
    bar.oninput=()=>move(+bar.value)
    get('.b-prev').onclick=()=>move(s.step-1)
    get('.b-next').onclick=()=>move(s.step+1)
    get('.b-reset').onclick=()=>move(0)
    choice.onchange=()=>{s.key=choice.value;s.step=0;setup();save()}
    get('form').onsubmit=e=>{
      e.preventDefault()
      const v=answer.value.normalize('NFKC').trim()
      get('form [role=status]').textContent=!/^\d+$/.test(v)?'请填一个非负整数。':
        +v===lessons[s.key][5]?'正确。请再说明理由。':'再想一想。对照两组的轮次和输出时刻。'
    }
    note.oninput=()=>{if(note.value.trim())s.notes[s.key]=note.value;else delete s.notes[s.key];save()}
    for(const b of root.querySelectorAll('[data-b-src]'))b.onclick=()=>source(b.dataset.bSrc)
    setup()
    return ()=>{}
  }
  return {clean,report,mount}
})()
