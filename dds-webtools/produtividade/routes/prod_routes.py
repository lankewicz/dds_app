import os
from produtividade.services.city_names import CITIES
from produtividade.services import ordens_repository
from datetime import datetime
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field
from produtividade.services.base_transfer import today, transfer
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

# Configura o diretório de templates relativo a este arquivo
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(base_dir, "templates"))

def format_number(value):
    try:
        if value is None: return "0,00"
        formatted = "{:,.2f}".format(float(value))
        return formatted.replace(",", "X").replace(".", ",").replace("X", ".")
    except (ValueError, TypeError):
        return value

templates.env.filters['format_number'] = format_number


from produtividade.services.productivity_service import (
    get_productivity_matrix, 
    get_latest_competence,
    list_productivity_data
)
from produtividade.services.cache_service import get_filters_cache

router = APIRouter(prefix="/produtividade", tags=["Produtividade"])

@router.get("/", response_class=HTMLResponse)
async def productivity_home(request: Request, ano: int = None, cidade: str = None, regiao: str = None, agencia: str = None, tipo: str = None):
    # Se não informar ano, busca o último disponível no banco
    if not ano:
        latest_year, _ = get_latest_competence()
        ano = latest_year or datetime.now().year

    # Busca os dados em formato de matriz (Linhas=Meses, Colunas=Equipes)
    regiao = request.query_params.get("regiao")
    cidade = request.query_params.get("cidade")
    agencia = request.query_params.get("agencia")
    contrato = request.query_params.get("contrato")
    tipo = request.query_params.get("tipo")
    
    filters = get_filters_cache()

    data = get_productivity_matrix(year=ano, region=regiao, city=cidade, agency=agencia, contract=contrato, tipo=tipo)
    if "cities" in data:
        filters["cidades"] = data["cities"]
        cidade = data["selected_city"]
    teams = data["teams"]
    team_keys = sorted({t["teamKey"] for t in teams})
    equipe = request.query_params.get("equipe")
    if equipe in team_keys:
        # Preserve a classificação original e não altere a matriz compartilhada.
        data = {**data, "teams": [
            {**team, "overall_rank": rank}
            for rank, team in enumerate(teams, 1) if team["teamKey"] == equipe
        ]}
    else:
        equipe = None
    
    visao = request.query_params.get("visao")
    if visao not in data["months"]:
        visao = None
    monthly_rows = []
    if visao:
        for team in data["teams"]:
            key = team["teamKey"]
            cell = data["matrix"][visao].get(key)
            if cell:
                monthly_rows.append({**cell, "key": key, "city": cell.get("cityBase") or "Sem localização"})
        monthly_rows.sort(key=lambda row: (row["city"].casefold(), row["key"]))

    return templates.TemplateResponse("index_prod.html", {
        "visao": visao,
        "monthly_rows": monthly_rows,
        "official_cities": CITIES,
        "ordens_ativas": ordens_repository.configured(),
        "request": request,
        "page_title": "Dashboard de Produtividade",
        "app_version": os.getenv('K_REVISION', 'file-month-ficha-2'),
        "data": data,
        "filters": filters,
        "selected_ano": ano,
        "selected_regiao": regiao,
        "selected_cidade": cidade,
        "selected_agencia": agencia,
        "selected_contrato": contrato,
        "team_keys": team_keys,
        "selected_equipe": equipe,
        "selected_tipo": tipo
    })

@router.get("/api/data")
async def get_raw_data(year: int = None, month: int = None):
    data = list_productivity_data(year=year, month=month)
    return {"ok": True, "data": data}


class TransferPayload(BaseModel):
    day: str = Field(min_length=10, max_length=10)
    city: str = Field(min_length=1, max_length=120)
    allocation: str
    version: str


@router.get("/api/equipes/{key}/base")
def read_base(key: str, day: str = ""):
    try:
        return transfer(key, day or today())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/equipes/{key}/base")
def save_base(key: str, payload: TransferPayload, request: Request):
    actor = (getattr(request.state, "portal_user", None) or {}).get("email")
    if not actor:
        raise HTTPException(401, "Entre novamente no portal.")
    try:
        return transfer(key, payload.day, city=payload.city.strip(), allocation=payload.allocation,
                        version=payload.version, actor=actor)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/ordens", response_class=HTMLResponse)
def saved_orders(request: Request, ano: int | None = None, contrato: str = "", os_numero: str = ""):
    import re
    from produtividade.services.producao_import_service import plate_identity, db, TARGET_COLLECTION, FieldFilter
    if not ordens_repository.configured():
        raise HTTPException(503, "Consulta de ordens indisponível neste ambiente.")
    year = ano or datetime.now().year
    number = os_numero.strip()
    if not 2000 <= year <= 2099 or (number and not re.fullmatch("[0-9]{1,40}", number)):
        raise HTTPException(400, "Confira o ano e o número da OS.")
    rows = ordens_repository.registered(year, contrato, str(int(number)) if number else "")
    if rows and not number:
        query = db.collection(TARGET_COLLECTION).where(filter=FieldFilter("year", "==", year))
        docs = query.select(["monthKey", "contract", "plate", "metrics.totalUs"]).stream()
        ordens_repository.compare(rows, (doc.to_dict() for doc in docs), plate_identity)
    return templates.TemplateResponse("ordens_gravadas.html", {
        "request": request, "rows": rows, "year": year, "contract": contrato, "number": number
    })
