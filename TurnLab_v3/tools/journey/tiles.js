// 6.4. Exact row traces are compiled from turnlab.tiles. Blocks use local
// query coordinates and absolute key coordinates, including the wrong example.
const Tiles=(()=>{
  'use strict'
  const fields={
    prefix:['复用长度 P',['0','1','2','3']],
    rows:['每块行数',['1','2','3','4']],
    cols:['每块列数',['1','2','3','4']],
    reverse:['列块次序',['从左向右','从右向左']],
    wrong:['因果条件',['按原位置　j ≤ P + i','按局部行号　j ≤ i（对照）']]
  }
  const defaults={prefix:0,rows:2,cols:2,reverse:0,wrong:0,step:0}
  const options=k=>fields[k][1].map((name,i)=>[k==='rows'||k==='cols'?i+1:i,name])
  const seq=n=>Array.from({length:n},(_,i)=>i)
  function clean(raw){
    const s={...defaults}
    for(const k in fields)if(options(k).some(([v])=>v===raw?.[k]))s[k]=raw[k]
    if(Number.isInteger(raw?.step)&&raw.step>=0&&raw.step<16)s.step=raw.step
    return s
  }
  const files={
    'turnlab/tiles.py':'分数演算','turnlab/prefill.py':'多行计算','turnlab/resume.py':'原解码器',
    'turnlab/sdpa.py':'设备对照','practice/tile_starter.py':'作答模板',
    'practice/tile_check.py':'判题程序','practice/tile_solution.py':'参考解'
  }
  const field=k=>`<label>${fields[k][0]}<select data-t-field="${k}">${options(k).map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label>`
  function blocks(s){
    const list=[]
    for(let i=0;i<4-s.prefix;i+=s.rows){
      const end=Math.min(4-s.prefix,i+s.rows),row=[]
      for(let j=0;j<4;j+=s.cols){
        const limit=Math.min(4,j+s.cols)
        let valid=0
        for(let r=i;r<end;r++)valid+=Math.max(0,Math.min(limit,r+(s.wrong?0:s.prefix)+1)-j)
        row.push({i,j,end,limit,valid,size:(end-i)*(limit-j)})
      }
      list.push(...(s.reverse?row.reverse():row))
    }
    return list
  }
  function grid(s,list,b){
    let text=`<div class="t-map" role="img" aria-label="行是查询的原位置，列是键的位置。着色方框标出当前块。"><b>行＼列</b>${seq(4).map(i=>`<b>${i}</b>`).join('')}`
    for(let r=0;r<4;r++){
      const i=r-s.prefix
      text+=`<b>${r}</b>`
      for(let j=0;j<4;j++){
        if(i<0){text+='<span class="t-kept">旧</span>';continue}
        const tile=list.find(t=>t.i<=i&&i<t.end&&t.j<=j&&j<t.limit)
        const visible=j<=i+(s.wrong?0:s.prefix),missing=!visible&&j<=r
        const cls=[tile===b?'t-now':'',missing?'t-lost':'',i===tile.i?'t-top':'',j===tile.j?'t-left':''].join(' ')
        const label=missing?'漏':!tile.valid?'—':visible?'●':'○'
        text+=`<span class="${cls}">${label}</span>`
      }
    }
    return text+'</div>'
  }
  const triple=v=>v?'('+v.join(', ')+')':'空'
  function calculation(r,x){
    const start=`<strong>位置 ${r}</strong>　`
    if(!x.block)return start+(x.before?'没有新项，三个量均保持原值。':'尚无可见项，不能求商。')
    if(!x.before)return start+`首次读到键 ${x.indices.join('、')}，直接取本块的三个量。`
    const eq=n=>`${x.alpha} × ${x.before[n]} + ${x.beta} × ${x.block[n]} = ${x.after[n]}`
    return start+`新块 ${triple(x.block)}。旧量乘 ${x.alpha}，新块的量乘 ${x.beta}。<br>z = ${eq(1)}<br>a = ${eq(2)}`
  }
  function mount(root,d,axes,save,source,table){
    const s=axes.tiles
    root.innerHTML=`
      <p class="j-intro">四个位置的查询完全相同。若每个位置只能使用自己和前面的键，四个位置的输出还会相同吗？</p>
      <details class="t-reading j-panel"><summary>课文与练习　从一行到整幅注意力图</summary><div class="a-text j-text">${d.text}</div></details>
      <section class="j-panel">
        <h2>一　新表的第 0 行</h2>
        <p>已保存位置 0、1 的键和值。现在一次补算位置 2、3。请选出新表第 0 行能够使用的全部键。</p>
        <div class="t-keys" role="group" aria-label="选择可见键">${seq(4).map(i=>`<button data-t-key="${i}" aria-pressed="false">键 ${i}</button>`).join('')}</div>
        <div class="j-actions"><button class="j-primary" data-t-check>核对</button><button data-t-try>重选</button></div>
        <div data-t-feedback role="status"></div>
      </section>
      <section class="j-panel t-explore">
        <h2>二　逐块求出注意力</h2>
        <p>各行的分数都是 0、ln 2、0、ln 8。值向量的第一分量依次是 ${d.values.join('、')}。先看完整的四行，再试着只算最后两行。</p>
        <div class="j-actions"><button data-t-reset>恢复例题</button><button data-t-resume>只算后两行</button><button data-t-empty>寻找空行</button></div>
        <div class="t-form">${Object.keys(fields).map(field).join('')}</div>
        <div class="t-compare" data-t-rule></div>
        <div class="t-steps"><button data-t-prev>上一块</button><b data-t-step></b><button data-t-next>下一块</button></div>
        <div data-t-panel aria-live="polite"></div>
        <div class="t-legend">● 参与归一化　○ 算出后屏蔽　— 整块略去<br>旧　沿用已有键值，本行不重算</div>
        <p>原位置的编号从 0 开始。下表只列当前行块。m 以 ln 2 为单位，z 是权重和，a 是加权和。商是截至此步的结果。</p>
        <div data-t-states></div>
        <div class="j-box" data-t-explain></div>
        <h3>整幅图的核算</h3>
        <div data-t-count></div>
        <p>全部块处理完毕，按当前条件得到的第一分量为 <strong data-t-output></strong>。</p>
        <div data-t-compare></div>
        <p class="j-muted">改变块长和访问次序，观察实际计算格数与有效格数。分数精确演算，未估计设备用时。</p>
        <pre data-t-command></pre>
      </section>
      <section class="j-panel">
        <h2>三　用设备记录检验</h2>
        <p>固定上面的复用长度 P，分别比较从整表截取的结果、按原位置计算的结果和按局部行号计算的结果。读数取自项目附带的 PyTorch 实验。</p>
        <label>记录来源　<select data-t-device><option value="cpu">CPU</option><option value="mps">Apple GPU</option></select></label>
        <div data-t-measured></div>
        <p>这里对照的是因果条件。设备记录没有指定分块尺寸和访问顺序。表中只列第一分量，实验程序逐项核对所有分量。</p>
      </section>
      <details class="j-panel" data-t-scale>
        <summary>探究　从 4 行到 8 192 行</summary>
        <p>单独考察无前缀的单头预填充。把整幅方图沿主对角线对折。对角块以外的矩形，哪一半可以略去？</p>
        <div class="t-size-fields">${['length','side'].map((key,i)=>`<label>${i?'方块边长 B':'序列长度 N'}
          <select data-t-size="${key}">${[...new Set(d.sizes.map(x=>x[key]))].map(v=>`<option ${v===(i?64:8192)?'selected':''}>${v}</option>`).join('')}</select></label>`).join('')}</div>
        <div class="t-size-info" aria-live="polite"></div>
        <p class="j-muted">边界只统计表内的格子。容量只计分数，未统计各头、输入输出、累加量和并发实例的总占用。</p>
      </details>
      <details class="t-manual j-panel"><summary>实验步骤与 15 分钟编程练习</summary><div class="a-text j-text">${d.manual}</div></details>
      <div class="j-actions">${Object.entries(files).map(([path,title])=>`<button data-t-src="${path}">${title}</button>`).join('')}</div>
      <label for="t-note"><strong>学习记录</strong>　有前缀时，怎样从局部行号确定最后一个可见键？</label>
      <textarea maxlength="3000" id="t-note" data-t-notes></textarea>
      <a class="j-next" href="#c05s1">实验第 05 课　工具返回后的前缀复用 →</a>`
    const get=q=>root.querySelector(q)
    const keys=Array.from(root.querySelectorAll('[data-t-key]'))
    for(const b of keys)b.onclick=()=>{
      b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')!=='true')
      get('[data-t-feedback]').textContent=''
    }
    get('[data-t-try]').onclick=()=>{
      for(const b of keys)b.setAttribute('aria-pressed','false')
      get('[data-t-feedback]').textContent=''
    }
    get('[data-t-check]').onclick=()=>{
      const selected=keys.map(b=>b.getAttribute('aria-pressed')==='true')
      get('[data-t-feedback]').textContent=selected[3]?'再想一想。第 0 行代表位置 2。键 3 在它之前还是之后？':
        selected.slice(0,3).every(Boolean)?'正确。原位置是 2 + 0 = 2，键 0、1、2 均可见。':
          '再想一想。两项旧键仍能使用，当前位置自己的键也要计入。'
    }
    const note=get('[data-t-notes]')
    note.value=axes.notes.tiles||''
    note.oninput=()=>{
      if(note.value.trim())axes.notes.tiles=note.value
      else delete axes.notes.tiles
      save()
    }
    for(const b of root.querySelectorAll('[data-t-src]'))b.onclick=()=>source(b.dataset.tSrc)
    function sizes(){
      const n=+get('[data-t-size=length]').value,b=+get('[data-t-size=side]').value
      const a=d.sizes.find(x=>x.length===n&&x.side===b)
      const show=x=>x.toLocaleString('en-US')
      const bytes=x=>x%1048576===0?x/1048576+' MiB':x%1024===0?x/1024+' KiB':show(x)+' B'
      get('.t-size-info').innerHTML=`<p>全表 ${show(a.dense)} 格。访问 <b data-t-stat="visited">${show(a.visited)}</b> 块，共计算 <b data-t-stat="computed">${show(a.computed)}</b> 格，允许参与归一化的有 <b data-t-stat="pairs">${show(a.pairs)}</b> 格。</p>
        <table class="t-state"><thead><tr><th>分数精度</th><th>整张表</th><th>最大单块</th></tr></thead><tbody>
        ${[2,4].map(v=>`<tr><th>FP${8*v}</th><td>${bytes(v*a.dense)}</td><td>${bytes(v*a.max_tile)}</td></tr>`).join('')}</tbody></table>
        <p>对角块共有 ${show(2*a.computed-a.dense)} 格。将它与全表格数相加，再除以 2，所得结果与实际计算的格数相等吗？</p>
        <pre>python -m turnlab.tiles --scale ${n} ${b}</pre>`
    }
    for(const x of root.querySelectorAll('[data-t-size]'))x.onchange=sizes
    sizes()
    function measured(){
      const device=get('[data-t-device]').value,record=d.devices[device],a=record.results[s.prefix]
      const n=x=>Number(x.toFixed(5))
      get('[data-t-measured]').innerHTML=`<p>${record.hardware} · PyTorch ${record.version} · FP32</p>`
        +table(['原位置','整表','原位置掩码','左上对齐'],a.square.map((x,i)=>[s.prefix+i,n(x),n(a.offset[i]),n(a.upper_left[i])]))
        +`<p class="j-muted">P = ${s.prefix}。小数至多保留五位。${s.prefix?'本例左上对齐漏掉了已允许的键。':'没有前缀时两种掩码重合。'}</p>
          <pre>python -m turnlab.sdpa --read examples/sdpa-${device}.json</pre>`
    }

    function draw(){
      const list=blocks(s)
      s.step=Math.min(list.length-1,s.step)
      const b=list[s.step]
      get('[data-t-prev]').disabled=s.step===0
      get('[data-t-next]').disabled=s.step===list.length-1
      get('[data-t-step]').textContent=(s.step+1)+'/'+list.length
      get('[data-t-rule]').textContent=s.wrong&&s.prefix?'对照　“漏”表示按局部行号错误排除的键。':'当前块用深色标出。第 i 行在原序列中的位置是 '+s.prefix+' + i。'
      const panel=get('[data-t-panel]')
      panel.dataset.block=[b.i,b.end,b.j,b.limit,b.valid].join(',')
      panel.innerHTML=grid(s,list,b)+`<div>${b.valid?'本块计算 '+b.size+' 格，参与 '+b.valid+' 格。':'本块没有可见键，整块略去。'}</div>`
      const row=i=>d.traces[[i+(s.wrong?0:s.prefix),s.cols,s.reverse].join('-')]
      const active=seq(b.end-b.i).map(n=>row(n+b.i).find(x=>x.j0===b.j))
      get('[data-t-states]').innerHTML=`<table class="t-state"><thead><tr><th>位置</th><th>m</th><th>z</th><th>a</th><th>a/z</th></tr></thead><tbody>
        ${active.map((x,n)=>`<tr data-t-i="${b.i+n}" data-state="${x.after?x.after.join(','):''}"><th>${b.i+s.prefix+n}</th>
          ${(x.after||['—','—','—']).map(t=>`<td>${t}</td>`).join('')}<td>${x.y??'—'}</td></tr>`).join('')}</tbody></table>`
      get('[data-t-explain]').innerHTML=active.map((x,n)=>`<div>${calculation(b.i+s.prefix+n,x)}</div>`).join('')
      const computed=list.reduce((a,t)=>a+(t.valid?t.size:0),0),pairs=list.reduce((a,t)=>a+t.valid,0)
      get('[data-t-count]').innerHTML=`共 ${4*(4-s.prefix)} 格，求出 <b data-t-computed>${computed}</b> 个分数，按所选条件保留 <b data-t-pairs>${pairs}</b> 格。`
      get('[data-t-output]').textContent=seq(4-s.prefix).map(i=>row(i).at(-1).y).join('、')
      const expected=seq(4-s.prefix).map(i=>d.traces[(i+s.prefix)+'-4-0'][0].y)
      get('[data-t-compare]').textContent=s.prefix&&s.wrong?'按原位置应为 '+expected.join('、')+'。每行漏掉了 '+s.prefix+' 个键。':'与完整计算的最后 '+expected.length+' 行一致。'
      get('[data-t-command]').textContent=`python -m turnlab.tiles --prefix ${s.prefix} --rows ${s.rows} --cols ${s.cols}${s.reverse?' --reverse':''}${s.wrong?' --wrong':''}`
    }
    function setup(){
      for(const k in fields)get('[data-t-field='+k+']').value=s[k]
      draw();measured()
    }
    for(const k in fields)get('[data-t-field='+k+']').onchange=e=>{
      s[k]=Number(e.target.value);s.step=0;draw();if(k==='prefix')measured();save()
    }
    for(const [name,values] of Object.entries({reset:{},resume:{prefix:2},empty:{prefix:1,reverse:1}}))
      get('[data-t-'+name+']').onclick=()=>{Object.assign(s,defaults,values);setup();save()}
    get('[data-t-prev]').onclick=()=>{s.step--;draw();save()}
    get('[data-t-next]').onclick=()=>{s.step++;draw();save()}
    get('[data-t-device]').onchange=measured
    setup()
  }
  return {clean,mount}
})()
