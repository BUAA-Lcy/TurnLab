// Calls in the archive have integer microsecond timestamps. Only the labels use ms.
const Dispatch=(()=>{
  'use strict'
  const routeRE=/^dispatch(?:-(\d{3})-(\d{1,2})(?:-(queue|once|survey))?)?$/
  const matches=route=>routeRE.test(route)
  const ms=n=>(n/1000).toFixed(3)
  const sign=(n,format=ms)=>(n>0?'+':n<0?'−':'')+format(Math.abs(n))
  const policy={whole:'整体淘汰',trim:'全程裁尾'}
  const label=(id,turn)=>`${id} 号·第${turn===1?'一':'二'}轮`
  const status=(end,d)=>end<=d?'按时':'逾期'
  const mark=(end,d)=>`<strong class="j-${end<=d?'good':'bad'}">${end<=d?'余':'超'} ${ms(Math.abs(end-d))}</strong>`
  const url=(seed,id,tab)=>`#dispatch-${seed}-${id}${tab?'-'+tab:''}`
  function trace(batch,mode){
    const calls=batch[mode].map(([id,turn,ready,start,end,hit],i)=>
      ({id,turn,ready,start,end,hit,step:i+1,deadline:batch.deadlines[id]}))
    const first=[],second=[]
    for(const c of calls)(c.turn===1?first:second)[c.id]=c
    return {calls,first,second}
  }
  function parts(run,id){
    const first=run.first[id],last=run.second[id]
    const segments=[first.start-first.ready,first.end-first.start,last.ready-first.end,last.start-last.ready,last.end-last.start]
    return {first,last,segments,total:last.end-first.ready}
  }
  function clean(raw){
    const notes={}
    for(const [code,value] of Object.entries(raw||{})){
      const m=/^(\d{3})-(\d{1,2})$/.exec(code)
      if(m&&+m[1]>=101&&+m[1]<=132&&+m[2]<96&&typeof value==='string'&&value.trim())notes[code]=value.slice(0,3000)
    }
    return notes
  }
  function report(data,notes){
    const rows=[]
    for(const [code,note] of Object.entries(notes)){
      const [seed,id]=code.split('-').map(Number)
      const group=data.records.find(r=>r.seed===seed)
      if(!group)continue
      const a=parts(trace(group,'whole'),id),b=parts(trace(group,'trim'),id)
      rows.push('','### 种子 '+seed+'　任务 '+id,'',
        '相对整体淘汰，全程裁尾时首轮排队变化 '+sign(b.segments[0]-a.segments[0])+' ms，第二轮排队变化 '+
        sign(b.segments[3]-a.segments[3])+' ms，第二轮服务变化 '+sign(b.segments[4]-a.segments[4])+
        ' ms，完成时刻变化 '+sign(b.total-a.total)+' ms。','',note,'')
    }
    return rows.length?['','## 逐次派发实验　单服务台仿真',...rows]:[]
  }
  const names=['首轮排队','首轮服务','工具用时','二轮排队','二轮服务']
  function compare({a,b,id,seed,deadline,table}){
    const max=Math.max(a.total,b.total,deadline-a.first.ready)
    const pct=t=>100*t/max+'%'
    const diffs=b.segments.map((x,i)=>x-a.segments[i])
    const delta=b.total-a.total, change=b.last.hit-a.last.hit
    const bar=(run,title)=>`<div class="d-run"><div class="j-run"><b>${title}</b><span>复用 ${run.last.hit} 个位置</span>${mark(run.last.end,deadline)}</div>
       <div class="d-bar" aria-hidden="true">${run.segments.map((x,i)=>`<span class="d-part${i}" style="width:${pct(x)}"></span>`).join('')}<i style="left:${pct(deadline-run.first.ready)}"></i></div></div>`
    const limit=deadline-a.last.end
    return `<div class="j-panel"><h2>一　比较两次推理的用时</h2>
      <p>任务 ${id} 在 ${ms(a.first.ready)} ms 到达，截止时刻为 ${ms(deadline)} ms。两组的工具用时和首轮计算量相同。比较两轮排队时间和第二轮服务时间，哪一项变化最大？</p>
      <div class="d-key">${names.map((x,i)=>`<span><i class="d-part${i}"></i>${x}</span>`).join('')}</div>
      ${bar(a,policy.whole)}${bar(b,policy.trim)}
      <p class="j-muted">图 1　两条时间线均从任务到达时起算，刻度相同。虚线为截止时刻。“余”与“超”的单位均为毫秒。</p>
      ${table(['用时 / ms','整体淘汰','全程裁尾','差值'],[...names.map((s,i)=>[s,ms(a.segments[i]),ms(b.segments[i]),sign(diffs[i])]),['合计',ms(a.total),ms(b.total),sign(delta)]])}
      <p class="j-muted">差值取全程裁尾减整体淘汰。两次派发规则相同，实际选中的任务可能不同。</p>
      <h3>完成时刻差的计算</h3>
      <p>每个待计算输入词元用时 0.020 ms。记两轮排队时间的变化为 Δw₁、Δw₂，复用词元数的变化为 Δh。</p>
      <div class="j-eq">Δt = Δw₁ + Δw₂ − 0.020 Δh</div>
      <p>把各项代入上式，求 Δt。若整体淘汰时的截止余量是 D，全程裁尾时按时完成的条件是什么？</p>
      <details data-derivation><summary>比较计算与仿真实际记录</summary>
        <p>Δh = ${b.last.hit} − ${a.last.hit} = ${change}。两轮排队合计变化 ${sign(diffs[0]+diffs[3])} ms，第二轮服务变化 ${sign(diffs[4])} ms。</p>
        <p class="j-box">Δt = (${sign(diffs[0])}) + (${sign(diffs[3])}) + (${sign(diffs[4])}) = <b data-delta>${sign(delta)} ms</b>。</p>
        <p>D = ${ms(deadline)} − ${ms(a.last.end)} = ${ms(limit)} ms。全程裁尾时，完成时刻不晚于截止时刻等价于 Δt ≤ D。这里 Δt ${delta<=limit?'≤':'>'} D，故全程裁尾时任务${status(b.last.end,deadline)}。从调用记录直接相减，${ms(b.last.end)} − ${ms(a.last.end)} = ${ms(delta)} ms，与计算相符。</p>
        <p>这些等式说明各段时间的差值。要判断哪一次准入决策影响了后面的任务，还须另作对照。</p>
      </details></div>
      <a class="j-next" href="${url(seed,id,'queue')}">下一步　找出排队期间执行的调用 →</a>`
  }
  // Partition [ready,start) by intersecting it with the actual service intervals.
  // The first call in this list can straddle the ready instant.
  function blockers(run,focus){
    const result=[]
    for(const x of run.calls){
      if(x.start>=focus.start)break
      const duration=Math.min(focus.start,x.end)-Math.max(focus.ready,x.start)
      if(duration>0)result.push({x,duration})
    }
    return result
  }
  function queue(node,ctx){
    const {table,runs,id,seed}=ctx
    let mode='trim',round=2,step=0
    const get=s=>node.querySelector(s)
    node.innerHTML=`<div class="j-panel"><h2>二　排队期间服务台在执行什么</h2>
      <p>每次派发从已就绪的调用中选取截止时刻最早的一项。按下方的调用序号，可以回到当次选择前的时刻。</p>
      <div class="d-toggle" role="group" aria-label="比较轮次"><button data-turn="1">第一轮</button><button data-turn="2">第二轮</button></div>
      <div data-blockers></div></div>
      <div class="j-panel" data-player><h2>按最早截止时刻派发</h2>
      <div class="d-toggle" role="group" aria-label="淘汰策略"><button data-mode="whole">整体淘汰</button><button data-mode="trim">全程裁尾</button></div>
      <div class="j-run d-stepper"><button data-before>上一次</button><b data-stepno></b><button data-after>下一次</button></div>
      <input data-position type="range" min="1" max="${runs.whole.calls.length}" step="1" aria-label="调用序号">
      <div data-instant></div><button data-return>回到所选任务</button>
      </div>
      <a class="j-next" href="${url(seed,id,'once')}">下一步　只改变一次准入决策 →</a>`
    const focus=key=>round===1?runs[key].first[id]:runs[key].second[id]
    function dispatch(next){
      const run=runs[mode]
      step=Math.min(run.calls.length,Math.max(1,next))
      const call=run.calls[step-1],now=call.start
      const ready=run.calls.slice(step-1).filter(x=>x.ready<=now).sort((x,y)=>x.id-y.id)
      const f=focus(mode)
      const anchor=now<f.ready?'尚未就绪':now>=f.end?'已结束':now===f.start?'已就绪':'正在排队'
      for(const btn of node.querySelectorAll('[data-mode]'))btn.setAttribute('aria-pressed',btn.dataset.mode===mode)
      for(const btn of node.querySelectorAll('[data-block]'))btn.setAttribute('aria-pressed',btn.dataset.which===mode&&+btn.dataset.block===step)
      get('[data-before]').disabled=step===1;get('[data-after]').disabled=step===run.calls.length
      get('[data-position]').value=step
      get('[data-stepno]').textContent=`第 ${step} / ${run.calls.length} 次`
      get('[data-instant]').innerHTML=`<p class="j-box">时刻 <b>${ms(now)} ms</b>　·　就绪 ${ready.length} 项<br>关注的调用　${label(id,round)}${anchor}。</p>
        <p>按任务编号列出就绪集合。试选出下一次调用。截止时刻相同时，先比较就绪时刻，再比较任务编号。</p>
        <div class="d-candidates"><div class="d-choice"><b>任务·轮</b><b>就绪 / ms</b><b>截止 / ms</b></div>
          ${ready.map(x=>`<button class="d-choice" data-pick="${x.id}" data-round="${x.turn}"><span>${x.id} · ${x.turn}</span><span>${ms(x.ready)}</span><span>${ms(x.deadline)}</span></button>`).join('')}
        </div><div data-feedback-line aria-live="polite"></div>
        <details data-readout><summary>查阅本次执行记录</summary>
          <p>在 ${ms(now)} ms 选择 ${label(call.id,call.turn)}，服务 ${ms(call.end-now)} ms，于 ${ms(call.end)} ms 完成。${call.turn===2?'复用 '+call.hit+' 个位置。':''}</p>
          <p>关注的调用在 ${ms(f.ready)} ms 就绪，${ms(f.start)} ms 开始。${now<f.ready?'本次派发时它尚未就绪。':call===f?'此时轮到它执行。':now>f.start?'此时它已执行完毕。':'本次派发时它已在候选集中，但排序靠后。'}</p>
        </details>`
      for(const btn of node.querySelectorAll('[data-pick]'))btn.onclick=()=>{
        const picked=ready.find(x=>x.id===+btn.dataset.pick)
        for(const el of node.querySelectorAll('[data-pick]'))el.setAttribute('aria-pressed',btn===el)
        const good=picked===call
        const tie=call.deadline===picked.deadline&&call.ready===picked.ready
        const why=good?'在就绪集合中，它的排序最靠前。':
           picked.deadline!==call.deadline?`它的截止时刻为 ${ms(picked.deadline)} ms，还有截止时刻更早的调用。`:
           tie?'截止和就绪时刻都相同，应先选编号较小的任务。':'截止时刻相同，应先选就绪时刻较早的调用。'
        get('[data-feedback-line]').innerHTML=`<p class="${good?'j-good':'j-bad'}"><b>${good?'选择正确。':'再试一次。'}</b>${why}</p>`
        if(good)get('[data-readout]').open=true
      }
    }
    function selectRound(){
      for(const btn of node.querySelectorAll('[data-turn]'))btn.setAttribute('aria-pressed',+btn.dataset.turn===round)
      get('[data-blockers]').innerHTML=Object.keys(policy).map(key=>{
        const f=focus(key),rows=blockers(runs[key],f)
        return `<h3>${policy[key]}　·　等待 <span data-wait="${key}">${ms(f.start-f.ready)}</span> ms</h3>
          <p class="j-muted">就绪 ${ms(f.ready)} ms　开始 ${ms(f.start)} ms</p>
          ${rows.length?table(['调用','任务·轮次','计入等待 / ms'],rows.map(({x,duration})=>[
            `<button data-block="${x.step}" data-which="${key}">第 ${x.step} 次</button>`,x.id+' · '+x.turn,ms(duration)])):'<p>就绪时立即开始，无须排队。</p>'}
          ${rows[0]?.x.start<f.ready?`<p class="j-muted">第 ${rows[0].x.step} 次调用开始时目标尚未就绪。只计它余下的 ${ms(rows[0].duration)} ms，已经开始的调用不能中途抢占。</p>`:''}`
      }).join('')
      const f=focus(mode)
      dispatch(blockers(runs[mode],f)[0]?.x.step||f.step)
    }
    for(const btn of node.querySelectorAll('[data-turn]'))btn.onclick=()=>{round=+btn.dataset.turn;selectRound()}
    for(const btn of node.querySelectorAll('[data-mode]'))btn.onclick=()=>{mode=btn.dataset.mode;dispatch(step)}
    get('[data-blockers]').onclick=e=>{
      const btn=e.target.closest('[data-block]')
      if(btn){mode=btn.dataset.which;dispatch(+btn.dataset.block);get('[data-player]').scrollIntoView({block:'start'})}
    }
    get('[data-position]').oninput=e=>dispatch(+e.target.value)
    get('[data-before]').onclick=()=>dispatch(step-1)
    get('[data-after]').onclick=()=>dispatch(step+1)
    get('[data-return]').onclick=()=>dispatch(focus(mode).step)
    selectRound()
  }
  // Reconstruct the whole and single-intervention traces at the same dispatch index.
  // Read each side's own ready times when explaining an eligibility change.
  function compareStep(box,ctx,t,batch){
    const {table,runs,id}=ctx,base=runs.whole
    const single=batch.whole.slice()
    for(const [step,...call] of t.patches)single[step-1]=call
    const test=trace({single,deadlines:batch.deadlines},'single')
    const diff=test.calls.find((x,j)=>x.id!==base.calls[j].id||x.turn!==base.calls[j].turn)
    const first=t.first?.step
    box.innerHTML=`<h3>同一派发序号下的两组记录</h3>
      <p class="j-muted">两组分别从头重放。相同序号可能对应不同的时刻和不同的任务。这里比较整体淘汰和仅第 ${t.k} 次允许裁尾。</p>
      <div class="j-actions"><button data-jump="${t.step}">申请时</button>${first?`<button data-jump="${first}">首次执行变化</button>`:''}${diff?`<button data-jump="${diff.step}">首次换序</button>`:''}<button data-jump="${test.second[id].step}">单次组的目标第二轮</button></div>
      <div class="j-run d-stepper"><button data-backstep>上一次</button><b data-nth></b><button data-forward>下一次</button></div>
      <input data-scrub type="range" min="1" max="${base.calls.length}" aria-label="对照与单次组的派发序号">
      <div data-side></div>`
    const get=s=>box.querySelector(s)
    function render(n){
      const x=base.calls[n-1],y=test.calls[n-1]
      const side=(name,c)=>[name,c.id+' · '+c.turn,ms(c.start),ms(c.end)]
      const check=(run,chosen,other)=>{
        const c=(other.turn===1?run.first:run.second)[other.id]
        const before=chosen.start<c.ready
        const why=before?`到 ${ms(c.ready)} ms 才就绪。`:c.end<=chosen.start?`已于 ${ms(c.end)} ms 结束。`:
          c.deadline>chosen.deadline?`也已就绪，截止时刻 ${ms(c.deadline)} ms 较晚。`:'截止时刻相同，按就绪时刻和任务编号排序后位于所选任务之后。'
        return `${label(chosen.id,chosen.turn)}的截止时刻为 ${ms(chosen.deadline)} ms。${label(c.id,c.turn)}${why}`
      }
      get('[data-scrub]').value=n
      get('[data-nth]').textContent='第 '+n+' 次'
      get('[data-backstep]').disabled=n===1;get('[data-forward]').disabled=n===base.calls.length
      get('[data-side]').innerHTML=table(['组别','任务·轮次','派发 / ms','结束 / ms'],[side('对照',x),side('单次',y)])+
         (x.id===y.id&&x.turn===y.turn?`<p>派发对象相同。开始时刻变化 ${sign(y.start-x.start)} ms，服务用时变化 ${sign((y.end-y.start)-(x.end-x.start))} ms。</p>`:
         `<p><b>对照组</b>　${check(base,x,y)}</p><p><b>单次组</b>　${check(test,y,x)}</p>`)
    }
    get('[data-scrub]').oninput=e=>render(+e.target.value)
    get('[data-backstep]').onclick=()=>render(+get('[data-scrub]').value-1)
    get('[data-forward]').onclick=()=>render(+get('[data-scrub]').value+1)
    for(const btn of box.querySelectorAll('[data-jump]'))btn.onclick=()=>render(+btn.dataset.jump)
    render(diff?.step||first||t.step)
  }
  function intervention(node,ctx,data){
    const {seed,id,deadline,a,b,runs,table}=ctx
    const group=data.single.records.find(x=>x.seed===seed)
    const choices=data.single.records.map(x=>`<a href="${url(x.seed,x.seed===101?59:35,'once')}">种子 ${x.seed} 的 96 次试验 →</a>`).join('')
    if(!group){
      node.innerHTML=`<div class="j-panel"><h2>三　只允许一次裁尾</h2><p>当前种子有两条完整轨迹。单次干预另选两个种子，每个种子有 96 组独立重放记录。</p><div class="j-refs">${choices}</div></div>`
      return
    }
    const {trials,baseline}=group
    const defaultTrial=trials.find(x=>x.flips.includes(id))||trials.find(x=>x.flips.length)||trials[0]
    const all=runs.trim.second.filter(x=>x.end<=x.deadline).length
    node.innerHTML=`<div class="j-panel">
      <h2>三　只允许一次裁尾</h2>
      <p>固定种子 ${seed} 的任务表。对照组始终整体淘汰。实验组只在第 k 次申请时允许裁尾，其余申请均整体淘汰。每次试验都回到相同的初始状态。</p>
      <p class="j-muted">每个任务首轮结束申请一次，拒绝也计数。模型调用序号还包括第二轮调用，两种序号要分开。</p>
      <div class="j-run d-stepper"><button data-minus>前一次</button><b data-k></b><button data-plus>后一次</button></div>
      <input type="range" min="1" max="${trials.length}" data-trial aria-label="允许裁尾的申请序号">
      <div class="j-actions"><label>选择申请　<select data-list>${trials.map(t=>`<option value="${t.k}">第 ${t.k} 次 · 任务 ${t.candidate}</option>`).join('')}</select></label></div>
      <div data-one></div>
      </div>
      <div class="j-panel"><h2>逐项核对这一批的 96 次试验</h2>
        <p>其中 ${trials.filter(t=>t.cut).length} 次实际裁尾，${trials.filter(t=>t.first).length} 次改变了派发次序或执行时刻，${trials.filter(t=>t.flips.length).length} 次改变了至少一项任务的按时状态。选择任意一项复核。</p>
        <div class="d-key"><span>○ 未裁尾</span><span>◇ 仅改变缓存</span><span>△ 执行发生改变</span><span>◆ 按时状态改变</span></div>
        <div class="d-matrix">${trials.map(t=>{
          const g=t.flips.length?3:t.first?2:t.cut?1:0
          return `<button data-kpick="${t.k}" class="d-case${g}" aria-label="第 ${t.k} 次，${['未裁尾','仅改变缓存','执行发生改变','按时状态改变'][g]}"><small>${'○◇△◆'[g]}</small>${t.k}</button>`
        }).join('')}</div>
        <details><summary>讨论　各次变化能否直接相加</summary>
          <p>96 次单点试验的按时数变化相加是 ${sign(trials.reduce((n,t)=>n+t.ontime-baseline,0),String)} 项。全程允许裁尾时，变化是 ${all} − ${baseline} = ${all-baseline} 项。</p>
          <p>每次试验都从整体淘汰出发。前一次裁尾可能改变下一次申请遇到的驻留页和就绪任务。全程裁尾的效果要由完整重放确定。</p></details>
      </div>
      <details class="j-panel j-text" data-proof><summary>实验推导　一次裁尾怎样改变派发次序</summary>${data.proof}</details>
      <a class="j-next" href="${url(seed,id,'survey')}">下一步　哪些任务改变了按时状态？ →</a>`
    const get=s=>node.querySelector(s)
    function show(t){
      get('[data-k]').textContent='k = '+t.k
      get('[data-trial]').value=t.k;get('[data-list]').value=t.k
      get('[data-minus]').disabled=t.k===1;get('[data-plus]').disabled=t.k===trials.length
      for(const button of node.querySelectorAll('[data-kpick]'))button.setAttribute('aria-pressed',+button.dataset.kpick===t.k)
      const {cut,first}=t
      const changed=t.updates.find(u=>u[0]===id)
      const targetEnd=changed?changed[1]:a.last.end
      const outcome=(title,end,hits,count)=>[title,hits,ms(end),status(end,deadline),count]
      const describe=([k,turn,ready,start,end,hits])=>[k+' · '+turn,ms(start),ms(end),hits]
      const timeline=first?`<p>从第 ${first.step} 次模型调用起，派发对象或执行时刻出现差别。</p>
        ${table(['组别','任务·轮次','开始 / ms','结束 / ms','命中'],[['对照',...describe(first.whole)],['单次',...describe(first.single)]])}`:
        '<p>两组的派发对象与各次执行时刻完全相同。</p>'
      get('[data-one]').innerHTML=`<div class="j-box" role="status">第 ${t.k} 次申请对应第 ${t.step} 次模型调用结束，申请者为 ${t.candidate} 号。${cut?`裁去 ${cut.id} 号的末尾 ${cut.released} 页，保留 ${cut.remaining} 页。`:'这次没有发生部分淘汰。'}</div>
        ${timeline}
        <h3>任务 ${id} 与整批按时数</h3>
        ${table(['方法','命中','完成 / ms','判定','整批按时'],[
          outcome('对照',a.last.end,a.last.hit,baseline),
          outcome('单次',targetEnd,changed?changed[2]:a.last.hit,t.ontime),
          outcome('全程',b.last.end,b.last.hit,all)])}
        <p data-single-diff>单次组相对对照组，任务 ${id} 的完成时刻变化 ${sign(targetEnd-a.last.end)} ms，整批按时数变化 ${sign(t.ontime-baseline,String)} 项。</p>
        ${t.flips.length?`<h3>越过截止线的任务</h3>
          ${table(['任务','对照 / ms','单次 / ms','结果'],t.flips.map(k=>{
            const end=t.updates.find(u=>u[0]===k)[1],base=runs.whole.second[k]
            return [k,ms(base.end),ms(end),'转为'+status(end,base.deadline)]
          }))}`:'<p>本次没有任务改变按时状态。</p>'}
        <div data-sides></div>
        <details><summary>查阅其他任务的变化（${t.updates.length} 项）</summary>
          ${t.updates.length?table(['任务','完成时刻差 / ms','命中数差'],t.updates.map(([k,end,hit])=>{
            const x=runs.whole.second[k]
            return [k,sign(end-x.end),sign(hit-x.hit,String)]
          })):'<p>没有任务改变完成时刻或复用量。</p>'}
        </details>`
      compareStep(get('[data-sides]'),ctx,t,data.dispatch.records.find(r=>r.seed===seed))
    }
    get('[data-trial]').oninput=get('[data-list]').onchange=e=>show(trials[+e.target.value-1])
    get('[data-minus]').onclick=()=>show(trials[+get('[data-trial]').value-2])
    get('[data-plus]').onclick=()=>show(trials[+get('[data-trial]').value])
    get('.d-matrix').onclick=e=>{
      const key=e.target.closest('button')?.dataset.kpick
      if(key){show(trials[+key-1]);get('[data-minus]').parentElement.scrollIntoView({block:'start'})}
    }
    show(defaultTrial)
  }
  function survey(node,ctx,records){
    const {table,seed,id}=ctx
    const cells=Array.from({length:9},()=>[])
    const hits=['复用减少','复用不变','复用增加'],states=['转为逾期','状态不变','转为按时']
    let selected=0
    for(const row of records){
      const a=trace(row,'whole').second,b=trace(row,'trim').second
      for(const [k,deadline] of row.deadlines.entries()){
        const h=b[k].hit-a[k].hit,change=Number(b[k].end<=deadline)-Number(a[k].end<=deadline)
        const pos=3*(Math.sign(h)+1)+change+1
        cells[pos].push({seed:row.seed,k,h,delta:b[k].end-a[k].end})
        if(row.seed===seed&&k===id)selected=pos
      }
    }
    const total=i=>cells[i].length+cells[i+3].length+cells[i+6].length
    node.innerHTML=`<div class="j-panel"><h2>四　全部任务的配对比较</h2>
       <p>将同一种子、同一任务的两次运行配成一对。按复用量和按时状态的变化分类，每项只计一次。选择表中的数字，查阅这一类任务。</p>
       <div class="d-cross">${table(['复用量',...states],hits.map((label,r)=>[label.slice(2),...[0,1,2].map(c=>{
          const n=3*r+c
          return `<button data-cell="${n}" aria-label="${label}，${states[c]}，${cells[n].length} 项">${cells[n].length}</button>`
       })]))}</div>
       <p class="j-muted">状态不变包括两次都按时和两次都逾期。数据来自 ${records.length} 批合成任务，差值均为全程裁尾减整体淘汰。</p>
       <div data-index></div></div>
       <div class="j-panel"><h2>观察与思考</h2>
         <p>共 ${total(2)} 项转为按时，${total(0)} 项转为逾期，合计改变 ${total(2)+total(0)} 项。按时完成的任务净增多少？能否把所有任务视为独立的重复试验？</p>
         <details><summary>核对分析</summary><p>净增 ${total(2)} − ${total(0)} = ${total(2)-total(0)} 项。${cells[8].length} 项既增加复用又转为按时，另有 ${cells[6].length} 项增加复用却转为逾期。同一批任务共享服务台与缓存池，不能把全部任务当作独立重复。第 18 课用批次之间的配对差值估计区间。</p></details>
       </div>`
    const list=node.querySelector('[data-index]')
    function show(index,page=0){
      selected=index;current=page
      for(const btn of node.querySelectorAll('[data-cell]'))btn.setAttribute('aria-pressed',+btn.dataset.cell===index)
      const group=cells[index],offset=page*8,count=Math.ceil(group.length/8)
      list.innerHTML=`<h3>${hits[Math.floor(index/3)]}，${states[index%3]}　·　${group.length} 项</h3>
        ${table(['种子·任务','复用量差','完成时刻差 / ms'],group.slice(offset,offset+8).map(x=>[
          `<a href="${url(x.seed,x.k)}">${x.seed} · ${x.k} →</a>`,sign(x.h,String),sign(x.delta)]))}
        ${count>1?`<div class="j-run"><button data-less ${!page?'disabled':''}>上一页</button><span>${page+1} / ${count}</span><button data-more ${page+1>=count?'disabled':''}>下一页</button></div>`:''}`
    }
    node.querySelector('.d-cross').onclick=e=>{
      const btn=e.target.closest('[data-cell]')
      if(btn)show(+btn.dataset.cell)
    }
    list.onclick=e=>{
      if(e.target.matches('[data-less]'))show(selected,current-1)
      if(e.target.matches('[data-more]'))show(selected,current+1)
    }
    let current=0
    show(selected)
  }
  function mount(root,data,route,{table,source,notes,save}){
    const [,s,k,tab='']=routeRE.exec(route)
    const records=data.dispatch.records
    const batch=records.find(r=>r.seed===+s)||records[0],seed=batch.seed
    const id=Number.isInteger(batch.deadlines[+k])?+k:59
    if((s&&+s!==seed)||(k&&+k!==id)){
      root.innerHTML='<div class="j-book"><p>随书记录不含这一组种子与任务编号。</p><a href="#dispatch">回到种子 101 的任务 59</a></div>'
      return ()=>{}
    }
    const runs={whole:trace(batch,'whole'),trim:trace(batch,'trim')}
    const a=parts(runs.whole,id),b=parts(runs.trim,id),deadline=batch.deadlines[id]
    const ctx={table,runs,a,b,deadline,seed,id}
    const tabs=[['','时间差'],['queue','逐次派发'],['once','单次裁尾'],['survey','全批统计']]
    root.innerHTML=`<div class="j-book d-book">
      <div class="j-top"><a href="#journey">← 两次推理之间</a><a href="#c18s5">第 18 课　例题与证明 →</a></div>
      <h1>复用量与完成时刻</h1>
      <div class="d-tag">仿真　/　种子 ${seed}　·　任务 ${id}</div>
      <div class="d-presets"><a href="${url(101,59,tab)}">101 · 任务 59</a><a href="${url(108,35,tab)}">108 · 任务 35</a>
        <details><summary>自选任务</summary><div class="j-actions">
          <label>种子 <select data-batch>${records.map(x=>`<option ${x.seed===seed?'selected':''}>${x.seed}</option>`).join('')}</select></label>
          <label>任务 <select data-focus>${batch.deadlines.map((d,i)=>`<option ${i===id?'selected':''}>${i}</option>`).join('')}</select></label>
          <a data-apply href="${url(seed,id,tab)}">查看 →</a></div></details>
      </div>
      <nav class="j-nav" aria-label="调度实验">${tabs.map(([key,title])=>`<a href="${url(seed,id,key)}" ${tab===key?'aria-current="page"':''}>${title}</a>`).join('')}</nav>
      <div data-dispatch></div>
      <div class="j-panel"><label for="d-note"><b>实验记录</b>　种子 ${seed} · 任务 ${id}</label>
        <textarea id="d-note" rows="4" maxlength="3000" placeholder="写出一段排队区间、核算过程和结论成立的条件。"></textarea>
        <p class="j-muted">同一任务的四页共用这份记录。可随学习笔记或复盘导出。</p>
        <details data-method><summary>实验条件与重放命令</summary>
          <p>每批包含 96 项任务，共用一个不可抢占的服务台和一个 288 页的暂停池。每页 16 个词元。所有策略使用相同初始任务、在线耗时估计规则和最早截止时刻优先派发。每次调用固定开销 2 ms，生成每个词元 3 ms，预填充每个词元 0.020 ms。</p>
          <p>档案以整数微秒保存，表内换算为毫秒。两端均使用随书数据。调度记录来自合成负载，未计入真实硬件的缓存操作成本。</p>
          <pre tabindex="0"><code>python -m turnlab.dispatch --verify examples/dispatch.json
python -m turnlab.intervention --verify examples/intervention.json</code></pre>
          <div class="j-actions"><button data-file="turnlab/dispatch.py">派发校验源码</button><button data-file="turnlab/intervention.py">干预实验源码</button></div>
        </details>
        <details data-program><summary>编程练习　计算各次调用占用的排队时间</summary>
          <p>已知按服务顺序排列的记录，每条依次给出任务编号、轮次、就绪时刻、开始时刻、结束时刻与命中词元数。编写函数，列出在指定调用排队期间占用服务台的各次调用序号和各自的占用时长。</p>
          <p>例如，在种子 108 的全程裁尾组中，35 号第二轮从第 62 次调用尚未结束时开始等待。第 62 次只计 33,690 微秒。完整结果应为</p>
          <pre tabindex="0"><code>[(62, 33690), (63, 57760),
 (64, 106560), (65, 58560)]</code></pre>
          <p>先写出两个区间交集的长度公式，再考虑恰好相接、无需等待和中间有空闲的情形。</p>
          <div class="j-actions"><button data-file="practice/wait_starter.py">题目与作答区</button><button data-file="practice/wait_solution.py">查阅参考实现</button></div>
          <pre tabindex="0"><code>python -m practice.wait_check --hint 1
python -m practice.wait_check</code></pre>
        </details>
      </div></div>`
    const pick=root.querySelector('[data-batch]'),target=root.querySelector('[data-focus]')
    pick.onchange=target.onchange=()=>{root.querySelector('[data-apply]').href=url(+pick.value,+target.value,tab)}
    const node=root.querySelector('[data-dispatch]')
    if(tab==='queue')queue(node,ctx)
    else if(tab==='once')intervention(node,ctx,data)
    else if(tab==='survey')survey(node,ctx,records)
    else node.innerHTML=compare(ctx)
    const code=seed+'-'+id,note=root.querySelector('#d-note')
    note.value=notes[code]||''
    note.oninput=()=>{
      if(note.value.trim())notes[code]=note.value
      else delete notes[code]
      save()
    }
    for(const btn of root.querySelectorAll('button[data-file]'))btn.onclick=()=>source(btn.dataset.file)
    return ()=>{}
  }
  return {matches,mount,clean,report}
})();
