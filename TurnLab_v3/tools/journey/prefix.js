// The arithmetic explorer and the fixed 32-prompt device run have different inputs.
const PrefixLesson=(()=>{
  'use strict'
  const tabs={prefix:'数方格','prefix-time':'设备实测','prefix-read':'课文与习题'}
  const changes={stable:'只追加“求”',position:'位置改为 14',page:'页长改为 5'}
  const metrics={first:'首步停表',split:'首步同步后计到第三步',end:'只在第三步停表'}
  const range=(n,a=1)=>Array.from({length:n},(_,i)=>i+a)
  const token=id=>({32:'页长',33:'位置',34:'求',35:'止'})[id]??String(id)
  const choices=(k,t,items)=>`<label>${t}<select id="pf-${k}">${items.map(item=>{
    const [id,label]=Array.isArray(item)?item:[item,item]
    return `<option value="${id}">${label}</option>`
  }).join('')}</select></label>`
  const ms=n=>(n/1e6).toFixed(Math.abs(n)<50&&n?7:4)
  const signed=n=>(n>0?'+':n<0?'−':'')+ms(Math.abs(n))
  const {median}=LabRecords
  function clean(raw){
    const s={change:'stable',keep:2,width:2,outputs:3,device:'mps',metric:'end',reuse:4,round:1,question:1,notes:{}}
    for(const [k,valid] of Object.entries({change:Object.keys(changes),metric:Object.keys(metrics),
      keep:range(3,0),width:range(4),outputs:range(4),device:['cpu','mps'],reuse:[2,4],round:range(24),question:range(32)}))
      if(valid.includes(raw?.[k]))s[k]=raw[k]
    for(const k of Object.keys(tabs)){
      const n=raw?.notes?.[k]
      if(typeof n==='string'&&n.trim())s.notes[k]=n.slice(0,3000)
    }
    return s
  }
  function report(s){
    const out=[]
    for(const [k,t] of Object.entries(tabs))if(s.notes[k])out.push('','### '+t,'',s.notes[k])
    return out.length?['','## 留下两页，能少算多少',...out,'']:[]
  }

  function count({old,new:seq},width,keep,outputs){
    const saved=Math.min(keep,Math.floor(old.length/width))*width
    let common=0
    while(common<old.length&&common<seq.length&&old[common]===seq[common])common++
    let reused=0
    while(reused+width<=Math.min(common,saved)&&reused+width<seq.length)reused+=width
    const prefill=seq.length-reused,rows=prefill+outputs-1
    const pairs=rows*(2*reused+rows+1)/2
    const dense=pairs+prefill*(prefill-1)/2
    return {saved,reused,common,prefill,rows,pairs,dense}
  }
  function plot(root,{groups},{state:s,save,table}){
    const q=k=>root.querySelector('#pf-'+k)
    root.innerHTML=`<p class="j-intro">旧题的前四个词元已经算过。工具返回后，哪些键和值仍能沿用？在纸上圈出连续相同的部分，再按物理页划分。</p>
      <div class="pf-fields">
      ${choices('change','返回后的变化',Object.entries(changes))}
      ${choices('width','每页可放的词元',range(4))}
      ${choices('keep','最多保留的页数',range(3,0))}
      ${choices('outputs','输出词元数',range(4))}</div>
      <div id="pf-cards"></div><div id="pf-counts"></div>
      <div id="pf-matrix"></div>
      <p class="pf-key">每行对应一个新计算的位置。蓝色格可以看见，斜线格先算出分数，随后被遮住。空白处尚无相应的键。行、列都从 0 起编号。</p>
      <div id="pf-explain" aria-live="polite"></div>
      <h2>多留一页，少算多少</h2><div id="pf-extra"></div>
      <div class="pf-controls"><button id="pf-default">恢复例题</button><a href="#prefix-time">核对设备上的用时 →</a></div>
      <p class="j-muted">方格按一层的一个查询头计数。题面中的“页长”是算术题的除数，物理页容量决定旧缓存如何划分。两者分别设置。</p>`
    function draw(){
      for(const k of ['change','width','keep','outputs'])q(k).value=s[k]
      const group=groups[s.change],d=count(group,s.width,s.keep,s.outputs)
      Object.assign(q('counts').dataset,d)
      const line=(ids,label,old)=>`<div><b>${label}</b>${ids.map((v,i)=>{
        const kind=i<d.reused?'use':old&&i<d.saved?'saved':!old&&i===d.common&&i<group.old.length?'edit':'plain'
        return `<span class="pf-${kind}" data-cut="${(i+1)%s.width===0}">${token(v)}</span>`
      }).join('')}</div>`
      q('cards').innerHTML=line(group.old,'原',true)+line(group.new,'新',false)+
        `<p class="pf-key">蓝底为复用。旧行中有斜线的格虽已保存，本次不能复用。竖线表示页界。</p>`
      q('counts').innerHTML=`<p class="pf-result">开头连续相同 <b>${d.common}</b> 个，留存 <b>${d.saved}</b> 个，按整页沿用 <b>${d.reused}</b> 个。首步还要算 <b>${d.prefill}</b> 行。</p>`
      const n=d.reused+d.rows
      const lines=range(d.rows,d.reused).map(i=>{
        const width=Math.max(group.new.length,i+1)
        return `<div class="pf-line ${i===5?'pf-divider':''}"><b>${i}</b>${range(width,0).map(j=>
          `<i class="pf-${j<=i?'visible':'hidden'}"></i>`).join('')}</div>`
      })
      q('matrix').style.setProperty('--pf-n',n)
      q('matrix').innerHTML=`<div class="pf-line"><b>键</b>${range(n,0).map(i=>`<b>${i}</b>`).join('')}</div>`+lines.join('')
      const terms=range(d.rows,d.reused+1).join(' + ')
      q('explain').innerHTML=`<p>首步最后一行给出第一个输出，此后还要处理 ${s.outputs-1} 行。共算 ${d.prefill} + ${s.outputs-1} = <strong>${d.rows} 行</strong>。</p>
        <div class="pf-result">可见格　${terms} = <b>${d.pairs}</b><br>构造格　${d.pairs} + ${d.dense-d.pairs} = <b>${d.dense}</b></div>`
      const rows=range(3,0).map(k=>{
        const row=count(group,s.width,k,s.outputs)
        return [k,row.reused,row.rows,row.pairs,row.dense]
      })
      q('extra').innerHTML=table(['留页上限','复用','行数','可见','构造'],rows)
      q('extra').querySelectorAll('tbody tr')[s.keep].classList.add('pf-focus')
    }
    for(const k of ['change','width','keep','outputs'])q(k).onchange=e=>{
      s[k]=k==='change'?e.target.value:Number(e.target.value)
      draw();save()
    }
    q('default').onclick=()=>{Object.assign(s,{change:'stable',width:2,keep:2,outputs:3});draw();save()}
    draw()
  }

  // Each base64 trace stores B blocks of [7-R,64] new scores followed by [7,64] full K,V.
  function readTrace(blob,r){
    return LabRecords.fp32(blob,32*(14-r)*64)
  }
  function imported(text,{ref,records}){
    const d=JSON.parse(text),sample=records[0].info
    const test=v=>{if(!v)throw Error()}
    test(!/[.eE]/.test(text.replace(/"(?:[^"\\]|\\.)*"|true|false|null/g,'')))
    test(['cpu','mps','cuda'].includes(d.device))
    test(Number.isInteger(d.threads)&&d.threads>0&&d.threads<=65536)
    const env={device:d.device,threads:d.threads}
    for(const k of ['torch','hardware','python','cuda']){
      if(k==='cuda'&&d.device!=='cuda')test(d[k]===null)
      else test(LabRecords.text(d[k])&&Array.from(d[k]).length<=200)
      env[k]=d[k]
    }
    const blocks=sample.blocks.map(({mode,runs},i)=>({mode,runs:runs.map(({reuse},j)=>{
      const {end_ns,first_ns}=d.blocks[i].runs[j]
      test(Number.isInteger(end_ns)&&end_ns>0&&end_ns<=1e14)
      test(mode==='split'?Number.isInteger(first_ns)&&first_ns>0&&first_ns<=end_ns:first_ns===null)
      return {reuse,first_ns,end_ns}
    })}))
    test(Array.isArray(d.traces)&&d.traces.length===3&&d.traces.every(t=>typeof t==='string'))
    LabRecords.checkObject(text,d,{...sample,...env,blocks,traces:d.traces})
    const truth=readTrace(ref.data,0)
    const errors=[]
    for(const r of [0,2,4]){
      const read=readTrace(d.traces[r/2],r)
      const max=[0,0,0]
      for(let b=0;b<32;b++)for(let j=r;j<14;j++){
        let largest=-Infinity,id=-1
        for(let k=0;k<64;k++){
          const x=read((b*(14-r)+j-r)*64+k),y=truth((b*14+j)*64+k)
          const e=Math.abs(x-y),type=j<7?0:k<32?1:2
          test(e<=.00003*(1+Math.abs(y)))
          max[type]=Math.max(e,max[type])
          if(x>largest){id=k;largest=x}
        }
        if(j>=4&&j<7)test(id===records[0].proof.choices[b][j-4])
      }
      errors.push(max)
    }
    return {info:d,proof:{...records[0].proof,errors}}
  }

  function measure(root,data,{state:s,table,save}){
    const q=k=>root.querySelector('#pf-'+k)
    const {records,ref}=data
    let local=null,ticket=0
    root.innerHTML=`<p class="j-intro">将 32 道留出题组成一批，题目都只追加“求”。比较同一批从头算与沿用前缀的时间。试把停表时刻从第三步改到首步。</p>
      <div class="pf-fields">
        ${choices('device','实验记录',[['mps','MPS'],['cpu','CPU']])}
        ${choices('reuse','复用长度',[[2,'2 个位置'],[4,'4 个位置']])}
        <div class="pf-wide">${choices('metric','测量方法',Object.entries(metrics))}</div>
      </div>
      <p id="pf-env" class="pf-key"></p><div id="pf-compare"></div>
      <div class="pf-fields"><div class="pf-wide">${choices('round','查看同一轮中的两个数',range(24))}</div></div>
      <div id="pf-pair" aria-live="polite"></div>
      <h2>续算一致，答题就正确吗</h2>
      <div id="pf-correct"></div>
      <div class="pf-fields"><div class="pf-wide">${choices('question','选择一道留出题',ref.questions.map(([p,x],i)=>[i+1,`第 ${i+1} 题　页长 ${p}　位置 ${x}`]))}</div></div>
      <div id="pf-answer"></div>
      <details id="pf-fault"><summary>题目改了，沿用旧页会怎样？</summary><div id="pf-mistake"></div></details>
      <details class="pf-import"><summary>复核本机记录</summary>
        <label class="st-pad">选择 prefix_bench 输出的 JSON 文件<input id="pf-file" type="file" accept=".json,application/json"></label>
        <p role="status" id="pf-status"></p><button id="pf-clear" hidden>移除记录</button>
        <p class="j-muted">本页在本机核对题序、张量、选择与计时字段。记录本身不能证明计时来源。离开本页即清除选入的文件，请另存原件。</p>
      </details><a class="j-next" href="#prefix-read">阅读实验方法和例题 →</a>`
    function draw(){
      for(const k of ['reuse','metric','round','question'])q(k).value=s[k]
      const {info:d,proof,edits}=q('device').value==='local'?local:records.find(rec=>rec.info.device===s.device)
      q('env').textContent=[d.device.toUpperCase(),d.hardware,'PyTorch '+d.torch,d.cuda&&'CUDA '+d.cuda,'CPU 算子线程 '+d.threads].filter(Boolean).join(' · ')
      const mode=s.metric==='end'?'end':'split'
      const field=s.metric==='first'?'first_ns':'end_ns'
      const groups=d.blocks.filter(b=>b.mode===mode)
      const samples=r=>groups.map(b=>b.runs.find(row=>row.reuse===r)[field])
      const base=samples(0),other=samples(s.reuse),diff=base.map((v,i)=>v-other[i])
      const paired=median(diff),wins=diff.filter(x=>x>0).length,loss=diff.filter(x=>x<0).length
      const max=Math.max(...diff.map(Math.abs),1),i=s.round-1
      q('compare').innerHTML=`<div class="pf-result">配对差的中位数　<b id="pf-paired" data-ns="${paired}">${signed(paired)} ms</b><br>
        复用较早 <strong id="pf-wins">${wins}</strong> 轮，较迟 ${loss} 轮，相同 ${24-wins-loss} 轮。</div>
        <p class="pf-key">每轮用从头算的时间减去续算的时间。正值在上，负值在下。点按一列可查原数。</p>
        <svg id="pf-plot" viewBox="0 0 288 114" role="img" aria-label="24 个配对差，纵轴范围正负 ${ms(max)} 毫秒">
          <rect x="${i*12+.5}" y="2" width="11" height="90" fill="none" stroke="currentColor"/>
          <path d="M0 47H288" stroke="currentColor" stroke-opacity=".65"/>
          ${diff.map((v,j)=>{
            const h=Math.abs(v)*43/max
            return `<rect x="${12*j+2}" y="${v>0?47-h:47}" width="8" height="${h}" fill="var(--${v<0?'st-warn':'j-accent'})"><title>第 ${j+1} 轮　${v} ns</title></rect>`
          }).join('')}
          ${[1,6,12,18,24].map(n=>`<text x="${12*n-6}" y="109" text-anchor="middle" font-size="12" fill="currentColor">${n}</text>`).join('')}
        </svg><div class="pf-key">横轴为轮次。纵轴随这组数调整，范围 ±${ms(max)} ms。</div>`
      q('plot').onclick=e=>{
        const rect=e.currentTarget.getBoundingClientRect()
        s.round=Math.max(1,Math.min(24,1+Math.floor(24*(e.clientX-rect.left)/rect.width)))
        draw();save()
      }
      const cell=(k,v)=>`<span id="pf-${k}" data-ns="${v}">${v}</span>`
      q('pair').innerHTML=table(['复用位置数','本轮用时 / ns','24 轮中位数 / ms'],
        [[0,cell('base',base[i]),ms(median(base))],[s.reuse,cell('other',other[i]),ms(median(other))]])+
        `<div class="pf-result">第 ${s.round} 轮的差为 <b>${cell('diff',diff[i])} ns</b>。<br>本组复用顺序　${groups[i].runs.map(row=>row.reuse).join(' → ')}</div>
        <p class="pf-key">${mode==='split'?'第一步和第三步均同步。两次读数都从恢复前算起。':'仅在第三步同步。此组没有单独的首步读数。'}计时包含张量拼接与输出选择，缓存截取在计时前完成。</p>`
      q('correct').innerHTML=`<p>复用 0、2、4 个位置时，每次的 96 个选择都与全量参照相同。再用整数除法验算，三项都正确的有 <b>${proof.exact} / 32</b> 题。</p>`
      const n=s.question-1,[p,x]=ref.questions[n],got=proof.choices[n],target=[Math.floor(x/p),x%p,35]
      const tokens=(k,v)=>`<span id="pf-${k}" data-tokens="${v.join(',')}">${v.map(token).join('　')}</span>`
      const wrong=got.findIndex((v,j)=>v!==target[j])
      // The negative control is a separate run with a different prior history.
      const fault=q('fault')
      fault.hidden=!edits
      if(edits){
        const r=edits[n]
        Object.assign(fault.dataset,{correct:r.correct_path,stale:r.stale_path,target:r.target,
          outside:r.outside,index:r.index,old:r.old,new:r.new,max:r.max_error})
        const same=edits.filter(v=>v.correct_path===v.stale_path).length
        const hits=k=>edits.filter(v=>v[k]===v.target).length
        q('mistake').innerHTML=`<p>另做一次试验。旧题的位置是 ${r.old}，新题是 ${r.new}，页长都是 ${r.page}。旧页中记下的最后一个数已经改变，只能沿用第一页。</p>`+
          table(['按新题计算','误用两页','算术页号'],[[r.correct_path,r.stale_path,r.target]])+
          `<p class="pf-result">${r.correct_path===r.stale_path?'首个选择相同，单看输出会漏掉错误。':'首个选择已经不同。'}对照新题的全量计算，误用旧页使 ${r.outside} 个分数超出容差。</p>
          <p>差得最多的是编号 ${r.index} 的分数。新题全量计算得 ${r.reference.toFixed(5)}，套用旧页得 ${r.observed.toFixed(5)}，相差约 ${r.max_error.toFixed(5)}。</p>
          <p>32 题中首个选择相同的占 ${same} / 32。只批改页号，按新题计算答对 ${hits('correct_path')} / 32，误用两页却答对 ${hits('stale_path')} / 32。选第 8 题，比较 18 ÷ 3 与 19 ÷ 3 的商和余数。</p>
          <a href="#prefix-read">读例 5，解释这个结果 →</a>`
      }else{
        for(const k of Object.keys(fault.dataset))delete fault.dataset[k]
        q('mistake').replaceChildren()
        fault.open=false
      }
      q('answer').innerHTML=table(['来源','页号　偏移　结束'],[['设备选择',tokens('got',got)],['算术答案',tokens('target',target)]])+
        `<p>验算　${x} = ${p} × ${target[0]} + ${target[1]}。${wrong<0?'三项都正确。':'第 '+(wrong+1)+' 个选择首先出错。'}试比较第 1 题和第 8 题。</p>
        <details><summary>怎样核对两层模型的中间结果？</summary>
        <p>保存每条路径第一份正式记录中的新增词表分数，以及所有位置的键和值。三条路径共 ${proof.components.toLocaleString('en-US')} 个分量。与独立的逐行参照逐项比较，允许误差为 0.00003 × (1 + 参照值的绝对值)。</p>
        <p>复用 ${s.reuse} 个位置时，词表分数、键、值的最大绝对差依次为 ${proof.errors[s.reuse/2].map(e=>e.toExponential(4)).join('、')}。</p></details>`
    }
    q('device').value=s.device
    for(const k of ['device','metric','reuse','round','question'])q(k).onchange=e=>{
      const v=e.target.value
      if(v!=='local')s[k]=k==='device'||k==='metric'?v:Number(v)
      draw();save()
    }
    function reset(){
      ticket++
      local=null
      q('device').querySelector('[value="local"]')?.remove()
      q('device').value=s.device
      q('status').textContent=''
      q('clear').hidden=true
      draw()
    }
    q('clear').onclick=()=>{q('file').value='';reset()}
    q('file').onchange=async()=>{
      reset()
      const file=q('file').files[0],id=ticket
      if(!file)return
      try{
        if(file.size>1024*1024)throw Error()
        const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
        if(id!==ticket||!root.isConnected)return
        local=imported(text,data)
        q('device').add(new Option('本机 '+local.info.device.toUpperCase(),'local'))
        q('device').value='local'
        q('clear').hidden=false
        q('status').textContent='核对通过。上方已切换为所选记录。'
        draw()
      }catch{
        if(id===ticket&&root.isConnected)q('status').textContent='核对未通过。请检查文件（至多 1 MiB）、模型、题目、计时和数值。上方仍为书中记录。'
      }
    }
    draw()
  }
  function mount(root,data,route,ctx){
    const {link,source,state:s,save}=ctx
    root.innerHTML=`<article class="j-book st-book pf-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 7、9、27 章　·　前缀续算</span></div>
      <h1>留下两页，<span class="st-title-tail">能少算多少</span></h1>
      <nav class="j-nav" aria-label="前缀续算">${Object.entries(tabs).map(([k,t])=>`<a href="#${k}" ${k===route?'aria-current="page"':''}>${t}</a>`).join('')}</nav>
      <div class="pf-body"></div>
      <label class="st-pad">学习记录　<span>${tabs[route]}</span><textarea id="pf-note" maxlength="3000" rows="3"></textarea></label>
      <div class="j-refs">${['ch7-1','ch9-3','ch27-7','c05s3','c09s4','c18s5'].map(link).join('')}</div></article>`
    const body=root.querySelector('.pf-body'),note=root.querySelector('#pf-note')
    note.value=s.notes[route]||''
    note.oninput=()=>{s.notes[route]=note.value;save()}
    if(route==='prefix')plot(body,data,ctx)
    else if(route==='prefix-time')measure(body,data,ctx)
    else{
      const files={prefix_plan:'留页计划',page_train:'增量前向',prefix_device:'设备续算',prefix_bench:'配对核对',prefix_edit:'旧页错例'}
      body.innerHTML=`<div class="a-text j-text p-handout">${data.text}</div>
        <div class="j-actions">${Object.entries(files).map(([k,t])=>`<button data-pf-src="turnlab/${k}.py">${t}</button>`).join('')}</div>
        <a class="j-next" href="#prefix">重画例 1 的方格 →</a>`
      for(const button of body.querySelectorAll('[data-pf-src]'))button.onclick=()=>source(button.dataset.pfSrc)
    }
    return ()=>{}
  }
  return {clean,report,mount,matches:k=>Object.hasOwn(tabs,k)}
})()

