import {mkdir,readFile,writeFile,rename} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'

const pending=new Map()
const retryAfter=new Map()
export function parsePrices(text,month,catalog=Object.create(null)){
 const [header,...lines]=text.trim().split(/\r?\n/)
 const fields=header.split('\t')
 if(fields[1]!=='codigo_fipe'||fields[8]!=='valor_centavos'||fields[10]!=='mes_referencia'||fields[11]!=='ano_referencia')throw Error('Formato FIPEX inesperado')
 const prices=Object.create(null)
 for(const line of lines){
  const a=line.split('\t')
  if(a.length!==12||a[11]+'-'+a[10].padStart(2,'0')!==month)throw Error('Referência FIPEX inválida')
  if(a[7]!=='false'||!a[6]||!/^\d{6}-\d$/.test(a[1]))continue
  const value=Number(a[8]),key=a[1]+'/'+a[6]
  if(!Number.isSafeInteger(value)||value<=0)continue
  const model=catalog[a[1]]??={brand:a[3],model:a[2],category:a[0]}
  if(model.model!==a[2]||model.brand!==a[3])model.ambiguous=true
  const fuels=prices[key]??=Object.create(null)
  fuels[a[4]]=fuels[a[4]]===undefined||fuels[a[4]]===value?value:0
 }
 if(Object.keys(prices).length<10000)throw Error('Tabela FIPEX incompleta')
 return prices
}
async function load(month){
 const file='.cache/fipe-v2-'+month+'.json'
 try{return JSON.parse(await readFile(file,'utf8'))}catch(e){if(e.code!=='ENOENT'&&!(e instanceof SyntaxError))throw e}
 const url='https://huggingface.co/datasets/alanwgt/fipex-veiculos-brasil/resolve/main/'+month.replace('-','/')+'/fipex-prices.csv'
 const response=await fetch(url,{signal:AbortSignal.timeout(25000)})
 if(response.status===404)return null
 if(!response.ok)throw Error('FIPEX HTTP '+response.status)
 const catalog=Object.create(null)
 const prices=parsePrices(await response.text(),month,catalog)
 const data={prices,catalog}
 await mkdir('.cache',{recursive:true})
 const tmp=file+'.'+randomUUID()
 await writeFile(tmp,JSON.stringify(data))
 await rename(tmp,file)
 return data
}
async function monthlyData(month){
 const today=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Sao_Paulo'}).slice(0,7)
 if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)||month<'2025-01'||month>today)return null
 if((retryAfter.get(month)||0)>Date.now())return null
 if(!pending.has(month))pending.set(month,load(month).then(data=>{
  if(!data)retryAfter.set(month,Date.now()+3600000)
  return data
 }).finally(()=>pending.delete(month)))
 return pending.get(month)
}

export async function monthlyPrices(month){
 return (await monthlyData(month))?.prices
}
export async function lookupModel(month,code){
 if(!/^\d{6}-\d$/.test(code))return null
 const data=await monthlyData(month)
 const model=data?.catalog[code]
 if(!model||model.ambiguous)return null
 return model
}
