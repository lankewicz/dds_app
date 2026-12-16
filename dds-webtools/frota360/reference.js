const monthPicker=document.createElement('select')
const monthLabel=document.createElement('label')
monthLabel.textContent='Mês de referência '
monthLabel.append(monthPicker)
monthLabel.style.cssText='display:flex;align-items:center;gap:10px;flex-wrap:wrap'
document.querySelector('main h1').after(monthLabel)
const monthNotice=document.createElement('small')
monthNotice.style.cssText='display:block;margin:0 0 12px;color:#f4cc85'
info.after(monthNotice)
const downloaded=new Map()
const localMonths=new Set()
const firstMonth=2025*12
const monthCode=n=>Math.floor(n/12)+'-'+String(n%12+1).padStart(2,'0')
const monthName=n=>new Date(Math.floor(n/12),n%12,1).toLocaleDateString('pt-BR',{month:'long',year:'numeric'})
function currentMonth(){
 const [y,m]=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Sao_Paulo'}).split('-')
 return Number(y)*12+Number(m)-1
}
if(typeof precos!=='undefined'){
 for(const fuels of Object.values(precos)){
  for(const series of Object.values(fuels))series.forEach((value,j)=>{if(value>0)localMonths.add(firstMonth+j)})
  if(localMonths.size===24)break
 }
}
let selectedMonth=null,monthMessage='',automatic=true,checking=false
const referenceTitle=()=>selectedMonth===null?'valores cadastrados':monthName(selectedMonth)
function referenceRows(rows){
 let missing=0
 const result=rows.map(row=>{
  if(selectedMonth===null)return row
  const key=String(row.f||'').trim()+'/'+row.y
  const fuels=downloaded.has(selectedMonth)?downloaded.get(selectedMonth)[key]:
   (typeof precos==='undefined'?null:precos[key])
  const options=row.combustivel?[fuels?.[row.combustivel]]:Object.values(fuels||{})
  const price=options.length===1?(Array.isArray(options[0])?options[0][selectedMonth-firstMonth]:options[0]):null
  if(!(price>0)){missing++;return row}
  return {...row,v:price}
 })
 monthNotice.textContent=[monthMessage,missing?missing+' de '+rows.length+' sem cotação FIPE única. Mantido o valor cadastrado.':''].filter(Boolean).join(' ')
 return result
}
async function selectMonth(target,auto){
 if(checking)return
 checking=true
 monthPicker.disabled=true
 const now=currentMonth()
 if(auto){
  monthPicker.replaceChildren()
  for(let n=now;n>=firstMonth;n--)monthPicker.add(new Option(monthName(n),String(n)))
  monthPicker.add(new Option('Valores cadastrados',''))
 }
 monthMessage=''
 try{
  if(target===null)selectedMonth=null
  else for(let n=target;n>=firstMonth;n--){
   if(!localMonths.has(n)&&!downloaded.has(n)){
    monthNotice.textContent='Buscando a tabela FIPE de '+monthName(n)+'…'
    const response=await fetch('./api/referencias/'+monthCode(n))
    if(response.ok)downloaded.set(n,await response.json())
    else if(response.status!==404)throw Error()
   }
   if(localMonths.has(n)||downloaded.has(n)){selectedMonth=n;break}
   if(!auto)break
  }
  if(selectedMonth!==target)monthMessage='Referência de '+monthName(target)+' ainda indisponível.'
 }catch{
  monthMessage='Não foi possível baixar a referência de '+monthName(target)+'.'
 }finally{
  monthPicker.value=selectedMonth===null?'':String(selectedMonth)
  monthPicker.disabled=false
  checking=false
  draw()
 }
}
monthPicker.onchange=()=>{
 automatic=monthPicker.value===String(currentMonth())
 selectMonth(monthPicker.value===''?null:Number(monthPicker.value),automatic)
}
function checkReference(){
 if(automatic&&revision!==undefined&&selectedMonth!==currentMonth())selectMonth(currentMonth(),true)
}
setInterval(checkReference,3600000)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)checkReference()})
function extendHistory(base,key){
 const end=Math.max(firstMonth+23,...downloaded.keys())
 const series={}
 for(const [fuelName,values] of Object.entries(base)){
  series[fuelName]=values.concat(Array(end-firstMonth-23).fill(null))
 }
 for(const [month,prices] of downloaded){
  for(const [fuelName,value] of Object.entries(prices[key]||{})){
   const values=series[fuelName]??=Array(end-firstMonth+1).fill(null)
   values[values.length-1-(end-month)]=value
  }
 }
 return {options:series,endMonth:end}
}
