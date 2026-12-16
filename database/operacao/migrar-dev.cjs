const {Client} = require('../../dds-webtools/frota360/node_modules/pg');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const read = name => fs.readFileSync(path.join(__dirname,name),'utf8').replace(/^\uFEFF/,'');
const args = ['connection-string','br-still-cell-bdnjm5pd','--project-id','polished-fog-85409444','--database-name','produtividade'];
const link = execFileSync('neon',args,{encoding:'utf8',shell:process.platform==='win32'}).trim();
if(new URL(link).hostname.includes('-pooler')) throw Error('Use conexão direta');
const db = new Client({connectionString:link});
async function main(){
    await db.connect();
    await db.query('BEGIN');
    try {
        const status = (await db.query("SELECT current_database() AS banco, current_setting('neon.branch_id',true) AS branch")).rows[0];
        if(status.banco !== 'produtividade' || status.branch !== args[1]) throw Error('Destino não confirmado: '+JSON.stringify(status));
        await db.query("SET LOCAL lock_timeout='5s'");
        await db.query("SELECT pg_advisory_xact_lock(hashtext('dds-operacao'))");
        await db.query('CREATE SCHEMA IF NOT EXISTS operacao'); await db.query('CREATE TABLE IF NOT EXISTS operacao.migracoes (arquivo text PRIMARY KEY, sha256 text NOT NULL, aplicado_em timestamptz DEFAULT now())');
        for(const file of fs.readdirSync(__dirname).filter(x=>/^\d+_.*\.sql$/.test(x)).sort()){
            const sql=read(file).replace(/\r\n/g,'\n');
            const hash=require('node:crypto').createHash('sha256').update(sql).digest('hex');
            const prior=(await db.query('SELECT sha256 FROM operacao.migracoes WHERE arquivo=$1',[file])).rows[0];
            if(prior && prior.sha256!==hash) throw Error('Migração modificada: '+file);
            if(prior) continue;
            await db.query(sql);
            await db.query('INSERT INTO operacao.migracoes(arquivo,sha256) VALUES ($1,$2)',[file,hash]);
        }
        await db.query('SAVEPOINT exemplo');
        await db.query(read('teste.sql'));
        await db.query('ROLLBACK TO exemplo');
        const result=await db.query('SELECT (SELECT count(*) FROM operacao.municipios) AS cidades,(SELECT count(*) FROM operacao.equipes) AS equipes,(SELECT count(*) FROM producao.mensal) AS producao,(SELECT count(*) FROM operacao.movimentacoes) AS historico');
        await db.query('COMMIT');
        console.log(status,result.rows[0],'Testes concluídos');
    } catch(e){await db.query('ROLLBACK');throw e}
}
main().catch(e=>{console.error(e.code,e.message,e.where);process.exitCode=1}).finally(()=>db.end());

