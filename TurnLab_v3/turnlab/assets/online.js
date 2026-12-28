'use strict';
/* All curves are from measured simulation events. The shaded future is for
   readers only. Decisions are generated in Python, never by the viewer. */
function adaptive(){
 const d=isolated||data.online
 if(!d){text(panel,'此记录没有在线实验。使用主实验命令运行至少两个任务，载入 results.json。');return}
 const m=node(panel,'div','minihead')
 node(m,'b','','在线估计能补回固定先验的损失吗？')
 const lesson=node(m,'a','onlybook','读第 13 课 ↗');lesson.href='#c13'
 const cn={mixed:'混合',shift:'耗时重排',switch:'中途重排',burst:'突发',roomy:'空间充足'}
 const row=control(panel)
 const methods=[['ema-fixed','在线 − 固定'],['ema-lru','在线 − LRU'],['fixed-lru','固定 − LRU'],['selected-ema','开发集优选 − 在线']]
 const pair=selector(row,'对照策略',methods,draw)
 const metrics=[['ontime_rate','按时率 ↑'],['early_rate','前 '+d.early+' 个任务的按时率 ↑'],['late_rate','其余任务的按时率 ↑'],['hit_rate','缓存命中率 ↑'],['p95_ms','任务 P95 ↓'],['goodput','有效吞吐 ↑']]
 const metric=selector(row,'评测指标',metrics,draw)
 const fig=node(panel,'div','forest')
 const note=text(panel,'')
 function draw(){
  fig.replaceChildren()
  const key=metric.value,scale=key.endsWith('_rate')?100:1
  const unit=scale===100?'百分点':key==='goodput'?'任务/s':'ms'
  const series=d.comparisons.filter(r=>r.test+'-'+r.base===pair.value)
  const extent=Math.max(.01,...series.flatMap(r=>[Math.abs(r.effects[key].lo),Math.abs(r.effects[key].hi),Math.abs(r.effects[key].delta)]))*1.1
  const x=v=>(50+v*50/extent)+'%'
  const fmt=v=>(v*scale>=.005?'+':'')+(Math.abs(v*scale)<.005?'0.00':num(v*scale,2))
  const h=node(fig,'div','forestrow fhead')
  for(const a of ['负载','← 减少　　 0 　　增加 →','均值差','95% 配对区间'])node(h,'span','',a)
  for(let r of series){
   const e=r.effects[key],line=node(fig,'div','forestrow '+(r.preset==='shift'?'fsel':''))
   node(line,'span','',cn[r.preset])
   const track=node(line,'div','ftrack')
   const w=node(track,'i','whisker')
   w.style.left=x(e.lo);w.style.width=((e.hi-e.lo)*50/extent)+'%'
   const pt=node(track,'i','dot');pt.style.left=x(e.delta)
   node(line,'b','mono',fmt(e.delta))
   node(line,'span','rangeval',fmt(e.lo)+' 至 '+fmt(e.hi))
  }
  const e=series.find(r=>r.preset==='shift').effects[key]
  const lo=key==='p95_ms'
  note.textContent='单位为'+unit+'。圆点为均值差，横线为按种子重采样的 95% 区间。耗时重排下，左侧方法胜、平、负各 '+[lo?e.negative:e.positive,e.ties,lo?e.positive:e.negative].join('、')+' 次。'+(e.lo<=0&&e.hi>=0?'区间包含零。':'区间未包含零。')
 }
 draw()
 const meta=node(panel,'details','metapane')
 node(meta,'summary','','试验条件与开发集选择')
 text(meta,'所有方法均用 EDF。开发集种子 '+d.development[0]+'–'+d.development.at(-1)+'，仅按耗时重排场景挑选。留出集 '+d.heldout[0]+'–'+d.heldout.at(-1)+'，每个种子 '+d.config.count+' 个任务。预设 α = '+d.alpha+'，优选 α = '+d.winner+'。每组配对重采样 '+d.samples+' 次。')
 table(meta,['α','开发集按时数','按时率'],d.grid.map(r=>[r.alpha,r.total+' / '+r.count,pct(r.total/r.count)]))
 const section=node(panel,'div','subpanel')
 caption(section,'逐次回放　工具返回后如何改变排名')
 const rc=control(section)
 const mode=selector(rc,'回执场景',[['shift','耗时重排'],['switch','中途重排']],redraw)
 const first=button(rc,'跳到首次反转',()=>{})
 const area=node(section,'div','')
 function redraw(){
  clear();area.replaceChildren()
  const ev=d.traces[mode.value]
  const state=[{index:110,scan:1100},...ev]
  const top=Math.ceil(Math.max(...state.map(e=>Math.max(e.scan,e.index)))/200)*200
  const fab=node(area,'div','legend')
  const value1=node(fab,'b','idx'), value2=node(fab,'b','scn'), high=node(fab,'span','')
  const wrap=node(area,'div','chartwrap')
  const sn=(tag,attrs,t='')=>{
    const o=document.createElementNS('http://www.w3.org/2000/svg',tag)
    for(let [k,v] of Object.entries(attrs))o.setAttribute(k,v)
    o.textContent=t;return o
  }
  const svg=sn('svg',{viewBox:'0 0 720 192',role:'img','aria-label':'index、scan 的估计耗时，横轴为累计回执数，纵轴为毫秒'})
  wrap.append(svg)
  const x=i=>77+617*i/ev.length,y=t=>157-t*135/top
  for(const a of [0,.5,1]){
   const yy=y(a*top)
   svg.append(sn('line',{x1:x(0),y1:yy,x2:x(ev.length),y2:yy,stroke:'var(--rule)'}))
   svg.append(sn('text',{x:61,y:yy+5,'text-anchor':'end'},String(top*a)))
  }
  for(const i of new Set([0,.25,.5,.75,1].map(z=>Math.round(ev.length*z)))){
   svg.append(sn('text',{x:x(i),y:182,'text-anchor':'middle'},String(i)))
  }
  const lines=[]
  for(let [k,c] of [['index','var(--blue)'],['scan','var(--sea)']]){
   const points=state.map((s,i)=>x(i)+','+y(s[k]))
   const line=sn('polyline',{fill:'none',stroke:c,'stroke-width':3,'stroke-linejoin':'round'})
   const pt=sn('circle',{fill:c,stroke:'var(--paper)','stroke-width':2,r:5.5})
   svg.append(sn('polyline',{points:points.join(' '),fill:'none',stroke:c,'stroke-width':2,opacity:'.2'}),line,pt)
   lines.push({line,pt,points,k})
  }
  const cursor=sn('line',{y1:10,y2:157,stroke:'var(--quiet)','stroke-dasharray':'3 4'})
  svg.append(cursor)
  const readout=node(area,'div','callout readout')
  const seek=player(area,ev.length,i=>{
   const r=ev[i],n=i+1
   value1.textContent='index '+num(r.index)+' ms';value2.textContent='scan '+num(r.scan)+' ms'
   high.textContent='优先保留 '+(r.prefer_scan?'scan':'index')
   cursor.setAttribute('x1',x(n));cursor.setAttribute('x2',x(n))
   for(let {line,pt,points,k} of lines){
    pt.setAttribute('cx',x(n));pt.setAttribute('cy',y(r[k]))
    line.setAttribute('points',points.slice(0,n+1).join(' '))
   }
   readout.textContent='任务 '+r.key+' · '+r.kind+'　'+num(r.release_ms,3)+' ms 返回，'+num(r.drained_ms,3)+' ms 被读取。工具用时 '+num(r.observed_ms,3)+' ms，扣除的回执等待为 '+num(r.drained_ms-r.release_ms,3)+' ms。估计从 '+num(r.old_ms,2)+' 更新为 '+num(r[r.kind],2)+' ms。'
  },320)
  const flip=ev.findIndex(e=>e.prefer_scan)
  first.disabled=flip<0;first.textContent=flip<0?'本次无反转':'跳到首次反转'
  first.onclick=()=>seek(flip)
  text(area,'留出种子 '+d.heldout[0]+'，α = '+d.alpha+'。横轴为回执序号，纵轴为估计毫秒数。浅色线仅用于回看后续轨迹。按有效概率除以预计等待排序，曲线交叉和排名反转可能发生在不同位置。')
  const sample=isolated?null:data.case
  if(mode.value==='shift'&&sample&&sample.divergence){
   const a=sample.divergence
   caption(area,'第一次准入分歧　·　第 '+a.step+' 次调用')
   text(area,'时刻 '+num(a.time_ms,3)+' ms，任务 '+a.candidate+'（'+a.class_name+'）申请 '+a.pages+' 页。下图按入池顺序排列，用长度表示空间。')
   function strip(label,r){
    const line=node(area,'div','admission')
    node(line,'span','',label)
    const pool=node(line,'div','slab')
    const drawBlock=(id,pages,kind)=>{
     const o=node(pool,'b',kind==='scan'?'scan':'index',pages/a.capacity>.09?'#'+id:'')
     o.style.width=100*pages/a.capacity+'%';o.title='任务 '+id+' · '+kind+' · '+pages+' 页'
    }
    for(const o of a.residents)if(!r||!r.victims.includes(o.id))drawBlock(o.id,o.pages,o.kind)
    if(r?.outcome==='retained')drawBlock(a.candidate,a.pages,a.class_name)
    node(line,'span','mono',(r?r.pool_after:a.occupied)+' / '+a.capacity)
   }
   strip('准入前');strip('固定后',a.fixed);strip('在线后',a.ema)
   const info=r=>(r.outcome==='retained'?'接纳':'拒绝')+'，'+(r.victims.length?'淘汰 '+r.victims.join('、'):'无淘汰')
   text(area,'蓝色为 index，青色为 scan。固定策略'+info(a.fixed)+'。在线策略'+info(a.ema)+'。两组全程比较，新增按时 '+sample.changes.filter(r=>r.ema).length+' 个，新增超时 '+sample.changes.filter(r=>r.fixed).length+' 个。')
  }
 }
 redraw()
}
