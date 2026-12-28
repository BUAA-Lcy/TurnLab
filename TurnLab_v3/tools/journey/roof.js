// The classroom plots use the exact cases produced by turnlab.roofline.
// Imported measurements are evaluated separately, without assuming a GPU model.
const Roof=(()=>{
  'use strict'
  const fact={memory:'传输时间较长',compute:'计算时间较长',ridge:'两项时间相等'}
  const line={memory:'带宽约束',compute:'算力约束',ridge:'两项约束相等'}
  const speeds=['原条件','算力加倍','带宽加倍','两者加倍']
  const defaults={n:480,reads:1,device:0,time:5,length:513,kv_heads:2}
  const show=x=>String(+x.toPrecision(6))
  const digits=x=>x.toLocaleString('en-US')
  function clean(cfg,obj){
    const state={...defaults}
    for(const k of ['n','reads','device']){
      if(cfg.squares.some(v=>v[k]===obj?.[k]))state[k]=obj[k]
    }
    if(cfg.times.some(v=>v.time_us===obj?.time))state.time=obj.time
    for(const k of ['length','kv_heads']){
      if(cfg.kv.some(v=>v[k]===obj?.[k]))state[k]=obj[k]
    }
    return state
  }
  function choices(k,items){
    return `<div class="rf-options">${items.map(([value,label])=>
      `<button type="button" data-rf-${k}="${value}" aria-pressed="false">${label}</button>`).join('')}</div>`
  }
  const mark=(name,x)=>`<b data-rf-value="${name}" data-number="${x}">${show(x)}</b>`
  const stat=(name,d)=>mark(name,d[name])
  function graph(v){
    const x=i=>47+i*2, y=r=>226-r*.79
    const path=(i,p)=>`M47 226L${x(i)} ${y(p)}H${x(160)}`
    const px=x(v.intensity),py=y(v.ceiling_tflops)
    const desc=`强度 ${show(v.intensity)} FLOP/B，速率上界 ${show(v.ceiling_tflops)} TFLOP/s。转折点强度 ${v.ridge} FLOP/B。`
    return `<svg class="rf-plot" role="img" viewBox="0 0 392 292" aria-label="${desc}">
      <text x="4" y="19">速率上界（TFLOP/s）</text>
      <g text-anchor="end">${[0,60,120,180,240].map(t=>`<path class="rf-grid" d="M47 ${y(t)}H367"/><text x="39" y="${y(t)+5}">${t}</text>`).join('')}</g>
      <g text-anchor="middle">${[0,40,80,120,160].map(t=>`<path class="rf-grid" d="M${x(t)} 33V226"/><text x="${x(t)}" y="250">${t}</text>`).join('')}
        <text x="205" y="281">算术强度（FLOP/B）</text></g>
      <path class="rf-axis" d="M47 28V226H376"/>
      ${v.device?`<path class="rf-base" d="${path(80,120)}"/>`:''}
      <path class="rf-roof" d="${path(v.ridge,v.peak)}"/>
      <rect class="rf-knee" x="${x(v.ridge)-9}" y="${y(v.peak)-9}" width="18" height="18"/>
      <path class="rf-guide" d="M${px} 226V${py}H47"/>
      <circle class="rf-point" cx="${px}" cy="${py}" r="7"/>
    </svg>`
  }
  function lesson(root,cfg,state,save,table,caption,note,src){
    const s=state.roof
    const get=q=>root.querySelector(q)
    const forms=(key,title,values)=>`<label>${title}<select data-rf-field="${key}">${values.map(([v,label])=>`<option value="${v}">${label}</option>`).join('')}</select></label>`
    const rows=cfg.columns.map(({n,once,tiled})=>[n,digits(once.work),digits(once.bytes),digits(tiled.bytes)])
    root.innerHTML=`<p class="j-intro">一次计算要完成 2.4 亿次浮点运算，数据要通过显存接口传送 600 万字节。计算和传输可以同时进行。最早何时可能完成？</p>
      <details class="j-panel rf-reading"><summary>课文与练习　从读写量到计算时间</summary>
        <div class="j-text a-text">${cfg.text}</div></details>
      <div class="j-panel">
        <h2>一　两项工作，哪一项先完成</h2>
        <p>假想设备每微秒至多完成 1.2 亿次浮点运算，至多传送 150 万字节。两项工作都从 0 时刻开始。下图按各自的最高速率画出。</p>
        <figure class="rf-bars" aria-label="计算至少需要 2 微秒，传输至少需要 4 微秒">
          <div><span>计算</span><div><i></i></div></div>
          <div><span>传输</span><div><i></i></div></div>
          <div class="rf-ticks"><span>μs</span><div>${[0,1,2,3,4,5,6].map(i=>`<b>${i}</b>`).join('')}</div></div>
        </figure>
        <p>从图上的两条横带看，至少要经过多长时间，两项工作才可能都完成？</p>
        ${choices('choice',[2,4,6].map(n=>[n,n+' μs']))}
        <div data-rf-explain aria-live="polite"></div>
        <div data-rf-counter hidden>
          <h3>检验一份记录</h3>
          <p>选择一项题设用时，检验它是否满足这两个条件。</p>
          ${choices('time',cfg.times.map(v=>[v.time_us,v.time_us+' μs']))}
          <div data-rf-verdict aria-live="polite"></div>
          <details><summary>核对单位和算式</summary>
            <p>本节用十进制单位。1 TFLOP/s = 每微秒 10⁶ 次浮点运算，1 TB/s = 每微秒 10⁶ 字节。代入 P = 120 TFLOP/s、B = 1.5 TB/s。</p>
            <p>计算　240 ÷ 120 = 2 μs<br>传输　6 ÷ 1.5 = 4 μs<br>强度　240 ÷ 6 = 40 FLOP/B<br>速率上界　min(120, 1.5 × 40) = 60 TFLOP/s</p>
            <pre><code data-rf-command></code></pre>
          </details>
        </div>
      </div>
      <div class="j-panel">
        <h2>二　读屋顶线图</h2>
        <p>两个 n 阶单精度方阵相乘。每个输入元素经过显存接口读取 r 次，结果只写一次。取 n = 480、r = 1，先预测算力加倍后上界会怎样改变。</p>
        <div class="rf-fields">
          ${forms('n','方阵阶数 n',[384,480,768].map(n=>[n,n]))}
          ${forms('reads','读取次数 r',[1,2,4].map(n=>[n,n]))}
          ${forms('device','设备条件',speeds.map((name,i)=>[i,name]))}
        </div>
        <div data-rf-lines></div><div data-rf-plotted></div>
        <div data-rf-result aria-live="polite"></div>
        <details><summary>逐项计算 W、Q 与时间下界</summary><div data-rf-steps></div></details>
        <div class="j-actions"><button data-rf-reset>恢复原条件</button></div>
      </div>
      <div class="j-panel">
        <h2>三　多一列，算术强度怎样变化</h2>
        <p>回到上一节的矩形矩阵。M = K = 128，输出块边长为 16。两个输入用 FP16，写回用 FP32。现在有两种不同的计数方法。</p>
        <p><b>甲</b>　假定每个输入只经过所考察的接口一次。<br><b>乙</b>　各输出块分别向全局内存提出读取请求。两种方法均只写一次结果。</p>
        ${table(['列数','运算量','甲 / B','乙 / B'],rows)}
        <p>把 W 分别除以甲、乙两列。输入由 16 列增加到 17 列时，两个商的变化方向相同吗？</p>
        ${choices('trend',[['same','方向相同'],['opposite','方向相反']])}
        <div data-rf-trend-result aria-live="polite"></div>
        <div class="j-refs"><a href="#gemm-scale">查看分块图</a><a href="#c17s2">用同样的办法分析 KV 缓存</a></div>
      </div>
      <div class="j-panel">
        <h2>四　一个键向量会被读几次</h2>
        <p>设有 8 个查询头，每头 64 个分量，每页 32 个位置。每个查询头由一个程序实例负责。将键值头数由 8 改为 2。要存的数少了，每个程序还要读完一条历史吗？</p>
        <div class="rf-kv-fields">
          ${forms('length','历史长度 T',[511,512,513].map(n=>[n,n]))}
          ${forms('kv_heads','键值头数',[1,2,4,8].map(n=>[n,n]))}
        </div>
        <div data-rf-groups></div>
        <div data-rf-kv aria-live="polite"></div>
        <details><summary>核算所有程序的读写请求</summary>
          <div data-rf-totals></div>
          <div class="j-actions">${src('turnlab/kv_traffic.py','查看计数程序')+src('turnlab/gpu_attention.py','核对第 17 课内核')}</div>
        </details>
      </div>
      <details class="j-panel"><summary>实验与编程　复核设备记录</summary>
        <div class="j-text a-text">${cfg.manual}</div>
        <div class="j-actions">${src('turnlab/roofline.py','计算程序')+src('practice/roof_starter.py','编程题')+src('practice/roof_solution.py','参考解')+src('practice/roof_check.py','判题程序')}</div>
      </details>
      ${note('写出能由两项上限推出的结论。若一份记录越过上界，列出要复核的量及理由。')}
      <a class="j-next" href="#gemm-run">测量矩阵乘法并复核记录 →</a>`
    function bind(key,click){
      const items=Array.from(root.querySelectorAll('[data-rf-'+key+']'))
      const value=b=>b.getAttribute('data-rf-'+key)
      const press=v=>items.forEach(b=>b.setAttribute('aria-pressed',String(value(b)===String(v))))
      for(const b of items)b.onclick=()=>{press(value(b));click(value(b))}
      return press
    }
    bind('choice',value=>{
      get('[data-rf-explain]').innerHTML={
        2:'<p class="j-bad">2 μs 内至多传送 300 万字节，只有所需的一半。还须满足传输的条件。</p>',
        4:'<p class="j-good">正确。两项时间分别不小于 2 μs 和 4 μs，必须同时满足。总用时至少为 4 μs，能否达到还要看实际执行条件。</p>',
        6:'<p class="j-bad">相加相当于两项工作没有重叠。若计算在传输期间完成，便无从推出至少需要 6 μs。请在图中找出较长的一条。</p>'
      }[value]
      get('[data-rf-counter]').hidden=value!=='4'
    })
    function verdict(){
      const value=cfg.times.find(t=>t.time_us===s.time)
      const reason={
        1:'两项都超出题设上限。请核对运算量、字节数、时间单位及计时范围。',
        3:'每微秒须传送 200 万字节，超过 150 万。若时间无误，应核实 600 万字节是否都经过了该接口。',
        4:'传输恰好用足题设带宽。两项条件都允许这一读数，仍需检验是否能够充分重叠。',
        5:'两项都未越界。多出的 1 μs 不能仅凭此式归因于同步或等待。'
      }
      get('[data-rf-verdict]').innerHTML=`<p>运算速率　${stat('observed_tflops',value)} TFLOP/s<br>所需带宽　${mark('tb',value.effective_gbs/1000)} TB/s</p>
        <p class="j-box" data-rf-breach="${value.violations.join(',')}">${reason[s.time]}</p>`
      get('[data-rf-command]').textContent='python -m turnlab.roofline model --work 240000000 --bytes 6000000 --time-us '+s.time
    }
    const time=bind('time',v=>{s.time=+v;verdict();save()})
    time(s.time);verdict()

    function square(){
      for(const el of root.querySelectorAll('[data-rf-field]'))el.value=s[el.dataset.rfField]
      const match=v=>v.n===s.n&&v.reads===s.reads
      const v=cfg.squares.find(r=>match(r)&&r.device===s.device)
      const original=cfg.squares.find(r=>match(r)&&!r.device)
      get('[data-rf-lines]').innerHTML=`<p>算力 P = ${v.peak} TFLOP/s<br>带宽 B = ${v.bandwidth} TB/s</p>`
      get('[data-rf-plotted]').innerHTML=graph(v)+`<p class="j-muted">方形标出转折点。圆形标出本题的速率上界。${v.limit==='ridge'?'此时两点重合。':''}${v.device?'灰色虚线为原条件下的上界。':''}图中两轴均为等距刻度。</p>`
      const same=original.ceiling_tflops===v.ceiling_tflops
      get('[data-rf-result]').innerHTML=`
        <p>算术强度　${stat('intensity',v)} FLOP/B<br>转折点强度　${stat('ridge',v)} FLOP/B</p>
        <p class="j-box" data-rf-limit="${v.limit}">速率上界　${stat('ceiling_tflops',v)} TFLOP/s<br>
          ${line[v.limit]}。${s.device?(same?'上界保持不变。':`原上界为 ${show(original.ceiling_tflops)} TFLOP/s。`)+'仅凭两条线不能求出实际加速比。':'改变一项条件，观察转折点和圆点的位置。'}</p>`
      get('[data-rf-steps]').innerHTML=`<p>W = 2 × ${v.n}³ = ${digits(v.work)} FLOP<br>Q = 4 × (2 × ${v.reads} + 1) × ${v.n}² = ${digits(v.bytes)} B</p>
        <p>计算至少需要 ${stat('compute_us',v)} μs，传输至少需要 ${stat('memory_us',v)} μs。${fact[v.limit]}，故时间下界为 ${stat('lower_us',v)} μs。</p>
        <p>在两条线相交处，n ÷ [2(2r + 1)] = P ÷ B。代入当前条件，得到 n = ${2*(2*v.reads+1)*v.ridge}。</p>
        <pre><code>python -m turnlab.roofline square --n ${v.n} --reads ${v.reads} --peak ${v.peak} --bandwidth ${v.bandwidth}</code></pre>`
    }
    function pages(){
      const t=cfg.kv.find(x=>x.length===s.length&&x.kv_heads===s.kv_heads)
      const head=Array.from({length:t.heads},(_,i)=>i)
      get('[data-rf-groups]').innerHTML=`<div class="rf-groups" aria-hidden="true">
        ${head.map(i=>`<span>${i}</span>`).join('')}
        ${head.filter(i=>i%t.group===0).map(i=>`<b style="grid-column:span ${t.group}">${i/t.group}</b>`).join('')}
        </div>
        <p class="j-muted">上行为查询头，下行为键值头。同一个键值头供 ${t.group} 个查询头使用。</p>`
      const bytes=k=>`<span data-rf-bytes="${k}">${digits(t[k])}</span>`
      get('[data-rf-kv]').innerHTML=`<p>共 ${t.pages} 页，末页空槽 ${t.tail} 个。K、V 均用 FP16。下表只计算 K、V。</p>`
        +table(['计数方法','字节数'],[['所有有效位置',bytes('valid_bytes')],['整页分配',bytes('allocated_bytes')],['各程序分别读',bytes('kv_requests')]])
        +`<p class="j-box">每个程序读取 2 × ${t.length} × 64 个数，共有 8 个程序。固定历史长度时，改变键值头数会改变有效存储量，按程序分别计数的读取量保持不变。缓存能否避免重复访问显存，还须测量。</p>`
      get('[data-rf-totals]').innerHTML=`<p>查询用 FP16，输出用 FP32。每个程序每页还读一个 4 字节页号。这里仅按源码的有效下标计数，每个程序中每个有效下标只计一次。</p>`
        +table(['其他读写','字节数'],[['查询读入',bytes('query_bytes')],['页表读取',bytes('table_requests')],['结果写出',bytes('output_bytes')]])
        +`<p>加上 K、V，按各程序分别计数共 ${bytes('requests')} B。如果同一输入即使由多个程序使用也只读一次，并且结果只写一次，则共 ${bytes('once')} B。</p>
        <pre><code>python -m turnlab.kv_traffic --length ${t.length} --kv-heads ${t.kv_heads} --check</code></pre>`
    }
    for(const el of root.querySelectorAll('[data-rf-field]'))el.onchange=()=>{
      s[el.dataset.rfField]=+el.value
      if(el.closest('.rf-kv-fields'))pages()
      else square()
      save()
    }
    get('[data-rf-reset]').onclick=()=>{Object.assign(s,{n:defaults.n,reads:defaults.reads,device:defaults.device});square();save()}
    square();pages()
    bind('trend',key=>{
      get('[data-rf-trend-result]').innerHTML=key==='same'?
        '<p class="j-bad">把两个商分别写出来。甲的字节数只增加了 768 B，乙还增加了一整份 A 的读取请求。</p>':
        `<p class="j-good">正确。前者上升，后者下降。</p>
        ${table(['列数','W ÷ 甲','W ÷ 乙'],cfg.columns.map(v=>[v.n,show(v.once.intensity),show(v.tiled.intensity)]))}
        <p>表中单位均为 FLOP/B。乙描述分块请求。把乙的字节数直接除以显存带宽，便混用了不同位置的计数。甲也要以输入只读一次、输出写回一次为前提。</p>`
    })
    caption('roof')
  }

  // Compare decimal products before rounding. With t in ms, the available work
  // and traffic are P*t*10^9 and B*t*10^9 respectively.
  function fraction(x){
    const [a,e='0']=String(x).toLowerCase().split('e')
    const [i,f='']=a.split('.')
    const n=f.length-Number(e)
    return [BigInt(i+f)*10n**BigInt(Math.max(0,-n)),10n**BigInt(Math.max(n,0))]
  }
  function product(a,b){
    const [u,v]=fraction(a),[r,s]=fraction(b)
    return [u*r,v*s]
  }
  function compare(a,b,c,d){
    const [u,v]=product(a,b),[r,s]=product(c,d)
    const diff=u*s-r*v
    return diff<0n?-1:diff>0n?1:0
  }
  function positive(value,name){
    if(!/^[0-9]{1,13}(?:\.[0-9]{1,9})?$/.test(value)||!(Number(value)>0)||compare(value,1,1e12,1)>0)
      throw Error(name+'须为不超过 10¹² 的正数，最多保留 9 位小数。')
    return value
  }
  function attach(panel,d){
    // Called only after the raw report has passed Gemm.output validation.
    const {m,n,k,methods,rounds}=d
    const area=document.createElement('details')
    area.className='rf-audit'
    area.innerHTML=`<summary>用屋顶线模型复核一项记录</summary>
      <p>请选择一项实现。按该方法的运算精度、执行方式和所研究的存储接口填写上限。报告没有硬件流量计数。</p>
      <form novalidate>
        <div class="rf-fields">
          <label>计算方法<select name="method">${methods.map(x=>`<option value="${x}">${x}</option>`).join('')}</select></label>
          <label>P（TFLOP/s）<input type="text" name="peak" inputmode="decimal" maxlength="23"></label>
          <label>B（TB/s）<input type="text" name="bandwidth" inputmode="decimal" maxlength="23"></label>
        </div>
        <label>单次调用传输字节数 Q（选填）<input type="text" name="traffic" inputmode="numeric" maxlength="16"></label>
        <p class="j-muted">留空时按输入各读一次、结果只写一次推算。若填写，须与上限对应同一个接口，并包含读和写。切换方法会清空所填条件。</p>
        <button type="submit" class="j-primary">复核这一项</button>
      </form>
      <div data-rf-record aria-live="polite"></div>`
    panel.append(area)
    const form=area.querySelector('form'),box=area.querySelector('[data-rf-record]')
    form.elements.method.value='shared'
    form.oninput=()=>box.replaceChildren()
    form.elements.method.onchange=()=>{
      for(const name of ['peak','bandwidth','traffic'])form.elements[name].value=''
      box.replaceChildren()
    }
    form.onsubmit=e=>{
      e.preventDefault()
      const field=name=>form.elements[name].value.trim()
      try{
        const method=field('method')
        if(!methods.includes(method))throw Error('记录中没有这一计算方法。')
        const p=positive(field('peak'),'算力上限 P'),b=positive(field('bandwidth'),'带宽上限 B')
        const entered=field('traffic')
        if(entered&&(!/^\d+$/.test(entered)||!Number.isSafeInteger(+entered)||+entered===0))
          throw Error('Q 须为 1 至 9 007 199 254 740 991 之间的整数字节数。')
        const q=entered?Number(entered):2*(m*k+k*n)+4*m*n,w=2*m*n*k
        const ms=LabRecords.median(rounds.map(row=>row.ms[row.order.indexOf(method)]))
        const tight=compare(w,b,q,p),limit=tight===0?'ridge':tight>0?'compute':'memory'
        const bad=[]
        if(compare(w,'1e-9',p,ms)>0)bad.push('compute')
        if(compare(q,'1e-9',b,ms)>0)bad.push('memory')
        const compute=w/(+p*1e6),memory=q/(+b*1e6)
        const desc=bad.length===2?'两项约束':bad.length?line[bad[0]]:''
        box.innerHTML=`<p data-rf-basis="${entered?'provided':'once'}">${entered?'Q 由读者提供，程序未核验硬件计数器。':'采用每个输入读一次、输出写一次的假设。'}P 和 B 均由读者填写。</p>
          <p>单次中位数　${mark('time_us',ms*1000)} μs<br>有效运算量　${digits(w)} FLOP<br>计入的数据量　${digits(q)} B<br>算术强度　${mark('intensity',w/q)} FLOP/B</p>
          <p data-rf-limit="${limit}">时间下界　${mark('lower_us',Math.max(compute,memory))} μs<br>速率上界　${mark('ceiling_tflops',Math.min(+p,+b*w/q))} TFLOP/s<br>记录速率　${mark('observed_tflops',w/(ms*1e9))} TFLOP/s<br>按 Q 折算　${mark('effective_gbs',q/(ms*1e6))} GB/s</p>
          <p class="j-box" data-rf-breach="${bad.join(',')}">${bad.length?'超出'+desc+'。请核对计时范围、单位、数据传输假设和所填上限。':'两项约束均允许该读数。不能据此断定达到了设备极限。'}</p>
          <p class="j-muted">按 Q 折算的数值不能单独证明真实显存吞吐。核对前使用原始轮次，比较时未取整。</p>
          <pre><code>python -m turnlab.roofline read summary.json --method ${method} --peak ${p} --bandwidth ${b}${entered?' --traffic-bytes '+q:''}</code></pre>`
      }catch(err){
        box.replaceChildren()
        const msg=document.createElement('p')
        msg.className='j-bad';msg.textContent=err.message;box.append(msg)
      }
    }
  }
  return {lesson,clean,attach}
})();
