// C(i,j) is updated in increasing k order. A null in a panel means a
// zero inserted by the bounds check, whereas a numerical zero was loaded.
const Gemm=(()=>{
  'use strict'
  const pages={'gemm-read':'课文',gemm:'逐轮求和','gemm-scale':'改变列数','gemm-roof':'屋顶线','gemm-run':'实验'}
  const matches=key=>Object.hasOwn(pages,key)
  const range=n=>Array.from({length:n},(_,i)=>i)
  const limits=(x,a,b)=>Number.isInteger(x)&&x>=a&&x<=b
  const examples={basic:'两行两列的积',edge:'三行五列的积'}
  const labels={...examples,scale:'输入列数与投影',roof:'从读写量到计算时间',lab:'矩阵乘法实验'}
  const initial={id:'basic',row:1,col:0,b:2,d:2,step:0}
  function clean(cfg,raw){
    const s={...initial,roof:Roof.clean(cfg.roof,raw?.roof),n:17,side:128,block:16,tx:0,ty:0,notes:{}}
    if(!raw)return s
    if(typeof raw.id==='string'&&Object.hasOwn(examples,raw.id)){
      const [a,b]=cfg.examples[raw.id]
      if(limits(raw.row,0,a.length-1)&&limits(raw.col,0,b[0].length-1)&&limits(raw.b,1,3)&&
        limits(raw.d,1,3)&&limits(raw.step,0,Math.ceil(b.length/raw.d)-1)){
        for(const key of Object.keys(initial))s[key]=raw[key]
      }
    }
    for(const [key,set] of [['side',cfg.sides],['n',cfg.widths],['block',cfg.blocks],['tx',range(8)],['ty',range(8)]]){
      if(set.includes(raw[key]))s[key]=raw[key]
    }
    for(const k of Object.keys(labels)){
      const note=raw.notes?.[k]
      if(typeof note==='string'&&note.trim())s.notes[k]=note.slice(0,3000)
    }
    return s
  }
  function report(s){
    const entries=Object.entries(s.notes)
    return entries.length?['','## 从内积到分块矩阵乘法','',...entries.flatMap(([k,note])=>['### '+labels[k],'',note,''])]:[]
  }
  const select=(key,title,options)=>`<label>${title}<select data-g-select="${key}">${(Array.isArray(options)?
    options.map(v=>[v,v]):Object.entries(options)).map(([value,name])=>`<option value="${value}">${name}</option>`).join('')}</select></label>`
  const grouped=n=>n.toLocaleString('en-US')
  const note=hint=>`<div class="j-panel"><h2>学习记录</h2><label for="g-note" data-g-caption></label><p class="j-muted">${hint}</p>
    <textarea rows="4" maxlength="3000" id="g-note"></textarea></div>`
  const src=(path,title)=>`<button data-g-src="${path}">${title}</button>`
  function board(name,values,mark,cell=(x)=>x===null?'补0':x){
    const head=range(values[0].length)
    return `<table class="g-mat" aria-label="${name}"><thead><tr><th>${name}</th>${head.map(i=>`<th scope="col">${i}</th>`).join('')}</tr></thead>
      <tbody>${values.map((row,i)=>`<tr><th scope="row">${i}</th>${row.map((x,j)=>
      `<td class="${x===null?'g-pad':mark(i,j)}">${cell(x,i,j)}</td>`).join('')}</tr>`).join('')}</tbody></table>`
  }
  const term=x=>x===null?'0':x<0?'('+x+')':x
  function stepper(root,cfg,s,save,table,caption){
    const get=q=>root.querySelector(q)
    root.innerHTML=`<p class="j-intro">求一个内积时，若一次只取两对数，第一轮结束后应该留下什么？</p>
      <div class="j-panel"><h2>一　选定积中的一个位置</h2>
        <div class="g-controls">${select('id','输出矩阵',examples)}${select('b','块边长 b',[1,2,3])}${select('d','每轮项数 d',[1,2,3])}</div>
        <p class="j-muted">点击 C 的方格，选择要计算的数。浅色表示本次一起求出的输出块。行、列、轮次均从 0 起计。</p>
        <div data-g-target></div>
        <div class="j-run"><b data-g-where></b><button data-g-reset>恢复例题</button></div>
      </div>
      <div class="j-panel"><h2>二　取出本轮要用的数</h2>
        <div class="g-steps" role="group" aria-label="轮次"></div>
        <p data-g-round></p>
        <div data-g-panels></div>
        <p class="j-muted">深色为求当前内积用到的数，浅色为同块其他位置要用的数。斜线格来自边界补零，普通的 0 仍要从输入读取。</p>
        <div data-g-equation class="j-box"></div>
        <form class="g-guess"><label for="g-guess">本轮结束后的部分和</label>
          <div class="j-actions"><input type="text" id="g-guess" inputmode="text" autocomplete="off" maxlength="12" placeholder="填整数">
            <button class="j-primary" type="submit">核对</button><button type="button" data-g-reveal>看解答</button></div>
        </form>
        <div data-g-feedback aria-live="polite"></div>
        <div data-g-result hidden></div>
        <div class="j-actions"><button data-g-prev>← 上一轮</button><button data-g-next>下一轮 →</button></div>
      </div>
      <div class="j-panel"><h2>三　数一数全矩阵的读写次数</h2>
        <p>只数程序读入的有效元素，同一输入在不同输出块中使用时分别计数。写回时每个有效结果只写一次。输入为 FP16，输出为 FP32。</p>
        <div data-g-cost></div>
        <details><summary>用 Python 逐轮核对</summary><pre><code data-g-command></code></pre>${src('turnlab/gemm.py','阅读演算程序')}</details>
      </div>
      ${note('两种数表分别保存。写出所选坐标、各轮部分和，再改变 b 或 d，记录哪些量保持不变。')}
      <a class="j-next" href="#gemm-scale">从 16 列增加到 17 列 →</a>`
    const jump=changes=>{Object.assign(s,changes);draw();save()}
    const input=get('#g-guess'),feedback=get('[data-g-feedback]'),result=get('[data-g-result]')
    function draw(){
      const {id,b,d,row,col,step}=s
      const [a,right]=cfg.examples[id]
      const m=a.length,k=right.length,n=right[0].length
      const y0=row-row%b,x0=col-col%b,lo=d*step,hi=Math.min(k,lo+d)
      const y1=Math.min(m,y0+b),x1=Math.min(n,x0+b),dy=row-y0,dx=col-x0
      const rounds=Math.ceil(k/d),gx=Math.ceil(n/b),gy=Math.ceil(m/b)
      const partial=(i,j,end)=>range(end).reduce((v,t)=>v+a[i][t]*right[t][j],0)
      const left=range(b).map(i=>range(d).map(t=>a[y0+i]?.[lo+t]??null))
      const top=range(d).map(t=>range(b).map(j=>right[lo+t]?.[x0+j]??null))
      const terms=range(d).map(t=>term(left[dy][t])+' × '+term(top[t][dx]))
      const prev=partial(row,col,lo),sum=partial(row,col,hi),inc=sum-prev
      const which=(i,j)=>i===row&&j===col?'g-on':i>=y0&&i<y1&&j>=x0&&j<x1?'g-block':''
      const focus=(i,j)=>i===dy&&j===dx?'g-on':''
      const out=range(m).map(i=>range(n).map(j=>partial(i,j,k)))
      const c=(i,j)=>`C(${i}, ${j})`
      for(const el of root.querySelectorAll('[data-g-select]'))el.value=String(s[el.dataset.gSelect])
      const target=get('[data-g-target]')
      // Reuse the buttons across steps so keyboard focus and scroll are stable.
      if(target.dataset.example!==id){
        target.dataset.example=id
        target.innerHTML=board('C',out,which,(_,i,j)=>
          `<button type="button" data-row="${i}" data-col="${j}" aria-label="${c(i,j)}">${i},${j}</button>`)
        for(const el of target.querySelectorAll('button'))el.onclick=()=>jump({row:+el.dataset.row,col:+el.dataset.col,step:0})
      }
      for(const el of target.querySelectorAll('button')){
        const mark=which(+el.dataset.row,+el.dataset.col)
        el.parentElement.className=mark
        el.setAttribute('aria-pressed',String(mark==='g-on'))
      }
      get('[data-g-where]').textContent=c(row,col)+'　块的左上角 ('+y0+', '+x0+')'
      const tabs=get('.g-steps')
      if(tabs.childElementCount!==rounds){
        tabs.innerHTML=range(rounds).map(i=>`<button type="button" data-g-step="${i}">第 ${i} 轮</button>`).join('')
        for(const el of tabs.children)el.onclick=()=>jump({step:+el.dataset.gStep})
      }
      for(const el of tabs.children)el.setAttribute('aria-pressed',String(+el.dataset.gStep===step))
      get('[data-g-round]').textContent=`求 ${c(row,col)}。从 A 的第 ${row} 行与 B 的第 ${col} 列中，取出下标为 ${range(hi-lo).map(t=>lo+t).join('、')} 的对应项。`
      const markA=(i,t)=>t>=lo&&t<hi&&i>=y0&&i<y1?(i===row?'g-on':'g-block'):''
      const markB=(t,j)=>t>=lo&&t<hi&&j>=x0&&j<x1?(j===col?'g-on':'g-block'):''
      get('[data-g-panels]').innerHTML=`<div class="g-pair">${board('A',a,markA)}${board('B',right,markB)}</div>
        <p class="g-caption">本轮装入的小矩阵，局部编号从 0 开始</p>
        <div class="g-pair g-small">${board('A′',left,i=>i===dy?'g-on':'g-block')+board('B′',top,(_,j)=>j===dx?'g-on':'g-block')}</div>`
      get('[data-g-equation]').innerHTML=`<div>已有的和　<b>${prev}</b></div><div>本轮增加　${terms.join(' + ')}</div>`
      feedback.replaceChildren();input.value='';input.removeAttribute('aria-invalid')
      result.hidden=true
      const sub=range(b).map(i=>range(b).map(j=>y0+i<m&&x0+j<n?partial(y0+i,x0+j,hi):null))
      result.innerHTML=`<p><b>${prev} + ${term(inc)} = <span data-g-sum>${sum}</span></b>。${hi===k?'已用完全部 '+k+' 个位置，可以写回。':'此数保留到下一轮。'}</p>
        <p class="g-caption">当前块的部分和，横线表示不写回</p>${board('C′',sub,focus,v=>v===null?'—':v)}
        ${hi===k?`<details><summary>核对整个乘积</summary>${board('C',out,which)}</details>`:''}`
      get('.g-guess').onsubmit=e=>{
        e.preventDefault()
        const str=input.value.trim().replace(/^−/,'-'),v=Number(str)
        const ok=/^[+-]?\d+$/.test(str)&&v===sum
        input.setAttribute('aria-invalid',String(!ok))
        result.hidden=!ok
        feedback.className=ok?'j-good':'j-bad'
        feedback.textContent=ok?'正确。':!/^[+-]?\d+$/.test(str)?'请填一个整数，负数前加负号。':
          prev!==0&&v===inc?'这是本轮增加的数。请把上一轮的和也加进来。':
          v===prev?'检查本轮新增的各项乘积。':'先逐对相乘，再把各项与已有的和相加。'
      }
      get('[data-g-reveal]').onclick=()=>{result.hidden=false;input.removeAttribute('aria-invalid');feedback.replaceChildren()}
      input.oninput=()=>{result.hidden=true;input.removeAttribute('aria-invalid');feedback.replaceChildren()}
      get('[data-g-prev]').disabled=step===0
      get('[data-g-next]').disabled=step===rounds-1
      const reads=m*k*gx+k*n*gy,slots=gx*gy*b*b*d*rounds,useful=m*n*k
      get('[data-g-cost]').innerHTML=`<p>横向 ${gx} 块，纵向 ${gy} 块。沿 K 分 ${rounds} 轮。<br>读 A　${m} × ${k} × ${gx} = ${m*k*gx}<br>读 B　${k} × ${n} × ${gy} = ${k*n*gy}</p>`+
        table(['方法','读入数','写出数','共计 / B'],[['独立内积',2*useful,m*n,4*(useful+m*n)],['分块',reads,m*n,2*reads+4*m*n]])+
        `<p class="j-box">有效乘加 ${useful} 次。若边缘也按完整块计算，共有 ${gx} × ${gy} × ${rounds} × ${b}² × ${d} = ${slots} 个乘加位置，其中 ${slots-useful} 个用于补齐。</p>`
      get('[data-g-command]').textContent=`python -m turnlab.gemm trace --example ${id} --row ${row} --col ${col} --block ${b} --depth ${d}`
      caption(id)
    }
    for(const el of root.querySelectorAll('[data-g-select]'))el.onchange=()=>{
      const field=el.dataset.gSelect
      if(field==='id')jump(el.value==='basic'?initial:{...initial,id:'edge',row:2,col:4})
      else jump({[field]:+el.value,step:0})
    }
    function advance(delta){
      jump({step:s.step+delta})
      get('.g-steps').scrollIntoView({block:'start'})
      get('[data-g-step="'+s.step+'"]').focus({preventScroll:true})
    }
    get('[data-g-prev]').onclick=()=>advance(-1)
    get('[data-g-next]').onclick=()=>advance(1)
    get('[data-g-reset]').onclick=()=>jump(initial)
    draw()
  }

  const pct=(a,b)=>Number((100*a/b).toFixed(3))+'%'
  function scale(root,cfg,s,save,table,caption){
    const get=q=>root.querySelector(q)
    root.innerHTML=`<p class="j-intro">固定权重矩阵 A，每列输入给出一个待投影的向量。若向右添一列，原来装入的权重还能供这一列使用吗？</p>
      <div class="j-panel"><h2>一　跨过一个块的边界</h2>
        <div class="g-controls">${select('side','M = K',cfg.sides)}${select('block','块边长 b',cfg.blocks)}${select('n','输入列数 N',cfg.widths)}</div>
        <p>每轮沿 K 取 16 项。先比较 N = 16 和 17，再改变块边长。每条横带代表输出矩阵的一行，每格代表一列，间隔表示分块。</p>
        <div data-g-bands></div><div data-g-widths></div>
        <p class="j-muted">以 b = 16 为例，输出的一行有第 0 至 15 列时只需一个横向块。有第 16 列时，另一个块要重新装入该行权重。各块之间有可能命中缓存。</p>
      </div>
      <div class="j-panel"><h2>二　比较三种数据量</h2>
        <p>设输入为 FP16，输出为 FP32。每次只写最终结果。算术强度须说明使用了哪一种字节数。</p>
        <div data-g-model></div>
        <details><summary>核对算式与程序</summary><div data-g-work></div><pre><code data-g-command></code></pre></details>
      </div>
      <div class="j-panel"><h2>三　一个线程负责哪四个位置</h2>
        <p>单独取一个完整的 16 × 16 输出块。程序 <code>register</code> 安排 8 行、8 列线程，每个线程保存四个部分和。这幅图使用固定块边长。</p>
        <div class="g-controls g-half">${select('tx','线程横坐标 x',range(8))}${select('ty','线程纵坐标 y',range(8))}</div>
        <div data-g-owner></div><p data-g-xy class="j-box"></p>
        <p>固定内积中的一个位置，取 A 的两个数和 B 的两个数，两两相乘可更新四个结果。临时值能否都留在寄存器内，须检查编译结果。</p>
        <p>在 <code>wmma</code> 中，整束线程共同执行矩阵乘加。不能沿用这张图推断每个线程持有的矩阵元素。</p>
        ${src('infra/gemm.cu','查看四个部分和的更新')}
      </div>
      <div class="j-panel"><h2>四　回到第 05 课的第一层</h2>
        <p>将已知词元按行排成矩阵 X，投影权重为 W。为沿用本节的列数记号，把 Y = XW 改写为 Yᵀ = WᵀXᵀ。于是 M 为输出宽度，N 为待计算的位置数，K 为输入宽度。</p>
        <p>共有 ${cfg.tokens.length} 个词元，暂停时已读 ${cfg.prefix} 个，每页 ${cfg.page} 个槽。只复用完整前缀页。先求还要计算几个位置，再核对三个投影的形状。</p>
        <details><summary>核对全量与恢复两条路径</summary>
          <p>可复用 ⌊${cfg.prefix} ÷ ${cfg.page}⌋ × ${cfg.page} = 4 个位置。尚有 5 个位置。剩余两项旧输入需要重算，另有三项新输入。</p>
          ${table(['投影','M','K','全量 N','恢复 N'],[['Q',32,32,9,5],['K',16,32,9,5],['V',16,32,9,5]])}
          <p>此处解码器按 FP32 计算。第一层的输入嵌入已经给定，能独立合并各位置的投影。第二层还要等第一层的注意力与前馈计算，未来尚未生成的词元也无法提前加入。</p>
          <pre><code>python -m turnlab.gemm verify</code></pre>
          <div class="j-actions">${src('turnlab/gemm.py','阅读投影核对程序')+src('turnlab/resume.py','阅读原解码器')}</div></details>
      </div>
      ${note('写出 N 从 16 增至 17 时两个输入的读取量。哪些变化能从公式推出，哪些需要测量？')}
      <a class="j-next" href="#gemm-roof">由读写量推算时间下界 →</a>`
    const stat=(x,key)=>`<span data-g-stat="${key}">${grouped(x[key])}</span>`
    function draw(){
      const {n,side,block:b,tx,ty}=s
      for(const el of root.querySelectorAll('select'))el.value=String(s[el.dataset.gSelect])
      const lookup=width=>cfg.sizes.find(x=>x.m===side&&x.n===width&&x.block===b)
      const t=lookup(n),baseline=lookup(16)
      get('[data-g-bands]').innerHTML=[baseline,t].map((v,i)=>
        `<p class="g-caption">${i?'所选':'参照'}　N = ${v.n}，横向 ${v.gx} 块</p><div class="g-bands" aria-hidden="true">${range(v.gx).map(block=>
          `<div style="--cells:${b}">${range(b).map(j=>`<i class="${block*b+j<v.n?'g-filled':''}"></i>`).join('')}</div>`).join('')}</div>`).join('')+
        `<p class="j-muted">深色格为有效列，空白格为补齐的列。每块 ${b} 列，长行折行显示。</p>`
      get('[data-g-widths]').innerHTML=table(['全矩阵','参照 16 列','所选 '+n+' 列'],[
        ['读 A',grouped(baseline.load_a),stat(t,'load_a')],['读 B',grouped(baseline.load_b),stat(t,'load_b')],
        ['写 C',grouped(baseline.writes),stat(t,'writes')],['有效乘加',grouped(baseline.useful),stat(t,'useful')],
        ['补齐后',grouped(baseline.slots),stat(t,'slots')],['有效占比',pct(baseline.useful,baseline.slots),pct(t.useful,t.slots)]])+
        `<p class="j-box">A 的每个数装入 ${t.gx} 次。B 的每个数装入 ${t.gy} 次。这里按独立输出块计算。补齐后的乘加位置数无法直接换算成执行时间。</p>`
      get('[data-g-model]').innerHTML=`<p>有效运算量为 2 × ${side} × ${n} × ${side} = <b>${stat(t,'flop')}</b> FLOP。</p>`+
        table(['计算条件','字节数','FLOP/B'],[['独立内积','direct'],['块内复用','tiled'],['各读一次','once']].map(([title,key])=>
          [title,stat(t,key),(t.flop/t[key]).toFixed(3)]))+
        `<p class="j-muted">前两行数的是读写请求中的有效字节，末行假设每个输入只从所讨论的存储层读一次。若用显存带宽作屋顶线分析，应采用显存接口的传输量或明确标注估算条件。</p>`
      get('[data-g-work]').innerHTML=`<p>独立内积　2 × (2MNK) + 4MN<br>块内复用　2 × (${grouped(t.load_a)} + ${grouped(t.load_b)}) + 4 × ${grouped(t.writes)}<br>各读一次　2 × (MK + KN) + 4MN</p>`
      get('[data-g-command]').textContent=`python -m turnlab.gemm count --m ${side} --n ${n} --k ${side} --block ${b} --depth 16`
      const cells=[]
      get('[data-g-owner]').innerHTML=`<div class="g-owner" aria-hidden="true"><i></i>${range(16).map(i=>`<small>${i}</small>`).join('')}
        ${range(16).map(i=>`<small>${i}</small>`+range(16).map(j=>{
          const on=i%8===ty&&j%8===tx
          if(on)cells.push('('+i+', '+j+')')
          return `<i class="${on?'g-on':''}" data-i="${i}" data-j="${j}"></i>`
        }).join('')).join('')}</div>`
      get('[data-g-xy]').textContent=`第 ${ty} 行和第 ${ty+8} 行分别与第 ${tx} 列和第 ${tx+8} 列相交，得到 ${cells.join('、')}。`
    }
    for(const el of root.querySelectorAll('select'))el.onchange=()=>{s[el.dataset.gSelect]=+el.value;save();draw()}
    draw();caption('scale')
  }

  const {check,equal,text,fmt,median,summarize}=LabRecords
  function output(d,cfg,table,esc){
    check(d?.schema===cfg.schema,'请选择矩阵乘法实验生成的 summary.json。')
    const {m,n,k,methods,repeat,inner,triton,device:g,runtime:v,rounds}=d
    check(typeof triton==='boolean'&&[m,n,k].every(x=>limits(x,1,4096)),'请核对形状和实验方法。')
    const orders=cfg.orders[Number(triton)]
    check(equal(methods,orders[0])&&limits(repeat,orders.length,120)&&repeat%orders.length===0&&limits(inner,1,50)
      &&d.warmup===cfg.warmup&&d.seed===cfg.seed&&2*m*n*k*methods.length*(d.warmup+repeat*inner)<=cfg.maxFlops,
      '方法、轮数、种子、预热次数或计算量不符。')
    check(d.source_sha256===cfg.version&&d.runner_sha256===cfg.runner&&equal(d.flags,cfg.flags),
      '源码版本或编译选项不符。请用实验时的教材复核。')
    check([d.system,d.compiler,d.utc].every(text)&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$/.test(d.utc)
      &&!d.utc.startsWith('0000')&&Number.isFinite(Date.parse(d.utc))&&new Date(d.utc).toISOString()===d.utc.slice(0,19)+'.000Z',
      '系统、时间或编译器信息不完整。')
    check(text(g?.name)&&limits(g.major,8,99)&&limits(g.minor,0,99)&&limits(g.index,0,65535)
      &&limits(g.memory_bytes,1,Number.MAX_SAFE_INTEGER)&&limits(g.driver,1,1e7),'请核对设备信息与计算能力。')
    check(v&&[v.python,v.numpy,v.torch,v.cuda].every(text)&&limits(v.cublas,1,1e7)
      &&(triton?text(v.triton):v.triton===null),'软件版本与实验方法不符。')
    check(d.checks&&Object.keys(d.checks).length===methods.length&&methods.every(x=>d.checks[x]===m*n),
      '每种方法都需要完成全部元素的检验。')
    check(Array.isArray(rounds)&&rounds.length===repeat,'计时记录不完整。')
    const samples=rounds.map((s,i)=>{
      check(equal(s?.order,orders[i%orders.length])&&Array.isArray(s.ms)&&s.ms.length===methods.length
        &&s.ms.every(x=>Number.isFinite(x)&&x>=1e-12&&x<=1e9),'第 '+(i+1)+' 轮的次序或读数不符。')
      return methods.map(name=>s.ms[s.order.indexOf(name)])
    })
    return `<p><b>M = ${m}，N = ${n}，K = ${k}</b><br>每种方法核对 ${grouped(m*n)} 个输出。每轮每种方法调用 ${inner} 次，共 ${repeat} 轮。</p>
      <p>${esc(g.name)}　计算能力 ${g.major}.${g.minor}　驱动 API ${g.driver}</p>
      <p class="j-muted">${esc(d.system)}　${esc(d.compiler)}<br>Python ${esc(v.python)}，NumPy ${esc(v.numpy)}，PyTorch ${esc(v.torch)}，CUDA ${esc(v.cuda)}，cuBLAS ${v.cublas}${triton?'，Triton '+esc(v.triton):''}<br>${esc(d.utc)}</p>
      ${table(['方法','中位数/ms','P95/ms','TFLOP/s'],summarize(samples,methods,2*m*n*k/1e9))}
      <p>有效运算速率按 2MNK 与用时中位数折算。${repeat<20?'本组不足 20 轮，P95 就是最大样本。':''}</p>
      <h3>同轮时差的中位数</h3>
      ${methods.slice(1).map((name,i)=>`<div>${name} − ${methods[i]}　<b data-delta>${fmt(median(samples.map(row=>row[i+1]-row[i])))}</b> ms</div>`).join('')}
      <p class="j-muted">先在每一轮内相减，再取中位数。负数表示减号左侧的方法用时较短。</p>
      <details><summary>逐轮核对单次平均用时（ms）</summary>${table(['轮次',...methods],samples.map((row,i)=>[i+1,...row.map(fmt)]))}</details>`
  }
  function run(root,cfg,table,esc,caption){
    root.innerHTML=`<div class="j-actions"><button data-g-jump>已有记录，前往复核 ↓</button><a href="#gemm-roof">屋顶线推算</a></div>
      <div class="j-panel j-text a-text">${cfg.manual}</div>
      <div class="j-panel"><h2>随书程序</h2><div class="j-actions">
        ${src('turnlab/gemm.py','纸笔演算与投影')+src('infra/gemm.cu','CUDA 与 cuBLAS')+src('turnlab/gemm_bench.py','计时与 Triton')}
        ${src('practice/gemm_starter.py','编程题')+src('practice/gemm_solution.py','参考解')+src('practice/gemm_check.py','判题程序')}</div></div>
      <p class="j-intro">有了计时记录，怎样判断其中的速率是否合理？先读<a href="#gemm-roof">屋顶线模型</a>，再在下方导入记录。</p>
      ${LabRecords.panel}
      ${note('写下矩阵形状、实验条件、测量结果，以及尚需检验的一项解释。')}
      <a class="j-next" href="#c05s2">第 05 课　从一个注意力头到双层解码器 →</a>`
    LabRecords.attach(root,d=>output(d,cfg,table,esc),(a,b)=>
      ['m','n','k','triton','repeat','inner'].some(key=>a[key]!==b[key])?
      '两份记录的实验条件不同。请指出改变了哪些量，逐份分析各方法的差异。':
      '矩阵形状、方法与计时参数相同。请比较两份记录中同轮时差的方向，核对硬件和软件版本。不同设备的样本分开统计。',Roof.attach)
    root.querySelector('[data-g-jump]').onclick=()=>{
      const file=root.querySelector('[data-file="0"]')
      file.scrollIntoView({block:'center'})
      file.focus({preventScroll:true})
    }
    caption('lab')
  }
  function mount(root,cfg,page,{state:s,save,source,table,link,esc}){
    root.innerHTML=`<div class="j-book g-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>${page==='gemm-roof'?'屋顶线　 /　 实验 17':'矩阵乘法　 /　 实验 05'}</span></div>
      <h1>${page==='gemm-roof'?'从读写量到计算时间':'从内积到分块矩阵乘法'}</h1>
      <nav class="j-nav" aria-label="矩阵乘法">${Object.entries(pages).map(([k,label])=>
        `<a href="#${k}" ${page===k?'aria-current="page"':''}>${label}</a>`).join('')}</nav>
      <div data-g-workbook></div>
      <div class="j-refs">${['ch3-1','ch3-2','ch3-3','ch3-4','c05s2','c17s2'].map(link).join('')}<a href="#warp-read">合并访存</a><a href="#axes">分组查询</a></div>
      </div>`
    const work=root.querySelector('[data-g-workbook]')
    if(page==='gemm-read'){
      work.innerHTML=`<div class="j-panel j-text a-text g-theory">${cfg.text}</div><a href="#gemm" class="j-next">逐轮求出 C(1, 0) →</a>`
      return ()=>{}
    }
    function caption(key){
      work.querySelector('[data-g-caption]').textContent=labels[key]
      const input=work.querySelector('#g-note')
      input.value=s.notes[key]||''
      input.oninput=()=>{
        if(input.value.trim())s.notes[key]=input.value
        else delete s.notes[key]
        save()
      }
    }
    if(page==='gemm')stepper(work,cfg,s,save,table,caption)
    else if(page==='gemm-scale')scale(work,cfg,s,save,table,caption)
    else if(page==='gemm-roof')Roof.lesson(work,cfg.roof,s,save,table,caption,note,src)
    else run(work,cfg,table,esc,caption)
    for(const b of work.querySelectorAll('[data-g-src]'))b.onclick=()=>source(b.dataset.gSrc)
    return ()=>{}
  }
  return {matches,clean,report,mount}
})();
