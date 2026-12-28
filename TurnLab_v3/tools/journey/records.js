// Shared offline reader. The two experiments validate their own schemas.
// Only validated values and escaped strings are formatted into the page.
const LabRecords=(()=>{
  'use strict'
  const require=(ok,msg)=>{if(!ok)throw Error(msg)}
  const equal=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((v,i)=>v===b[i])
  const text=s=>typeof s==='string'&&s.trim()&&Array.from(s).length<=256&&!/[\p{C}\p{Z}]/u.test(s.replaceAll(" ",""))
  const sorted=xs=>[...xs].sort((a,b)=>a-b)
  const median=xs=>{
    const a=sorted(xs),i=Math.floor(a.length/2)
    return xs.length%2?a[i]:(a[i-1]+a[i])/2
  }
  const fmt=x=>Number(x.toPrecision(6))
  function summarize(samples,methods,rate){
    return methods.map((key,i)=>{
      const times=samples.map(row=>row[i]),ms=median(times)
      return [key,fmt(ms),fmt(sorted(times)[Math.ceil(.95*times.length)-1]),fmt(rate/ms)]
    })
  }
  const panel=`
      <div class="j-panel"><h2>复核实验记录</h2>
        <p>选择一份或两份 <code>summary.json</code>。本页只在本地读取，离开页面即清除所选文件。可将结论写入下方记录。文件检查只核对格式和记录是否一致。请保留原始文件与运行日志。</p>
        ${[0,1].map(i=>`<div class="w-file"><label>实验${i?'乙':'甲'}<input type="file" data-file="${i}" accept=".json,application/json"></label>
          <button data-clear="${i}" hidden>清除</button></div><div data-readout="${i}" aria-live="polite"></div>`).join('')}
        <p data-warning class="j-box" hidden></p>
      </div>
  `
  function attach(root,output,comparePair,bind){
    const entries=[],pending=[]
    const warning=root.querySelector('[data-warning]')
    function compare(){
      const [a,b]=entries
      warning.hidden=!a||!b
      warning.textContent=warning.hidden?'':comparePair(a,b)
    }
    for(const i of [0,1]){
      const input=root.querySelector('[data-file="'+i+'"]')
      const clear=root.querySelector('[data-clear="'+i+'"]')
      const result=root.querySelector('[data-readout="'+i+'"]')
      function reset(){
        pending[i]=null
        entries[i]=null
        clear.hidden=true
        result.replaceChildren()
        compare()
      }
      clear.onclick=()=>{input.value='';reset()}
      input.onchange=async()=>{
        reset()
        const file=input.files[0]
        if(!file)return
        pending[i]=file
        clear.hidden=false
        try{
          if(file.size>1024*1024)throw Error('文件超过 1 MiB，请检查选择的文件。')
          const contents=await file.text()
          if(pending[i]!==file)return
          const d=JSON.parse(contents)
          result.innerHTML=output(d)
          bind?.(result,d)
          entries[i]=d
          compare()
        }catch(e){
          if(pending[i]!==file)return
          const p=document.createElement('p')
          p.className='j-bad'
          p.textContent=e instanceof SyntaxError?'文件不是完整的 JSON。':e.message
          result.replaceChildren(p)
        }
      }
    }
  }
  // Compare a closed schema and reject duplicate keys, including escaped spellings.
  function checkObject(source,record,ref){
    const equal=(a,b)=>{
      if(b===null||typeof b!=='object')return a===b
      if(!a||typeof a!=='object'||Array.isArray(a)!==Array.isArray(b))return false
      return Object.keys(a).length===Object.keys(b).length&&Object.entries(b).every(([k,v])=>Object.hasOwn(a,k)&&equal(a[k],v))
    }
    if(!equal(record,ref))throw Error()
    const fields=s=>(s.match(/"(?:[^"\\]|\\.)*"\s*:?/g)||[]).filter(token=>token.endsWith(':')).length
    if(fields(source)!==fields(JSON.stringify(record)))throw Error()
  }
  function fp32(blob,n){
    const bytes=4*n
    if(typeof blob!=='string'||blob.length!==4*Math.ceil(bytes/3))throw Error()
    const raw=atob(blob)
    if(raw.length!==bytes)throw Error()
    const data=new DataView(Uint8Array.from(raw,c=>c.charCodeAt(0)).buffer)
    return i=>data.getFloat32(i*4,true)
  }
  return {fp32,checkObject,check:require,equal,text,median,fmt,summarize,panel,attach}
})();
