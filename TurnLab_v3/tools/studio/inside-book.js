'use strict'
// This script only runs inside the sandboxed textbook, never in the surrounding lab.
const turnlabReport=(event,value)=>parent.postMessage({book:'turnlab/reading/1',event,value},'*')
const turnlabStorage={
  saved:/* initial-reading-state */null,
  getItem(key){return key==='ai-textbook-3'?JSON.stringify(this.saved):null},
  setItem(key,data){
    if(key!=='ai-textbook-3')return
    this.saved=JSON.parse(data)
    turnlabReport('progress',this.saved)
  }
}
function turnlabGoto(id){
  const target=document.getElementById(id)
  if(!target)return
  const overlay=document.querySelector('dialog[open]')
  if(overlay)overlay.close()
  document.body.classList.remove('sidenav')
  const discussion=target.closest('.ed-think details')
  if(discussion)discussion.open=true
  target.scrollIntoView({block:'start'})
}
window.addEventListener('message',e=>{
  if(e.source!==parent||e.data?.book!=='turnlab/reading/1'||e.data.event!=='goto')return
  // A previously hidden frame can still have its old viewport until the resize step.
  requestAnimationFrame(()=>turnlabGoto(e.data.value))
})
document.addEventListener('click',e=>{
  const lesson=e.target.closest('[data-supplement]')
  if(lesson){turnlabReport('supplement',lesson.dataset.supplement);return}
  const action=e.target.closest('[data-join]')
  if(action){turnlabReport('join',action.dataset.join);return}
  const a=e.target.closest('a[href^="#"]')
  if(!a||e.defaultPrevented)return
  e.preventDefault()
  const id=a.getAttribute('href').slice(1)
  turnlabGoto(id);turnlabReport('position',id)
})
window.addEventListener('load',()=>turnlabReport('ready',true))
