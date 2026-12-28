// A fixed pair of vectors isolates the position term. The second experiment
// reuses real prefix entries and lets the hidden states change in both layers.
const Position=(()=>{
  'use strict'
  const pages={'position-read':'课文',position:'作图','position-lab':'模型','position-run':'实验'}
  const omega=[Math.PI/2,1,.1,.01,.001]
  const labels=['π/2（直角）','1','0.1','0.01','0.001']
  const defaults={r:3,j:1,n:1,f:0,k:0,shift:0,reuse:4,page:4,pos:13}
  const count=n=>Array.from({length:n},(_,i)=>i)
  const num=x=>Math.abs(x)<1e-12?'0':String(+x.toPrecision(7)).replace('-','−')
  const errorText=x=>x!==0&&x<1e-4?x.toExponential(2):String(+x.toPrecision(6))
  const angle=(i,f)=>!i?'0':f?num(i*omega[f]):(i<0?'−':'')+(Math.abs(i)===1?'':Math.abs(i))+'π/2'
  const keyName=k=>k?'(0, 1)':'(1, 0)'
  const methods={full:'全量',resume:'正确续算',shift:'全部加 7',reset:'后缀归零'}
  function clean(raw){
    const s={...defaults,notes:{}}
    for(const [k,max] of Object.entries({r:6,j:3,f:4,k:1,shift:1,pos:31,page:8})){
      const v=raw?.[k]
      if(Number.isInteger(v)&&v>=(k==='page'?2:0)&&v<=max)s[k]=v
    }
    if(Number.isInteger(raw?.n)&&raw.n>=0&&raw.n<=s.r+s.j)s.n=raw.n
    else s.n=Math.min(s.n,s.r+s.j)
    if(raw?.reuse===2)s.reuse=2
    for(const id of ['circle','model']){
      const note=raw?.notes?.[id]
      if(typeof note==='string'&&note.trim())s.notes[id]=note.slice(0,3000)
    }
    return s
  }
  function report(s){
    const rows=[]
    for(const [name,t] of [['circle','作图与推导'],['model','双层模型实验']])
      if(s.notes[name])rows.push('','### '+t,'',s.notes[name],'')
    return rows.length?['','## 从平面旋转到相对位置',...rows]:[]
  }
  function options(v){
    return v.map(([value,label])=>`<option value="${value}">${label}</option>`).join('')
  }
  function field(name,label,v){
    return `<label>${label}<select id="ro-${name}">${options(v)}</select></label>`
  }
  const integers=(n,first=0)=>count(n).map(i=>[first+i,first+i])
  function note(root,s,id,save){
    const box=root.querySelector('#ro-note')
    box.value=s.notes[id]||''
    box.oninput=()=>{
      if(box.value.trim())s.notes[id]=box.value
      else delete s.notes[id]
      save()
    }
  }
  function bind(root,s,keys,draw,save){
    for(const name of keys){
      root.querySelector('#ro-'+name).onchange=e=>{
        s[name]=+e.currentTarget.value
        s.n=Math.min(s.n,s.r+s.j)
        draw();save()
      }
    }
    const refresh=()=>keys.forEach(name=>root.querySelector('#ro-'+name).value=s[name])
    return refresh
  }
  function pair(s,m,n){
    const q=m*omega[s.f],k=n*omega[s.f]+s.k*Math.PI/2
    const x=Math.cos(q),y=Math.sin(q),u=Math.cos(k),v=Math.sin(k)
    return {m,n,x,y,u,v,dot:x*u+y*v}
  }
  function wheel(s,name,a){
    const {m,n,x,y,u,v,dot}=a
    const label=`${name}，查询用位置 ${m}，键用位置 ${n}，点积 ${num(dot)}`
    // The y axis points up in the mathematical plane. Draw K as an open
    // circle so that both endpoint markers remain visible when Q and K agree.
    return `<div data-dot="${dot}" data-q="${m}" data-k="${n}">
      <b>${name}</b>
      <svg role="img" aria-label="${label}" viewBox="-82 -82 164 164">
        <g fill="none" stroke="currentColor" opacity=".36"><circle r="57"/>
        <path d="M-72 0 H72 l-5 -3 m5 3 l-5 3 M0 72 V-72 l-3 5 m3 -5 l3 5"/></g>
        <g font-size="13" font-style="italic" fill="currentColor"><text x="69" y="15">x</text><text x="8" y="-66">y</text></g>
        <g transform="scale(1 -1)" fill="none" stroke-linecap="round">
          <line class="ro-q" x2="${57*x}" y2="${57*y}" stroke-width="3.5"/>
          <line class="ro-k" x2="${57*u}" y2="${57*v}" stroke-width="2.6" stroke-dasharray="4 5"/>
          <circle class="ro-q" cx="${57*x}" cy="${57*y}" r="3.3" fill="currentColor"/>
          <circle class="ro-k" cx="${57*u}" cy="${57*v}" r="7" stroke-width="2.8"/>
          <circle r="2" fill="currentColor"/>
        </g>
      </svg>
      <span>位置差　${n} − ${m} = ${num(n-m)}</span>
      <strong>内积　${num(dot)}</strong>
    </div>`
  }
  function geometry(root,{state:s,save,table}){
    root.innerHTML=`<p class="j-intro">保存了前 3 个位置的键。接着计算位置 3、4。若把两个新位置编成 0、1，位置 4 的查询与哪些键的内积会改变？</p>
      <div class="ro-fields">${field('r','复用长度 R',integers(7))}${field('j','后缀下标 j',integers(4))}
      ${field('f','每步转角 ω（弧度）',labels.map((v,i)=>[i,v]))}${field('k','旋转前的键',[[0,keyName(0)],[1,keyName(1)]])}</div>
      <p class="ro-query"></p>
      <div class="ro-strip" role="group" aria-label="选择要比较的键"></div>
      <div class="ro-switch"><button data-ro-shift="0">仅后缀从零起</button><button data-ro-shift="1">全部加 7</button></div>
      <div class="ro-legend"><span class="ro-q">● 查询</span><span class="ro-k">◯ 键</span><span>旋转前 q = (1, 0)</span></div>
      <div class="ro-wheels"></div>
      <p class="ro-feedback j-box" aria-live="polite"></p>
      <details><summary>核算向量的两个分量</summary><div class="ro-calc"></div></details>
      <details><summary>逐个检查所有可见键</summary><div class="ro-all"></div></details>
      <div class="j-actions"><button data-ro-set="book">恢复例 4</button><button data-ro-set="turn">转一整周</button><button data-ro-set="rad">改用 1 弧度</button></div>
      <p class="j-muted">教学图先取每步转一个直角。双层模型的头维度为 8，四对相邻分量每步分别转 1、0.1、0.01、0.001 弧度。两图只比较一对分量的贡献，未除以头维度的平方根。</p>
      <h2>思考与讨论</h2>
      <p>将 R 设为 4，先试每步转一个直角，再试每步转 1 弧度。旧键 0 能否在两次检验中都揭示后缀编号的错误？</p>
      <label for="ro-note">作图笔记</label><textarea id="ro-note" maxlength="3000" rows="3" placeholder="写出两次的位置差与内积，用转角解释。"></textarea>
      <details><summary>核对分析</summary><p>后缀归零使位置差增加 4。每步转一个直角时，恰好多转一周。改用 1 弧度，取 j = 0，旋转前 q = k = (1, 0)，正确值是 cos 4，错误值是 1。</p></details>
      <a class="j-next" href="#position-lab">用双层模型检验这条规律 →</a>`
    const el=x=>root.querySelector(x)
    const changed=(a,b)=>Math.abs(a.dot-b.dot)>1e-12
    const refresh=bind(root,s,['r','j','f','k'],draw,save)
    function draw(){
      refresh()
      const m=s.r+s.j,old=s.n<s.r
      const index=i=>s.shift?i+7:i<s.r?i:i-s.r
      const rows=count(m+1).map(i=>[pair(s,m,i),pair(s,index(m),index(i))])
      const [a,b]=rows[s.n]
      const title=s.shift?'全部加 7':'后缀归零'
      el('.ro-query').innerHTML=`查询位置 <b>m = ${s.r} + ${s.j} = ${m}</b>。点选一个键。`
      const strip=el('.ro-strip')
      if(strip.childElementCount!==m+1){
        strip.innerHTML=count(m+1).map(i=>`<button data-ro-key="${i}"><small></small>${i}</button>`).join('')
        for(const btn of strip.children)btn.onclick=()=>{s.n=+btn.dataset.roKey;draw();save()}
      }
      Array.from(strip.children).forEach((btn,i)=>{
        btn.querySelector('small').textContent=i<s.r?'旧':'新'
        btn.setAttribute('aria-pressed',String(i===s.n))
      })
      for(const btn of root.querySelectorAll('[data-ro-shift]')){
        btn.setAttribute('aria-pressed',String(s.shift===+btn.dataset.roShift))
        btn.onclick=()=>{s.shift=+btn.dataset.roShift;draw();save()}
      }
      el('.ro-wheels').innerHTML=wheel(s,'原序列',a)+wheel(s,title,b)
      const explanation=s.shift?'两支向量都多转了 7ω，位置差和内积保持不变。':
        !s.r?'没有已保存的键，后缀下标就是序列位置。':
        !old?'新键和查询都少转了 Rω。两者的位置差不变，内积也不变。':
        changed(a,b)?'查询少转了 Rω，旧键的方向不变，内积随之改变。':
        !s.f&&s.r===4?'查询少转了整整一周。编号有误，内积却没有变化。':
        '位置差已经改变，但两向量夹角的余弦相同。可换一个键再试。'
      el('.ro-feedback').innerHTML=`<b>${old?'旧':'新'}键 ${s.n}</b>　${explanation}`
      el('.ro-calc').innerHTML=`<p>对向量 (a, b) 逆时针旋转 θ，得 (a cos θ − b sin θ, a sin θ + b cos θ)。两向量对应分量相乘再相加。</p>`+
        table(['计算','原序列',title],[
          ['查询转角',angle(a.m,s.f),angle(b.m,s.f)],['键转角',angle(a.n,s.f),angle(b.n,s.f)],
          ...['x','y','u','v'].map((key,i)=>[['查询 x','查询 y','键 x','键 y'][i],num(a[key]),num(b[key])]),
          ['内积',num(a.dot),num(b.dot)]])+'<p class="j-muted">转角单位为弧度。表中最多保留七位有效数字，绝对值小于 10⁻¹² 时显示为 0。计算时使用未舍入的数。</p>'
      el('.ro-all').innerHTML=table(['键','原序列',title,'比较'],rows.map(([u,v],i)=>[
        (i<s.r?'旧 ':'新 ')+i,num(u.dot),num(v.dot),changed(u,v)?'改变':'相同']))
    }
    for(const btn of root.querySelectorAll('[data-ro-set]'))btn.onclick=()=>{
      const kind=btn.dataset.roSet
      Object.assign(s,{k:0,shift:0},kind==='book'?{r:3,j:1,n:1,f:0}:{r:4,j:0,n:0,f:+(kind==='rad')})
      draw();save()
    }
    note(root,s,'circle',save)
    draw()
  }

  function compare(values,reference){
    const delta=values.map((x,i)=>Math.abs(x-reference[i]))
    const failed=delta.flatMap((x,i)=>x>3e-5+3e-5*Math.abs(reference[i])?[i]:[])
    return {failed,max:Math.max(...delta)}
  }
  function normalize(row){
    const peak=Math.max(...row.dots)
    const weights=row.dots.map(x=>Math.exp((x-peak)/Math.sqrt(8)))
    const mass=weights.reduce((a,b)=>a+b)
    return weights.map(x=>x/mass)
  }
  function token(id){
    return ({32:'页长',33:'位置',34:'求',35:'止'})[id]??(id<32?String(id):'〈'+id+'〉')
  }
  function model(root,data,{state:s,save,table}){
    const infer=PageNet.load(data.weights.blobs)
    const evaluate=(p,t,r)=>infer.comparePositions([32,p,33,t,34],r)
    const formats=Object.keys(methods)
    const ref=data.position.record.groups
    root.innerHTML=`<p class="j-intro">同一道题，用四种方法计算第一个输出词元。选择相同的词元，能否证明缓存续算正确？</p>
      <div class="ro-fields ro-three">${field('page','题面页长',integers(7,2))}${field('pos','题面位置',integers(32))}${field('reuse','复用长度 R',[[4,4],[2,2]])}</div>
      <div class="ro-presets j-actions"><button data-ro-case="4,4">例一　复用 4 项</button><button data-ro-case="4,2">只复用 2 项</button><button data-ro-case="2,2">例二　换题面</button></div>
      <div class="ro-ids"></div>
      <div class="ro-results" aria-live="polite"></div>
      <details><summary>第一层　哪几个内积变了？</summary><div class="ro-dots"></div></details>
      <details><summary>内积不变，权重也不变吗？</summary><div class="ro-mass"></div></details>
      <details><summary>末层　比较所有 64 个词表分数</summary><div class="ro-logits"></div></details>
      <details><summary>实验条件与数值精度</summary><p>全量一组从头计算。其余三组各复用 R 个位置。全部加 7 时，先按新编号计算前缀。后缀归零时，保留原有的键，只把后缀中的查询与键从零重新编号。四组输入与可见范围完全相同。</p>
      <p>本页按第 05 课的计算顺序使用内置权重。浏览器采用双精度，缓存为按位置排列的数组。工程中的 NumPy 实验采用 FP32，将缓存装入一页，页容量恰为 R，独立于题面的除数。比较采用未舍入的分数。全量分数为 x，待测值为 y，满足下式时判为相符。</p>
      <p class="j-eq">|y − x| ≤ 0.00003 + 0.00003 × |x|</p></details>
      <h2>换一组题再检验</h2>
      <p>取 7 种题面页长，每种各有 32 个位置。先按 R = 4 做 224 题，再按 R = 2 复算同一批题。每次只生成第一项。这里比较的是同一模型的两次计算，答题正误另见<a href="#weights">权重实验</a>。</p>
      <div class="j-actions"><button class="j-primary" id="ro-start">比较两组 224 题</button><output role="status"></output></div>
      <div class="ro-summary"></div>
      <label for="ro-note">模型实验笔记</label><textarea id="ro-note" maxlength="3000" rows="3" placeholder="记下一个首选词元相同、分数却超差的例子。"></textarea>
      <a class="j-next" href="#position-run">复核实验记录与程序 →</a>`
    const el=x=>root.querySelector(x)
    let stopped=false,results
    const refresh=bind(root,s,['page','pos','reuse'],draw,save)
    function detail(){
      const d=el('.ro-logits')
      if(!d.parentElement.open)return
      const f=results.full.logits
      d.innerHTML=table(['词元','全量','正确续算','全部加 7','后缀归零'],f.map((_,i)=>[token(i),...formats.map(k=>{
        const v=results[k].logits[i],bad=Math.abs(v-f[i])>3e-5+3e-5*Math.abs(f[i])
        return `<span data-ro-score="${v}"${bad?' class="j-bad"':''}>${v.toFixed(4)}${bad?'*':''}</span>`
      })]))+'<p class="j-muted">星号表示该项超出容差。各列保留四位小数。</p>'
    }
    function draw(){
      refresh()
      const {page:p,pos:t,reuse:r}=s
      results=evaluate(p,t,r)
      const {full,reset}=results
      const checks=formats.map(k=>compare(results[k].logits,full.logits))
      const ids=['页长',p,'位置',t,'求']
      el('.ro-ids').innerHTML=`<div>输入${ids.map((v,i)=>`<b class="${i<r?'ro-kept':''}">${v}</b>`).join('')}</div>`+
        [['原编号',i=>i],['加 7',i=>i+7],['归零',i=>i<r?i:i-r]].map(([title,f])=>
          `<div>${title}${ids.map((v,i)=>`<span class="${i===r?'ro-edge':''}">${f(i)}</span>`).join('')}</div>`).join('')+
        `<small>底色表示复用的前 ${r} 个位置，竖线标出后缀的起点。</small>`
      const out=el('.ro-results')
      out.innerHTML=table(['计算','首选','超差项数','最大绝对差'],formats.map((k,i)=>[
        methods[k],token(results[k].choice),i?checks[i].failed.length+' / 64':'—',i?errorText(checks[i].max):'—']))+
        `<p class="j-box">后缀归零后，${full.choice===reset.choice?'首选仍为 '+token(full.choice):'首选由 '+token(full.choice)+' 变为 '+token(reset.choice)}，${checks[3].failed.length} 个词表分数超出容差。</p>`
      el('.ro-dots').innerHTML=`<p>取第 0 个查询头，末项“求”与五个键依次作内积。表中未除以 √8。</p>`+
        table(['键','全量','正确续算','全部加 7','后缀归零'],ids.map((_,i)=>[(i<r?'旧 ':'新 ')+i,...formats.map(k=>
          `<span data-ro-dot="${results[k].dots[i]}">${results[k].dots[i].toFixed(3)}</span>`)]))+
        `<p>后 ${5-r} 个键随查询一起少转了 R 步，内积保持不变。前 ${r} 个旧键仍按原位置旋转。即使某项的内积没变，若别的项改变了归一化分母，它的权重也可能改变。</p>`
      const w=normalize(full),v=normalize(reset)
      el('.ro-mass').innerHTML=`<p>将第一层第 0 头的五个内积各除以 √8，分别取指数，再除以这五个指数的和。固定一个新键，比较分子和分母各发生了什么变化。</p>`+
        table(['键','全量权重','归零后权重'],ids.map((_,i)=>[(i<r?'旧 ':'新 ')+i,...[w[i],v[i]].map(x=>
          `<span data-ro-weight="${x}">${x.toExponential(4)}</span>`)]))+
        `<p>再取任意两个新键，将它们的权重相除。共同的分母约去以后，这个比值只由两项分数之差决定。${r===4?'此处只有一个新键。将 R 换成 2 后再检验。':'试用新键 2 和 3 验算。'}</p>`
      detail()
    }
    el('.ro-logits').parentElement.ontoggle=detail
    function choose(page,pos,reuse){
      Object.assign(s,{page,pos,reuse});draw();save()
    }
    for(const b of root.querySelectorAll('[data-ro-case]'))b.onclick=()=>{
      const [p,r]=b.dataset.roCase.split(',').map(Number)
      choose(p,13,r)
    }
    el('#ro-start').onclick=async()=>{
      const start=el('#ro-start'),out=el('output'),area=el('.ro-summary')
      start.disabled=true;area.replaceChildren()
      const same=[],stats=[]
      let done=0,agree=true
      try{
        for(const group of ref){
          const runs=[]
          for(let p=2;p<=8;p++){
            out.textContent=done+' / 448'
            await new Promise(resolve=>requestAnimationFrame(resolve))
            if(stopped)return
            for(let t=0;t<32;t++){
              const run=evaluate(p,t,group.reuse)
              if(run.reset.choice===run.full.choice&&compare(run.reset.logits,run.full.logits).failed.length)
                same.push([p,t,group.reuse])
              runs.push(run);done++
            }
          }
          for(const mode of formats.slice(1)){
            const count=fn=>runs.filter(x=>fn(x[mode],x.full)).length
            const a=count((v,f)=>!compare(v.logits,f.logits).failed.length)
            const b=count((v,f)=>v.choice===f.choice),c=count(v=>v.choice===35)
            const saved=group.stats[mode]
            if(a!==saved.passed||b!==saved.same||c!==saved.stop)agree=false
            stats.push([group.reuse,methods[mode],a,b,c])
          }
        }
        out.textContent=done+' / 448'
        area.innerHTML=table(['R','方法','分数通过','首选相同','首选为止'],stats)+
          `<p>各行分别统计 224 题。分数通过要求 64 项均满足容差。以上三列计数与随书 NumPy 记录${agree?'一致':'存在差异，请查阅实验手册'}。</p>
          <h3>首选相同，分数超差的 ${same.length} 例</h3>
          <p>点选一例，回到上表逐项比较。括号内依次为题面页长和题面位置。</p>
          <div class="ro-picks">${same.map(([p,t,r])=>`<button data-ro-pick="${p},${t},${r}">R=${r} (${p}, ${t})</button>`).join('')}</div>`
        for(const b of area.querySelectorAll('[data-ro-pick]'))b.onclick=()=>{
          choose(...b.dataset.roPick.split(',').map(Number))
          el('.ro-fields').scrollIntoView({block:'center'})
        }
      }finally{start.disabled=false}
    }
    note(root,s,'model',save)
    draw()
    return ()=>{stopped=true}
  }

  function mount(root,data,route,ctx){
    const {link,source}=ctx
    const files={'turnlab/position.py':'四组实验','turnlab/resume.py':'解码器','practice/tensor_starter.py':'张量练习',
      'practice/tensor_check.py':'检查程序','practice/tensor_solution.py':'参考实现'}
    root.innerHTML=`<article class="j-book ro-book">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 6、20 章　·　旋转位置编码</span></div>
      <h1>从平面旋转到相对位置</h1>
      <nav class="j-nav" aria-label="旋转位置编码">${Object.entries(pages).map(([url,t])=>`<a href="#${url}" ${url===route?'aria-current="page"':''}>${t}</a>`).join('')}</nav>
      <div class="ro-body"></div>
      <div class="j-refs">${link('ch6-2')}${link('ch20-5')}${link('c05s1')}${link('c11s6')}</div>
    </article>`
    const body=root.querySelector('.ro-body')
    if(route==='position')geometry(body,ctx)
    else if(route==='position-lab')return model(body,data,ctx)
    else{
      const reading=route==='position-read'
      body.innerHTML=`<div class="a-text j-text p-handout">${reading?data.position.text:data.position.manual}</div>`+
        (reading?'<a class="j-next" href="#position">画出查询和键的方向 →</a>':
          `<div class="j-actions">${Object.entries(files).map(([path,t])=>`<button data-ro-src="${path}">${t}</button>`).join('')}</div>`)
      for(const b of body.querySelectorAll('[data-ro-src]'))b.onclick=()=>source(b.dataset.roSrc)
    }
    return ()=>{}
  }
  return {matches:route=>Object.hasOwn(pages,route),clean,report,mount}
})()
