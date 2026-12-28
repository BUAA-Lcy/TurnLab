"""Reuse the textbook's renderers while mounting only the visible reading unit."""
import re


def figure_script(book: str) -> str:
    """Compile the original scene definitions and a scoped, touch-friendly controller."""
    _, _, raw = book.partition("<script>")
    script, marker, _ = raw.partition("\n;\n{\nconst doc=document")
    targets = re.findall(r'<figure class="lab" id="lab-([\w-]+)"', book)
    renderers = re.findall(r"^lab\('([\w-]+)'", script, re.MULTILINE)
    if (not marker or not targets or len(set(targets)) != len(targets)
            or sorted(targets) != sorted(renderers) or "</script" in script.lower()):
        raise ValueError("book figure definitions no longer match the markup")

    # Leave the math, parameters, frames, and original step controls untouched.
    header = """function lab(id,title,modes,render,n,options=[]){
 const el=$('#lab-'+id)
 const no=$$('.lab').indexOf(el)+1"""
    mount = """const scenes=new Map(), mounted=new WeakSet()
function lab(id,...spec){scenes.set('lab-'+id,spec)}
function mount(el,title,modes,render,n,options=[]){
 const no=el.dataset.no"""
    if script.count(header) != 1:
        raise ValueError("review the textbook figure controller before compiling")
    script = script.replace(header, mount)
    return ";(()=>{\n" + script + r"""
function init(el) {
 const spec=scenes.get(el.id)
 if(!spec || mounted.has(el))return
 mount(el,...spec)
 mounted.add(el)
 const art=$('.scene',el), viewport=document.createElement('div')
 viewport.className='lab-viewport'
 viewport.setAttribute('aria-label',spec[0])
 viewport.setAttribute('role','group')
 art.replaceWith(viewport)
 viewport.append(art)
 const zoom=document.createElement('button')
 zoom.type='button'
 zoom.textContent='放大看图'
 zoom.className='lab-zoom'
 zoom.setAttribute('aria-pressed','false')
 $('.labtop',el).append(zoom)
 zoom.onclick=()=>{
   const big=viewport.classList.toggle('expanded')
   zoom.setAttribute('aria-pressed',String(big))
   zoom.textContent=big?'适应宽度':'放大看图'
   viewport.setAttribute('aria-label',spec[0]+(big?'，可横向滑动':''))
   viewport.tabIndex=big?0:-1
   viewport.scrollLeft=0
 }
}
window.showFigures=root=>{
 if(root.matches?.('.lab'))init(root)
 root.querySelectorAll('.lab').forEach(init)
}
})();
"""
