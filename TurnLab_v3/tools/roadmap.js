// Shared by the two standalone readers. Only acceptance checks are persisted.
const Roadmap = (() => {
  const titles={roadmap:'12 周主线',diagnose:'首周实验',project:'结课项目',extensions:'进阶选修'}
  const matches=route=>Object.hasOwn(titles,route)
  function clean(data,raw){
    const out={mode:raw?.mode==='gpu'?'gpu':'local',local:{},gpu:{}}
    for(const mode of ['local','gpu'])for(const s of data.stages){
      const id=s.lessons[0]
      if(raw?.[mode]?.[id]===true)out[mode][id]=true
    }
    return out
  }
  const count=state=>Object.keys(state[state.mode]).length
  const modeName=mode=>mode==='gpu'?'单卡':'本机'
  const progress=state=>modeName(state.mode)+'已验收 '+count(state)+' / 6 阶段'
  function report(data,state){
    return ['## 12 周主线',...['local','gpu'].flatMap(mode=>[
      '### '+modeName(mode),...data.stages.map(s=>
        '- ['+(state[mode][s.lessons[0]]?'x':' ')+'] 第 '+s.span+' 周 · '+s.title+'　'+s[mode])
    ])]
  }
  function plan(root,data,state,lessons,save){
    root.insertAdjacentHTML('beforeend',`
      <div class="rm-title"><div><small>AGENT FOR INFRA　 /　学习计划</small>
        <h1>从服务变慢到独立诊断</h1></div>
        <a class="rm-cta" href="#diagnose">先做首周实验 →</a></div>
      <p>每周约 10 小时，含阅读、编程、测量与复盘，共 120 小时。课号沿用原书。按下方顺序学习，遇到陌生概念再回原理篇查阅。</p>
      <div class="rm-switch"><div role="group" aria-label="实验条件">
        <button data-mode="local">本机 · 无需 GPU</button><button data-mode="gpu">单卡 · 实测</button>
      </div><b aria-live="polite"></b></div>
      <div class="rm-progress"></div>
      <p class="rm-note">两套验收记录分开保存在当前浏览器。手机可读题、回放并记录进度，运行 Python 和设备实验需换到电脑。</p>
      <div class="rm-stages">${data.stages.map(s=>`
        <section class="rm-stage">
          <div class="rm-week">第 ${s.span} 周</div>
          <div><h2>${s.title}</h2><p>${s.question}</p>
          <div class="rm-classes">${s.lessons.concat(s.review||[]).map(id=>`<a href="#c${id}"><b>${s.review?.includes(id)?'重访 ':''}${id}</b> ${lessons[id].title}</a>`).join('')}</div>
          <div class="rm-links">${s.links.map(([id,label])=>`<a href="#${id}">${label} ↗</a>`).join('')}</div></div>
          <div class="rm-task"><label><input type="checkbox" data-stage="${s.lessons[0]}">已完成本阶段验收</label><p></p></div>
        </section>`).join('')}</div>
      <p class="rm-note">进阶实验四选一，另计时间。也可按目标选读<a href="#paths">专题路线 →</a></p>`)
    function refresh(){
      for(const b of root.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b.dataset.mode===state.mode))
      root.querySelector('.rm-switch b').textContent=progress(state)
      root.querySelector('.rm-progress').style.setProperty('--done',count(state)/data.stages.length*100+'%')
      root.querySelectorAll('.rm-stage').forEach((el,i)=>{
        const box=el.querySelector('input')
        box.checked=!!state[state.mode][box.dataset.stage]
        el.querySelector('.rm-task p').textContent=data.stages[i][state.mode]
      })
    }
    root.addEventListener('click',e=>{
      const mode=e.target.dataset.mode
      if(!mode)return
      state.mode=mode
      refresh();save()
    })
    root.addEventListener('change',e=>{
      const key=e.target.dataset.stage
      if(!key)return
      if(e.target.checked)state[state.mode][key]=true
      else delete state[state.mode][key]
      refresh();save()
    })
    refresh()
  }

  function diagnosis(root,series){
    const keys=['ref','A','B'], names=['基准','甲','乙']
    const median=(k,c)=>[...series[k][c]].sort((a,b)=>a-b)[1]
    const limit=Math.ceil(Math.max(...keys.map(k=>median(k,'c2')))/25)*25
    const chart=c=>`<div class="rm-chart"><h3>并发 ${c.slice(1)}　<span>毫秒</span></h3>
      ${keys.map((k,i)=>`<div><b>${names[i]}</b><span><i style="width:${median(k,c)*100/limit}%"></i></span>
      <strong>${median(k,c).toFixed(2)}</strong></div>`).join('')}
      <details><summary>查看三轮 P95</summary>${keys.map((k,i)=>`<p>${names[i]}　${series[k][c].map(n=>n.toFixed(2)).join(' / ')}</p>`).join('')}</details></div>`
    root.insertAdjacentHTML('beforeend',`<div class="rm-case">
      <small>第 1 周　 /　本机 HTTP 回环</small>
      <h1>两个服务都慢了，先查什么？</h1>
      <p>甲、乙各改了一个条件。一处减少了同时执行请求的槽位，另一处给每个请求增加了固定等待。你只有一次补测机会。</p>
      <p class="rm-note">从发送请求到收到首段非空文字，每轮 24 条，分别算 P95，再取三轮中位数。图中是随书回放，未调用 GPU。</p>
      <div class="rm-charts">${chart('c2')}<div class="rm-cover">补测后显示第二组读数</div></div>
      <div class="rm-decision" aria-live="polite"></div>
      <div class="rm-links"><a href="#c00">读第 00 课 ↗</a><a href="#c09">核查计时口径 ↗</a><a href="#project">用 Python 复算 ↗</a></div>
      </div>`)
    const decision=root.querySelector('.rm-decision')
    const choices=(q,items)=>`<h2 tabindex="-1">${q}</h2><div class="rm-buttons">${items.map(([key,label])=>`<button data-pick="${key}">${label}</button>`).join('')}</div>`
    const first=choices('你要如何使用这次补测？',[['repeat','同并发再测一轮'],['lower','仅把并发降到 1'],['guess','直接按快慢归因']])
    const reset='<button data-pick="reset">重新推演</button>'
    decision.innerHTML=first
    decision.addEventListener('click',e=>{
      const pick=e.target.dataset.pick
      if(!pick)return
      if(pick==='reset'){
        root.querySelector('.rm-charts').innerHTML=chart('c2')+'<div class="rm-cover">补测后显示第二组读数</div>'
        decision.innerHTML=first
      }else if(pick==='lower'){
        root.querySelector('.rm-cover').outerHTML=chart('c1')
        decision.innerHTML=choices('和同并发基准比较，哪一组更像槽位减少？',[['A','甲'],['B','乙'],['both','两组都一样']])
      }else if(pick==='repeat'||pick==='guess'){
        decision.innerHTML=`<h2 tabindex="-1">证据还不够</h2><p>${pick==='repeat'?'重复能检查波动，但两个原因都能让并发 2 变慢。请预测没有竞争时二者会怎样变化。':'谁更慢只说明幅度，无法区分竞争等待和固定开销。要找一种让两种解释产生不同预测的操作。'}</p>${reset}`
      }else{
        decision.innerHTML=`<h2 tabindex="-1">${pick==='A'?'判断正确':'再看单请求的变化'} · 甲更像槽位减少</h2>
          <p>降到并发 1，甲回到基准附近，乙仍比基准慢 ${(median('B','c1')-median('ref','c1')).toFixed(2)} ms。单请求不再争用执行槽，固定等待依然存在。</p>
          <p>核对实验配置，甲的执行槽从 2 减至 1，乙的首段等待从 25 增至 98 ms。真实服务还要看请求入队、开始执行与首段发送时间。仅凭客户端记录无法证明排队发生在哪一层。</p>
          <div class="rm-buttons">${reset}<a class="rm-cta" href="#c03">继续学证据核查 →</a></div>`
      }
      decision.querySelector('h2').focus({preventScroll:true})
      root.querySelector('.rm-charts').scrollIntoView({block:'nearest'})
    })
  }

  function project(root,results){
    root.insertAdjacentHTML('beforeend',`<div class="rm-manual rm-brief">
      <small>第 10–12 周　 /　独立项目</small>
      <h1>少查一次，值得冒多大的风险？</h1>
      <p>把首周的判断写成可调用的策略。每题最多补测一次，证据不足可以暂缓。两条规则和你的策略在同一批输入上比较。</p>
      <ol>
        <li>先确定补测、错归与弃答各自的代价。冻结规则，另备未见题。</li>
        <li>编辑 <code>practice/diagnose_starter.py</code>，用开发集调试，再让同学用新题评测。</li>
        <li>交付逐题记录，指出哪一条观察改变了判断。保留一例失败并做<a href="#talk-12">闭卷答辩 ↗</a>。</li>
      </ol>
      <details class="rm-cost">
        <summary>成本推演 · 展开后会看到随书留出题的汇总结果</summary>
        <p>每补测一次计 1 分。用滑块改变损失，比较两种规则的总分。分数越低越好。</p>
        <label>一次错归 <output></output><input type="range" min="0" max="12" value="4"></label>
        <label>一次弃答 <output></output><input type="range" min="0" max="6" value="0"></label>
        <div aria-live="polite"></div>
        <p class="rm-note">总损失 = 补测数 + 错归数 × 错归代价 + 弃答数 × 弃答代价。这是自设损失函数。成绩只来自随书合成题，不代表真实引擎或模型表现。</p>
      </details>
    </div>`)
    const panel=root.querySelector('.rm-cost')
    function update(){
      const costs=Array.from(panel.querySelectorAll('input'),input=>{
        input.previousElementSibling.textContent=input.value+' 分'
        return +input.value
      })
      const total=row=>row.probes+row.wrong*costs[0]+row.abstain*costs[1]
      const diff=total(results.fixed)-total(results.adaptive)
      const verdict=diff===0?'两种规则总损失相同':(diff>0?'按需规则':'固定规则')+'少损失 '+Math.abs(diff)+' 分'
      const line=(label,r)=>`<p>${label}　${r.probes} 次补测，${r.wrong} 次错归，${r.abstain} 次弃答，共 <b>${total(r)} 分</b></p>`
      panel.querySelector('div').innerHTML=line('固定',results.fixed)+line('按需',results.adaptive)+`<strong>${results.fixed.n} 道题 · ${verdict}</strong>`
    }
    panel.addEventListener('input',update)
    update()
  }

  function contents(section){
    const jump=document.createElement('div')
    jump.className='rm-contents'
    for(const heading of section.querySelectorAll('h2')){
      const button=document.createElement('button')
      button.textContent=heading.textContent
      button.onclick=()=>{
        heading.tabIndex=-1
        heading.focus({preventScroll:true})
        heading.scrollIntoView()
      }
      jump.append(button)
    }
    section.querySelector('h1,.rm-manual-title')?.after(jump)
  }

  function mount(host,data,state,lessons,route,save,phone=false){
    const root=document.createElement('div')
    root.className='rm'
    host.replaceChildren(root)
    root.innerHTML='<nav aria-label="主线与实验">'+Object.entries(titles).map(([k,v])=>
      `<a href="#${k}" ${k===route?'aria-current="page"':''}>${v}</a>`).join('')+'</nav>'
    if(route==='roadmap')plan(root,data,state,lessons,save)
    else if(route==='diagnose')diagnosis(root,data.intro)
    else{
      if(route==='project')project(root,data.cost)
      const before=route==='extensions'?'<div class="rm-links">'+['KV 量化','投机解码','RL 采样','AI 提案验收'].map((v,i)=>
        `<a href="#${phone?'':'read-'}${['ch7-4','ch8-5','ch13-4','ch16-4'][i]}">${v} ↗</a>`).join('')+'</div>':''
      root.insertAdjacentHTML('beforeend','<div class="rm-manual">'+before+data[route]+'<a href="#roadmap">返回 12 周主线 ↑</a></div>')
      const section=root.lastElementChild
      if(route==='project'){
        const heading=section.querySelector('h1')
        const label=document.createElement('strong')
        label.className='rm-manual-title'
        label.textContent='实验手册 · '+heading.textContent
        heading.replaceWith(label)
      }
      contents(section)
      if(!phone)for(const b of root.querySelectorAll('.snippet button'))
        b.onclick=()=>copy(b,b.closest('.snippet').querySelector('pre').textContent)
    }
  }
  return {matches,titles,clean,mount,progress,report}
})()
