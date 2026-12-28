// One local record per question. Never accept a score, route or rendered text from a backup.
const Prestudy = (() => {
  const id = (t, i) => 'prep-' + t.slug + (i ? '-2' : '')
  const all = topics => topics.flatMap(t=>t.questions.map((q,i)=>({t,q,i,key:id(t,i)})))
  const valid = n => Number.isInteger(n) && n >= 0 && n <= 999999
  const esc = x => String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
  function clean(topics, raw) {
    const state = {}
    for (const {key} of all(topics)) {
      const r = raw?.[key]
      if (valid(r?.first) && valid(r.last)) state[key] = {first:r.first, last:r.last}
    }
    return state
  }
  function summary(topics, state) {
    const rows = all(topics)
    const tried = rows.filter(r=>state[r.key])
    const review = tried.filter(r=>state[r.key].last !== r.q.key)
    const corrected = tried.filter(r=>state[r.key].last === r.q.key && state[r.key].first !== r.q.key)
    const next = review[0] || rows.find(r=>!state[r.key])
    return {rows, tried, review, corrected, next}
  }
  function brief(topics,state) {
    const {rows,tried,review} = summary(topics,state)
    return tried.length ? '已答 '+tried.length+' / '+rows.length+'　待订正 '+review.length+' 问' :
           topics.length+' 组基础题与变式，按答题情况选读两册'
  }
  function report(topics,state) {
    const {tried,review,corrected} = summary(topics,state)
    if(!tried.length) return []
    const lines = ['## 课前自测','',brief(topics,state)+'　已订正 '+corrected.length+' 问','']
    for(const {t,i,q,key} of tried) {
      const {first,last} = state[key]
      lines.push('- '+t.name+'（'+(i?'变式':'基础')+'）　首次 '+first+'，最近 '+last+'，参考值 '+q.key+' '+q.unit+
         (last!==q.key?'。复习原理篇 '+t.book+'，再读实验篇 '+t.lab:'。'))
    }
    if(review.length) lines.push('', '订正时，先重画数表，说明题目中哪个条件改变了。')
    return [...lines,'']
  }
  function matches(topics, route) {
    return route==='prep' || (route.startsWith('prep-') && all(topics).some(r=>r.key===route))
  }
  function outline(topics, state) {
    const {next, tried, review, corrected} = summary(topics,state)
    const start = !next ? '<a class="ps-next" href="#c00">读实验篇第 00 课 →</a>' :
      '<a class="ps-next" href="#'+next.key+'">'+(!tried.length?'开始自测':review.length?'先订正':'接着做')+'　'+esc(next.t.name)+' →</a>'
    let body = '', group
    topics.forEach((t,n)=>{
      if(t.group!==group) {
        if(group) body+='</section>'
        group=t.group
        body+='<section><h2>'+esc(group)+'</h2>'
      }
      const row = t.questions.map((q,i)=>{
        const key = id(t,i), a=state[key], bad=a && a.last!==q.key
        const word=a ? bad?'待订正':a.first===q.key?'答对':'已订正' : i?'变式':'基础'
        return `<a href="#${key}" aria-label="${esc(t.name)}${i?'变式':'基础'}　${word}" class="${bad?'ps-wrong':a?'ps-right':''}">${word}</a>`
      }).join('')
      body+='<div class="ps-unit"><span><small>'+String(n+1).padStart(2,'0')+'</small>'+esc(t.name)+'</span>'+row+'</div>'
    })
    return `<div class="ps-top"><a href="#home">← 首页</a><span>原理篇　·　实验篇</span></div>
      <h1>课前自测</h1>
      <p>每组共用一张表。先做左边的基础题，再做右边的变式。遇到困难，可按题下的节号回到课文。</p>
      <div class="ps-summary"><span>${tried.length?'已答 '+tried.length+' 问　待订正 '+review.length+' 问　已订正 '+corrected.length+' 问':'四个单元　每组两问'}</span>${start}</div>
      <div class="ps-grid">${body}</section></div>
      <p class="ps-note">各题可重做，记录首次和最近一次作答。这里的记录与课后习题分开保存。答对后，请合上书说明两问的解法有什么联系。</p>`
  }
  function mount(host, topics, state, route, save, phone=false) {
    const slate=document.createElement('div')
    slate.className='ps-study'
    host.replaceChildren(slate)
    if(route==='prep') {
      slate.innerHTML=outline(topics,state)
      return
    }
    const rows=all(topics), index=rows.findIndex(r=>r.key===route)
    const {t,q,i,key}=rows[index], no=String(topics.indexOf(t)+1).padStart(2,'0')
    const grid=t.table.map((row,j)=>'<tr>'+row.map((cell,k)=>
      j && k ? '<td>'+esc(cell)+'</td>' : '<th scope="'+(j?'row':'col')+'">'+esc(cell)+'</th>').join('')+'</tr>').join('')
    const tabs=['基础题','变式'].map((name,j)=>
      '<a href="#'+id(t,j)+'" '+(i===j?'aria-current="page"':'')+'>'+name+'</a>').join('')
    const next=rows[index+1]
    slate.innerHTML=`<div class="ps-top"><a href="#prep">← 自测目录</a><span>${esc(t.group)}　${no} / ${topics.length}</span></div>
      <h1>${esc(t.name)}</h1>
      <div class="ps-spread">
        <section><p>${esc(t.stem)}</p>
          <table aria-label="${esc(t.name)}题设"><tbody>${grid}</tbody></table>
          <nav aria-label="同组两问">${tabs}</nav>
          <p id="ps-ask">${esc(q.ask)}</p>
          <form novalidate class="ps-row">
            <input aria-labelledby="ps-ask" inputmode="numeric" autocomplete="off" placeholder="填整数" type="text">
            <span>${esc(q.unit)}</span><button type="submit">核对</button>
          </form>
          <div class="ps-status" role="status"></div>
          <details class="ps-hint"><summary>提示</summary><p>${esc(q.hint)}</p></details>
          <details class="ps-analysis"><summary>解答</summary><p>${esc(q.solution)}</p></details>
        </section>
        <section class="ps-follow">
          <h2>对照课文</h2>
          <a href="#${phone?'':'read-'}${t.section}"><small>原理篇</small>${esc(t.book)}</a>
          <a href="#${t.target}"><small>实验篇</small>${esc(t.lab)}</a>
          <a class="ps-next" href="#${next?.key||'prep'}">${!next?'查看自测记录':i?'下一组　'+esc(next.t.name):'换个条件再算'} →</a>
        </section>
      </div>`
    const form=slate.querySelector('form'), input=form.querySelector('input')
    const result=slate.querySelector('.ps-status'), analysis=slate.querySelector('.ps-analysis')
    function feedback(auto) {
      const attempt=state[key]
      if(!attempt)return
      const ok=attempt.last===q.key
      const word=ok ? (attempt.first===q.key?'正确':'已订正') : '请再想一想'
      const message=ok ? '请用自己的话说明每一步的依据。' : attempt.last===q.error ? q.why : q.hint
      result.innerHTML=`<div class="${ok?'ps-right':'ps-wrong'}"><b>${word}</b>　${esc(message)}
        <small>首次填写 ${attempt.first}　最近填写 ${attempt.last}</small></div>`
      if(auto) analysis.open=ok
    }
    if(state[key]) {
      input.value=state[key].last
      feedback(false)
    }
    form.onsubmit=e=>{
      e.preventDefault()
      const digits=input.value.trim().replace(/[０-９]/g,c=>String(c.charCodeAt(0)-65296))
      if(!/^[0-9]{1,6}$/.test(digits)) {
        input.setAttribute('aria-invalid','true')
        result.textContent='请填 0 至 999999 的整数，不加单位。本次未记录。'
        return
      }
      input.removeAttribute('aria-invalid')
      state[key]={first:state[key]?.first??Number(digits), last:Number(digits)}
      save()
      feedback(true)
      result.scrollIntoView({block:'nearest'})
    }
  }
  // When a question opens an actual chapter, preserve the exact question for the return trip.
  function backlink(topics, previous, target) {
    document.querySelector('a.ps-back')?.remove()
    if(!previous?.startsWith('prep-'))return
    const item=all(topics).find(r=>r.key===previous)
    if(!item || ![item.t.section,item.t.target].includes(target))return
    const heading=document.getElementById(target)
    if(!heading)return
    const link=document.createElement('a')
    link.className='ps-back'
    link.href='#'+previous
    link.textContent='← 回课前自测 · '+item.t.name+(item.i?'（变式）':'')
    const strip=heading.nextElementSibling
    if(strip?.matches('.pair'))strip.prepend(link)
    else heading.after(link)
  }
  return {brief,clean,matches,mount,report,backlink}
})()

