const modelCache=new Map()
async function getModel(code,month){
 const key=monthCode(month)+'/'+code
 if(modelCache.has(key))return modelCache.get(key)
 const response=await fetch('./api/catalogo/'+key)
 if(!response.ok)return null
 const model=await response.json()
 modelCache.set(key,model)
 return model
}
function setupRegistration(row){
 setupDocuments(row)
 const equipe=editor.elements.equipe
 equipe.placeholder='Ex.: E3K61'
 equipe.maxLength=32
 equipe.pattern='[A-Z0-9_\\-]+'
 equipe.title='Código da equipe no DDS. Deixe vazio se o veículo estiver disponível.'
 equipe.oninput=()=>{
  const pos=equipe.selectionStart
  equipe.value=equipe.value.toUpperCase().trim()
  equipe.setSelectionRange(pos,pos)
 }
 const code=editor.elements.frotaChicoEletro
 code.placeholder='VU-001'
 code.pattern='[A-Z]{2}-[0-9]{3}'
 code.title='Duas letras e três números, como VU-001'
 code.oninput=()=>{
  const start=code.selectionStart
  const value=code.value.toUpperCase().replace(/^([A-Z]{2})(?=[0-9])/,'$1-')
  if(value===code.value)return
  const cursor=start+(start>2?value.length-code.value.length:0)
  code.value=value
  code.setSelectionRange(cursor,cursor)
 }
 const {f,y,m,c,v}=editor.elements
 const month=selectedMonth
 const data=downloaded.get(month)??(typeof precos==='undefined'?{}:precos)
 const manual=new Set()
 const filled=new Set()
 const years=document.createElement('datalist')
 years.id='modelYears'
 y.setAttribute('list',years.id)
 y.inputMode='numeric'
 f.placeholder='000000-0'
 f.inputMode='numeric'
 fields.prepend(f.parentElement,y.parentElement)
 m.parentElement.style.gridColumn='1 / -1'

 const fuelLabel=document.createElement('label')
 const choice=document.createElement('select')
 fuelLabel.textContent='Combustível'
 choice.name='combustivel'
 fuelLabel.append(choice)
 fuelLabel.hidden=true
 const modelNote=document.createElement('small'),priceNote=document.createElement('small')
 for(const note of [modelNote,priceNote])note.style.cssText='display:block;margin:6px 0;color:#92dacc'
 f.parentElement.append(modelNote,years)
 v.parentElement.append(priceNote)
 fields.insertBefore(fuelLabel,v.parentElement)
 editor.elements.s.parentElement.style.gridColumn='1 / -1'
 let sequence=0
 function assign(input,value){
  if(manual.has(input))return
  input.value=value
  filled.add(input)
 }
 for(const input of [m,c,v])input.oninput=()=>{
  if(input.value==='')manual.delete(input)
  else manual.add(input)
  filled.delete(input)
  if(input===v)priceNote.textContent=''
 }
 function quote(){
  const options=data[f.value+'/'+y.value.trim()]||{}
  const fuels=Object.keys(options)
  const last=choice.value
  choice.replaceChildren(new Option('Selecione o combustível',''),...fuels.map(name=>new Option(name,name)))
  choice.value=fuels.length===1?fuels[0]:fuels.includes(last)?last:''
  choice.required=fuels.length>1
  fuelLabel.hidden=fuels.length<2
  const series=options[choice.value]
  const price=Array.isArray(series)?series[month-firstMonth]:series
  if(filled.delete(v))v.value=''
  priceNote.textContent=''
  if(month===null)priceNote.textContent='Selecione um mês de referência para consultar o preço.'
  else if(fuels.length>1&&!choice.value)priceNote.textContent='Escolha o combustível para consultar a FIPE.'
  else if(price>0){
   assign(v,(price/100).toFixed(2))
   priceNote.textContent='FIPE · '+monthName(month)+' · '+money(price)
  }else if(y.value.length===4&&f.value)priceNote.textContent='Sem cotação neste mês. Confira o valor manualmente.'
  calc()
 }
 function updateCode(){
  const token=++sequence
  const digits=f.value.trim().replace(/^(\d{6})-?(\d)$/,'$1-$2')
  if(/^\d{6}-\d$/.test(digits))f.value=digits
  const code=f.value
  for(const input of [m,c])if(filled.delete(input))input.value=''
  years.replaceChildren()
  modelNote.textContent=''
  choice.replaceChildren()
  quote()
  if(!/^\d{6}-\d$/.test(code))return
  const available=Object.keys(data).filter(k=>k.startsWith(code+'/')).map(k=>k.split('/')[1]).sort().reverse()
  years.replaceChildren(...available.map(year=>new Option(year,year)))
  modelNote.textContent='Buscando modelo…'
  const ref=month??Math.max(...localMonths,currentMonth())
  getModel(code,ref).catch(()=>null).then(model=>model||ref===currentMonth()?model:getModel(code,currentMonth()).catch(()=>null)).then(model=>{
   if(token!==sequence||!fields.contains(f))return
   if(!model){
    modelNote.textContent='Modelo indisponível. Preencha manualmente.'
    return
   }
   assign(m,model.brand+' '+model.model)
   assign(c,model.category.charAt(0).toUpperCase()+model.category.slice(1))
   modelNote.textContent=available.length?available.length+' anos disponíveis.':'Sem anos disponíveis na base local.'
  })
 }
 f.oninput=updateCode
 y.oninput=quote
 choice.onchange=quote
 if(row){
  if(row.combustivel)choice.add(new Option(row.combustivel,row.combustivel))
 }else{
  v.value=''
 }
}
 
function setupDocuments(row){
 const section=document.createElement('fieldset')
 section.style.cssText='grid-column:1/-1;min-width:0;margin:8px 0;border:1px solid #728899;border-radius:12px;padding:12px'
 section.innerHTML=`<legend>Documentação · opcional</legend>
 <div class="pair">
 <label>Chassi<input name="chassi" pattern="[A-HJ-NPR-Z0-9]{17}" placeholder="17 caracteres" title="17 letras ou números, sem I, O ou Q"></label>
 <label>Renavam<input name="renavam" inputmode="numeric" pattern="[0-9]{9,11}" placeholder="9 a 11 dígitos" title="Informe de 9 a 11 dígitos"></label>
 <label>Exercício do CRLV<input name="crlvAno" inputmode="numeric" pattern="[12][0-9]{3}" placeholder="AAAA"></label>
 <label>Vencimento do licenciamento<input type="date" name="licenciamento" min="1000-01-01" max="2999-12-31"></label>
 <small style="grid-column:1/-1" aria-live="polite"></small>
 <label style="grid-column:1/-1">Observações da documentação<textarea style="display:block;width:100%;box-sizing:border-box;font:inherit;background:transparent;color:inherit;border-radius:8px;padding:8px" rows="2" maxlength="500" name="docNotas"></textarea></label>
 </div>`
 fields.append(section)
 for(const input of section.querySelectorAll('[name]'))input.value=row?.[input.name]??''
 const {chassi,renavam,licenciamento}=editor.elements
 for(const input of [chassi,renavam])input.oninput=()=>{
  const clean=input.value.toUpperCase().replace(/[.\s-]/g,'')
  if(clean!==input.value)input.value=clean
 }
 const status=section.querySelector('small')
 function updateStatus(){
  const now=new Date()
  const days=(licenciamento.valueAsNumber-Date.UTC(now.getFullYear(),now.getMonth(),now.getDate()))/86400000
  status.hidden=!Number.isFinite(days)
  status.textContent=days<0?'Licenciamento vencido':days===0?'Vence hoje':days===1?'Vence amanhã':'Vence em '+days+' dias'
  status.style.color=days<=30?'#ffbd70':'#92dacc'
 }
 licenciamento.oninput=updateStatus
 updateStatus()
}

