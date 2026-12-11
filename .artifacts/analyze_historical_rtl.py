"""Read-only analysis. Produces candidates, never rewrites team/production data."""
import os, json, gzip, re, calendar, html
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from google.cloud import storage

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/rtl-historico-2026'; OUT.mkdir(parents=True,exist_ok=True)
CACHE=ROOT/'.artifacts/rtl-history-2026'; CACHE.mkdir(parents=True,exist_ok=True)
inventory=json.loads((ROOT/'.artifacts/historical-rtl-inventory.json').read_text(encoding='utf-8'))
registry=inventory['registry']
os.environ['GOOGLE_APPLICATION_CREDENTIALS']=str(ROOT/'firebase_config.json')
client=storage.Client(project='dds-treinamentos'); bucket=client.bucket('dds-treinamentos.firebasestorage.app')
START='2026-06-01'; END='2026-11-25'
paths=[p for folder in ('quilometragem/diario/','eletricistas/diario/') for p in inventory[folder] if START<=p.rsplit('/',1)[-1][:10]<=END]

def read(path):
    cache=CACHE/path.split('/rotalog/',1)[1]
    try:
        raw=cache.read_bytes() if cache.exists() else bucket.blob(path).download_as_bytes(timeout=30,retry=None)
        if not cache.exists(): cache.parent.mkdir(parents=True,exist_ok=True); cache.write_bytes(raw)
        return path,json.loads(gzip.decompress(raw) if raw[:2]==b'\x1f\x8b' else raw),None
    except Exception as exc: return path,{},type(exc).__name__

with ThreadPoolExecutor(max_workers=10) as pool: loaded=list(pool.map(read,paths))
names={}; events={}; issues=[]; partial=0; personnel_rows=[]

def registration(value):
    value=str(value or '').strip()
    return value if re.fullmatch(r'\d+',value) else ''

def day_of(reference):
    match=re.search(r'\d{2}/\d{2}/\d{4}',str(reference or ''))
    try:return datetime.strptime(match.group(),'%d/%m/%Y').date().isoformat() if match else None
    except ValueError:return None

def add(code, day, crew, source, ref, agency='', contract='', identity=''):
    global partial
    code=str(code or '').strip().upper()
    members={registration(reg):str(name or '').strip() for reg,name in crew if registration(reg)}
    names.update({k:v for k,v in members.items() if v})
    if len(members)!=2 or not re.fullmatch(r'E[A-Z0-9]{3,7}',code):partial+=1; return
    if not day or not START<=day<=END:return
    key=(tuple(sorted(members)),code,day)
    event=events.setdefault(key,{'crew':sorted(members),'code':code,'day':day,'sources':[], 'shiftReferences':[], 'agencies':[], 'contracts':[], 'identities':[]})
    for field,value in [('sources',source),('shiftReferences',ref),('agencies',agency),('contracts',contract),('identities',identity)]:
        if value and value not in event[field]:event[field].append(value)

for path,payload,error in loaded:
    if error:issues.append({'kind':'read_error','source':path,'error':error});continue
    file_day=path.rsplit('/',1)[-1][:10]; document_day=str(payload.get('data') or '')
    company=str(payload.get('empresa') or payload.get('empresaKey') or payload.get('company') or '')
    if company and company.casefold()!='chicoeletro':issues.append({'kind':'other_company','source':path});continue
    if document_day!=file_day:issues.append({'kind':'document_date_mismatch','source':path,'fileDay':file_day,'documentDay':document_day});continue
    if '/eletricistas/' in path:
        for row in payload.get('registros',[]):personnel_rows.append({'day':document_day,'source':path,**row})
        continue
    for row in (payload.get('resumoEquipes') or {}).get('registros',[]):
        ref=row.get('turnoReferencia'); shift_day=day_of(ref)
        if shift_day!=file_day:
            issues.append({'kind':'shift_date_mismatch' if shift_day else 'missing_shift_date','source':path,'fileDay':file_day,'shiftDay':shift_day,'code':row.get('equipe'),'shiftReference':ref})
            continue
        crew=[(row.get(f'eletricista{i}Registro'),row.get(f'eletricista{i}Nome')) for i in (1,2)]
        add(row.get('equipe'),shift_day,crew,path,ref,row.get('agencia'),row.get('contrato'))

for identity,team in registry.get('teams',{}).items():
    professionals={str(p.get('professionalId')):p for p in team.get('professionals',[])}
    for person in professionals.values():
        reg=registration(person.get('registration'))
        if reg and person.get('fullName'): names[reg]=person['fullName']
    for row in team.get('crewHistory',[]):
        ref=row.get('shiftReference'); day=day_of(ref)
        if not day:
            issues.append({'kind':'registry_missing_shift_date','identity':identity,'observedAt':row.get('observedAt')});continue
        crew=[]
        for pid in row.get('professionalIds',[]):
            person=professionals.get(str(pid),{})
            crew.append((person.get('registration') or pid,person.get('fullName')))
        add(row.get('vehicleCode'),day,crew,'dados/chicoeletro/rotalog/equipes/team-registry.json.gz',ref,identity=identity)

# Daily personnel files have no shift timestamp: corroborate, never date a transfer alone.
uncorroborated=0
for row in personnel_rows:
    members={registration(p.get('registro')):p.get('nome') for p in row.get('eletricistas',[]) if registration(p.get('registro'))}
    key=(tuple(sorted(members)),str(row.get('equipe','')).upper(),row['day'])
    if len(members)==2 and key in events:
        if row['source'] not in events[key]['sources']:events[key]['sources'].append(row['source'])
    else:uncorroborated+=1

by_crew=defaultdict(list)
for event in events.values():by_crew[tuple(event['crew'])].append(event)
candidates=[]; ambiguities=[]
last_evidence_day=max((e['day'] for e in events.values()),default=START)

def transitions(group_events, crew, individual=False):
    days=defaultdict(set)
    for e in group_events:days[e['day']].add(e['code'])
    ambiguous={d:codes for d,codes in days.items() if len(codes)>1}
    if not individual:
        ambiguities.extend({'day':d,'crew':list(crew),'codes':sorted(codes)} for d,codes in ambiguous.items())
    runs=[]
    for day,codes in sorted(days.items()):
        if len(codes)!=1:continue
        code=next(iter(codes))
        if not runs or runs[-1]['code']!=code:runs.append({'code':code,'days':[]})
        runs[-1]['days'].append(day)
    found=[]
    for index,(old,new) in enumerate(zip(runs,runs[1:])):
        previous_day=old['days'][-1];next_day=new['days'][0]
        boundary=[d for d,codes in ambiguous.items() if previous_day<d<next_day and {old['code'],new['code']}<=codes]
        last_old=max([previous_day]+boundary);first_new=min([next_day]+boundary)
        gap=(date.fromisoformat(first_new)-date.fromisoformat(last_old)).days
        returning=index+2<len(runs) and runs[index+2]['code']==old['code'] and (date.fromisoformat(runs[index+2]['days'][0])-date.fromisoformat(first_new)).days<=14
        confidence='Forte' if len(old['days'])>=3 and len(new['days'])>=3 and gap<=14 and not returning else 'Provável' if len(old['days'])>=2 and len(new['days'])>=2 and gap<=30 and not returning else 'Revisar'
        followup=(date.fromisoformat(last_evidence_day)-date.fromisoformat(first_new)).days
        if confidence=='Forte' and followup<14:confidence='Provável'
        selected=[e for e in group_events if (e['code']==old['code'] and e['day']==last_old) or (e['code']==new['code'] and e['day']==first_new)]
        found.append({'origin':old['code'],'destination':new['code'],'members':[{'registration':reg,'name':names.get(reg,reg)} for reg in crew],
            'lastOriginObservation':last_old,'firstDestinationObservation':first_new,'originSupportDays':len(old['days']),'destinationSupportDays':len(new['days']),
            'confidence':confidence,'returnWithin14Days':returning,'followupDays':followup,'gapDays':gap,'sameDayBothCodes':sorted(boundary),'evidence':selected,
            'classification':'Mudança individual' if individual else 'Mesma dupla em outro código'})
    return found

for crew,crew_events in by_crew.items():candidates.extend(transitions(crew_events,crew))
individual_events=defaultdict(list)
for event in events.values():
    for reg in event['crew']:individual_events[reg].append(event)
individual=[]
for reg,observations in individual_events.items():
    for transition in transitions(observations,(reg,),True):
        if not any(reg in [p['registration'] for p in c['members']] and c['origin']==transition['origin'] and c['destination']==transition['destination'] and abs((date.fromisoformat(c['firstDestinationObservation'])-date.fromisoformat(transition['firstDestinationObservation'])).days)<=7 for c in candidates):individual.append(transition)

priority={'Forte':0,'Provável':1,'Revisar':2}
candidates.sort(key=lambda c:(priority[c['confidence']],c['firstDestinationObservation'],c['origin']))
coverage=[]
for month in range(6,12):
    key=f'2026-{month:02d}'
    observed={e['day'] for e in events.values() if e['day'].startswith(key)}
    expected_end=min(date(2026,month,calendar.monthrange(2026,month)[1]),date.fromisoformat(END))
    coverage.append({'month':key,'summaryFiles':sum('/quilometragem/' in path and key in path for path in paths),'personnelFiles':sum('/eletricistas/' in path and key in path for path in paths),
        'daysWithUsableEvidence':len(observed),'firstUsableDay':min(observed) if observed else None,'lastUsableDay':max(observed) if observed else None,
        'daysWithoutUsableEvidence':[(date(2026,month,1)+timedelta(days=i)).isoformat() for i in range(expected_end.day) if (date(2026,month,1)+timedelta(days=i)).isoformat() not in observed]})
target_candidates=[c for c in candidates if {c['origin'],c['destination']}&{'E2277','E3A74','E4A74','E3K91','E3A59','E3D70'} or any('MARIS' in p['name'].upper() or 'EVERT' in p['name'].upper() for p in c['members'])]
result={'periodRequested':{'from':START,'to':END},'coverage':coverage,'counts':{'identities':len(registry.get('teams',{})),'usableCrewVehicleDays':len(events),'crews':len(by_crew),'candidateTransfers':len(candidates),'byConfidence':dict(Counter(c['confidence'] for c in candidates)),'individualMovements':len(individual),'dateIssues':dict(Counter(i['kind'] for i in issues)),'ambiguousCrewDays':len(ambiguities),'partialOrUnidentifiedRows':partial,'uncorroboratedPersonnelRows':uncorroborated},
    'candidateTransfers':candidates,'individualMovements':individual,'simultaneousCodes':ambiguities,'issues':issues,'targetExamples':target_candidates,
    'method':'Same two distinct registrations, dated shift references; current vehicle assignments excluded. Files with conflicting document/shift dates excluded. Daily personnel only corroborates independently dated evidence. Confidence denotes screening priority, never approval. Dates are observations, not guaranteed exact transfer dates.'}
(OUT/'analise.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'observacoes-validadas.json').write_text(json.dumps(list(events.values()),ensure_ascii=False,indent=2),encoding='utf-8')
esc=lambda value:html.escape(str(value if value is not None else '—'))
def table(rows,fields):
    return '<table><thead><tr>'+''.join('<th>'+esc(label)+'</th>' for key,label in fields)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(row.get(key))+'</td>' for key,label in fields)+'</tr>' for row in rows)+'</tbody></table>'
def flatten(items):
    return [{**c,'people':'; '.join(p['name']+' ('+p['registration']+')' for p in c['members']),'support':str(c['originSupportDays'])+' / '+str(c['destinationSupportDays']),'notes':('Retorno em até 14 dias. ' if c['returnWithin14Days'] else '')+('Ambos os códigos no dia da troca; conferir horários. ' if c['sameDayBothCodes'] else '')+('Janela de acompanhamento menor que 14 dias. ' if c['followupDays']<14 else '')+('Lacuna superior a 30 dias.' if c['gapDays']>30 else '')} for c in items]
columns=[('confidence','Evidência'),('origin','Origem'),('destination','Destino'),('people','Integrantes / matrículas'),('lastOriginObservation','Última observação na origem'),('firstDestinationObservation','Primeira observação no destino'),('support','Dias de apoio origem / destino'),('notes','Ressalvas')]
report='''<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>RTL — levantamento histórico de transferências</title><style>body{font:15px/1.6 system-ui,sans-serif;color:#213044;background:#f5f7fa;max-width:1500px;margin:auto;padding:32px}h1,h2{color:#13273c}table{border-collapse:collapse;width:100%;background:white;margin:18px 0}td,th{text-align:left;padding:10px;border-bottom:1px solid #d9e0e8;vertical-align:top}th{background:#e8eef5}section{overflow:auto}p{max-width:1000px}summary{cursor:pointer;font-weight:bold}a{color:#205dc3}</style><h1>Levantamento histórico de transferências — RTL</h1><p>Período solicitado: 01/06 a 25/11/2026. Consulta somente de leitura. Nenhuma equipe, vínculo ou produção foi alterado.</p><p><strong>Junho e julho sem cobertura nas fontes diárias inventariadas.</strong> Os dados disponíveis permitem um levantamento parcial desde agosto. Datas abaixo são limites observados, não necessariamente o instante exato da troca. Evidência forte ainda requer confirmação humana.</p><h2>Cobertura disponível</h2>'''
report+=table(coverage,[('month','Competência'),('summaryFiles','Arquivos de resumo'),('personnelFiles','Arquivos de eletricistas'),('daysWithUsableEvidence','Dias com alguma evidência útil'),('firstUsableDay','Primeira data útil'),('lastUsableDay','Última data útil')])
report+='<p>'+esc(result['counts'])+'</p><h2>Como foi feita a análise</h2><p>Cruzamento das mesmas duas matrículas em códigos diferentes. São usadas referências de turno datadas dos resumos e do histórico de formações. Os vínculos atuais e oscilações de sincronização de veículos não determinam transferências. Registros com datas divergentes foram excluídos. O índice diário de eletricistas só reforça evidências já datadas por outra fonte.</p><p>Forte: pelo menos três dias observados em cada código, intervalo até 14 dias e sem retorno à origem nos 14 dias seguintes observados. Provável: pelo menos dois dias em cada código e intervalo até 30 dias. Demais casos: revisar. O suporte temporal é da dupla em cada código; fontes podem compartilhar a mesma origem no coletor.</p><h2>Exemplos citados e formações relacionadas</h2><section>'+table(flatten(target_candidates),columns)+'</section><h2>Todas as possíveis transferências de dupla</h2><section>'+table(flatten(candidates),columns)+'</section><details><summary>Movimentações individuais: não confirmam transferência de equipe</summary><section>'+table(flatten(individual),columns)+'</section></details><details><summary>Registros excluídos por problemas de data ou leitura</summary><section>'+table(issues,[('kind','Motivo'),('source','Arquivo'),('code','Código'),('fileDay','Dia do arquivo'),('shiftDay','Dia do turno'),('shiftReference','Referência do turno')])+'</section></details><p>Fontes e evidências por candidato estão no arquivo analise.json. Observações aproveitadas estão em observacoes-validadas.json. Não há inferência de cidade pelo código da agência.</p></html>'
(OUT/'relatorio.html').write_text(report,encoding='utf-8')
print('COUNTS',json.dumps(result['counts'],ensure_ascii=True))
print('COVERAGE',json.dumps(coverage,ensure_ascii=True))
print('EXAMPLES',json.dumps([{k:c[k] for k in ('origin','destination','people','lastOriginObservation','firstDestinationObservation','confidence','notes')} for c in flatten(target_candidates)],ensure_ascii=True))
print('REPORT',OUT/'relatorio.html')
