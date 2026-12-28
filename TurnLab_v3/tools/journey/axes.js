// The exact fractions are generated once, from the same input as practice.axes_check.
const Axes=(()=>{
  'use strict'
  const pages={'axes-read':'课文与练习',axes:'逐项演算','axes-check':'辨误与编程','axes-tiles':'分块注意力'}
  const modes={transpose:'漏写转置',late:'先归一化',interleave:'交错分组'}
  const matches=key=>Object.hasOwn(pages,key)
  const ids=[0,1,2,3]
  const initial={head:0,mask:2,t:1,d:0,mode:'transpose'}
  function clean(raw){
    const state={...initial,notes:{},tiles:Tiles.clean(raw?.tiles)}
    for(const id of ['head','t','d','mask']){
      if(ids.includes(raw?.[id])||id==='mask'&&raw?.mask===4)state[id]=raw[id]
    }
    if(typeof raw?.mode==='string'&&Object.hasOwn(modes,raw.mode))state.mode=raw.mode
    for(const [key,s] of Object.entries(raw?.notes||{}))
      if(key==='tiles'&&typeof s==='string'&&s.trim())state.notes.tiles=s.slice(0,3000)
      else if(/^[0-3]-[0-4]-(transpose|late|interleave)$/.test(key)&&typeof s==='string'&&s.trim())
        state.notes[key]=s.slice(0,3000)
    return state
  }
  const visible=row=>ids.filter(i=>row.weights[i]!=='0').join('、')
  const vector=xs=>'('+xs.join(', ')+')'
  function report(data,state){
    const lines=[]
    for(const [key,note] of Object.entries(state.notes)){
      if(key==='tiles')continue
      const [head,mask,mode]=key.split('-')
      const a=data.grid.correct[head][mask],b=data.grid[mode][head][mask]
      lines.push('','### 查询头 '+head+'　可见位置 '+visible(a)+'　'+modes[mode],'',
        '按定义所得 '+vector(a.out)+'，改动后为 '+vector(b.out)+'。','',note)
    }
    return (lines.length?['','## 从点积到分组查询',...lines,'']:[]).concat(
      state.notes.tiles?['','## 从一行到整幅注意力图','',state.notes.tiles,'']:[])
  }
  const fact=x=>Number(x)<0?'('+x+')':x
  const dot=(a,b)=>a.map((n,i)=>n+' × '+fact(b[i])).join(' + ')
  const choices=(name,label,values)=>`<div class="j-control" role="group" aria-label="${label}"><b>${label}</b>
      <div class="j-choices">${Object.entries(values).map(([k,v])=>`<button data-ax="${name}" data-pick="${k}">${v}</button>`).join('')}</div></div>`
  const controls=(data,check)=>`<div class="a-settings">
    ${choices('head','查询头号',ids)}
    <label><b>可见位置</b><select data-mask>${data.grid.correct[0].map((row,i)=>
      `<option value="${i}">${visible(row)}${i===2?'　例 1':i===4?'　练习 4':''}</option>`).join('')}</select></label>
    ${check?choices('mode','改变一步',modes):''}
    <div class="j-run"><span data-heading></span><button data-original>恢复例题</button></div></div>`
  function matrix(title,grid,axis,index,x,y){
    return `<div class="a-block"><b>${title}</b><table aria-label="${title}"><thead><tr><th>${y}＼${x}</th>${ids.map(j=>`<th scope="col">${j}</th>`).join('')}</tr></thead>
      <tbody>${grid.map((row,i)=>`<tr><th scope="row">${i}</th>${row.map((v,j)=>`<td class="${(axis==='row'?i:j)===index?'a-lit':''}">${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
  }
  const transpose=k=>ids.map(j=>k.map(row=>row[j]))
  const mark=(x,lit)=>lit?`<b class="a-ink">${x}</b>`:x
  const dataAt=(data,s,which='correct')=>data.grid[which][s.head][s.mask]
  const command=(data,s,mode='correct')=>{
    const [r,skip]=data.masks[s.mask]
    return `python -m turnlab.axes --head ${s.head} --through ${r}${skip===null?'':' --skip '+skip}${mode==='correct'?'':' --mode '+mode}`
  }
  function exercise(data){
    return `<p class="j-intro">原理篇第 6.2 节例 1 中，第三个位置的一个输出分量等于 5。由哪些数相乘、相加，能得到这个结果？</p>
      <div class="j-panel"><h2>一　由点积求分数</h2>
      ${controls(data,false)}
      <p class="j-muted">从 0 开始编号。每两个相邻的查询头共用一组键值。t 表示位置，d 表示分量。变更可见位置时，查询向量保持不变。</p>
      ${choices('t','考察键的位置 t',ids)}
      <div data-product aria-live="polite"></div></div>
      <div class="j-panel"><h2>二　求各位置的权重</h2>
      <p>设上一步所得的分数是 n × ln 2，则分数的指数为 2<sup>n</sup>。只把允许读取的项相加作为分母。</p>
      <div data-sum></div></div>
      <div class="j-panel"><h2>三　用权重求输出</h2>
      <p>让权重与值矩阵的某一列对应相乘，再把各项相加。先任选一列在纸上列式，再选择相应的分量核对。</p>
      ${choices('d','输出分量 d',ids)}
      <div data-value aria-live="polite"></div>
      <details><summary>在电脑上复算这一行</summary><p>在工程目录运行第一条命令，只需 Python 标准库。第二条命令使用 NumPy 核对全部算例。</p>
        <pre tabindex="0"><code data-command></code></pre>
        <div class="j-actions"><button data-axes-src="turnlab/axes.py">分数计算程序</button><button data-axes-src="turnlab/attention.py">分组与分页程序</button></div></details></div>
      <a href="#axes-check" class="j-next">矩阵的形状相同，计算就正确吗？ →</a>`
  }
  function compute(root,data,s,table){
    const row=dataAt(data,s), k=data.k[row.kv], v=data.v[row.kv], u=data.u[s.head]
    const {head,t,d}=s, n=row.powers[t], key=k[t]
    const power=n===0?'0':n===1?'ln 2':n+' × ln 2'
    const tag='₀₁'[row.kv]
    root.querySelector('[data-product]').innerHTML=`
      <div class="a-pair">${matrix('键矩阵 K'+tag,k,'row',t,'d','t')}
        ${matrix('转置 K'+tag+'ᵀ',transpose(k),'col',t,'t','d')}</div>
      <p class="a-caption">图 1　原表第 ${t} 行对应转置表第 ${t} 列，分量次序保持不变。</p>
      <p>查询头 ${head} 的向量是 2 ln 2 × ${vector(u)}。取图中标出的四个数，与括号内的数求点积。</p>
      <div class="j-box"><span data-dot>${dot(u,key)} = ${n}</span><br>再乘 2 ln 2，除以 √4，得分数 <b>${power}</b>。</div>
      <p class="j-muted">${row.weights[t]==='0'?'这个位置被遮挡。这里列出分数只为比较，计算权重时须排除这一项。':'这个位置可见，分数的指数为 '+row.raw[t]+'。'}</p>`
    const selected=ids.filter(i=>row.weights[i]!=='0')
    root.querySelector('[data-sum]').innerHTML=`
      ${table(['位置','n','指数','计入分母','权重'],ids.map(i=>[i,row.powers[i],row.raw[i],row.weights[i]==='0'?'排除':row.raw[i],row.weights[i]].map(x=>mark(x,t===i))))}
      <div class="j-box">分母为 ${selected.map(i=>row.raw[i]).join(' + ')}${selected.length===1?'':' = '+row.denom}。<br>权重行是 <b data-w>${vector(row.weights)}</b>，各项之和为 1。</div>`
    const col=v.map(row=>row[d])
    root.querySelector('[data-value]').innerHTML=`
      <div class="a-pair a-value"><div class="a-block"><b>权重行</b><div class="a-weights">${row.weights.map(x=>`<span>${x}</span>`).join('')}</div></div>
      ${matrix('值矩阵 V'+tag,v,'col',d,'d','t')}</div>
      <p class="a-caption">图 2　从上到下读第 ${d} 列。被遮挡的位置权重为 0。</p>
      <div class="j-box">${dot(row.weights,col)} = <b data-component>${row.out[d]}</b></div>
      <p>输出向量为 <b data-vector>${vector(row.out)}</b>。</p>
      <p class="j-muted">求分数时沿分量 d 求和，求输出时沿位置 t 求和。两次相乘所取的列各表示什么？</p>`
    root.querySelector('[data-command]').textContent=command(data,s)+'\npython -m turnlab.axes --verify'
  }

  const key=s=>[s.head,s.mask,s.mode].join('-')
  function diagnostic(data){
    return `<p class="j-intro">两段程序都得到四个数。若只比较第一个数，能否发现它们的差别？</p>
    <div class="j-panel"><h2>一　对照两种算法</h2>
      ${controls(data,true)}
      <div data-question></div>
      <fieldset class="a-quiz"><legend>在这个算例中，最先出现差异的量是什么？</legend>
        ${['键值头号','缩放后的分数','归一化分母','以上各量均相同'].map((x,i)=>`<button data-guess="${i}">${x}</button>`).join('')}
      </fieldset>
      <div data-reason aria-live="polite"></div>
      <details data-show><summary>核对逐项计算和各列的结果</summary><div data-proof></div></details>
    </div>
    <div class="j-panel"><h2>二　设计检验用的输入</h2>
      <p>恢复例题，分别试验三种改动。选择「交错分组」时先看头 0，再看头 1。说明仅用头 0 检验分组规则有什么不足。</p>
      <label for="a-note"><strong>实验记录</strong>　<small data-setting></small></label>
      <textarea id="a-note" rows="4" maxlength="3000" placeholder="写出一个能发现错误的输入，并说明比较哪一个量。"></textarea>
      <p class="j-muted">各组条件分开记录。可随笔记或复盘导出。</p>
      <details><summary>在电脑上复算两种结果</summary><pre tabindex="0"><code data-command></code></pre></details>
    </div>
    <div class="j-panel"><h2>三　编程练习</h2>
      <p>给定一个位置的查询、全部键值和位置的有效标记，求各查询头的输出。若当前查询位置无效，规定全部输出为零。若查询有效，只允许读取不晚于它的有效位置。</p>
      <p>在 <code>practice/axes_starter.py</code> 中完成 <code>grouped</code>。先写出两次矩阵乘法各自的形状，再用 NumPy 实现，保持输入不变。同组的查询头要共用一份键值数据。</p>
      <div class="j-actions"><button data-axes-src="practice/axes_starter.py">题目与接口</button><button data-axes-src="practice/axes_check.py">检验程序</button></div>
      <pre tabindex="0"><code>python -m practice.axes_check
python -m practice.axes_check --hint 1</code></pre>
      <details><summary>核对参考实现</summary>
        <p>将查询的头轴拆成键值头号和组内编号。计算分数时交换键的最后两个轴。归一化前排除无效位置，沿位置轴求权重。用权重右乘值矩阵，最后合并两个头轴。</p>
        <pre tabindex="0"><code>python -m practice.axes_check --solution</code></pre>
        <button data-axes-src="practice/axes_solution.py">阅读参考实现</button>
        <p>逐项核对输出可以发现许多计算错误。是否复制了整份键值数组，还须检查代码及内存分配。</p>
      </details>
    </div>
    <a class="j-next" href="#c01s1">返回实验第 01 课　分组查询与在线归一化 →</a>`
  }
  function compare(root,data,s,table){
    const a=dataAt(data,s), b=dataAt(data,s,s.mode)
    const options={
      transpose:'甲按 qKᵀ 计算。乙漏写转置，算成 qK。两者都除以 √4，再按相同的可见范围归一化。',
      late:'甲只用可见位置的指数之和作分母。乙先对全部位置归一化，再把不可见位置的权重置零，未重新归一化。',
      interleave:'甲让头 0、1 共用第一组键值，头 2、3 共用第二组。乙让头 0、2 共用第一组，头 1、3 共用第二组。'
    }
    const answer=a.kv!==b.kv?0:a.powers.some((v,i)=>v!==b.powers[i])?1:a.denom!==b.denom?2:3
    root.querySelector('[data-question]').innerHTML=`<p>${options[s.mode]}</p>`
    const reason=root.querySelector('[data-reason]')
    reason.textContent=''
    const fold=root.querySelector('[data-show]')
    fold.open=false
    const comment=[
      `甲读取键值头 ${a.kv}，乙读取键值头 ${b.kv}。此后两者使用的键和值都可能不同。`,
      `两种算法都读取键值头 ${a.kv}。甲依次取 K 的行，乙依次取 K 的列。把分数除以 ln 2，分别得到 ${vector(a.powers)} 和 ${vector(b.powers)}。`,
      `分数相同。甲的分母为 ${a.denom}，乙的分母为 ${b.denom}。乙最终使用的权重之和为 ${b.total}。`,
      s.mode==='interleave'?'按两种方法分组，这个头使用同一组键值。改用查询头 1 或 2 再试。':
        s.mode==='late'?'全部位置均可见，两种算法的分母相同。把可见位置改为 0、1、2 再试。':
        '对这组输入，两种乘法所得的分数碰巧相同。应当换一组输入继续检验。'
    ][answer]
    for(const button of root.querySelectorAll('[data-guess]')){
      button.setAttribute('aria-pressed','false')
      button.onclick=()=>{
        for(const item of root.querySelectorAll('[data-guess]'))item.setAttribute('aria-pressed',String(item===button))
        const ok=Number(button.dataset.guess)===answer
        reason.innerHTML=`<p class="j-box" data-correct="${ok}"><b>${ok?'判断正确。':'请再核对。'}</b>${comment}</p>`
        if(ok)fold.open=true
      }
    }
    const changed=a.out.map((v,i)=>v!==b.out[i]?i:null).filter(i=>i!==null)
    const special=s.mode==='transpose'&&s.mask===2&&s.head===0
    const calc=(x,k)=>k==='kv'?x.kv:k==='powers'?vector(x.powers):k==='weights'?vector(x.weights):x[k]
    const rows=[['kv','键值头'],['powers','分数 ÷ ln 2'],['denom','分母'],['weights','权重'],['total','权重和']].map(([k,label])=>[label,calc(a,k),calc(b,k)])
    const k=data.k[a.kv], u=data.u[s.head]
    const diff=ids.find(i=>a.powers[i]!==b.powers[i])
    let trace=''
    if(s.mode==='transpose'&&diff!==undefined)trace=`
      <p>比较第 ${diff} 项（单位为 ln 2）。甲用第 ${diff} 行，乙用第 ${diff} 列。下表标出两次所取的数。</p>
      <div class="a-pair">${matrix('甲　取 K 的行',k,'row',diff,'d','t')+matrix('乙　取 K 的列',k,'col',diff,'d','t')}</div>
      <p class="j-box">甲　${dot(u,k[diff])} = ${a.powers[diff]}<br>乙　${dot(u,transpose(k)[diff])} = ${b.powers[diff]}</p>`
    root.querySelector('[data-proof]').innerHTML=`${trace}
      <div class="a-comparison">${table(['计算过程','甲','乙'],rows)}</div>
      <div data-results>${table(['输出分量','甲','乙','比较'],ids.map(i=>[i,a.out[i],b.out[i],mark(changed.includes(i)?'不同':'相同',changed.includes(i))]))}</div>
      <p>${changed.length?'不同的分量编号为 '+changed.join('、')+'。':'本次四个分量都相同。其他输入仍须检验。'}</p>
      ${special?'<p class="j-box">分量 0 的三个值为 2、5、8。首尾两项分别比 5 小 3 和大 3。两种权重下，首尾两项都恰好等权，偏差相抵，平均值都是 5。分量 1 的三个值是 4、0、5，此时两个结果分别为 9/4 和 18/5。</p>':''}`
    root.querySelector('[data-setting]').textContent=`头 ${s.head}　可见 ${visible(a)}　${modes[s.mode]}`
    root.querySelector('#a-note').value=s.notes[key(s)]||''
    root.querySelector('[data-command]').textContent=command(data,s)+'\n'+command(data,s,s.mode)
  }

  function mount(root,{axes:data,primer,tiled},page,{state:s,save,source,table,link}){
    const check=page==='axes-check',tile=page==='axes-tiles'
    root.innerHTML=`<div class="j-book a-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>数学准备　 /　 实验 01</span></div>
      <h1>${tile?'从一行到整幅注意力图':'从点积到分组查询'}</h1>
      <nav class="j-nav" aria-label="分组查询">${Object.entries(pages).map(([url,name])=>`<a href="#${url}" ${url===page?'aria-current="page"':''}>${name}</a>`).join('')}</nav>
      ${page==='axes-read'?`<div class="j-panel j-text a-text">${primer}</div><a class="j-next" href="#axes">逐项计算例 1 的四个分量 →</a>`:tile?'<div data-t-root></div>':check?diagnostic(data):exercise(data)}
      <div class="j-refs">${tile?link('ch6-4')+link('c05s1')+link('c01s2'):''}${link('ch3-1')}${link('ch6-2')}${link('c01s1')}<a href="#journey-math">分块在线归一化</a></div>
      </div>`
    if(page==='axes-read')return ()=>{}
    if(tile){
      Tiles.mount(root.querySelector('[data-t-root]'),tiled,s,save,source,table)
      return ()=>{}
    }
    const mask=root.querySelector('[data-mask]')
    function draw(){
      mask.value=String(s.mask)
      for(const b of root.querySelectorAll('button[data-ax]'))
        b.setAttribute('aria-pressed',String(s[b.dataset.ax])===b.dataset.pick?'true':'false')
      root.querySelector('[data-heading]').textContent=`${s.head} = 2 × ${Math.floor(s.head/2)} + ${s.head%2}　按定义用键值头 ${Math.floor(s.head/2)}`
      if(check)compare(root,data,s,table)
      else compute(root,data,s,table)
    }
    for(const b of root.querySelectorAll('[data-ax]'))b.onclick=()=>{
      const k=b.dataset.ax
      s[k]=k==='mode'?b.dataset.pick:Number(b.dataset.pick)
      save();draw()
    }
    for(const b of root.querySelectorAll('[data-axes-src]'))b.onclick=()=>source(b.dataset.axesSrc)
    if(check){
      const note=root.querySelector('#a-note')
      note.oninput=()=>{
        if(note.value.trim())s.notes[key(s)]=note.value
        else delete s.notes[key(s)]
        save()
      }
    }
    mask.onchange=()=>{s.mask=Number(mask.value);save();draw()}
    root.querySelector('[data-original]').onclick=()=>{Object.assign(s,initial);save();draw()}
    draw()
    return ()=>{}
  }
  return {matches,clean,mount,report}
})();

