// The reader replays prefixes of audited records. It neither runs the agent
// nor connects to a database. A choice in the second lab selects a legal prefix.
const Receipts=(()=>{
  'use strict'
  const pages={'receipts-read':'课文',receipts:'回执','receipts-race':'提交','receipts-run':'实验'}
  const labels={
    after:'旧回执在发布后到达',before:'旧回执在发布前到达',
    serial:'依次查询',parallel:'同时查询',optional:'发布信息缺失',
    timeout:'必要查询超时',conflict:'核查指标未增长',swapped:'指标错配',repair:'引用修正'
  }
  const questions={
    after:'已停止等待的查询，还会有回执吗？请比较本地取消、发布与旧回执返回的时刻。',
    before:'旧回执到达时，新判断还没有发布。此时应按哪个版本核对回执？',
    serial:'按发出的先后，记下四次概览查询各自的起止时刻。有没有两次发生重叠？',
    parallel:'在第一条概览回执到达前，已发出几项查询？哪项决定收齐概览的时刻？',
    optional:'缺少服务发布号，能否比较三个环节的增量？应怎样标明这次诊断的局限？',
    timeout:'缺少预填充读数，能否仅凭其他两项断定哪一项增长最多？',
    conflict:'设排队时间增加，等待请求数却不变。按本课的核查规则，应如何处理？',
    swapped:'若排队回执的指标名是 prefill_ms，哪一步能发现抄错的栏目？',
    repair:'第一次提案用预填充的编号支持排队判断。修改引用以后，是否还须查验等待请求数？'
  }
  const terms={queue:'排队',prefill:'预填充',tool:'工具调用',release:'发布号',
    'probe/queue':'等待请求数','probe/prefill':'未命中词元数'}
  const events={observe:'开始观测',supersede:'切换版本',tool_start:'发出查询',tool_end:'接纳回执',
    cancelled:'停止等待',timeout:'查询超时',error:'查询失败',invalid_row:'拒收回执',stale_dropped:'丢弃旧回执',
    decide_start:'开始提案',decide_end:'提案通过',rejected:'退回提案',commit:'发布结论',abstain:'暂缓判断'}
  const outcomes={accepted:'核查通过',degraded:'缺少可选信息',insufficient:'缺少必要证据',inconclusive:'核查依据不足'}
  const actions={A:'甲查版本',B:'乙换版本',C:'甲试写入',D:'乙写新版'}
  const reasons={current:'第一版仍有效，记下允许。',outdated:'已换版，记下不允许。',advance:'改用第二版并清空结果。',
    skipped:'初查未通过，跳过写入。',published:'写入成功，版本相符。',stale_write:'写入了过期结论。',guard_rejected:'条件不成立，更新了 0 行。'}
  const printed=v=>v?'v'+v:'—'
  function clean({runs,race},raw){
    const scene=typeof raw?.scene==='string'&&Object.hasOwn(labels,raw.scene)?raw.scene:'after'
    const trace=runs[scene].trace
    const step=Number.isInteger(raw?.step)&&raw.step>0&&raw.step<=trace.length
      ?raw.step:trace.findIndex(e=>['commit','abstain'].includes(e.event))+1
    const order=typeof raw?.order==='string'&&race.cases.some(c=>c.order.startsWith(raw.order))?raw.order:''
    const notes={}
    for(const id of [...Object.keys(labels),...race.cases.map(c=>c.order)]){
      const text=raw?.notes?.[id]
      if(typeof text==='string'&&text.trim())notes[id]=text.slice(0,3000)
    }
    return {scene,step,order,notes}
  }
  function report({notes}){
    const rows=[]
    for(const [k,text] of Object.entries(notes))rows.push('','### '+(labels[k]||'提交顺序 '+k),'',text,'')
    return rows.length?['','## 从工具回执到结论发布',...rows]:[]
  }
  const paper='<label class="rc-pad"><span></span><textarea id="rc-note" maxlength="3000" rows="3"></textarea></label>'
  function note(root,state,id,save){
    const control=root.querySelector('#rc-note')
    control.parentElement.hidden=!id
    control.previousElementSibling.textContent='实验记录　'+(labels[id]||id)
    control.value=state.notes[id]||''
    control.oninput=()=>{
      if(!id)return
      if(control.value.trim())state.notes[id]=control.value
      else delete state.notes[id]
      save()
    }
  }

  function describe(e){
    switch(e.event){
      case 'observe':return '采用第 '+e.version+' 版资料，开始读取各项观测。'
      case 'supersede':return '第二版已经生效。从此刻起，第一版的测量均不能作为新判断的依据。'
      case 'tool_start':return '已发出查询。收到回执并核对后，才可把读数填进下表。'
      case 'cancelled':return '本地等待任务已响应取消。仅凭这一事件，无法判断远端操作是否结束。'
      case 'stale_dropped':return e.row.id+' 的排队读数为 '+e.row.now+' ms，属于第一版。有效版本为 v'+e.active_version+'，本次读数不入表。'
      case 'error':return '可选的发布信息读取失败。仍可以比较三个必要环节的耗时。'
      case 'timeout':return '等候超过规定时限。缺少预填充的读数，不能将它的增量记为零。'
      case 'invalid_row':return e.reason+'。排队查询要求 queue_ms，收到的指标名却是 prefill_ms。'
      case 'decide_start':return '第 '+e.attempt+' 次提案。请核对最大增量是否为正，且只出现一次。'
      case 'rejected':return e.reason+'。指定的环节与所引编号不符，退回修正。'
      case 'decide_end':return '根据 '+e.proposal.evidence+' 先查'+terms[e.proposal.stage]+'。还要查询另一项指标。'
      case 'tool_end':return e.row.id+'　'+e.row.metric+'，基准为 '+e.row.before+'，观测值为 '+e.row.now+'。'
      case 'commit':return '本次优先调查'+terms[e.answer]+'。请核对发布所引的四个编号。发布号是附加信息，不计入这四项。'
      case 'abstain':return outcomes[e.status]+'，本次不发布诊断结论。'
    }
  }

  function replay(root,{runs},{state:s,table,save,esc}){
    root.innerHTML=`<div class="rc-choose"><label for="rc-scene">观察情形</label>
      <select id="rc-scene">${Object.entries(labels).map(([k,label])=>`<option value="${k}">${label}</option>`).join('')}</select></div>
      <p id="rc-question" class="j-intro"></p>
      <div class="rc-turn"><button id="rc-prev">上一步</button><label for="rc-step"></label><button class="j-primary" id="rc-next">下一步</button></div>
      <input id="rc-step" aria-label="事件序号" type="range" min="1" step="1">
      <div id="rc-jump" role="group" aria-label="跳到指定事件"></div>
      <div id="rc-observe" aria-live="polite"></div>
      <details><summary>本步的原始记录</summary><pre id="rc-current"></pre></details>
      <h3>当前版本已接纳的记录</h3><div id="rc-valid"></div>
      <div id="rc-conclusion"></div>
      <details><summary>依次查阅已经发生的事件</summary><div id="rc-log"></div></details>
      ${paper}
      <p class="j-muted">本页记录了本地程序的九次运行。工具提供合成数据，事件时刻取自本地计时器。可将各组的毫秒读数填入实验手册的表格中。</p>
      <a class="j-next" href="#receipts-race">两人共用一栏，怎样避免写入旧结论？ →</a><a href="#lease-read">延伸阅读　注销请求后，原来的物理页能否立即再用？ →</a>`
    const el=q=>root.querySelector(q),slider=el('#rc-step'),pick=el('#rc-scene')
    const draw=()=>{
      const run=runs[s.scene],trace=run.trace.slice(0,s.step),e=trace.at(-1)
      // Derive the state from the visible prefix, including at supersede and
      // when the last event is a reply to a now obsolete request.
      const v=trace.reduce((x,r)=>r.event==='supersede'?r.version:x,1)
      const rows=trace.filter(r=>r.event==='tool_end'&&r.version===v)
      const end=trace.find(r=>['commit','abstain'].includes(r.event))
      const issued=trace.some(r=>r.version===1&&r.tool==='queue'&&r.event==='tool_start')
      const old=k=>trace.some(r=>r.version===1&&r.tool==='queue'&&r.event===k)
      for(const button of root.querySelectorAll('[data-rc-jump]'))
        button.setAttribute('aria-pressed',Number(button.dataset.rcJump)===s.step)
      slider.value=s.step
      el('.rc-turn label').textContent='第 '+s.step+' / '+run.trace.length+' 步'
      el('#rc-prev').disabled=s.step===1
      el('#rc-next').disabled=s.step===run.trace.length
      el('#rc-observe').innerHTML=`<div class="rc-focus">
        <div class="j-run"><b>${events[e.event]}${e.tool?' · '+terms[e.tool]:''}</b><span>${e.t_ms.toFixed(4)} ms</span></div>
        <div class="rc-id"><span id="rc-event">${e.event}</span>　事件 v${e.version}　有效 <b id="rc-active">v${v}</b></div>
        <p>${esc(describe(e))}</p></div>
        ${run.case==='revision'&&issued?`<div class="rc-pair">
          <div>第一版排队 · 本地<b>${old('cancelled')?'已停止等待':'正在等待'}</b></div>
          <div>第一版排队 · 远端<b>${old('stale_dropped')?'已返回并丢弃':'尚未见回执'}</b></div></div>`:''}`
      el('#rc-current').textContent=JSON.stringify(e,null,2)
      el('#rc-valid').innerHTML=table(['编号','基准','观测','增量'],rows.map(({row:r,tool})=>[
        esc(r.id),esc(r.before),esc(r.now),tool==='release'?'—':r.now-r.before]))+
        (rows.length?'<small>三项耗时的单位为 ms。核查项按请求数或词元数计，发布号不作减法。</small>':'<small>目前尚无可填入的读数。</small>')
      el('#rc-conclusion').innerHTML=end?`<p><b>${end.event==='commit'?terms[end.answer]:'暂缓判断'}</b>　${outcomes[end.status]}（${end.status}）</p>
        ${end.evidence.length?'<ol>'+end.evidence.map(id=>'<li>'+esc(id)+'</li>').join('')+'</ol>':''}
        ${s.step===run.trace.length?`<p>从起点到确定结论或暂缓判断用去 ${run.latency_ms.toFixed(4)} ms，此后清理用去 ${run.drain_ms.toFixed(4)} ms。</p>`:''}`:
        '<p>尚未作出最后判断。</p>'
      el('#rc-log').innerHTML=table(['步','时刻 / ms','版本','事件'],trace.map((r,i)=>[
        i+1,r.t_ms.toFixed(4),printed(r.version),events[r.event]+(r.tool?' · '+terms[r.tool]:'')]))
    }
    const sync=()=>{
      pick.value=s.scene
      const run=runs[s.scene]
      slider.max=run.trace.length
      const jumps=run.case==='revision'
        ?[['supersede','换版'],['cancelled','取消'],['commit','结论'],['stale_dropped','旧回执']]
        :[['tool_end','首条回执'],['decide_start','提案'],['invalid_row','异常'],['rejected','异常'],
          ['error','异常'],['timeout','异常'],['commit','结论'],['abstain','结论']]
      const group=el('#rc-jump')
      group.replaceChildren()
      for(const [key,label] of jumps){
        const n=run.trace.findIndex(e=>e.event===key&&(key!=='cancelled'||e.tool==='queue'))+1
        if(!n)continue
        const button=document.createElement('button')
        button.dataset.rcJump=n
        button.textContent=label
        button.onclick=()=>move(n)
        group.append(button)
      }
      el('#rc-question').textContent=questions[s.scene]
      note(root,s,s.scene,save)
      draw()
    }
    function move(n){s.step=n;draw();save()}
    el('#rc-prev').onclick=()=>move(s.step-1)
    el('#rc-next').onclick=()=>move(s.step+1)
    slider.oninput=()=>move(slider.valueAsNumber)
    pick.onchange=()=>{s.scene=pick.value;s.step=1;sync();save()}
    sync()
  }

  const methods={split:'先查后写',guarded:'条件更新'}
  function publication(root,{race},{state:s,table,save}){
    root.innerHTML=`<p class="j-intro">两人各有一个算好的结论。甲先查再试写，乙先换版再写入。点选四步，每次比较两栏中读到的结果。</p>
      <div class="rc-options">${Object.entries(actions).map(([k,t])=>`<button data-rc-add="${k}"><b>${k}</b>${t}</button>`).join('')}</div>
      <div class="rc-turn"><button id="rc-undo">退一步</button><b id="rc-order"></b><button id="rc-reset">重排</button></div>
      <div id="rc-state" aria-live="polite"></div>
      <p class="j-muted">条件更新把“仍为第一版”写入 C 的更新条件。两组的 A、B、D 相同。横线表示结果栏为空。</p>
      <div id="rc-history"></div>${paper}
      <details><summary>核对六种顺序</summary>
        <p>下表各列分别统计曾经出现过期结果、最后仍有过期结果及仅查终态会漏检的顺序数。每种方法都试了六次。</p>
        ${table(['方法','曾经','最后','漏检'],Object.entries(methods).map(([k,t])=>{
          const v=race.summary[k]
          return [t,v.ever_stale,v.final_stale,v.missed]
        }))}
        <div class="rc-presets">${race.cases.map(c=>`<button data-rc-order="${c.order}">${c.order}</button>`).join('')}</div>
        <p>选择一种顺序查看四步的读数。若想逐步检查，可按“退一步”。这些计数说明某种顺序是否可能，不能用来估计故障概率。</p>
      </details>
      <p class="j-muted">页面重放构建教材时两个 SQLite 连接的实际读数。每次操作后，由另一个连接读取。两人共用一条记录，操作按指定顺序依次执行。</p>
      <a class="j-next" href="#receipts-run">实验　用两个连接复核每次写入 →</a>`
    const el=q=>root.querySelector(q)
    const legal=prefix=>race.cases.find(c=>c.order.startsWith(prefix))
    const init={active:1,visible:null,answer:null,reason:'initial'}
    const select=(prefix,persist=true)=>{
      // Only the recorded prefix is displayed. Every completion of a given
      // prefix has the same history, regardless of which one is used here.
      const record=legal(prefix),n=prefix.length
      if(!record)return
      s.order=prefix
      el('#rc-order').textContent=prefix||'—'
      for(const b of root.querySelectorAll('[data-rc-add]')){
        const key=b.dataset.rcAdd
        b.disabled=!legal(prefix+key)
        b.classList.toggle('rc-used',prefix.includes(key))
      }
      el('#rc-reset').disabled=el('#rc-undo').disabled=!n
      const columns=Object.entries(methods).map(([k,title])=>{
        const row=n?record[k].steps[n-1]:init
        return `<section id="rc-${k}" class="${row.stale?'rc-stale':''}">
          <b>${title}</b>
          <div>有效版本　<strong class="rc-active">${printed(row.active)}</strong></div>
          <div>可见版本　<strong class="rc-visible">${printed(row.visible)}</strong></div>
          <span class="rc-answer">${row.answer||'—'}</span>
          <div>${reasons[row.reason]||'初始状态'}</div>
          <small class="rc-reason">${row.reason}</small>
        </section>`
      })
      const rows=record.split.steps.slice(0,n).map((r,i)=>{
        const other=record.guarded.steps[i]
        return [r.event,printed(r.active),printed(r.visible)+(r.stale?'（过期）':''),printed(other.visible)]
      })
      el('#rc-state').innerHTML=`<div class="rc-pair rc-db">${columns.join('')}</div>`
      const mistakes=record.split.steps.slice(0,n).findIndex(r=>r.stale)
      const result=mistakes<0?'到这一步为止，两栏均符合要求。':
        '先查后写在第 '+(mistakes+1)+' 步出现过期结果。'+(record.split.steps[n-1].stale?'此时仍可读到旧结论。':'旧结论现已被覆盖。只看末行，会漏掉这次错误。')
      el('#rc-history').innerHTML=n?'<h3>每一步结束时可见的版本</h3>'+
        table(['操作','有效','先查后写','条件更新'],rows)+'<p>'+result+'</p>':
        '<p>开始时可选 A 或 B。请先试 A、B、C，在做 D 以前预测两栏将怎样变化。</p>'
      note(root,s,n===4?prefix:'',save)
      if(persist)save()
    }
    for(const b of root.querySelectorAll('[data-rc-add]'))b.onclick=()=>select(s.order+b.dataset.rcAdd)
    for(const b of root.querySelectorAll('[data-rc-order]'))b.onclick=()=>select(b.dataset.rcOrder)
    el('#rc-reset').onclick=()=>select('')
    el('#rc-undo').onclick=()=>select(s.order.slice(0,-1))
    select(s.order,false)
  }

  function mount(root,{receipts:data},route,ctx){
    const {link,source}=ctx
    root.innerHTML=`<article class="j-book rc-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 10、14、15 章　·　智能体</span></div>
      <h1>从工具回执到结论发布</h1>
      <nav class="j-nav" aria-label="回执与条件提交">${Object.entries(pages).map(([k,t])=>`<a href="#${k}" ${k===route?'aria-current="page"':''}>${t}</a>`).join('')}</nav>
      <div class="rc-body"></div>
      <div class="j-refs">${['ch10-3','ch10-4','ch14-4','ch15-4','c03s2','c04s3'].map(link).join('')}</div>
    </article>`
    const body=root.querySelector('.rc-body')
    if(route==='receipts')replay(body,data,ctx)
    else if(route==='receipts-race')publication(body,data,ctx)
    else{
      const files={agent:'诊断程序',agent_data:'测量快照',receipts:'回执采集',commit_race:'条件更新'}
      const reading=route==='receipts-read'
      body.innerHTML=`<div class="a-text j-text p-handout">${reading?data.text:data.manual}</div>`+
        (reading?'<a class="j-next" href="#receipts">核对表 2 的五个时刻 →</a>':
          `<div class="j-actions">${Object.entries(files).map(([k,t])=>`<button data-rc-src="turnlab/${k}.py">${t}</button>`).join('')}</div>`)
      for(const b of body.querySelectorAll('[data-rc-src]'))b.onclick=()=>source(b.dataset.rcSrc)
    }
    return ()=>{}
  }
  return {clean,report,mount,matches:route=>Object.hasOwn(pages,route)}
})()
