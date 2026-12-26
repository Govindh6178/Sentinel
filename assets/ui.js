const search=document.querySelector('#search'), filter=document.querySelector('#filter')
function narrow(){
 let shown=0
 document.querySelectorAll('[data-state]').forEach(row=>{
   row.hidden=!(row.textContent.toLowerCase().includes(search.value.toLowerCase()) && (!filter.value||filter.value===row.dataset.state))
   if(!row.hidden)shown++
 })
 document.querySelector('#none').hidden=shown>0
}
search?.addEventListener('input',narrow)
filter?.addEventListener('change',narrow)
document.querySelector('#copy')?.addEventListener('click',async e=>{
 try{await navigator.clipboard.writeText(document.querySelector('#key').textContent);e.target.textContent='Copied'}
 catch{e.target.textContent='Select and copy manually'}
})
document.querySelectorAll('[data-confirm]').forEach(f=>f.onsubmit=()=>confirm('Disconnect this agent permanently? Its incident history will remain.'))
if(document.body.dataset.refresh)setInterval(()=>{if(!document.hidden&&!document.querySelector('input:focus')&&!search?.value&&!filter?.value)location.reload()},30000)
