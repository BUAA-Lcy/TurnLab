'use strict';
const $=(s,p=document)=>p.querySelector(s), all=(s,p=document)=>Array.from(p.querySelectorAll(s))
const el=(tag,c='',s='')=>{const d=document.createElement(tag);d.className=c;d.textContent=s;return d}
const add=(p,...items)=>{p.append(...items);return p}
const node=(p,t,c,s)=>{const d=el(t,c,s);p.append(d);return d}
function button(p,label,fn,c=''){const d=node(p,'button',c,label);d.onclick=fn;return d}
function selector(p,label,values,fn,index=0){const d=node(p,'select');d.setAttribute('aria-label',label);values.forEach(([v,s])=>d.add(new Option(s,v)));d.selectedIndex=index;d.onchange=()=>fn(d.value);return d}
const root=document.documentElement, panel=$('#panel')
let notice=0
function say(s){const t=$('#toast');t.textContent=s;t.className='show';clearTimeout(notice);notice=setTimeout(()=>t.className='',2300)}
function recall(k,d){try{return JSON.parse(localStorage.getItem('tl.1.'+k))??d}catch{return d}}
function store(k,d){try{localStorage.setItem('tl.1.'+k,JSON.stringify(d))}catch{}}
function skin(){root.toggleAttribute('data-night',recall('night',false));root.style.setProperty('--fs',[17,19,21,15][recall('size',0)]+'px')}
skin()
$('#theme').onclick=()=>{const v=!root.hasAttribute('data-night');root.toggleAttribute('data-night',v);store('night',v)}
$('#size').onclick=()=>{const k=[17,19,21,15],i=(k.indexOf(parseInt(getComputedStyle(root).getPropertyValue('--fs')))+1)%4;root.style.setProperty('--fs',k[i]+'px');store('size',i)}
let isolated=null
let data=JSON.parse($('#data').textContent),tab=0,interval
const num=(v,n=1)=>Number(v).toFixed(n),pct=v=>num(100*v)+'%',signed=v=>(v>0?'+':'')+num(v*100,2)
const methods=['drop','lru','value','lru_edf','value_edf']
function bar(p,name,x,value,col='blue'){
 const row=node(p,'div','barrow')
 node(row,'span','mono',name)
 const b=node(node(row,'div','track'),'i',col);b.style.width=Math.max(0,Math.min(100,x*100))+'%'
 node(row,'b','mono',value)
}
function table(p,headers,rows){
 const box=node(p,'div','tb'),t=node(box,'table')
 for(let [j,row] of [headers,...rows].entries()){const tr=node(t,'tr');row.forEach(v=>node(tr,j?'td':'th','',v))}
}
function text(p,s,c='explain'){return node(p,'p',c,s)}
function control(p){return node(p,'div','controls')}
function caption(p,s){return node(p,'h3','labtitle',s)}
function comparison(){
 const menu=control(panel)
 const source=selector(menu,'输入分布',[['sim','合成时长'],['serial','串行工具回放'],['parallel','并发工具回放']],draw)
 const metric=selector(menu,'指标',[['ontime_rate','按时率 ↑'],['p95_ms','任务 P95 ↓'],['goodput','有效吞吐 ↑'],['hit_rate','命中率 ↑']],draw)
 const area=node(panel,'div')
 function draw(){
  area.replaceChildren()
  const series=methods.map(k=>source.value==='sim'?data.sim[k].stats:data.replay[source.value][k])
  const k=metric.value,rate=k.endsWith('rate'),scale=rate?1:Math.max(.001,...series.map(d=>d[k]))
  methods.forEach((name,i)=>{const v=series[i][k];bar(area,name,v/scale,rate?pct(v):k==='goodput'?num(v,2)+' 任务/s':num(v)+' ms',i>=3?'blue':i===0?'grey':'aqua')})
  text(area,'单服务台仿真 · '+data.meta.count+' 个任务。'+(source.value==='sim'?'前 3 行按就绪顺序执行，后 2 行优先绝对截止时间最早的调用。':'仅将实测工具耗时循环代入，模型调用和执行排队仍由仿真器计算。'))
 }
 draw()
 const bot=node(panel,'div','subpanel')
 caption(bot,'改变工具等待分布后，优先级还有效吗？')
 const c=control(bot)
 const pairs=data.sweep.filter(r=>r.preset==='mixed')
 const s=selector(c,'控制变量',pairs.map((r,i)=>[i,r.test+'  −  '+r.base]),redraw,3)
 const dest=node(bot,'div')
 function redraw(){
  const pair=pairs[+s.value],rows=data.sweep.filter(r=>r.test===pair.test&&r.base===pair.base)
  dest.replaceChildren()
  const titles={mixed:'混合',shift:'耗时重排',roomy:'充足空间',burst:'突发'}
  table(dest,['负载','按时率变化','95% 区间','胜 / 平 / 负'],rows.map(r=>{
   const e=r.effects.ontime_rate;return [titles[r.preset],signed(e.delta),signed(e.lo)+' 至 '+signed(e.hi),[e.positive,e.ties,e.negative].join(' / ')]
  }))
  text(dest,'独立的合成负载实验。每种负载使用 '+data.meta.seeds+' 个配对种子，按时率差和区间单位均为百分点。区间采用按种子重采样的百分位法。')
 }
 redraw()
}
function player(p,n,fn,step=650){
 const row=control(p)
 const run=button(row,'播放',()=>{if(interval)return stop();if(+slider.value===n-1)slider.value=0;run.textContent='暂停';render();interval=setInterval(()=>{slider.value=+slider.value+1;render();if(+slider.value>=n-1)stop()},step)},'major')
 const back=button(row,'◀',()=>{stop();slider.value=+slider.value-1;render()})
 const slider=node(row,'input','seek');slider.type='range';slider.min=0;slider.max=n-1;slider.value=0;slider.setAttribute('aria-label','回放位置')
 const next=button(row,'▶',()=>{stop();slider.value=+slider.value+1;render()})
 const count=node(row,'span','mono')
 function stop(){clearInterval(interval);interval=null;run.textContent=+slider.value>=n-1?'重播':'播放'}
 function render(){const i=+slider.value;fn(i);count.textContent=(i+1)+' / '+n;back.disabled=!i;next.disabled=i>=n-1}
 slider.oninput=()=>{stop();render()};render()
 return i=>{slider.value=i;stop();render()}
}
function clear(){clearInterval(interval);interval=null}
function trace(){
 const menu=control(panel),caseSel=selector(menu,'任务',[['revision','版本变化'],['queue','队列延迟'],['prefill','预填充'],['tool','外部调用']],draw)
 const mode=selector(menu,'执行方式',[['parallel','并行'],['serial','串行']],draw)
 const box=node(panel,'div')
 function draw(){
  clear();box.replaceChildren()
  const row=data.trace.find(v=>v.case===caseSel.value&&v.policy===mode.value)
  const events=row.trace, end=Math.max(...events.map(e=>e.t_ms),.01)
  const starts=events.filter(e=>e.event==='tool_start')
  const timeline=node(box,'div','timeline')
  const lanes=starts.map(e=>{
   const r=node(timeline,'div','lane')
   node(r,'span','mono','v'+e.version+' · '+e.tool)
   const track=node(r,'div','track'),b=node(track,'i',e.version===row.version?'blue':'orange')
   b.style.left=e.t_ms/end*100+'%'
   const finish=events.find(t=>t.t_ms>=e.t_ms&&e.tool===t.tool&&e.version===t.version&&['tool_end','cancelled','timeout','error'].includes(t.event))
   return [b,e.t_ms,finish?.t_ms??end]
  })
  const info=node(box,'div','callout')
  player(box,events.length,i=>{
   const e=events[i]
   for(let [b,a,z] of lanes)b.style.width=Math.max(0,Math.min(e.t_ms,z)-a)/end*100+'%'
   info.textContent=num(e.t_ms,2)+' ms　v'+e.version+'　'+e.event+'　'+(e.tool||'')+(e.event==='stale_dropped'?'　旧版本已失效，丢弃回执。':'')
  },430)
  text(box,'第 1 轮实测。蓝色为有效版本，橙色为旧版本任务的本地生命周期。取消不保证远端停止。最终选择 '+row.answer+'，证据为 '+row.evidence.join('、')+'。')
 }
 draw()
 table(panel,['规则策略','正确数','中位 ms','P95 ms','丢弃旧回执'],['serial','parallel'].map(k=>{const a=data.agent[k];return [k,a.correct+'/'+a.n,num(a.median_ms,2),num(a.p95_ms,2),a.stale_dropped]}))
 text(panel,'实测使用本地异步计时和合成 RPC。注入相互矛盾的证据后，两种策略分别返回 '+data.fault.join('、')+'。')
}
function pages(){
 const menu=control(panel),choice=selector(menu,'缓存策略',methods.map(x=>[x,x]),draw,4), box=node(panel,'div')
 function draw(){
  clear();box.replaceChildren()
  const s=data.sim[choice.value],n=s.stats.capacity,events=s.sample,scale=Math.max(n,1)
  const top=node(box,'div','callout')
  const grid=node(box,'div','pool')
  const cells=Array.from({length:Math.min(144,n)},()=>node(grid,'i'))
  const details=node(box,'div','explain')
  if(!n)text(grid,'暂停池容量为零')
  player(box,events.length,i=>{
   const e=events[i]
   top.textContent='任务 '+e.id+'　/　第 '+e.turn+' 轮　·　'+num(e.start_ms)+' – '+num(e.end_ms)+' ms　·　'+e.outcome
   cells.forEach((c,j)=>c.style.opacity=String(.09+.91*Math.max(0,Math.min(1,(e.pool_after/scale*cells.length-j)))))
   details.textContent='调用结束后 '+e.pool_after+' / '+n+' 页。有效复用 '+e.cached_tokens+' 个词元，本次预填充 '+e.prefill+' 个。'+(e.victims.length?'本次淘汰任务 '+e.victims.join('、')+' 的缓存。':'')
  })
  text(box,'按执行顺序回放前 '+events.length+' 次调用。图中只表示已占用的比例，色块与物理页地址无关。调度器只统计暂停池，未计入当前正在计算的工作空间。')
 }
 draw()
}
function verify(){
 if(data.attention){
  caption(panel,'单词元 GQA · CPU 实测')
  table(panel,['算法','中位 ms','最大绝对误差','对照'],data.attention.methods.map(x=>[x.name,num(x.median_ms,4),x.max_abs_error.toExponential(2),x.passed?'通过':'失败']))
  caption(panel,'两层微型解码器 · 末位置 logits')
  table(panel,['场景','复用 / 重算','全算 ms','恢复 ms','最大误差'],data.resume.cases.map(x=>[x.name,x.reused_tokens+' / '+x.recomputed_tokens,num(x.full_median_ms,3),num(x.resume_median_ms,3),x.max_abs_error.toExponential(2)]))
  text(panel,'随机权重用于检验数值。装页耗时 '+num(data.resume.cache.pack_ms,3)+' ms 单独记录。跳过部分计算不保证小矩阵上的墙钟时间减少。')
 }else text(panel,'本次运行跳过了 NumPy 实验。')
 if(data.bench){
  const s=data.bench;caption(panel,'流式接口 · 本地模拟服务')
  table(panel,['测量请求','成功','失败','TTFT P50','TTFT P95'],[[s.requests,s.successes,s.failures,num(s.ttft_ms.p50)+' ms',num(s.ttft_ms.p95)+' ms']])
  text(panel,'客户端通过回环网络计时，服务端按配置发出合成帧。这些数字只用于验证测量路径。')
 }
}
function budget(){
 caption(panel,'单卡显存预算 · 均匀的全注意力层')
 const fields=node(panel,'div','numbers'),inputs={}
 for(const [k,s,v] of [['p','参数量 B',27],['b','权重 bit',4],['mem','单卡 GiB',24],['over','额外权重开销 %',8],['keep','运行预留 GiB',4],['layers','层数',32],['h','KV 头',8],['dim','头维',128],['width','KV 字节',2],['t','总上下文',8192],['page','每页词元',16]]){
  const input=node(node(fields,'label','',s),'input');input.type='number';input.value=v;input.min=0;input.step='any';inputs[k]=input;input.oninput=draw
 }
 const note=node(panel,'div','callout')
 function draw(){
  const a={}
  for(let [k,i] of Object.entries(inputs)){
   a[k]=i.valueAsNumber
   if(!Number.isFinite(a[k])||a[k]>1e9||a[k]<0||(!['over','keep'].includes(k)&&a[k]===0)||(['layers','dim','h','t','page'].includes(k)&&!Number.isInteger(a[k]))){note.textContent='请检查参数，张量维度和长度须为正整数。';return}
  }
  const w=a.p*1e9*a.b/8*(1+a.over/100)/2**30,b=2*a.layers*a.h*a.dim*a.width
  const one=b*Math.ceil(a.t/a.page)*a.page/2**30,free=a.mem-a.keep-w
  note.textContent='权重 '+num(w,2)+' GiB　/　每位置 '+num(b/1024,2)+' KiB　/　单请求 '+num(one,4)+' GiB　/　'+(free<0?'权重与预留已超出 '+num(-free,2)+' GiB':'静态上限 '+Math.floor(free/one)+' 条完整请求')
 }
 draw();text(panel,'参数为可修改的教学假设。真实模型需按配置核对层类型、滑动窗口、运行时反量化和工作区。')
}
function display(i){
 clear();tab=i;panel.replaceChildren()
 all('#tabs button').forEach((b,j)=>b.setAttribute('aria-pressed',j===i))
 const m=data.meta
 const study=isolated||data.online
 const stamp=i===5&&isolated?'已载入独立评测':(data===original?(document.body.classList.contains('report')?'本次运行':'随附记录'):'载入记录')+' · Python '+m.python+' · '+m.system
 $('#stamp').textContent=stamp+(i===5&&study?' · 留出 '+study.heldout.length+' 组':' · seed '+m.seed)

 ;[comparison,trace,pages,verify,budget,adaptive][i]()
}
const original=data
all('#tabs button').forEach((b,i)=>b.onclick=()=>display(i))
$('#import').onclick=()=>$('#upload').click()
$('#restore').onclick=()=>{isolated=null;data=original;$('#restore').hidden=true;display(tab)}
$('#upload').onchange=async e=>{
 const f=e.target.files[0];e.target.value=''
 if(!f)return
 const prior=data, previous=isolated
 try{
  if(f.size>8000000)throw Error()
  const d=JSON.parse(await f.text())
  const o=d.kind==='online'?d:d.online
  if(o){
   if(!o.heldout?.length||!o.development?.length||!o.config||o.comparisons?.length!==20||!o.grid?.length)throw Error()
   for(const key of ['shift','switch']){
    const tr=o.traces[key]
    if(!Array.isArray(tr)||!tr.length||tr.length>12000||tr.some(r=>!(Number.isFinite(r.index)&&Number.isFinite(r.scan)&&r.index>0&&r.scan>0)))throw Error()
   }
   for(const pair of ['fixed-lru','ema-fixed','ema-lru','selected-ema']){
    const rows=o.comparisons.filter(r=>r.test+'-'+r.base===pair)
    if(!['shift','switch','roomy','burst','mixed'].every(p=>rows.some(r=>r.preset===p)))throw Error()
    for(const r of rows)for(const key of ['ontime_rate','p95_ms','early_rate','late_rate','hit_rate','goodput']){
     const v=r.effects[key]
     if(![v.lo,v.hi,v.delta,v.positive,v.negative,v.ties].every(Number.isFinite))throw Error()
    }
   }
  }
  if(d.kind==='online'){
   isolated=d;display(5);$('#restore').hidden=false;say('仅更新在线估计。完整准入分歧请载入 results.json。');return
  }
  isolated=null
  if(d.schema!=='turnlab/1'||!methods.every(k=>d.sim[k]?.stats&&d.sim[k].sample?.length)||!d.trace?.length)throw Error()
  data=d;const old=tab;for(let i=0;i<6;i++)display(i);display(old);$('#restore').hidden=false;say('实验台已更新，正文算例仍采用原始条件。')
 }catch{isolated=previous;data=prior;display(0);say('请选择完整的 results.json 或 online.json。')}
}
display(data.online?5:0)
if(document.body.classList.contains('report'))$('#stamp').textContent=$('#stamp').textContent.replace('随附记录','本次运行')

