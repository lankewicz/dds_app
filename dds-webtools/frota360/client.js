let revision, busy=false
async function request(path,body){
 const response=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
 if(!response.ok)throw Error(response.status===409?'A frota mudou. Recarregue a página antes de editar.':'Falha no Neon. Confira o terminal.')
 return response.json()
}
async function save(next){
 if(busy||revision===undefined)return
 busy=true
 try{
  const result=await request('frota',{revision,rows:next.rows})
  revision=result.revision
  state=next
  modal.close()
  draw()
 }catch(e){alert(e.message)}finally{busy=false}
}
cloud.onclick=async()=>{
 if(!state.rows.length||busy)return
 try{const result=await request('backup',{revision});alert('Backup verificado em uploads/'+result.key)}
 catch(e){alert(e.message)}
}
document.querySelector('main').inert=true
file.disabled=cloud.disabled=true
request('frota').then(data=>{
 revision=data.revision
 state.rows=data.rows
 draw()
 if(!data.rows.length)info.textContent='Frota vazia no Neon. Use Importar JSON para carregar seus veículos.'
 document.querySelector('main').inert=false
 file.disabled=cloud.disabled=false
}).catch(e=>info.textContent=e.message)
