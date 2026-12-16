"""Conciliação local sem inferir identidade operacional ou datas de troca."""
import json, re, unicodedata, html
from collections import defaultdict, Counter

from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "saida_equipes" / "pre_migracao"
data = json.loads((OUT/"firestore.json").read_text(encoding="utf8"))
fleet = json.loads((OUT/"frota.json").read_text(encoding="utf8"))
def clean(x):
    return str(x or "").strip().upper()
def key(x):
    return re.sub("[^A-Z0-9]", "", unicodedata.normalize("NFD",clean(x)))
def plate(x):
    x = key(x)
    return x if re.fullmatch("[A-Z]{3}[0-9][A-Z0-9][0-9]{2}",x) else ""
def code(r):
    return clean(r.get("teamKey") or r["path"].split("/")[1])
def names(items):
    return ", ".join(sorted(set(items)))
cities = {key(n.replace("''","'")):n.replace("''","'") for n in re.findall(
    r"\(\d+, '(.+)'\)", (HERE/"002_municipios_pr.sql").read_text(encoding="utf-8-sig"))}
assert len(cities)==399
def city(x):
    return cities.get(key(x),str(x or "").strip())
byplate, teams, monthly, plates, owners = [defaultdict(list) for _ in range(5)]
assigned={clean(v.get("equipe")):v["id"] for v in fleet if clean(v.get("equipe"))}
byid={v["id"]:clean(v.get("equipe")) for v in fleet}
for v in fleet:
    if plate(v["placa"]):
        byplate[plate(v["placa"])].append(v["id"])
for r in data["dds_teams"]:
    teams[code(r)].append(r)
for r in data["dds_producao_mensal"]:
    monthly[code(r)].append(r)
for group in ("dds_teams","dds_producao_mensal","assignment_months","assignment_decisions"):
    for r in data[group]:
        for part in [r]+[r.get(k) or {} for k in ("values","closingValues","before","after")]:
            for field in ("licensePlate","plate"):
                p=plate(part.get(field))
                if p:
                    plates[code(r)].append(p)
                    owners[p].append(code(r))
def pk(r):
    return (code(r),str(r.get("monthKey","")).replace("_","-"),clean(r.get("contract")))
counts=Counter(map(pk,data["dds_producao_mensal"]))
report, candidates, issues, staged=[],[],[],[]
totals=Counter()
for c in sorted(set(teams)|set(monthly)|set(plates)):
    reg=teams.get(c,[])
    hist=sorted(monthly.get(c,[]),key=pk)
    ps=set(plates[c])
    flags=[]
    if not reg: flags.append("Sem cadastro")
    if len(reg)>1: flags.append("Cadastro duplicado")
    if not re.fullmatch("[A-Z0-9_-]{1,32}",c): flags.append("Código inválido")
    if not ps: flags.append("Sem placa válida")
    if len(ps)>1: flags.append("Várias placas")
    if any(len(set(owners[p]))>1 for p in ps): flags.append("Placa compartilhada")
    if any(not byplate[p] for p in ps): flags.append("Fora do Frota360")
    if any(len(byplate[p])>1 for p in ps): flags.append("Placa duplicada na frota")
    for p in ps:
        for ident in byplate[p]:
            if byid[ident] and byid[ident]!=c or c in assigned and assigned[c]!=ident:
                flags.append("Vínculo divergente no Frota360")
    if reg and reg[0].get("active") is False: flags.append("Inativa")
    base=city(reg[0].get("city") or reg[0].get("cityBase")) if reg else ""
    last=city(hist[-1].get("cityBase")) if hist else ""
    if base and last and key(base)!=key(last): flags.append("Cidades divergentes")
    if not hist: flags.append("Sem produção")
    if not flags:
        p=next(iter(ps))
        candidates.append(dict(codigo=c,placa=p,frota360_id=byplate[p][0]))
    totals.update(flags)
    report.append([c,names(ps),base,last,pk(hist[-1])[1] if hist else "",len(hist),"; ".join(flags) or "Candidata por placa"])
    for r in hist:
        _,m,contract=pk(r)
        met=r.get("metrics") or {}
        notes=[]
        if counts[pk(r)]>1: notes.append("Chave repetida")
        if not contract: notes.append("Sem contrato")
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",m): notes.append("Mês inválido")
        if met.get("totalUs") is None: notes.append("Sem US")
        loc=city(r.get("cityBase"))
        if not loc: notes.append("Sem localização")
        elif key(loc) not in cities: notes.append("Fora da lista do PR")
        if notes: issues.append([c,m,contract,loc,"; ".join(notes)])
        staged.append(dict(origem=r["path"],codigo=c,mes=m,contrato=contract,cidade=loc,metricas=met,pendencias=notes))
assert len(staged)==len(data["dds_producao_mensal"])
assert len({x["frota360_id"] for x in candidates})==len(candidates)
(OUT/"simulacao.json").write_text(json.dumps(dict(candidatos=candidates,lancamentos=staged),ensure_ascii=False,indent=2),encoding="utf8")
def table(headers,rows):
    return '<table><thead><tr>'+''.join('<th>'+h+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'
months=Counter(x["mes"] for x in staged)
summary=f'{len(fleet)} veículos no Frota360 · {len(teams)} códigos cadastrados · {len(monthly)} códigos com produção · {len(staged)} lançamentos de {min(months)} a {max(months)}'
page="""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Conciliação DDS e Frota360</title>
<style>body{font:15px system-ui;color:#172940;background:#f4f7fb;margin:3vw}table{width:100%;border-collapse:collapse;background:white;font-size:14px}th,td{text-align:left;padding:10px;border-bottom:1px solid #d5e0ee}th{background:#124665;color:white;position:sticky;top:0}tr:hover{background:#def4ef}input{padding:10px;width:310px;border:1px solid #9bb4c8;border-radius:6px}h2{margin-top:32px}p{max-width:95ch;line-height:1.55}</style>
<h1>Conciliação DDS e Frota360</h1>"""
page+=f'<p>{summary}</p><p>Leitura do Firestore em {data["readTime"]}. Revisão da frota {fleet[0]["revision"]}.</p>'
page+=f'<p><b>{len(candidates)} candidatos por placa.</b> A correspondência exige uma placa única nos dois sistemas. Confirme a vigência antes de vincular. O último mês de produção não comprova a lotação atual. Nenhum registro foi importado.</p>'
page+='<p>Verificar E3A59, ausente na extração inicial, e a transferência de E3K61. A data exata da troca e a identidade da equipe operacional exigem confirmação.</p>'
page+='<input type="search" placeholder="Filtrar por código, cidade ou situação" aria-label="Filtrar linhas"><h2>Equipes e veículos</h2>'
page+=table(["Código","Placas observadas","Cidade cadastrada","Última cidade na produção","Último mês","Registros","Conferência"],report)
suggestions={
    "Assis Chautebriand":"Assis Chateaubriand", "Itapejara do Oeste":"Itapejara d'Oeste",
    "Pérola do Oeste":"Pérola d'Oeste", "Marquinhos":"Marquinho",
    "Fernandes Pinheiro - Angaí":"Fernandes Pinheiro", "Franciso Beltrão":"Francisco Beltrão",
    "Mangeurinha":"Mangueirinha"}
assert set(suggestions.values()) <= set(cities.values())
invalid=Counter(row[3] for row in issues if "Fora da lista do PR" in row[-1])
page+='<h2>Municípios para conferir</h2><p>Sugestões sem alteração dos registros. Confirme o município de cada localidade.</p>'
page+=table(["Nome de origem","Lançamentos","Sugestão do município"],[[n,count,suggestions.get(n,"Verificar localidade")] for n,count in invalid.most_common()])
page+=f'<h2>Lançamentos para revisão ({len(issues)})</h2>'+table(["Código","Mês","Contrato","Cidade","Motivo"],issues)
page+="""<script>const norm=s=>s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');document.querySelector('input').oninput=e=>document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!norm(r.textContent).includes(norm(e.target.value)))</script></html>"""
(OUT/"conferencia.html").write_text(page,encoding="utf8")
print(summary,len(report),len(candidates),len(issues),totals,Counter(y for row in issues for y in row[-1].split("; ")))
print([x for x in report if x[0] in ("E3S03","E3K61","E3A59")])
