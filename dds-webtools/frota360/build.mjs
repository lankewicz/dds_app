import {readFile, mkdir, writeFile} from 'node:fs/promises'
import {Script} from 'node:vm'
import {execFileSync} from 'node:child_process'
execFileSync(process.execPath,['--check','server.mjs'])
const html=(await readFile('dist/index.html','utf8')).replaceAll('\r\n','\n')
const adapter=await readFile('client.js','utf8')
if(!html.includes('function save(next)')||!html.includes('draw()\n</script>')) throw Error('Layout inesperado')
const output=html.replace('function save(next)','function saveOffline(next)')
.replace(/let state=JSON.parse.*?, grouped=false/,'let state={rows:[], sample:false}, grouped=false')
.replace('draw()\n</script>',()=>adapter+'\n</script>')
.replace('Minha garagem','Frota360')
.replace('Salvo neste navegador','Neon PostgreSQL')
.replace('Substituir a lista deste navegador','Substituir a frota no Neon')
.replace('<nav>','<nav><button id="cloud">Backup no Neon</button>')
new Script(output.split('<script>')[1].split('</script>')[0])
await mkdir('.build',{recursive:true})
await writeFile('.build/index.html',output)
console.log('OK build Frota360')
