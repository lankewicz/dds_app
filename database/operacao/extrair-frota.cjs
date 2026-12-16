const {Client} = require('../../dds-webtools/frota360/node_modules/pg');
const fs = require('node:fs');
const path = require('node:path');
const db = new Client({connectionString:process.env.PG_LINK});
async function main(){
  await db.connect();
  await db.query('BEGIN READ ONLY');
  const result=await db.query(`SELECT revision, x->>'id' AS id, x->>'p' AS placa, x->>'equipe' AS equipe
    FROM frota360.garagens CROSS JOIN LATERAL jsonb_array_elements(dados) x
    WHERE nome='principal'`);
  await db.query('ROLLBACK');
  if(!result.rowCount) throw Error('Frota vazia');
  const out=path.resolve(__dirname,'../../saida_equipes/pre_migracao');
  fs.mkdirSync(out,{recursive:true});
  fs.writeFileSync(path.join(out,'frota.json'), JSON.stringify(result.rows));
  console.log('Veículos',result.rowCount);
}
main().catch(e=>{console.error(e.code||'erro'); process.exitCode=1}).finally(()=>db.end());
