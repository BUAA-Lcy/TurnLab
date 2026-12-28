// The same FP32 checkpoint is embedded in the two offline editions.
// The answer key is used for comparison only, never as a decoding input.
const Weights=(()=>{
  'use strict'
  const files={'turnlab/page_task.py':'题目和词表','turnlab/checkpoint.py':'读取权重',
    'turnlab/page_train.py':'训练程序','turnlab/page_eval.py':'核对生成结果',
    'turnlab/page_device.py':'设备对照','practice/greedy_starter.py':'作答模板',
    'practice/greedy_check.py':'判题程序','practice/greedy_solution.py':'参考解'}
  const token=i=>({32:'页长',33:'位置',34:'求',35:'止'})[i]??(i<32?String(i):'〈'+i+'〉')
  const nums=(len,start=0)=>Array.from({length:len},(_,i)=>start+i)
  const key=(p,i)=>p+'-'+i
  const pages=nums(7,2), positions=nums(32), steps=['页号','页内偏移','结束符']
  const task=(p,i)=>[32,p,33,i,34]
  const solution=(p,i)=>[Math.floor(i/p),i%p,35]
  const within=(a,p)=>a>=0&&a<p
  const first=(got,goal)=>got.findIndex((x,i)=>x!==goal[i])
  function clean(raw){
    const s={page:4,pos:13,step:0,notes:{}}
    if(pages.includes(raw?.page))s.page=raw.page
    if(positions.includes(raw?.pos))s.pos=raw.pos
    if([0,1,2].includes(raw?.step))s.step=raw.step
    for(const p of pages)for(const i of positions){
      const k=key(p,i),value=raw?.notes?.[k]
      if(typeof value==='string'&&value.trim())s.notes[k]=value.slice(0,1800)
    }
    return s
  }
  function report(s){
    const lines=[]
    for(const [k,v] of Object.entries(s.notes)){
      const [p,i]=k.split('-').map(Number)
      lines.push('','### 页长 '+p+'　位置 '+i,'','正解　'+solution(p,i).map(token).join('、'),'',v)
    }
    return lines.length?['','## 从词元编号到模型输出',...lines,'']:[]
  }
  function select(name,values,label){
    return `<label for="p-${name}">${label}</label><select id="p-${name}">${values.map(i=>`<option value="${i}">${i}</option>`).join('')}</select>`
  }
  function ranks(values){
    const max=Math.max(...values), mass=values.reduce((s,v)=>s+Math.exp(v-max),0)
    return values.map((score,id)=>({score,id,prob:Math.exp(score-max)/mass}))
      .sort((a,b)=>b.score-a.score||a.id-b.id)
  }
  function candidates(items){
    return items.map(({id,score,prob})=>`<div data-token="${id}" data-logit="${score}" data-prob="${prob}">
      <b>${token(id)}</b><span>${score.toFixed(4)}</span><span class="p-bar"><i style="width:${prob*100}%"></i></span>
      <span>${(prob*100).toFixed(3)}%</span></div>`).join('')
  }
  function mount(root,d,{table,source,link,state:s,save}){
    const infer=PageNet.load(d.blobs),held=new Set(d.test.map(x=>x.join('-')))
    root.innerHTML=`<article class="j-book p-lab">
      <div class="j-top"><a href="#home">← 自学教材</a><span>第 6 章　·　语言模型的输入与输出</span></div>
      <h1>从词元编号到模型输出</h1>
      <details class="j-panel j-text a-text p-handout" id="p-text"><summary>课文　查表、投影与逐词元生成</summary>${d.text}</details>
      <p class="j-intro">每页容纳 4 项，位置从 0 起算。第 13 号位置在哪一页？它在这一页里的偏移是多少？先用除法计算，再观察模型怎样作答。</p>
      <div class="p-options">${select('page',pages,'页长')}${select('pos',positions,'位置')}</div>
      <div class="p-examples j-actions"><button data-p-choose="4,13">例题　4，13</button><button data-p-choose="4,16">换位置　4，16</button><button data-p-choose="7,7">看余数　7，7</button></div>
      <section class="p-execution">
        <div class="p-caption"><b class="p-split"></b><span>两层解码器　18 432 个参数</span></div>
        <div class="p-seq"></div>
        <div class="p-controls">${steps.map((name,j)=>`<button data-p-step="${j}">${j}　${name}</button>`).join('')}</div>
        <div class="p-result" aria-live="polite"></div>
      </section>
      <details class="p-all"><summary>查看这一步的全部 64 个分数</summary><div class="p-scores"></div></details>
      <details class="p-audit"><summary>用整数除法验算这一题</summary><div></div></details>
      <div class="j-muted">本页用内置的训练权重现场计算，断网也能运行。矩阵中存放的是 FP32 数值，浏览器用双精度运算。每题固定取三项输出，分数相同时取编号较小者。</div>
      <section class="j-panel p-test">
        <h2>检验　换一组题目</h2>
        <p class="j-intro">7 种页长与 32 个位置可以组成 224 道题。训练中使用了 192 道。若把其余各题也交给模型，它能答对多少道？</p>
        <div class="j-actions"><button class="p-eval j-primary">逐题计算 224 题</button><output role="status"></output></div>
        <div class="p-totals"></div>
        <details><summary>观察训练过程中损失与答对题数的变化</summary>
        ${table(['更新次数','平均交叉熵','全对题数'],d.curve.map(r=>[r.step,r.train_loss.toFixed(6),r.train_exact+' / 192']))}
        <p>算交叉熵时，每一步读到的是前面的标准答案。算答对题数时，模型须接着自己的答案往下生成，三项都对才计一题。</p>
        <p class="j-muted">随书权重文件的 SHA-256 摘要<br>${d.digest}</p></details>
      </section>
      <label for="p-note">本题笔记</label><textarea id="p-note" maxlength="1800" rows="3" placeholder="写出正解，并说明第一次分歧发生在哪一步。"></textarea>
      <details id="p-manual" class="j-panel j-text a-text p-handout"><summary>实验指导　权重与逐词元生成</summary>${d.manual}</details>
      <div class="j-actions">${Object.entries(files).map(([file,t])=>`<button data-p-src="${file}">${t}</button>`).join('')}</div>
      <div class="j-refs">${link('ch6-1')}${link('ch6-3')}${link('c05s2')}<a href="#position-lab">从缓存续算，位置应当怎样编号？ →</a><a href="#batch">比较两条序列怎样同时计算 →</a></div>
    </article>`
    const get=k=>root.querySelector(k),all=k=>root.querySelectorAll(k)
    const page=get('#p-page'),pos=get('#p-pos'),note=get('#p-note'),section=get('.p-result')
    let trace, scores, stopped=false
    function draw(){
      const {page:p,pos:i,step:j}=s
      const ids=task(p,i),result=trace.tokens,goal=solution(p,i),wrong=first(result,goal)
      const seq=[...ids,...result]
      get('.p-split').textContent=held.has(key(p,i))?'留出题':'训练题'
      get('.p-seq').innerHTML=seq.map((n,k)=>`<span class="${k===5+j?'p-chosen':k<5?'p-known':k<5+j?'p-prev':''}">
        <small>${k}</small><b>${k>5+j?'？':token(n)}</b></span>`).join('')
      for(const btn of all('[data-p-step]'))btn.setAttribute('aria-pressed',String(+btn.dataset.pStep===j))
      Object.assign(section.dataset,{tokens:result.join(','),step:String(j),first:wrong<0?'':String(wrong)})
      scores=ranks(trace.rows[j+4].logits)
      section.innerHTML=`<div class="p-explain">${j?'把上一步选出的“'+token(result[j-1])+'”送回模型。':'读入五个提示词元。'}已有 <b class="p-cached">${5+j}</b> 个位置写入键值缓存。</div>
        <div class="p-top"><div><b>词元</b><span>分数</span><span></span><span>概率</span></div>${candidates(scores.slice(0,3))}</div>
        <div class="p-foot">选择 <strong>${token(result[j])}</strong>　<span>概率按全部 64 项归一化</span></div>`
      const [q,r]=result,eq=p*q+r===i,legal=within(r,p)
      get('.p-audit div').innerHTML=`<p>${i} = ${p} × ${goal[0]} + ${goal[1]}，且 0 ≤ ${goal[1]} &lt; ${p}。</p>`+
        table(['比较',...steps],[['模型',...result.map(token)],['正解',...goal.map(token)]])+
        `<p>还原位置　${p} × ${q} + ${r} = ${p*q+r}，${eq?'等式成立':'与题设不符'}。<br>检查偏移　${r} ${legal?'在规定范围内':'超出规定范围'}。</p>
        <p><b class="${wrong<0?'j-good':'j-bad'}">${wrong<0?'三项全对。':'第 '+wrong+' 步首次答错。'}</b>${eq&&!legal?'只用乘加验算会漏掉这个错误。':wrong<0?'还须换题检验。':'下一步是在模型自己给出的前缀上计算的。'}</p>`
      if(get('.p-all').open)full()
    }
    function full(){
      get('.p-scores').innerHTML=`<div class="p-top">${candidates(scores)}</div>`
    }
    function choose(p,i,j=0){
      s.page=p;s.pos=i;s.step=j;page.value=p;pos.value=i
      note.value=s.notes[key(p,i)]||''
      trace=infer(task(p,i))
      section.dataset.trace=JSON.stringify(trace.rows.map(r=>[...r.logits,...r.k,...r.v]))
      get('.p-all').open=get('.p-audit').open=false
      draw()
    }
    function selectQuestion(p,i){
      choose(p,i);save()
    }
    for(const btn of all('[data-p-choose]'))btn.onclick=()=>selectQuestion(...btn.dataset.pChoose.split(',').map(Number))
    for(const button of all('[data-p-step]'))button.onclick=()=>{s.step=+button.dataset.pStep;draw();save()}
    page.onchange=pos.onchange=()=>selectQuestion(+page.value,+pos.value)
    get('.p-all').ontoggle=()=>{if(get('.p-all').open)full()}
    note.oninput=()=>{
      const name=key(s.page,s.pos)
      if(note.value.trim())s.notes[name]=note.value
      else delete s.notes[name]
      save()
    }
    for(const b of all('[data-p-src]'))b.onclick=()=>source(b.dataset.pSrc)
    get('.p-eval').onclick=async()=>{
      const start=get('.p-eval'),out=get('.p-test output'),area=get('.p-totals')
      start.disabled=true;area.replaceChildren()
      const records=[],sets=[[],[]]
      for(const p of pages){
        out.textContent='已算 '+records.length+' / 224'
        await new Promise(resolve=>requestAnimationFrame(resolve))
        if(stopped)return
        for(const i of positions){
          const {tokens}=infer(task(p,i)),[q,r]=tokens
          const item={p,i,tokens,wrong:first(tokens,solution(p,i)),eq:p*q+r===i,legal:within(r,p)}
          sets[+held.has(key(p,i))].push(item)
          records.push(item)
        }
      }
      const group=sets[1],right=xs=>xs.filter(x=>x.wrong<0).length
      out.textContent='已算 224 / 224'
      area.innerHTML=table(['题目','题数','等式成立','三项全对'],sets.map((xs,n)=>[n?'留出':'训练',xs.length,xs.filter(x=>x.eq).length,right(xs)]))+
        `<p>留出题中，有 ${group.filter(x=>x.wrong===0).length} 题先错在页号，${group.filter(x=>x.wrong===1).length} 题先错在偏移。下列方格只列出留出题。点选一题回到生成过程。</p>
        <div class="p-matrix">${pages.map(p=>`<div><b>页长 ${p}</b>${group.filter(x=>x.p===p).map(x=>`<button data-p-pos="${x.p},${x.i}" title="页长 ${x.p}，位置 ${x.i}">${x.i}${x.wrong<0?' ✓':!x.legal?' !':' ×'}</button>`).join('')}</div>`).join('')}</div>
        <p class="j-muted">数字为位置。✓ 表示三项全对，! 表示偏移越界，× 表示其余错题。</p>
        <p>当位置加上页长的三倍可以被 7 整除时，这一题留作检验。请观察页长为 7 的一行。若只用这一行考查模型，会遗漏哪些偏移？</p>`
      for(const b of all('[data-p-pos]'))b.onclick=()=>{
        selectQuestion(...b.dataset.pPos.split(',').map(Number))
        get('.p-options').scrollIntoView({block:'start'})
      }
      start.disabled=false
    }
    choose(s.page,s.pos,s.step)
    return ()=>{stopped=true}
  }
  return {clean,report,mount}
})()
