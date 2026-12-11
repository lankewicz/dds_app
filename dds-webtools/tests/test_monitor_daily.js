const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const zlib = require('node:zlib');
const root = path.join(__dirname, '..');
let now = Date.parse('2026-11-24T10:00:00-03:00');
class Clock extends Date {
  constructor(...args) { super(...(args.length ? args : [now])); }
  static now() { return now; }
}
const logs = [];
const docs = new Map();
let listingCalls = 0, fileCalls = 0, unavailable = false;
const elements = {kpis: {innerHTML: ''}, activityFeedPanel: {hidden: false}};
const context = vm.createContext({Intl, URLSearchParams, Map, Set, Clock, Date: Clock, Promise, JSON,
  Uint8Array, TextDecoder, Response, Blob, DecompressionStream, console,
  document: {getElementById: name => elements[name], createElement: () => ({style:{}}),
    head:{appendChild() {}}, addEventListener() {}},
  window: {monitorUtils: {escapeHtml: value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')},
    orangeTorre: {
      listData: async () => {
        listingCalls++;
        if (unavailable) throw Error('offline');
        return {entries: [...docs.keys()].map(date => ({kind:'file', name:`${date}.json.gz`}))};
      },
      downloadData: async relative => {
        fileCalls++;
        const doc = docs.get(relative.split('/').at(-1).slice(0,10));
        const body = typeof doc === 'string' ? doc : JSON.stringify(doc);
        return {source:'orangepi', blob:new Blob([zlib.gzipSync(body)])};
      },
    },
  },
});
for (const file of ['hosting/monitor-daily.js','hosting/monitor-direct.js','monitor/static/js/monitor_cards.js'])
  vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),context);
const daily = context.window.monitorDaily;
const stamp = '2026-11-24T05:00:00-03:00';
const document = (date, company='ChicoEletro') => ({data:date, empresa:company, collectedAt:stamp,
  resumoEquipes:{registros:[{equipe:'E1',servicosExecutados:5,kmInformado:100,kmAutorizadoFinal:90},
    {equipe:'E1',servicosExecutados:2,kmInformado:20,kmAutorizadoFinal:18}]}});
const card = key => ({teamKey:key,equipe:key,active:true,setor:'A',ddsHistory:['ok'],ddsDays:['2026-11-23'],
  ddsTimes:{},estado:'EXECUCAO',operacional:{veiculo:key},rotalogSnapshot:{ordensServico:{atual:{statusAtual:'EXECUCAO'}}}});
const projection = stale => ({company:'ChicoEletro',empresa:'ChicoEletro',serverTime:stamp,collectedAt:stamp,
  items:[card('E1'),card('E2')],sources:{rotalog:{stale,updatedAt:new Clock().toISOString()}}});
(async () => {
  docs.set('2026-11-23',document('2026-11-23'));
  docs.set('2026-11-24',document('2026-11-24')); // Current day must not replace yesterday.
  let result = await daily.adapt(projection(true),'ChicoEletro');
  assert.equal(result.monitorMode,'daily');
  assert.equal(result.dailyReferenceDate,'2026-11-23');
  assert.equal(result.dailyOutdated,false);
  assert.equal(result.items[0].dailySummary.services,7);
  assert.equal(result.items[0].dailySummary.kmInformed,undefined);
  assert.equal(result.items[0].dailySummary.kmAuthorized,undefined);
  assert.equal(result.items[1].dailySummary.services,null);
  assert.equal(result.items[0].rotalogSnapshot,null);
  assert.equal(result.items[0].estado,'HISTORICO_DIARIO');
  assert.equal(result.items[0].ddsHistory[0],'ok');
  assert.equal(result.items[0].active,true);
  assert.equal(result.items[0].setor,'A');
  assert.equal(projection(true).items[0].estado,'EXECUCAO');
  await daily.adapt(projection(true),'ChicoEletro');
  assert.equal(listingCalls,1); assert.equal(fileCalls,1);
  const recovered = await daily.adapt(projection(false),'ChicoEletro');
  assert.equal(recovered.monitorMode,'realtime');
  assert.equal(recovered.items[0].estado,'EXECUCAO');
  assert.equal(listingCalls,1);
  // A frozen projection that once said healthy still expires by timestamp.
  assert.equal(daily.realtimeValid({...projection(false),sources:{rotalog:{stale:false,updatedAt:stamp}}}),false);
  // Generic staleness in unrelated DDS/catalog data must not disable valid realtime.
  assert.equal(daily.realtimeValid({...projection(false),stale:true}),true);
  assert.match(daily.syncLabel(result,()=>'-'),/Modo diário.*23\/11\/2026/);
  assert.throws(()=>daily.normalize(document('2026-11-23','Other'),'ChicoEletro','2026-11-23'));
  assert.throws(()=>daily.normalize(document('2026-11-23'),'ChicoEletro','2026-11-22'));
  const invalid=document('2026-11-23'); invalid.resumoEquipes.registros[0].servicosExecutados=-1;
  assert.throws(()=>daily.normalize(invalid,'ChicoEletro','2026-11-23'));
  // Corrupt newest day: use older valid date with a warning.
  docs.set('2026-11-23','corrupt'); docs.set('2026-11-22',document('2026-11-22'));
  result=await daily.adapt(projection(true),'ChicoEletro',true);
  assert.equal(result.dailyReferenceDate,'2026-11-23');
  assert.ok(result.dailyWarning);
  unavailable=true;
  result=await daily.adapt(projection(true),'ChicoEletro',true);
  assert.equal(result.dailyReferenceDate,'2026-11-23'); assert.match(result.dailyWarning,/Mantida/);
  const other=await daily.adapt({...projection(true),company:'Other'},'Other');
  assert.equal(other.monitorMode,'stale'); assert.ok(other.dailyWarning);
  unavailable=false;
  docs.set('2026-11-22',document('2026-11-22','EmpresaTeste'));
  const old=await daily.adapt({...projection(true),company:'EmpresaTeste'},'EmpresaTeste');
  assert.equal(old.dailyReferenceDate,'2026-11-22'); assert.equal(old.dailyOutdated,true);
  // UI uses daily metrics, retains DDS, escapes names and updates signatures.
  vm.runInContext('ddsSequenceHtml = () => "<div>DDS preservado</div>";',context);
  const html=context.window.monitorCards.tile({...result.items[0],equipe:'<script>'});
  assert.ok(html.includes('&lt;script>')); assert.ok(!html.includes('<script>'));
  assert.ok(html.includes('DDS preservado')); assert.ok(!html.includes('KM informado'));
  assert.ok(!html.includes('EXECUCAO')); assert.ok(!html.includes('ART 66'));
  context.window.monitorCards.renderDailyKpis(result.items);
  assert.ok(elements.kpis.innerHTML.includes('7 serviços'));
  assert.ok(!elements.kpis.innerHTML.includes('km'));
  assert.ok(!elements.kpis.innerHTML.includes('Equipes em aberto'));
  const signature=context.window.monitorCards.getTeamUpdateSignature(result.items[0]);
  assert.notEqual(signature,context.window.monitorCards.getTeamUpdateSignature({...result.items[0],dailySummary:{...result.items[0].dailySummary,services:8}}));
  const historical = document('2026-11-21');
  const completed = {equipe:'E1',protocolo:'123',inicioExecucao:'21/11/26 09:50',fimExecucao:'21/11/26 10:00'};
  historical.servicos = [completed, {...completed,kmInformado:50},
    {...completed,protocolo:'124',fimExecucao:'21/11/26 11:00'},
    {equipe:'E1',protocolo:'125'}, {...completed,equipe:'E2'}];
  docs.set(historical.data,historical);
  const dates = await daily.listDates('ChicoEletro');
  assert.equal(dates.includes('2026-11-24'),false);
  assert.equal(dates.at(-1),'2026-11-21');
  const history = await daily.readServiceHistory('ChicoEletro',historical.data,'e1');
  assert.equal(history.total,7);
  assert.equal(history.services.map(row=>row.protocol).join(','),'124,123');
  assert.deepEqual(Object.keys(history.services[0]),['protocol','start','end']);
  await assert.rejects(daily.readServiceHistory('Other',historical.data,'E1'));
  docs.set('2026-11-23',document('2026-11-23'));
  const inactive = key => ({...card(key), active:false, ddsHistory:[], ddsDays:[]});
  const activityItems = [
    inactive('E1'),
    {...inactive('E2'),ddsDays:['2026-11-24'],ddsHistory:['ok']},
    {...inactive('E3'),turnoInicio:'2026-11-24T07:00:00-03:00'},
    {...inactive('E4'),turnoInicio:'2026-11-01T07:00:00-03:00'},
    inactive('E5'),
  ];
  for (const stale of [true,false]) {
    const classified = await daily.adapt({...projection(stale),items:activityItems},'ChicoEletro',true);
    assert.equal(classified.items.map(item=>item.active).join(','),'true,true,true,false,false');
    assert.equal(activityItems[0].active,false);
  }
  const fromDaily = await daily.adapt({company:'ChicoEletro',items:[],collectionFailed:true},'ChicoEletro');
  assert.equal(fromDaily.monitorMode,'daily');
  assert.equal(fromDaily.empresa,'ChicoEletro');
  assert.equal(fromDaily.items.length,1);
  assert.equal(fromDaily.items[0].teamKey,'E1');
  assert.equal(fromDaily.items[0].dailySummary.services,7);
  assert.equal(fromDaily.items[0].turnoInicio,null);
  console.log('OK: modo diário, volta automática, datas, métricas oficiais, cache, corrupção, isolamento, DDS e cartões.');
})().catch(error=>{console.error(error);process.exitCode=1;});
