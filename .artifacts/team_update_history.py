import os, json, html
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from collections import Counter
from google.cloud import firestore

ROOT=Path(__file__).resolve().parents[1]
os.environ['GOOGLE_APPLICATION_CREDENTIALS']=str(ROOT/'firebase_config.json')
db=firestore.Client(project='dds-treinamentos')
labels={'city':'Cidade/base','cityBase':'Cidade/base','contract':'Contrato','agency':'Agência',
 'electricians':'Eletricistas','members':'Integrantes','vehicleCode':'Veículo/código',
 'licensePlate':'Placa','plate':'Placa','workSchedule':'Escala','workScheduleNote':'Descrição da escala',
 'equipment':'Equipamentos','tablet':'Tablet','tabletPhone':'Telefone do tablet','motorista':'Motorista',
 'coringas':'Coringas','tracker':'Rastreio','insurance':'Seguro','vehicleBlock':'Bloqueio'}
rows=[]
for snap in db.collection_group('assignment_decisions').stream(timeout=60):
    # Only decisions attached to the actual team catalog, excluding test collections.
    parts=snap.reference.path.split('/')
    if len(parts)!=4 or parts[0]!='dds_teams':continue
    data=snap.to_dict() or {}; before=data.get('before') or {}; after=data.get('after') or {}
    changes=[]
    for key in sorted(after):
        if key not in labels or before.get(key)==after.get(key):continue
        changes.append({'field':key,'label':labels[key],'before':before.get(key),'after':after.get(key)})
    stamp=data.get('decidedAt'); timestamp=stamp.isoformat() if hasattr(stamp,'isoformat') else str(stamp or '')
    local=stamp.astimezone(ZoneInfo('America/Sao_Paulo')).strftime('%d/%m/%Y %H:%M:%S') if hasattr(stamp,'astimezone') else timestamp
    rows.append({'id':snap.id,'teamKey':parts[1],'timestamp':timestamp,'localTime':local,
      'actor':data.get('actorEmail') or data.get('changedByName') or 'Não registrado',
      'decision':data.get('decision'),'monthKey':data.get('monthKey'),'effectiveFrom':data.get('effectiveFrom'),
      'note':data.get('note') or '', 'file':(data.get('importContext') or {}).get('fileName'), 'changes':changes,
      'source':snap.reference.path})
rows.sort(key=lambda row:row['timestamp'],reverse=True)
folder=ROOT/'work/historico-atualizacoes'; folder.mkdir(parents=True,exist_ok=True)
snapshot={'consultedAt':datetime.now(timezone.utc).isoformat(),'entries':rows,
          'counts':dict(Counter(row['decision'] or 'sem decisão' for row in rows)),
          'scope':'Decisões existentes em dds_teams/{equipe}/assignment_decisions. Não inclui edições por outras rotas ou propostas não confirmadas.'}
(folder/'historico.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2),encoding='utf-8')
esc=lambda v:html.escape(str(v if v is not None else '—'))
def value(v):
    if isinstance(v,list) and all(isinstance(p,dict) and 'fullName' in p for p in v):
        return '; '.join(p['fullName']+(' · matrícula '+str(p.get('registration')) if p.get('registration') else '') for p in v) or 'Não informado'
    if isinstance(v,(list,dict)):return json.dumps(v,ensure_ascii=False)
    return str(v) if v is not None and v!='' else 'Não informado'
document='''<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Histórico de conferências de equipes</title><style>body{font:15px/1.6 system-ui,sans-serif;background:#f4f7fb;color:#22344d;max-width:1150px;margin:auto;padding:30px}article{background:white;border:1px solid #dce4ee;border-radius:12px;padding:20px;margin:18px 0}h2{font-size:19px;margin:0}p{margin:8px 0}small{color:#52647a}table{width:100%;border-collapse:collapse;margin-top:14px}th,td{padding:10px;text-align:left;vertical-align:top;border-bottom:1px solid #dce4ee;overflow-wrap:anywhere}th{background:#edf2f8}input,select{padding:10px;font:inherit;border:1px solid #c4d0df;border-radius:7px;max-width:100%}.filters{display:flex;flex-wrap:wrap;gap:16px}label{display:grid;gap:5px}.scroll{overflow:auto}.source{font-size:12px;color:#607188}article[hidden]{display:none}</style><h1>Histórico de conferências de equipes</h1><p>Consulta somente de leitura. Horários de Brasília. Este relatório contém decisões salvas pela conferência; outras formas de edição podem não gerar registros nesta fonte.</p>'''
document+=f'<p><strong>{len(rows)} registro(s)</strong> · {esc(snapshot["counts"])}</p>'
document+='''<div class="filters"><label>Buscar equipe, responsável ou campo<input id="search" type="search" placeholder="Ex.: E2277"></label><label>Situação<select id="decision"><option value="">Todas</option><option value="accepted">Atualização do cadastro</option><option value="confirmed">Conferência mensal confirmada</option><option value="pending">Pendência registrada</option></select></label></div><p id="count" role="status"></p>'''
for row in rows:
    title={'accepted':'Atualização do cadastro','confirmed':'Conferência mensal confirmada','pending':'Pendência registrada'}.get(row['decision'],str(row['decision']))
    search=' '.join([row['teamKey'],row['actor'],row['monthKey'] or '',row['note'],json.dumps(row['changes'],ensure_ascii=False)]).casefold()
    document+=f'<article data-search="{esc(search)}" data-decision="{esc(row["decision"])}"><h2>{esc(row["teamKey"])} · {esc(title)}</h2><small>{esc(row["localTime"])} · {esc(row["actor"])}</small>'
    if row['monthKey']:document+=f'<p>Competência: <strong>{esc(row["monthKey"])}</strong> · Vigência informada: {esc(row["effectiveFrom"])}</p>'
    if row['file']:document+=f'<p>Arquivo de origem: {esc(row["file"])}</p>'
    if row['note']:document+=f'<p>Observação: {esc(row["note"])}</p>'
    if row['changes']:
        document+='<div class="scroll"><table><thead><tr><th>Campo</th><th>Antes</th><th>Depois</th></tr></thead><tbody>'
        for change in row['changes']:document+='<tr><td>'+esc(change['label'])+'</td><td>'+esc(value(change['before']))+'</td><td>'+esc(value(change['after']))+'</td></tr>'
        document+='</tbody></table></div>'
    else:document+='<p>Sem alteração dos campos cadastrais nesta decisão.</p>'
    document+=f'<p class="source">Registro: {esc(row["source"])}</p></article>'
if not rows:document+='<p>Nenhuma decisão encontrada nesta fonte. As propostas do levantamento histórico permanecem separadas deste histórico.</p>'
document+='''<script>const search=document.getElementById('search'),decision=document.getElementById('decision'),items=[...document.querySelectorAll('article')];function filter(){const q=search.value.toLocaleLowerCase('pt-BR');let count=0;for(const item of items){item.hidden=!(item.dataset.search.includes(q)&&(!decision.value||item.dataset.decision===decision.value));if(!item.hidden)count++;}document.getElementById('count').textContent=count+' registro(s) exibido(s).';}search.addEventListener('input',filter);decision.addEventListener('change',filter);filter();</script></html>'''
(folder/'historico.html').write_text(document,encoding='utf-8')
print('TOTAL',len(rows),'COUNTS',snapshot['counts'])
for row in rows[:12]:print(json.dumps({k:row[k] for k in ('teamKey','localTime','decision','monthKey','effectiveFrom')}|{'changedFields':[c['label'] for c in row['changes']]},ensure_ascii=True))
print('REPORT',folder/'historico.html')
