let revision, busy=false
async function request(path,body){
 const response=await fetch('./api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
 if(response.status===403)throw Error('Você não tem permissão para alterar a frota.')
 if(!response.ok)throw Error(response.status===409?'A frota mudou. Recarregue a página antes de editar.':'Falha no Neon. Confira o terminal.')
 return response.json()
}
async function save(next){
 if(busy||revision===undefined)return
 const repeated=duplicateTeam(next.rows)
 if(repeated)return alert('A equipe '+repeated+' já está vinculada a outro veículo. Confira os dois cadastros antes de salvar.')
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
 selectedMonth=Math.max(...[...localMonths].filter(n=>n<=currentMonth()))
 if(!Number.isFinite(selectedMonth))selectedMonth=null
 draw()
 selectMonth(currentMonth(),true)
 if(!data.rows.length)info.textContent='Frota vazia no Neon. Use Importar JSON para carregar seus veículos.'
 document.querySelector('main').inert=false
 file.disabled=cloud.disabled=false
}).catch(e=>info.textContent=e.message)
const exportMenu=document.createElement('details')
exportMenu.id='fleetExport'
exportMenu.innerHTML=`<summary class="btn">↓ Exportar</summary><div>
 <label for="fleetPaper">Papel</label>
 <select id="fleetPaper">
  <option value="a4">A4</option>
  <option value="a3">A3</option>
 </select>
 <button type="button" id="fleetPdf">Baixar PDF</button>
 <button type="button" id="fleetPrint">Imprimir tabela</button>
</div>`
const paper=exportMenu.querySelector('#fleetPaper')
paper.value=prefs.paper==='a3'?'a3':'a4'
paper.onchange=()=>{prefs.paper=paper.value;remember()}
backup.before(exportMenu)
backup.textContent='Exportar JSON'
exportMenu.querySelector('div').append(backup)
const exportStyle=document.createElement('style')
exportStyle.textContent=`
#fleetExport{position:relative}
#fleetExport summary{cursor:pointer;list-style:none}
#fleetExport>div{width:180px;position:absolute;right:0;top:calc(100% + 6px);z-index:100;display:grid;gap:4px;padding:6px;background:#142329;border:1px solid #345059;border-radius:12px;box-shadow:0 8px 22px #0006}
#fleetExport:not([open])>div{display:none}
#fleetExport label{padding:6px 10px 0;font-size:13px;color:#b5cdd1}
#fleetExport select{width:100%;margin-bottom:6px}
#fleetExport button{white-space:nowrap;text-align:left;width:100%}
`
document.head.append(exportStyle)
document.addEventListener('click',event=>{
 if(!exportMenu.contains(event.target)||event.target.closest('button'))exportMenu.open=false
})
exportMenu.onkeydown=event=>{
 if(event.key==='Escape'){exportMenu.open=false;exportMenu.querySelector('summary').focus()}
}
let printFrame
function exportFleet(print){
 if(!tableRows.length)return alert('Nenhum veículo na seleção para exportar.')
 const doc=fleetReport(tableRows,Object.keys(columns).filter(k=>!prefs.hidden.includes(k)),paper.value)
 if(!print)return doc.save('Frota360-'+new Date().toLocaleDateString('sv-SE')+'.pdf')
 if(printFrame){URL.revokeObjectURL(printFrame.src);printFrame.remove()}
 printFrame=document.createElement('iframe')
 printFrame.style.cssText='position:fixed;width:1px;height:1px;border:0;bottom:0;right:0'
 printFrame.title='Impressão da frota'
 printFrame.onload=()=>printFrame.contentWindow.print()
 printFrame.src=doc.output('bloburl')
 document.body.append(printFrame)
}
document.getElementById('fleetPdf').onclick=()=>exportFleet(false)
document.getElementById('fleetPrint').onclick=()=>exportFleet(true)
