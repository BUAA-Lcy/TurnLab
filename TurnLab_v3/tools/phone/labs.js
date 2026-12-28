;(()=>{
  'use strict'
  const add = (parent, tag, cls, text) => {
    const el = document.createElement(tag)
    if (cls) el.className = cls
    if (text != null) el.textContent = text
    parent.append(el)
    return el
  }
  const line = (root, text) => add(root, 'div', 'ml-caption', text)
  const box = root => add(root, 'div', 'ml-box')
  const fmt = n => Number(n.toFixed(3)).toString()
  function choose(root, title, options, initial, update) {
    const group = add(root, 'div', 'ml-controls')
    group.setAttribute('role','group')
    group.setAttribute('aria-label',title)
    const buttons = options.map((label,i)=>{
      const button = add(group, 'button', '', label)
      button.type = 'button'
      button.onclick = () => select(i)
      return button
    })
    function select(i){
      buttons.forEach((button,k)=>button.setAttribute('aria-pressed',String(k===i)))
      update(i)
    }
    select(initial)
  }
  function output(root) {
    const el = add(root, 'div', 'ml-results')
    el.setAttribute('aria-live','polite')
    return el
  }
  function pair(root, name, value) {
    const row = add(root, 'div','ml-pair')
    add(row,'span','',name)
    add(row,'strong','',value)
  }
  function bar(root, segments, max, deadline) {
    const track = add(root, 'div', 'ml-track')
    track.setAttribute('aria-hidden', 'true')
    segments.forEach(([cls, value])=>{
      add(track, 'span', cls).style.width = (100 * value / max)+'%'
    })
    if (deadline != null) add(track,'i').style.left = (100 * deadline / max)+'%'
  }
  function page(root) {
    line(root,'单层 FP16，2 个 KV 头，头维 64。每个位置占 2 × 2 × 64 × 2 = 512 B。切换序列长度，观察尾页。')
    const controls = add(root, 'div')
    const dest = output(root)
    choose(controls,'序列长度（词元）',[511,512,513],1,i=>{
      const n = 511+i, pages = Math.ceil(n/32), empty = pages*32-n
      dest.replaceChildren()
      const chart = box(dest)
      pair(chart,'第 '+pages+' 页（末页）', (32-empty)+' / 32 已用')
      const cells = add(chart,'div','ml-cells')
      cells.setAttribute('aria-hidden','true')
      for(let k=0;k<32;k++) add(cells,'span',k<32-empty?'ml-on':'')
      pair(dest,'有效 KV', (n*512).toLocaleString('en-US')+' B')
      pair(dest,'K/V 张量容量', (pages*32*512).toLocaleString('en-US')+' B')
      pair(dest,'空槽',empty+' 个 · '+empty/2+' KiB')
      add(dest,'div','ml-hint',[
        '末页尚余一个空槽。再追加一个词元是否需要新页？',
        '16 页均已填满。追加第 513 个词元时，分配容量将增加多少？',
        '新增的有效数据只有 512 B，整页分配却增加 16 KiB。页表另增 4 B。'
      ][i])
    })
    line(root,'这里计算的是张量容量。预分配页池可以直接取用空闲页，进程显存占用未必随之增加。')
  }
  function trim(root, task) {
    const budget = task.deadline_ms-task.arrival_ms
    const rows = ['whole','trim'].map(key=>{
      const item = task[key]
      return [item.ready_ms-task.arrival_ms, item.start_ms-item.ready_ms, item.end_ms-item.start_ms, item.end_ms-task.arrival_ms]
    })
    const delta = rows[1].map((n,i)=>n-rows[0][i])
    const tokens = task.trim.cached_tokens-task.whole.cached_tokens
    line(root,'种子 101 · 任务 '+task.id+'。裁尾多复用 '+tokens.toLocaleString('en-US')+' 个词元，能更早完成吗？')
    const controls = add(root,'div')
    const dest = output(root)
    choose(controls,'比较时间范围',['只看第二轮服务','从任务到达算起'],0,full=>{
      dest.replaceChildren()
      const chart = box(dest)
      const index = full ? 3 : 2
      const max = Math.max(full ? budget : 0,...rows.map(r=>r[index])) * 1.03
      if(full)line(chart,'竖线为截止时间，到达后 '+fmt(budget)+' ms。')
      rows.forEach((r,k)=>{
        const gap = budget-r[3]
        const status = (gap<0?'超时 ':'提前 ')+fmt(Math.abs(gap))+' ms'
        pair(chart,k?'部分裁尾':'整条淘汰',full ? status : fmt(r[2])+' ms')
        const service = ['ml-on',r[2]]
        bar(chart,full ? [['ml-ready',r[0]],['ml-wait',r[1]],service] : [service],max,full?budget:null)
      })
      if(full){
        const grid = add(dest,'table','ml-matrix')
        const header = add(grid,'tr')
        for(const text of ['单位 ms','整淘','裁尾','差值']) add(header,'th','',text)
        const labels = ['到就绪','排队','服务','总耗时']
        const colors = ['ml-ready','ml-wait','ml-on','']
        labels.forEach((label,i)=>{
          const tr = add(grid,'tr')
          const head = add(tr,'th')
          if(colors[i]) add(head,'i',colors[i])
          head.append(label)
          rows.forEach(r=>add(tr,'td','',fmt(r[i])))
          add(tr,'td','',(delta[i]>0?'+':'')+fmt(delta[i]))
        })
      }
      add(dest,'div','ml-hint',full ?
        '第二轮就绪推迟，排队又变长，抵消了服务时间的节省。裁尾最终晚了 '+fmt(delta[3])+' ms。' :
        '部分淘汰使服务时间缩短了 '+fmt(-delta[2])+' ms。选择“从任务到达算起”，判断任务能否按时完成。')
    })
    line(root,'第 18 课单服务台仿真。到就绪包含第一轮和工具等待。单个任务的结果不能代表整批收益。')
  }
  function recovery(root){
    line(root,'A 有 1 GiB 可用前缀，排队 90 ms。B 排队 20 ms，重算需 65 ms。迁移另有 8 ms 固定开销。')
    const input = box(root)
    const label = add(input,'label')
    const readout = add(label,'div','ml-pair')
    add(readout,'span','','有效带宽')
    const value = add(readout,'strong')
    const slider = add(label,'input')
    Object.assign(slider,{type:'range',min:'0',max:'50',step:'0.5',value:'25'})
    slider.setAttribute('aria-label','有效带宽 GiB/s')
    const quick = add(input,'div','ml-presets')
    for(const bw of [12.5,16,25]){
      const button = add(quick,'button','',bw+' GiB/s')
      button.type = 'button'
      button.onclick = ()=>{slider.value=bw; redraw()}
    }
    const controls = add(root,'div')
    const dest = output(root)
    let overlap
    function redraw(){
      const bw = slider.valueAsNumber
      value.textContent = bw+' GiB/s'
      const move = bw ? 8+1000/bw : Infinity
      const transfer = overlap ? Math.max(20,move) : 20+move
      const route = ['A 等待','B 重算','迁移到 B']
      const times = [90,85,transfer]
      const best = times.indexOf(Math.min(...times))
      const max = Math.max(...times.filter(Number.isFinite))
      dest.replaceChildren()
      route.forEach((name,k)=>{
        const v = times[k]
        pair(dest,name+(k===best?' · 最快':''), Number.isFinite(v)?fmt(v)+' ms':'不可用')
        bar(dest,[[k===best?'ml-on':'ml-ready',Number.isFinite(v)?v:0]],max)
      })
      const expr = overlap ? 'max(20, 8 + 1000 ÷ '+bw+')' : '20 + 8 + 1000 ÷ '+bw
      add(dest,'div','ml-hint',bw?'迁移耗时 = '+expr+' ≈ '+fmt(transfer)+' ms。':'带宽为零，无法迁移。')
    }
    slider.oninput=redraw
    choose(controls,'迁移与 B 排队',['排完队再迁移','排队时迁移'],0,i=>{overlap=!!i;redraw()})
    line(root,'试试 16 GiB/s 再切换时序。假设 B 有空间，重叠时整段迁移能与排队独立进行。按题设推算至可处理新内容，不含后续生成。')
  }
  window.phoneLab=(root,key,data)=>{
    root.replaceChildren()
    const el=add(root,'div','phone-lab')
    if(key==='page')page(el)
    if(key==='trim')trim(el,data.task)
    if(key==='recovery')recovery(el)
  }
})();
