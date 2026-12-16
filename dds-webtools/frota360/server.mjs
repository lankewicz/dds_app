import {monthlyPrices,lookupModel} from './prices.mjs'
import http from 'node:http'
import {readFile} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'
import pg from 'pg'
import {S3Client,PutObjectCommand,GetObjectCommand,DeleteObjectCommand} from '@aws-sdk/client-s3'
import assert from 'node:assert/strict'
for(const k of ['DATABASE_URL','AWS_ENDPOINT_URL_S3','AWS_REGION','AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY']){
 if(!process.env[k])throw Error('Variável ausente: '+k)
}
const db=new pg.Pool({connectionString:process.env.DATABASE_URL,max:4,connectionTimeoutMillis:20000})
const s3=new S3Client({forcePathStyle:true,endpoint:process.env.AWS_ENDPOINT_URL_S3,region:process.env.AWS_REGION})
const test=process.argv.includes('--test')
const name=test?'teste_'+randomUUID():'principal'
async function snapshot(){
 return (await db.query('SELECT revision, dados AS rows FROM frota360.garagens WHERE nome=$1',[name])).rows[0]
}
async function backup(data){
 const key=(test?'testes/':'backups/')+Date.now()+'-'+randomUUID()+'.json'
 const params={Bucket:'uploads',Key:key}
 const Body=JSON.stringify(data.rows)
 try{
  await s3.send(new PutObjectCommand({...params,Body,ContentType:'application/json'}))
  const result=await s3.send(new GetObjectCommand(params))
  assert.equal(await result.Body.transformToString(),Body)
  return {key,verified:true}
 }finally{if(test)await s3.send(new DeleteObjectCommand(params))}
}
import {validDocuments,duplicateTeam} from './documents.mjs'
function valid(rows){
 if(Array.isArray(rows)&&rows.some(row=>!row||!validDocuments(row)))return false
 return Array.isArray(rows)&&!duplicateTeam(rows)&&new Set(rows.map(x=>x?.id)).size===rows.length&&rows.every(x=>x&&typeof x.m==='string'&&[x.id,x.v,x.i].every(n=>Number.isSafeInteger(n)&&n>=0))
}
let origin
const server=http.createServer(async(req,res)=>{
 const send=(status,data)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(data))}
 try{
  if(req.headers.host!==new URL(origin).host)return send(403,{})
  const path=req.url.split('?')[0]
  if(req.method==='GET'){
   if(path.startsWith('/api/catalogo/')){
    const [, , ,month,code]=path.split('/')
    const model=await lookupModel(month,code)
    return model?send(200,model):send(404,{})
   }
   if(path.startsWith('/api/referencias/')){
    const prices=await monthlyPrices(path.split('/').at(-1))
    return prices?send(200,prices):send(404,{})
   }
   if(path==='/api/frota')return send(200,await snapshot())
   const html=path==='/'||path==='/index.html'
   if(!html&&!/^\/(precos|historico\/\d{3})\.js$/.test(path))return send(404,{})
   const content=await readFile(html?'.build/index.html':'dist'+path)
   res.writeHead(200,{'Content-Type':html?'text/html; charset=utf-8':'text/javascript','X-Frame-Options':'DENY'})
   return res.end(content)
  }
  if(req.method!=='POST'||req.headers.origin!==origin||req.headers['content-type']!=='application/json')return send(403,{})
  let raw=''
  req.setEncoding('utf8')
  for await(const chunk of req){raw+=chunk;if(raw.length>5000000)return send(413,{})}
  const {revision,rows}=JSON.parse(raw)
  if(path==='/api/backup'){
   const data=await snapshot()
   if(data.revision!==revision)return send(409,{})
   return send(200,await backup(data))
  }
  if(path!=='/api/frota'||!valid(rows))return send(400,{})
  const result=await db.query('UPDATE frota360.garagens SET dados=$1::jsonb, revision=revision+1 WHERE nome=$2 AND revision=$3 RETURNING revision',[JSON.stringify(rows),name,revision])
  return result.rowCount?send(200,result.rows[0]):send(409,{})
 }catch(e){console.error('API',e.code||e.name);send(500,{})}
})
try{
 await readFile('.build/index.html')
 await db.query("CREATE SCHEMA IF NOT EXISTS frota360; CREATE TABLE IF NOT EXISTS frota360.garagens(nome text PRIMARY KEY, revision integer NOT NULL DEFAULT 0, dados jsonb NOT NULL DEFAULT '[]')")
 await db.query('INSERT INTO frota360.garagens(nome) VALUES ($1) ON CONFLICT DO NOTHING',[name])
 await new Promise((ok,fail)=>server.once('error',fail).listen(test?0:3600,'127.0.0.1',ok))
 origin='http://127.0.0.1:'+server.address().port
 console.log('Frota360',origin)
 if(test){
  const call=async(path,body)=>{
   const r=await fetch(origin+'/api/'+path,body?{method:'POST',headers:{Origin:origin,'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
   assert.equal(r.status,200)
   return r.json()
  }
  assert.match(await (await fetch(origin)).text(),/Backup no Neon/)
  const rows=[{id:1,m:'Teste',v:12000,i:500}]
  const result=await call('frota',{rows,revision:0})
  assert.deepEqual((await call('frota')).rows,rows)
  console.log('OK PostgreSQL: gravacao e leitura via HTTP')
  assert.equal((await call('backup',result)).verified,true)
  console.log('OK uploads: envio, leitura, comparacao e exclusao')
 }
}catch(e){console.error('Falha:',e.code||e.name);process.exitCode=1}
finally{
 if(test||process.exitCode){
  server.close()
  if(test)await db.query('DELETE FROM frota360.garagens WHERE nome=$1',[name]).catch(()=>console.error('Falha ao limpar teste'))
  await db.end()
  s3.destroy()
 }
}
