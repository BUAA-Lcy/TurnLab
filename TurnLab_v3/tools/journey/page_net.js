// The two-layer decoder used in the page-address lesson. Stored weights are
// little-endian FP32. Arithmetic below uses JavaScript's double-precision Number.
const PageNet=(()=>{
  'use strict'
  const width=32, vocab=64, dim=8, queryHeads=4, kvHeads=2, layers=2

  function unpack(blobs,name,size){
    if(!Object.hasOwn(blobs,name)||typeof blobs[name]!=='string')throw Error('缺少参数 '+name)
    const bytes=atob(blobs[name])
    if(bytes.length!==4*size)throw Error('参数长度不符 '+name)
    const buffer=Uint8Array.from(bytes,c=>c.charCodeAt(0)).buffer
    const data=new DataView(buffer), values=new Float64Array(size)
    for(let j=0;j<size;j++){
      values[j]=data.getFloat32(4*j,true)
      if(!Number.isFinite(values[j]))throw Error('参数含非有限值 '+name)
    }
    return values
  }

  // x is a row vector. Matrix rows are contiguous in the checkpoint.
  function project(x,matrix){
    const cols=matrix.length/x.length
    const y=Array(cols).fill(0)
    for(let i=0;i<x.length;i++)
      for(let j=0;j<cols;j++)y[j]+=x[i]*matrix[i*cols+j]
    return y
  }
  function rms(x){
    const scale=Math.sqrt(x.reduce((s,v)=>s+v*v,0)/x.length+1e-6)
    return x.map(v=>v/scale)
  }
  function rotate(x,pos){
    for(let j=0;j<x.length;j+=2){
      const angle=pos*10000**(-(j%dim)/dim)
      const a=x[j],b=x[j+1],c=Math.cos(angle),s=Math.sin(angle)
      x[j]=a*c-b*s
      x[j+1]=a*s+b*c
    }
    return x
  }

  // Only past positions and the current position are in rows. One KV head
  // serves a consecutive group of query heads. Each layer has its own slice.
  function attend(q,rows,layer){
    const context=Array(width).fill(0)
    for(let h=0;h<queryHeads;h++){
      const query=h*dim, kv=(layer*kvHeads+Math.floor(h*kvHeads/queryHeads))*dim
      const scores=rows.map(row=>{
        let dot=0
        for(let j=0;j<dim;j++)dot+=q[query+j]*row.k[kv+j]
        return dot/Math.sqrt(dim)
      })
      const peak=Math.max(...scores)
      let mass=0
      for(let t=0;t<rows.length;t++){
        const w=Math.exp(scores[t]-peak)
        mass+=w
        for(let j=0;j<dim;j++)context[query+j]+=w*rows[t].v[kv+j]
      }
      for(let j=0;j<dim;j++)context[query+j]/=mass
    }
    return context
  }

  function load(blobs){
    if(!blobs||Object.keys(blobs).length!==2+6*layers)throw Error('参数清单不符')
    const embedding=unpack(blobs,'embedding',vocab*width)
    const output=unpack(blobs,'output',width*vocab)
    const blocks=Array.from({length:layers},(_,i)=>{
      const get=(key,n)=>unpack(blobs,'layers.'+i+'.'+key,n)
      return {wq:get('wq',width*width),wk:get('wk',width*kvHeads*dim),
        wv:get('wv',width*kvHeads*dim),wo:get('wo',width*width),
        up:get('up',width*width*2),down:get('down',width*width*2)}
    })

    function step(rows,id,pos=rows.length,observe=false){
      const row={k:[],v:[]}
      rows.push(row)
      let x=Array.from(embedding.subarray(id*width,(id+1)*width))
      for(let i=0;i<layers;i++){
        const block=blocks[i], h=rms(x)
        const q=rotate(project(h,block.wq),pos)
        row.k.push(...rotate(project(h,block.wk),pos))
        row.v.push(...project(h,block.wv))
        if(observe&&i===0){
          row.dots=rows.map(key=>q.slice(0,dim).reduce((sum,v,j)=>sum+v*key.k[j],0))
        }
        const attn=project(attend(q,rows,i),block.wo)
        x=x.map((z,j)=>z+attn[j])
        const hidden=project(rms(x),block.up).map(z=>Math.max(z,0))
        const ff=project(hidden,block.down)
        x=x.map((z,j)=>z+ff[j])
      }
      row.logits=project(rms(x),output)
      if(!row.logits.every(Number.isFinite))throw Error('模型计算出现非有限值')
    }

    function infer(ids,count=3){
      if(!Array.isArray(ids)||!ids.length||!Number.isSafeInteger(count)||count<1)
        throw Error('请输入非空词元序列和正整数输出长度')
      const tokens=[], rows=[]
      for(const id of ids){
        if(!Number.isInteger(id)||id<0||id>=vocab)throw Error('词元编号应为 0 到 63 的整数')
        step(rows,id)
      }
      for(let i=0;i<count;i++){
        const scores=rows[rows.length-1].logits
        const next=scores.indexOf(Math.max(...scores))
        tokens.push(next)
        // The last prediction is not an input and has no cache entry yet.
        if(i+1<count)step(rows,next)
      }
      return {tokens,rows}
    }
    // Keep the geometry experiment separate from generation. The reference
    // runs through all five inputs. Branches share immutable prefix rows
    // only where those rows were computed in the same coordinate system.
    infer.comparePositions=(ids,reuse)=>{
      if(!Array.isArray(ids)||ids.length!==5||ids.some(id=>!Number.isInteger(id)||id<0||id>=vocab)
          ||![2,4].includes(reuse))throw Error('请核对五个词元和复用长度')
      function run(prefix,number){
        const rows=prefix.slice()
        for(let i=prefix.length;i<ids.length;i++)step(rows,ids[i],number(i),i===ids.length-1)
        const {logits,dots}=rows.at(-1)
        return {logits,dots,choice:logits.indexOf(Math.max(...logits))}
      }
      const prefix=[],shifted=[]
      for(let i=0;i<reuse;i++){
        step(prefix,ids[i])
        step(shifted,ids[i],i+7)
      }
      return {
        full:run([],i=>i),resume:run(prefix,i=>i),
        shift:run(shifted,i=>i+7),reset:run(prefix,i=>i-reuse)
      }
    }
    return infer
  }
  return {load}
})()
