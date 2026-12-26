document.querySelector('#copy')?.addEventListener('click',async e=>{
 try{await navigator.clipboard.writeText(document.querySelector('#key').textContent);e.target.textContent='Copied'}
 catch{e.target.textContent='Select and copy manually'}
})
document.querySelectorAll('[data-confirm]').forEach(f=>f.onsubmit=()=>confirm('Disconnect this agent permanently? Its incident history will remain.'))
if(document.body.dataset.refresh)setInterval(()=>{if(!document.hidden&&!document.querySelector('input:focus')&&!document.querySelector('input[name=q],select:focus'))location.reload()},30000)
