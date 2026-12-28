// Both editions use the integer examples produced by tp.py and the same archived run.
const TensorParallel=(()=>{
  'use strict'
  const tabs={tp:'分列演算','tp-run':'两进程实验','tp-read':'课文与习题'}
  const faults={flat:'把两列抄成两行',double_bias:'两边都加偏置',late_relu:'先乘，再把负数换成零'}
  const methods=['全收集','求和全规约']
  const range=n=>Array.from({length:n},(_,i)=>i)
  const fmt=x=>x.toLocaleString('en-US')
  const num=x=>String(x).replace('-','−')
  const term=x=>x<0?'('+num(x)+')':String(x)
  const plus=x=>x<0?' − '+(-x):' + '+x
  const ms=x=>num((x/1e6).toFixed(6))
  const delta=x=>(x>0?'+':'')+ms(x)
  const {median}=LabRecords
  const select=(k,title,rows)=>`<label>${title}<select id="tp-${k}">${rows.map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label>`
  function clean(raw){
    const s={bias:-21,cell:3,fault:'flat',event:0,round:1,notes:{}}
    for(const [k,values] of Object.entries({bias:range(31).map(i=>i-30),cell:range(4),
      fault:Object.keys(faults),event:range(12),round:range(20).map(i=>i+1)})){
      if(values.includes(raw?.[k]))s[k]=raw[k]
    }
    for(const k of Object.keys(tabs)){
      const t=raw?.notes?.[k]
      if(typeof t==='string'&&t.trim())s.notes[k]=t.slice(0,3000)
    }
    return s
  }
  function report(s){
    const rows=[]
    for(const [k,title] of Object.entries(tabs))if(s.notes[k])rows.push('','### '+title,'',s.notes[k])
    return rows.length?['','## 两台设备怎样合算一层',...rows,'']:[]
  }
  function grid(label,rows,focus=[],bad=false){
    return `<div class="tp-grid"><span>${label}</span><div style="--cols:${rows[0].length}">${rows.flat().map((v,i)=>
      `<b class="${focus.includes(i)?bad?'tp-error':'tp-hit':''}">${num(v)}</b>`).join('')}</div></div>`
  }
  function arithmetic(root,{examples},{state:s,save}){
    root.innerHTML=`<p class="j-intro">甲、乙各有一列数。要使两人都得到完整的结果，应当交换手中的数，还是先各算一部分？</p>
      <section class="j-panel"><h2>一　各算一列</h2>
      <div class="pf-fields">${select('bias','b₁ 的第一个数',range(31).map(i=>[i-30,num(i-30)]))}
      ${select('cell','追踪一个数',range(4).map(i=>[i,`Y[${i>>1}, ${i%2}]`]))}</div>
      <div id="tp-start"></div><div class="j-actions"><button id="tp-reset">恢复例题</button><button id="tp-try">改为 −27</button></div></section>
      <section class="j-panel"><h2>二　两种方法求同一个数</h2><div id="tp-ways" aria-live="polite"></div></section>
      <section class="j-panel"><h2>三　辨认错误</h2>
      <div class="pf-fields"><div class="pf-wide">${select('fault','假如这样计算',Object.entries(faults))}</div></div>
      <div id="tp-wrong" aria-live="polite"></div>
      <details><summary>怎样找出能检验程序的数？</summary><p>先把第一个偏置改为 −27，再改为 −21。把两列抄成两行时，恰有两个数交换了位置。如果这两个数相等，即使程序有错，也会得到原来的积。</p></details></section>
      <a class="j-next" href="#tp-run">把两种方法用于两层模型 →</a>`
    const q=k=>root.querySelector('#tp-'+k)
    function draw(){
      const {cell,bias,fault}=s,i=cell>>1,j=cell%2
      const e=examples[bias+30],{x,w,z,h,u,b1,b2,parts,y}=e
      const a=parts[0][i][j],b=parts[1][i][j],target=`Y[${i}, ${j}]`
      for(const k of ['bias','cell','fault'])q(k).value=s[k]
      q('start').innerHTML=`<div class="tp-mats">${grid('X',x,[3*i,3*i+1,3*i+2])}${grid('W',w)}${grid('b₁',[b1])}</div>
        <p class="j-muted">行和列都从 0 编号。将 X 的第 ${i} 行分别与 W 的两列作内积，加上相应的偏置，再将负数换成零。</p>
        <div class="tp-paths">${[0,1].map(r=>`<div><strong>${r?'乙':'甲'}　·　第 ${r} 列</strong>
          <div>${x[i].map((n,k)=>n+' × '+term(w[k][r])).join(' + ')}${plus(b1[r])}</div>
          <div>= ${num(z[i][r])}</div><b>H[${i}, ${r}] = ${h[i][r]}</b></div>`).join('')}</div>`
      q('ways').innerHTML=`<div class="tp-mats">${grid('H',h,[2*i,2*i+1])}${grid('U',u,[j,j+2])}${grid('b₂',[b2],[j])}</div>
        <h3>方法一　先合并，再乘</h3><p>甲、乙交换两列，按原列号排成 H。用标出的行、列计算。</p>
        <div class="j-eq">${target} = ${h[i][0]} × ${term(u[0][j])} + ${h[i][1]} × ${term(u[1][j])}${plus(b2[j])} = <b>${num(y[i][j])}</b></div>
        <h3>方法二　先乘，再合并</h3><p>甲、乙各用一列乘 U 中相应的一行。标出的两个部分积，应填入结果中的同一格。</p>
        <div class="tp-mats">${grid('甲',parts[0],[cell])}${grid('乙',parts[1],[cell])}${grid('Y',y,[cell])}</div>
        <div class="j-eq">${target} = ${num(a)}${plus(b)}${plus(b2[j])} = <b>${num(y[i][j])}</b></div>
        <p class="j-muted">若每个数用 4 B，传一列需 2 × 4 = 8 B，传一张部分积表需 4 × 4 = 16 B。这里只估算一个进程发给另一方的数据量。</p>`
      const wrong=e[fault],diff=range(4).filter(n=>wrong[n>>1][n%2]!==y[n>>1][n%2])
      const reason={flat:`重排后首行为 (${h[0][0]}, ${h[1][0]})，原来是 (${h[0][0]}, ${h[0][1]})。`,
        double_bias:'同一位置的两项相加以后，每行就多加了一个 (2, −1)。',
        late_relu:'正确做法在 Z 上把负数换成零。若在各部分积上才做这一步，原应参加求和的负数也可能被抹去。'}
      const n=diff[0]
      q('wrong').innerHTML=`<div class="tp-mats">${grid('原式',y,diff)}${grid('改写后',wrong,diff,true)}</div>
        <p class="j-box" data-count="${diff.length}">${diff.length?`有 ${diff.length} 格不同。按行查找，最先不同的是 Y[${n>>1}, ${n%2}]。`:'四格恰好相同。能由此断定两种算法等价吗？'}${reason[fault]}</p>`
    }
    for(const k of ['bias','cell','fault'])q(k).onchange=()=>{s[k]=k==='fault'?q(k).value:+q(k).value;draw();save()}
    q('reset').onclick=()=>{Object.assign(s,{bias:-21,cell:3,fault:'flat'});draw();save()}
    q('try').onclick=()=>{Object.assign(s,{bias:-27,fault:'flat'});draw();save()}
    draw()
  }
  // Rebuild the expected schema from the audited sample. Never trust a file's summary.
  function imported(text,{tp,prefix}){
    const d=JSON.parse(text), test=v=>{if(!v)throw Error()}
    test(!/[.eE]/.test(text.replace(/"(?:[^"\\]|\\.)*"|true|false|null/g,'')))
    const label=x=>{test(LabRecords.text(x)&&Array.from(x).length<=200);return x}
    test(['gloo','nccl'].includes(d.backend))
    test(d.backend==='nccl'?label(d.cuda):d.cuda===null)
    const ranks=tp.info.ranks.map((item,r)=>{
      const rank=d.ranks[r]
      const runs=item.runs.map((run,m)=>{
        const {data,ns}=rank.runs[m]
        test(typeof data==='string'&&Array.isArray(ns)&&ns.length===20)
        test(ns.every(n=>Number.isInteger(n)&&n>0&&n<=1e14))
        return {...run,data,ns}
      })
      return {...item,hardware:label(rank.hardware),runs}
    })
    const info={...tp.info,backend:d.backend,cuda:d.cuda,python:label(d.python),torch:label(d.torch),ranks}
    LabRecords.checkObject(text,d,info)
    const errors=[0,0,0],truth=LabRecords.fp32(prefix.ref.data,32*14*64)
    for(const {rank,runs} of ranks)for(const run of runs){
      const val=LabRecords.fp32(run.data,32*7*96)
      for(let q=0;q<32;q++)for(let p=0;p<7;p++){
        let best=-Infinity,choice=-1
        for(let j=0;j<96;j++){
          const t=j<64?j:7*64+Math.floor((j-64)/8)*16+rank*8+j%8
          const x=val((q*7+p)*96+j),y=truth((q*14+p)*64+t),delta=Math.abs(x-y)
          test(delta<=3e-5+3e-5*Math.abs(y))
          const a=j<64?0:j<80?1:2
          errors[a]=Math.max(errors[a],delta)
          if(j<64&&x>best){best=x;choice=j}
        }
        if(p>=4)test(choice===prefix.records[0].proof.choices[q][p-4])
      }
      delete run.data
    }
    return {info,proof:{...tp.proof,errors}}
  }
  function measure(root,data,{state:s,save,table}){
    const eventLabel=i=>`第 ${1+Math.floor(i/4)} 步 · 第 ${(i>>1)%2} 层 · ${i%2?'前馈':'注意力'}`
    root.innerHTML=`<p class="j-intro">让两个进程合算同一批 32 道题。每题读入 5 个词元，选出第一个词元，再接着算两步。两个进程是否要交换过去所有位置的键和值？</p>
      <section class="j-panel"><h2>一　查一笔通信</h2>
      <div class="pf-fields"><div class="pf-wide">${select('event','每种方法参加 12 次集合通信',range(12).map(i=>[i+1,eventLabel(i)]))}</div></div>
      <div id="tp-traffic"></div></section>
      <section class="j-panel"><h2>二　核对分数、键和值</h2><div id="tp-proof"></div>
      <details><summary>两种方法都算对了吗？</summary><p>第 1 题求页长为 2 时位置 1 对应的页号和页内位置。完整模型和两个进程都选出“1　0　止”。然而 1 = 2 × 0 + 1，应答“0　1　止”。程序可以准确地复现一个错答。</p></details></section>
      <section class="j-panel"><h2>三　从两只钟读出一个差</h2>
      <p id="tp-machine" class="j-muted"></p>
      <div class="pf-fields"><div class="pf-wide">${select('round','选择同一轮的两次测量',range(20).map(i=>[i+1,`第 ${i+1} 轮 · 先${methods[i%2]}`]))}</div></div>
      <div id="tp-time"></div><p class="j-muted">每种方法各预热 2 次。每次在屏障后开始，计入三步前向和选择。CUDA 在读钟前同步。取两个读数中的较大值只是比较本轮用时的约定，不能据此分离出网络延迟。随书 Gloo 结果只反映本机这次运行。</p></section>
      <section class="j-panel"><h2>复核自己的记录</h2>
      <p>可载入 <code>turnlab.tp_run</code> 生成的单机 Gloo 或 NCCL 记录。网页核对题目、权重标识、通信形状、分数和键值，无法鉴定硬件来源或计时真伪。离开本页后恢复随书数据。</p>
      <label class="st-pad">选择 JSON 文件<input type="file" id="tp-file" accept=".json,application/json"></label>
      <p role="status" id="tp-status"></p><button id="tp-clear" hidden>恢复随书记录</button></section>
      <a class="j-next" href="#tp-read">读例题，做实验 →</a>`
    const q=k=>root.querySelector('#tp-'+k)
    let current=data.tp,ticket=0
    function draw(){
      q('event').value=s.event+1
      q('round').value=s.round
      const {info:d,proof}=current,runs=d.ranks[0].runs
      const bytes=shape=>shape.reduce((prod,x)=>prod*x,4)
      const shape=r=>r.events[s.event][2]
      q('traffic').innerHTML=`${table(['一个进程',...methods],[
        ['通信输入',...runs.map(r=>shape(r).join(' × '))],
        ['本次估算',...runs.map(r=>fmt(bytes(shape(r)))+' B')],
        ['三步合计',...runs.map(r=>fmt(r.events.reduce((n,e)=>n+bytes(e[2]),0))+' B')],
        ['权重元素',...runs.map(r=>fmt(r.parameters))]])}
        <p class="j-box">以全收集为例，本次每进程传送的有效数据估计为 ${shape(runs[0]).join(' × ')} × 4 = ${fmt(bytes(shape(runs[0])))} B。${s.event%2?'前馈层的中间宽度为 64，分一半恰与输出宽度相同。':'注意力输出的 32 个分量分成两份，每份 16 个。'}</p>
        <p>两个进程各保留一个键值头，按层保存到当前位置。通信输入只含本步新增的 ${shape(runs[0])[1]} 个位置。</p>
        <p class="j-muted">表内按一种方法单独计算权重，实验为交替测量同时装入了两套权重。发送量不计接收、屏障或协议开销，实际链路流量未测。</p>`
      q('proof').innerHTML=`<p>按进程和方法分别核对，共检查 ${fmt(proof.components)} 个 FP32 分量，含重复的词表分数。每种方法、每个进程的 96 次选择都与完整模型相同。三项全对的题有 <b>${proof.exact}/32</b>。</p>
        ${table(['最大绝对误差','分数','键','值'],[['对照完整模型',...proof.errors.map(x=>x.toExponential(2))]])}`
      q('machine').textContent=(current===data.tp?'随书记录':'所选文件')+' · '+d.backend.toUpperCase()+' · '+d.ranks.map(r=>r.hardware).join(' / ')+' · PyTorch '+d.torch+(d.cuda?' · CUDA '+d.cuda:'')
      const times=d.orders.map((_,i)=>methods.map((m,k)=>d.ranks.map(r=>r.runs[k].ns[i])))
      const pairs=times.map(row=>row.map(xs=>Math.max(...xs))),diff=pairs.map(([a,b])=>a-b)
      const n=s.round-1
      q('time').innerHTML=`${table(['毫秒',...methods],[
        ...[0,1].map(i=>['进程 '+i,...times[n].map(ns=>ms(ns[i]))]),
        ['两者取大',...pairs[n].map(ms)],
        ['20 轮中位数',...methods.map((_,i)=>ms(median(pairs.map(xs=>xs[i]))))]])}
        <div class="j-box" aria-live="polite">第 ${s.round} 轮　全收集减去求和全规约<br>${pairs[n].map(ms).join(' − ')} = <b>${delta(diff[n])} ms</b></div>
        <p>先将每一轮的两个数相减。20 个差的中位数为 <b>${delta(median(diff))} ms</b>。全收集较短 ${diff.filter(x=>x<0).length} 轮，求和全规约较短 ${diff.filter(x=>x>0).length} 轮，另有 ${diff.filter(x=>x===0).length} 轮相等。</p>
        <details><summary>查阅全部 20 对读数</summary>${table(['轮次',...methods,'差值 / ms'],pairs.map(([a,b],i)=>[i+1,ms(a),ms(b),delta(a-b)]))}</details>`
    }
    for(const k of ['event','round'])q(k).onchange=()=>{s[k]=+q(k).value-(k==='event'?1:0);draw();save()}
    const reset=()=>{ticket++;current=data.tp;q('clear').hidden=true;q('status').textContent='';draw()}
    q('clear').onclick=()=>{q('file').value='';reset()}
    q('file').onchange=async()=>{
      reset()
      const file=q('file').files[0],id=ticket
      if(!file)return
      try{
        if(file.size>1024*1024)throw Error()
        const text=await file.text()
        if(id!==ticket||!root.isConnected)return
        current=imported(text,data)
        draw()
        q('clear').hidden=false
        q('status').textContent='核对通过。上方已切换到所选记录。'
      }catch{
        if(id!==ticket||!root.isConnected)return
        reset()
        q('status').textContent='核对未通过。请检查文件大小（至多 1 MiB）、格式、题目和数值。上方为随书记录。'
      }
    }
    draw()
  }
  function mount(root,data,route,ctx){
    const {source,link,state:s,save}=ctx
    root.innerHTML=`<article class="j-book st-book pf-book tp-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 3、5、8 章　·　张量并行</span></div>
      <h1>两台设备怎样合算一层</h1>
      <nav class="j-nav" aria-label="张量并行">${Object.entries(tabs).map(([k,t])=>`<a href="#${k}" ${k===route?'aria-current="page"':''}>${t}</a>`).join('')}</nav>
      <div class="tp-body"></div>
      <label class="st-pad">学习记录　<span>${tabs[route]}</span><textarea id="tp-note" maxlength="3000" rows="3"></textarea></label>
      <div class="j-refs">${['ch3-1','ch5-2','ch5-4','ch8-4','c05s2','c10s3'].map(link).join('')}</div>
      </article>`
    const body=root.querySelector('.tp-body'),note=root.querySelector('#tp-note')
    note.value=s.notes[route]||''
    note.oninput=()=>{s.notes[route]=note.value;save()}
    if(route==='tp')arithmetic(body,data.tp,ctx)
    else if(route==='tp-run')measure(body,data,ctx)
    else{
      const files={'turnlab/tp':'整数演算','turnlab/tp_model':'分片与合并','turnlab/page_train':'增量前向',
        'turnlab/tp_run':'启动与计时','practice/tp_starter':'编程练习','practice/tp_solution':'参考程序'}
      body.innerHTML=`<div class="a-text j-text p-handout">${data.tp.text}</div>
        <div class="j-actions">${Object.entries(files).map(([file,t])=>`<button data-tp-src="${file}.py">${t}</button>`).join('')}</div>
        <a class="j-next" href="#tp">回到例 1，改变一个偏置 →</a>`
      for(const b of body.querySelectorAll('[data-tp-src]'))b.onclick=()=>source(b.dataset.tpSrc)
    }
    return ()=>{}
  }
  return {clean,mount,report,matches:k=>Object.hasOwn(tabs,k)}
})()
