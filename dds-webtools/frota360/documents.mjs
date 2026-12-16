export function validDocuments(row){
 const {chassi='',renavam='',crlvAno='',licenciamento='',docNotas=''}=row
 const {frotaChicoEletro:code=''}=row
 const {equipe=''}=row
 if(typeof equipe!=='string'||(equipe&&!/^[A-Z0-9_-]{1,32}$/.test(equipe)))return false
 if(typeof code!=='string'||(code&&!/^[A-Z]{2}-[0-9]{3}$/.test(code)))return false
 return [chassi,renavam,crlvAno,licenciamento,docNotas].every(value=>typeof value==='string')
  && (!chassi||/^[A-HJ-NPR-Z0-9]{17}$/.test(chassi))
  && (!renavam||/^\d{9,11}$/.test(renavam))
  && (!crlvAno||/^[12]\d{3}$/.test(crlvAno))
  && (!licenciamento||(/^[12]\d{3}-\d\d-\d\d$/.test(licenciamento)
   && Number.isFinite(Date.parse(licenciamento))
   && new Date(licenciamento).toISOString().startsWith(licenciamento)))
  && docNotas.length<=500
}

export function duplicateTeam(rows){
 const codes=new Set()
 for(const row of rows){
  if(!row.equipe)continue
  if(codes.has(row.equipe))return row.equipe
  codes.add(row.equipe)
 }
 return null
}
