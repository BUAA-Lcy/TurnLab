// Both readers use the same archived calls, numerical observations and marking rules.
const Journey=(()=>{
  'use strict'
  const routes=['journey-math','journey','journey-exam','journey-sheet']
  const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
  const key=c=>[c.blocks,c.gap_ms,Number(c.valid)].join('-')
  const condition=c=>`${c.blocks} 页，甲等待 ${c.gap_ms} ms，首词元${c.valid?'不变':'改写'}`
  const find=(lab,s,trim)=>lab.cases.find(c=>key(c)===key(s)&&c.trim===trim)
  const initial={blocks:4,gap_ms:8,valid:true}
  function clean({lab,exam,gemm,receipts,lease,streams},raw){
    const s={...initial,notes:{},tp:TensorParallel.clean(raw?.tp),prefix:PrefixLesson.clean(raw?.prefix),sync:SyncLab.clean(raw?.sync),streams:Streams.clean(streams,raw?.streams),lease:Lease.clean(lease,raw?.lease),receipts:Receipts.clean(receipts,raw?.receipts),position:Position.clean(raw?.position),weights:Weights.clean(raw?.weights),batch:Batch.clean(raw?.batch),axes:Axes.clean(raw?.axes),warp:Warp.clean(raw?.warp),gemm:Gemm.clean(gemm,raw?.gemm),dispatch:Dispatch.clean(raw?.dispatch),exam:JourneyExam.clean(exam,raw?.exam)}
    for(const c of lab.cases){
      if(c.trim)continue
      if(c.blocks===raw?.blocks&&c.gap_ms===raw?.gap_ms&&c.valid===raw?.valid)
        Object.assign(s,{blocks:c.blocks,gap_ms:c.gap_ms,valid:c.valid})
      const note=raw?.notes?.[key(c)]
      if(typeof note==='string'&&note.trim())s.notes[key(c)]=note.slice(0,5000)
    }
    return s
  }
  function report({lab,exam,dispatch,axes,lease,streams},state){
    const rows=['','## 综合实验　两次推理之间','','下列完成时刻来自单服务台仿真，单位为 ms。','']
    for(const c of lab.cases){
      if(c.trim||!state.notes[key(c)])continue
      const times=x=>[0,1].map(i=>x.tasks.find(t=>t.id===i).finish_ms).join('、')
      rows.push('### '+condition(c),'','甲、乙完成时刻　整体淘汰 '+times(c)+'，裁尾 '+times(find(lab,c,true))+'。','',state.notes[key(c)],'')
    }
    const log=Axes.report(axes,state.axes).concat(Weights.report(state.weights),Position.report(state.position),Receipts.report(state.receipts),Lease.report(lease,state.lease),Streams.report(streams,state.streams),SyncLab.report(state.sync),PrefixLesson.report(state.prefix),TensorParallel.report(state.tp),Batch.report(state.batch),Warp.report(state.warp),Gemm.report(state.gemm),Dispatch.report(dispatch,state.dispatch))
    const test=state.exam
    if(test.graded||test.elapsedMs||test.startedAt||Object.keys(test.answers).length)
      return (rows.length>5?rows:[]).concat(log,JourneyExam.report(exam,test))
    return (rows.length>5?rows:[]).concat(log)
  }
  const table=(labels,rows)=>`<div class="j-table" tabindex="0"><table><thead><tr>${labels.map(s=>`<th scope="col">${s}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
  const number=x=>Number(x.toFixed(5))
  function integrate({scores,values,output},step){
    let m=-Infinity,z=0,a=0
    const rows=[]
    for(let i=0;i<scores.length;i+=step){
      const end=Math.min(i+step,scores.length)
      const next=Math.max(m,...scores.slice(i,end)),scale=Math.exp(m-next)
      z*=scale;a*=scale;m=next
      for(let j=i;j<end;j++){
        const w=Math.exp(scores[j]-m)
        z+=w;a+=w*values[j]
      }
      rows.push([i===end-1?i:i+'–'+(end-1),number(m),i?number(scale):'—',number(z),number(a)])
    }
    return table(['位置','最大值 m','旧量乘数','权重和 z','加权和 a'],rows)+
      `<p class="j-box">输出 a ÷ z ≈ <b data-out>${(a/z).toFixed(8)}</b><br>与整段计算结果的绝对差为 ${a/z===output?'0':Math.abs(a/z-output).toExponential(2)}。</p>`
  }
  function calculations(root,lab,link){
    const A=lab.inputs[0],ids=A.prompt.concat(A.output),{scores,values}=A.attention
    root.innerHTML=`<details class="j-panel" data-numeric><summary>一　分块计算一个注意力分量</summary>
      <p>甲的初始输入含 ${A.prompt.length} 个词元，模型选出的下一个词元编号为 ${A.output}。选定词元时，它的键、值尚未计算。将它加入序列再计算，便得到 13 个位置的记录。</p>
      <p>取第一层位置 12 的第 0 个查询头。它与另一个查询头共用第 0 个键值头。记各位置的缩放点积为 s，值向量的第 0 个分量为 v。求这个查询头输出的第 0 个分量。</p>
      <details><summary>查阅 13 个位置的原始记录</summary>
        ${table(['位置','词元编号','分数 s','分量 v'],ids.map((id,i)=>[i,id,number(scores[i]),number(values[i])]))}</details>
      <p>读到新的最大值 m′ 时，先把原有的 z 和 a 同乘 exp(m − m′)，再加上新块的贡献。每次读 4 个位置时，找出旧量需要缩小的那一步。</p>
      <div class="j-actions"><label>每块读取位置数　<select data-step>${[2,4,8,13].map(n=>`<option ${n===4?'selected':''}>${n}</option>`).join('')}</select></label></div>
      <div data-integral></div><p class="j-muted">表内数值经过舍入。浏览器用未舍入的归档数据计算，整段参考值由 CPU 按双精度求得。</p>
      <div class="j-refs">${link('ch6-2')}${link('c01s2')}<a href="#axes-tiles">多行怎样分块 →</a></div></details>
      <details class="j-panel" data-page><summary>二　由逻辑位置查物理页</summary>
      <p>每页容纳 4 个位置。甲的前 3 页各有 4 个词元，第 4 页只有 1 个词元。下面两行分别给出两层的页表。物理页号在各层的存储池内独立编号。</p>
      <label>选取甲的位置　<b data-pos-label></b><input type="range" min="0" max="12" value="8" step="1" data-pos></label>
      <div data-map></div><p>模型有 2 层，每层 2 个键值头，每个头的键、值各有 8 个分量。单精度数占 4 字节。一个位置在两层中共占</p>
      <p class="j-eq">2 × 2 × 2 × 8 × 4 = ${lab.bytes_per_token} 字节。</p>
      ${table(['任务','有效位置','有效字节','分配字节','页表字节'],lab.inputs.map(c=>['甲乙'[c.id],c.prompt.length+1,c.valid_bytes,c.kv_bytes,c.table_bytes]))}
      <p>甲的完整快照需分配 4 页，整页复用却至多能用 3 页。两者为什么相差 1 页？</p>
      <details><summary>核对推理</summary><p>存下第 13 个位置就要分配新页。暂停池只接收完整的逻辑前缀页，因此这个未满页在恢复时仍需重算。两层页表共 8 项，每项 4 字节，另计 32 字节。</p></details>
      <div class="j-refs">${link('ch7-3')}${link('c17s3')}</div></details>`
    const step=root.querySelector('[data-step]'),pos=root.querySelector('[data-pos]')
    step.onchange=()=>{root.querySelector('[data-integral]').innerHTML=integrate(A.attention,Number(step.value))}
    pos.oninput=()=>{
      const n=Number(pos.value),p=Math.floor(n/lab.page),r=n%lab.page
      root.querySelector('[data-pos-label]').textContent=n+'　词元编号 '+ids[n]
      const row=c=>`<div class="j-pages">${c.map((v,i)=>`<span class="${i===p?'j-current':''}">${v}</span>`).join('')}</div>`
      root.querySelector('[data-map]').innerHTML=`<div class="j-map">逻辑页号${row([0,1,2,3])}第一层${row(A.tables[0])}第二层${row(A.tables[1])}</div>
        <p class="j-box">${n} = 4 × ${p} + ${r}。逻辑页 ${p} 对应第一层物理页 ${A.tables[0][p]}、第二层物理页 ${A.tables[1][p]}。两层都取页内第 ${r} 号槽。</p>`
    }
    step.onchange();pos.oninput()
  }
  const call=(c,id,turn=2)=>c.calls.find(k=>k.id===id&&k.turn===turn)
  const task=(c,id)=>c.tasks.find(t=>t.id===id)
  const wait=r=>r.start_ms-r.ready_ms
  const duration=r=>r.end_ms-r.start_ms
  const name=c=>c.trim?'裁尾':'整体淘汰'
  const deadline=[17.5,19.5]
  function timing(c,id){
    const first=call(c,id,1),r=call(c,id),t=task(c,id)
    const span=(kind,start,end)=>end<=start?'':`<span class="j-${kind}" style="left:${100*start/24}%;width:${100*(end-start)/24}%"></span>`
    return `<div class="j-timing" data-task="${id}"><div class="j-run"><b>${'甲乙'[id]}</b>
      <span>复用 ${r.cached_tokens} 个位置</span><strong class="${t.ontime?'j-good':'j-bad'}">${t.finish_ms} ms　${t.ontime?'按时':'逾期'}</strong></div>
      <div class="j-track" aria-hidden="true">${span('first',first.start_ms,first.end_ms)}${span('tool',first.end_ms,r.ready_ms)}${span('queue',r.ready_ms,r.start_ms)}${span('last',r.start_ms,r.end_ms)}
        <i style="left:${100*deadline[id]/24}%"></i></div></div>`
  }
  function diagram(c){
    return `<div class="j-plot" data-policy="${c.trim?'trim':'whole'}"><div class="j-run"><b>${name(c)}</b><span>按时完成 ${c.tasks.filter(t=>t.ontime).length} 项</span></div>
      ${timing(c,0)}${timing(c,1)}<div class="j-axis" aria-hidden="true"><span>0</span><span>6</span><span>12</span><span>18</span><span>24 ms</span></div></div>`
  }
  function effect(whole,trim){
    const A=call(whole,0),B=call(whole,1),a=call(trim,0),b=call(trim,1)
    const diff=A.end_ms-a.end_ms,delay=wait(B)-wait(b)
    const release=call(trim,1,1).trim
    const story=release?`乙存入 2 页时还缺 ${release.released} 页。整体淘汰使甲失去全部 3 页。裁去尾部的 ${release.released} 页后，甲还保留 ${release.remaining} 页。`:
      trim.blocks===2?'甲的 3 个完整页超过了暂停池总容量，两种策略都不接收这段历史。乙的 2 页可以全部存入。':
      '甲有 3 个完整页，乙有 2 个。合计恰好 5 页，无须淘汰。'
    const cause=!trim.valid?'甲的首词元被改写，连续的共同前缀长度变为 0。即使池中还有甲的页，也不能复用。':
      diff?`裁尾使甲多复用 ${a.cached_tokens-A.cached_tokens} 个位置。第二轮少算这些位置，甲的服务时间减少 ${a.cached_tokens-A.cached_tokens} × 0.25 = ${diff} ms。`:
      '两种策略下，甲的复用量相同，第二轮服务时间也相同。'
    const queue=trim.gap_ms===9?'乙先于甲就绪，13.75 ms 开始服务。甲到 14 ms 才就绪，须等到乙结束。':
      trim.gap_ms===2?'甲在 7 ms 就绪，乙的首轮调用还未结束。甲要等到 8.75 ms 才能开始第二轮。':
      '甲在 13 ms 就绪并开始服务。乙在 13.75 ms 就绪，要等甲结束。'
    const explanation=delay?`乙的排队时间从 ${wait(B)} ms 缩短至 ${wait(b)} ms，因此提前 ${delay} ms 完成。`:'两种策略下乙的排队时间相等，完成时刻也相同。'
    return `<p>${story}${cause}</p><p>${queue}乙在两组中都复用 ${b.cached_tokens} 个位置，服务时间均为 ${duration(b)} ms。<b>${explanation}</b></p>`
  }
  function results(root,lab,state){
    const whole=find(lab,state,false),trim=find(lab,state,true)
    const pair=[whole,trim]
    const rows=pair.flatMap(c=>[0,1].map(id=>{
      const r=call(c,id)
      return [name(c)+'·'+'甲乙'[id],r.prefill,r.ready_ms,r.start_ms,wait(r),duration(r),r.end_ms]
    }))
    const checks=pair.flatMap(c=>c.checks.map(q=>[name(c)+'·'+'甲乙'[q.id],q.hit,q.max_abs.toExponential(3),q.passed?'相符':'请复核']))
    root.innerHTML=`<p class="j-muted" role="status">${condition(state)}。甲、乙的截止时刻分别为 17.5 和 19.5 ms。</p>
      <div class="j-legend"><span><i class="j-first"></i>首轮</span><span><i class="j-tool"></i>工具</span><span><i class="j-queue"></i>排队</span><span><i class="j-last"></i>第二轮</span><span><i></i>截止</span></div>
      <div class="j-plots">${pair.map(diagram).join('')}</div>
      <details data-calls><summary>核算第二轮的开始与完成时刻</summary>
        <p>用时均以毫秒计。待算位置数 n = 历史长度 + 2 − 复用位置数。甲、乙的历史长度分别为 13 和 8。</p>
        <p class="j-box">排队时间 = 开始时刻 − 就绪时刻<br>服务时间 = 1 + 0.25n + 1<br>完成时刻 = 开始时刻 + 服务时间</p>
        ${table(['策略与任务','n','就绪','开始','排队','服务','完成'],rows)}
        <p>以裁尾时的甲为例，n = 15 − ${call(trim,0).cached_tokens} = ${call(trim,0).prefill}，完成时刻为 ${call(trim,0).start_ms} + 2 + 0.25 × ${call(trim,0).prefill} = ${call(trim,0).end_ms} ms。</p>
      </details>
      <details data-cause><summary>分析两组结果的差异</summary>${effect(whole,trim)}</details>
      <details data-checks><summary>检验复用后的数值结果</summary>
        <p>CPU 按仿真指定的命中长度恢复计算。将新后缀各层的键、值和末位输出分数逐一与全量计算比较。表中列出三者中最大的绝对误差。</p>
        ${table(['策略与任务','复用量','最大绝对误差','检验'],checks)}
        <p>每个分量须满足 |恢复值 − 全量值| ≤ ${lab.model.atol} + ${lab.model.rtol} × |全量值|。CPU 保留了完整快照，用命中长度限制读数。淘汰发生在仿真中，不能据此推断真实显存已释放。</p>
      </details>`
  }
  function experiment(root,data,state,save,source,link){
    const {lab}=data
    const choices=(field,label,values,unit='')=>`<div class="j-control" role="group" aria-label="${label}"><b>${label}</b><div class="j-choices">${values.map(x=>`<button data-choice="${field}" data-val="${x}">${typeof x==='boolean'?(x?'不变':'改写'):x+unit}</button>`).join('')}</div></div>`
    root.innerHTML=`<p class="j-intro">甲、乙各调用两次模型。两轮之间，工具在运行，已经算出的键和值可以暂存。甲少算几个位置，乙的完成时刻会怎样变化？</p>
      <div data-calculations></div>
      <div class="j-panel"><h2>三　比较两项任务的完成时刻</h2>
      <p>一个服务台依次处理两项任务。暂停池只保存完整的前缀页。池中空间不足时，一组移除所选任务的全部页，另一组从尾部移除恰好够用的页。</p>
      <details data-setup><summary>实验条件与计时规则</summary>
        <p>每次调用均生成一个词元。首轮结束立即调用工具，返回后续接两个词元。甲在 0 ms 到达，乙在 5 ms 到达。两项任务的总时限分别是 17.5 ms 和 14.5 ms，恰好到期算按时。</p>
        ${table(['任务','初始词元编号','生成','追加','工具用时'],lab.inputs.map(x=>['甲乙'[x.id],x.prompt[0]+' 至 '+x.prompt.at(-1),x.output,x.extra.join('、'),x.id?'5 ms':'可调']))}
        <p>一次服务的启动与输出各用 1 ms，每个待算输入位置用 0.25 ms。甲的首轮在 5 ms 结束，乙的首轮在 8.75 ms 结束。工具用时从各自的首轮结束算起。服务台空闲时，先处理已就绪且截止时刻最早的调用，开始后不再中断。</p>
        <p>两组均按最近最少使用的顺序选择淘汰对象。每次首轮服务结束，先处理入池申请，再选择下一轮调用。单项历史的完整页数若超过池容量，则不存入。选择「改写」时，甲的工具返回后将首词元从 1 改为 ${lab.edited_first}，其余历史沿用原记录。</p>
      </details>
      <div class="j-settings">${choices('blocks','暂停池容量',[2,3,4,5],' 页')}${choices('gap_ms','甲的工具用时',[2,8,9],' ms')}${choices('valid','甲的首词元',[true,false])}</div>
      <div class="j-run"><h3>图 1　任务时间线</h3><button data-reset>恢复初始条件</button></div>
      <p class="j-muted">单服务台仿真　·　横轴为从甲到达起的毫秒数</p>
      <div data-result></div></div>
      <div class="j-panel"><h2>四　改变一个条件</h2>
      <p>将暂停池扩大到 5 页，观察两条时间线。保持 5 页，把甲的工具用时从 8 ms 改为 9 ms。先判断谁先得到第二轮服务，再核对图 1。甲的完成时刻推迟了几毫秒？</p>
      <label for="j-note"><b>实验记录</b>　<span data-condition></span></label>
      <textarea rows="4" maxlength="5000" id="j-note" placeholder="记下预测、两组读数和解释。"></textarea>
      <p class="j-muted">每组条件各存一份记录，可随学习笔记或复盘导出。</p>
      <details><summary>核对分析</summary><p>两项任务共需 5 页，均可完整保留。甲等待 8 ms 时先执行，完成时刻为 13 + 2.75 = 15.75 ms。等待 9 ms 时，乙先执行，甲须等到 16.25 ms 才开始，完成时刻为 19 ms。推迟的 3.25 ms 中，1 ms 来自工具，2.25 ms 来自排队。</p></details>
      <div class="j-refs">${link('ch8-1')}${link('c06s2')}${link('c18s1')}</div>
      </div>
      <div class="j-panel"><h2>复现实验</h2><p>在安装了 NumPy 的工程目录中运行下列命令。程序复算 48 组仿真并核对 96 次解码恢复。图中用时来自计时规则，未测量 GPU 时延。</p>
        <pre tabindex="0"><code>python -m turnlab.journey --verify examples/journey.json</code></pre>
        <div class="j-actions"><button data-source>阅读实验源码</button><a href="#journey-sheet">实验记录表与参考推导 →</a></div>
      </div>
      <a class="j-next" href="#dispatch">拓展实验　复用增加，任务为什么仍会超时？ →</a>
      <a href="#journey-exam" class="j-next">阶段测验　从注意力计算到任务完成 →</a>`
    calculations(root.querySelector('[data-calculations]'),lab,link)
    const note=root.querySelector('#j-note')
    const draw=()=>{
      for(const b of root.querySelectorAll('[data-choice]'))
        b.setAttribute('aria-pressed',String(state[b.dataset.choice])===b.dataset.val)
      results(root.querySelector('[data-result]'),lab,state)
      note.value=state.notes[key(state)]||''
      root.querySelector('[data-condition]').textContent=condition(state)
    }
    note.oninput=()=>{
      if(note.value.trim())state.notes[key(state)]=note.value
      else delete state.notes[key(state)]
      save()
    }
    root.querySelector('[data-source]').onclick=source
    root.querySelector('[data-reset]').onclick=()=>{Object.assign(state,initial);save();draw()}
    for(const b of root.querySelectorAll('[data-choice]'))b.onclick=()=>{
      state[b.dataset.choice]=JSON.parse(b.dataset.val)
      save();draw()
    }
    draw()
  }
  function mount(root,data,state,save,route,{phone=false,source}){
    if(Dispatch.matches(route))return Dispatch.mount(root,data,route,{table,source,notes:state.dispatch,save})
    const link=ref=>`<a href="#${!phone&&ref.startsWith('ch')?'read-':''}${ref}">${esc(data.titles[ref])}</a>`
    if(TensorParallel.matches(route))return TensorParallel.mount(root,data,route,{table,source,link,state:state.tp,save,esc})
    if(PrefixLesson.matches(route))return PrefixLesson.mount(root,data.prefix,route,{table,source,link,state:state.prefix,save,esc})
    if(Streams.matches(route))return Streams.mount(root,data,route,{table,source,link,state:state.streams,sync:state.sync,save,esc})
    if(Lease.matches(route))return Lease.mount(root,data,route,{table,source,link,state:state.lease,save,esc})
    if(Receipts.matches(route))return Receipts.mount(root,data,route,{table,source,link,state:state.receipts,save,esc})
    if(Position.matches(route))return Position.mount(root,data,route,{table,source,link,state:state.position,save})
    if(route==='weights')return Weights.mount(root,data.weights,{table,source,link,state:state.weights,save})
    if(route==='batch')return Batch.mount(root,data.batch,{table,source,link,state:state.batch,save})
    if(Axes.matches(route))return Axes.mount(root,data,route,{table,source,link,state:state.axes,save})
    if(Warp.matches(route))return Warp.mount(root,data.warp,route,{table,source,link,state:state.warp,save,esc})
    if(Gemm.matches(route))return Gemm.mount(root,data.gemm,route,{table,source,link,state:state.gemm,save,esc})
    const tab=['数学准备','综合实验','阶段测验']
    const sheet=route==='journey-sheet'
    root.innerHTML=`<div class="j-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>综合学习　 /　 推理与调度</span></div>
      <h1>两次推理之间</h1>
      <nav class="j-nav" aria-label="综合学习">${tab.map((v,i)=>`<a href="#${routes[i]}" ${routes[i]===route||sheet&&i===1?'aria-current="page"':''}>${v}</a>`).join('')}</nav>
      <div data-lesson></div></div>`
    const body=root.querySelector('[data-lesson]')
    if(route==='journey-exam')return JourneyExam.mount(body,data.exam,state.exam,{save,esc,link})
    if(route==='journey-math'){
      body.innerHTML=`<a href="#axes-read">先读　从点积到分组查询 →</a><div class="j-panel j-text">${data.math}</div><a class="j-next" href="#journey">用这三种方法分析两项任务 →</a>`
    }else if(sheet){
      body.innerHTML=`<div class="j-actions j-print"><a href="#journey">返回对照实验</a><button data-print>打印实验记录表</button></div>
        <div class="j-panel j-text j-sheet">${data.sheet}</div>`
      body.querySelector('[data-print]').onclick=()=>window.print()
    }else experiment(body,data,state,save,()=>source('turnlab/journey.py'),link)
    return ()=>{}
  }
  return {accepts:route=>TensorParallel.matches(route)||PrefixLesson.matches(route)||Streams.matches(route)||Lease.matches(route)||Receipts.matches(route)||Position.matches(route)||route==='weights'||route==='batch'||routes.includes(route)||Dispatch.matches(route)||Axes.matches(route)||Warp.matches(route)||Gemm.matches(route),clean,mount,report}
})();
