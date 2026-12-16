function fleetReport(rows, keys, format='a4') {
 const createDocument = () => new window.jspdf.jsPDF({orientation:'landscape', unit:'pt', format})
 let doc = createDocument()
 const amount = k => ['v','i','total'].includes(k)
 const vehicle = sum(rows,'v'), equipment = sum(rows,'i')
 const totals = [
  ['v','Veículos',vehicle],
  ['i','Implementos',equipment],
  ['total','Patrimônio total ('+referenceTitle()+')',vehicle+equipment]
 ].filter(([key])=>key==='total'||keys.includes(key))
 const width = doc.internal.pageSize.getWidth()
 const height = doc.internal.pageSize.getHeight()
 const date = new Date().toLocaleDateString('pt-BR')
 const weights = {id:35,p:53,m:145,y:36,c:57,s:55,f:54,v:87,i:87,n:65,total:92}
 const scale = (width-56)/keys.reduce((n,k)=>n+weights[k],0)
 const table = {
  head:[keys.map(k=>({content:columns[k],styles:{halign:amount(k)?'right':'left'}}))],
  body:rows.map(row=>keys.map(k=>{
   const value=field(row,k)
   return amount(k)?money(value):String(value===''?'—':value)
  })),
  theme:'plain', startY:100, margin:{top:45,left:28,right:28,bottom:36},
  styles:{fontSize:8,cellPadding:{vertical:3,horizontal:4},textColor:'#193346',overflow:'linebreak'},
  headStyles:{fillColor:'#173748',textColor:'#ffffff',fontStyle:'bold'},
  alternateRowStyles:{fillColor:'#eff5f5'},
  columnStyles:Object.fromEntries(keys.map((k,j)=>[j,{
   cellWidth:weights[k]*scale,halign:amount(k)?'right':'left',
   fontStyle:k==='total'?'bold':'normal'
  }])),
  rowPageBreak:'avoid',showHead:'everyPage'
 }
 doc.autoTable(table)
 // Reserve space with the final row only if the closing summary would overflow.
 if(doc.getNumberOfPages()>1 && doc.lastAutoTable.finalY+55>height-36){
  doc=createDocument()
  doc.autoTable({...table,showFoot:'lastPage',foot:[[{content:'',colSpan:keys.length}]],
   footStyles:{minCellHeight:55,fillColor:false}})
  doc.lastAutoTable.finalY-=55
 }
 const pages=doc.getNumberOfPages()
 for(let page=1;page<=pages;page++){
  doc.setPage(page)
  doc.setFont('helvetica','bold').setFontSize(17).setTextColor('#12354a')
  doc.text('Frota360  |  Tabela da frota',28,32)
  doc.setFont('helvetica','normal').setFontSize(10)
  doc.text(rows.length+(rows.length===1?' veículo':' veículos')+'   /   '+date,width-28,31,{align:'right'})
  if(page===1 || page===pages){
   const y=page===1?45:doc.lastAutoTable.finalY+10
   doc.setFillColor('#e6f5f0').rect(28,y,width-56,45,'F')
   totals.forEach(([,label,value],j)=>{
    const x=40+j*(width-56)/totals.length
    doc.setFont('helvetica','normal').setFontSize(9).setTextColor('#365565').text(label,x,y+16)
    doc.setFont('helvetica','bold').setFontSize(13).setTextColor('#096459').text(money(value),x,y+34)
   })
  }
  doc.setFont('helvetica','normal').setFontSize(8).setTextColor('#526878')
  doc.text('Frota360   /   Valores em reais   /   '+referenceTitle(),28,height-17)
  doc.text('Página '+page+' de '+pages,width-28,height-17,{align:'right'})
 }
 return doc
}
