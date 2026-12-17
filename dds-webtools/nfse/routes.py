import json
import io
import hmac
import os
from typing import List, Optional
from decimal import Decimal
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Request, HTTPException, UploadFile, File, Query
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.templating import Jinja2Templates
import pandas as pd

from nfse import db as fiscal_db
from nfse.config import nfse_settings
from nfse.calculator import calcular_tributos_nfse
from nfse.validator import validar_rascunho_nfse
from nfse.providers.factory import get_nfse_provider
from nfse.pdf_simulado import gerar_pdf_nfse_simulada

_MODULE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(_MODULE_DIR / "templates"))

router = APIRouter()

# In-memory storage fallback (quando Neon SQL nao esta configurado)
_pedidos_store = []
_rascunhos_store = {}
_nfse_store = {}
_auditoria_store = []


def _sync_pedido_firestore(pedido: dict):
    return None


def _sync_rascunho_firestore(pedido_id: int, rascunho: dict):
    return None


def _sync_auditoria_firestore(log_entry: dict):
    if fiscal_db.is_configured():
        try:
            fiscal_db.registrar_auditoria(
                acao=str(log_entry.get("acao") or "EVENTO"),
                entidade=str(log_entry.get("entidade") or "NFSe"),
                entidade_id=str(log_entry.get("entidade_id") or ""),
                usuario=str(log_entry.get("usuario") or ""),
                detalhes=log_entry,
            )
        except Exception:
            pass


def _sync_nfse_firestore(numero_nfse: str, nota: dict):
    return None

def _require_test_auth(request: Request) -> str:
    configured_code = nfse_settings.TEST_AUTH_CODE.strip()
    informed_code = request.headers.get("X-Test-Auth", "").strip()
    if not nfse_settings.TEST_ONLY_MODE:
        raise HTTPException(status_code=503, detail="O ambiente temporario de testes esta desativado.")
    if not configured_code:
        raise HTTPException(status_code=503, detail="Defina TEST_AUTH_CODE no ambiente local.")
    if not informed_code or not hmac.compare_digest(informed_code, configured_code):
        raise HTTPException(status_code=401, detail="Autenticacao de teste obrigatoria ou codigo invalido.")
    return "operador.teste"

def _init_demo_data():
    global _pedidos_store, _rascunhos_store, _auditoria_store, _nfse_store
    if _pedidos_store:
        return

    # Inicializa os dados padrão (somente fallback offline quando Neon SQL nao esta em uso)
    test_notes = [
        {"id": 1, "nfse_num": "4226", "mun": "CORBELIA", "ibge": "4106308", "bruto": "677.23", "aliq_iss": "5.00", "inss": "23.70", "pedido_num": "PED-4226", "boletim": "BOL-2026-01", "contrato": "4600025149"},
        {"id": 2, "nfse_num": "4227", "mun": "CORONEL DOMINGOS SOARES", "ibge": "4106456", "bruto": "2335.09", "aliq_iss": "3.00", "inss": "81.73", "pedido_num": "PED-4227", "boletim": "BOL-2026-01", "contrato": "4600025149"},
        {"id": 3, "nfse_num": "4228", "mun": "CORONEL VIVIDA", "ibge": "4106506", "bruto": "3491.12", "aliq_iss": "5.00", "inss": "122.19", "pedido_num": "PED-4228", "boletim": "BOL-2026-01", "contrato": "46000251749"}, # Discrepancia: 11 dígitos
        {"id": 4, "nfse_num": "4229", "mun": "CRUZ MACHADO", "ibge": "4106803", "bruto": "894.33", "aliq_iss": "5.00", "inss": "44.72", "pedido_num": "PED-4229", "boletim": "BOL-2026-01", "contrato": "4600025149"},
        {"id": 5, "nfse_num": "4230", "mun": "CRUZEIRO DO IGUACU", "ibge": "4106571", "bruto": "2331.79", "aliq_iss": "5.00", "inss": "81.61", "pedido_num": "PED-4230", "boletim": "BOL-2026-01", "contrato": "4600025149"},
        {"id": 6, "nfse_num": "4231", "mun": "DIAMANTE DO SUL", "ibge": "4107157", "bruto": "321.50", "aliq_iss": "3.00", "inss": "11.25", "pedido_num": "PED-4231", "boletim": "BOL-2026-01", "contrato": "4600025149"}
    ]

    for n in test_notes:
        calc = calcular_tributos_nfse(
            valor_bruto=n["bruto"],
            aliquota_iss_perc=n["aliq_iss"],
            iss_retido=True,
            contrato_numero=n["contrato"],
            municipio_nome=n["mun"],
            codigo_ibge_prestacao=n["ibge"]
        )
        
        status = "Pendente de conferência"
        if n["id"] == 1:
            status = "Aprovado"
        elif n["id"] == 3:
            status = "Rejeitado"

        ped = {
            "id": n["id"],
            "numero_pedido": n["pedido_num"],
            "boletim": n["boletim"],
            "contrato_numero": n["contrato"],
            "municipio_nome": n["mun"],
            "codigo_ibge_prestacao": n["ibge"],
            "periodo_medicao": "2026/01",
            "valor_bruto": float(calc["valor_bruto"]),
            "valor_liquido": float(calc["valor_liquido"]),
            "item_pedido_codigo": "4504472658",
            "descricao_servico": f"Manutenção de redes de distribuição de energia elétrica - {n['mun']}",
            "status": status,
            "faturado": False,
            "nf_numero": n["nfse_num"],
            "created_at": datetime.utcnow().isoformat()
        }
        _pedidos_store.append(ped)

        # Valida divergências
        alertas = validar_rascunho_nfse(
            contrato_numero=n["contrato"],
            pedido_numero=n["pedido_num"],
            municipio_nome=n["mun"],
            codigo_ibge_prestacao=n["ibge"],
            codigo_ibge_incidencia=n["ibge"],
            tomador_cnpj="04370282000170",
            servico_codigo="7.05",
            valor_bruto=calc["valor_bruto"],
            base_iss=calc["base_iss"],
            aliquota_iss=calc["aliquota_iss"],
            valor_iss=calc["valor_iss"],
            iss_retido=True,
            valor_pis=calc["valor_pis"],
            valor_cofins=calc["valor_cofins"],
            valor_csll=calc["valor_csll"],
            valor_ir=calc["valor_ir"],
            valor_inss=calc["valor_inss"],
            valor_liquido=calc["valor_liquido"],
            descricao_texto=calc["descricao_analitica"],
            aprovado_humano=(status == "Aprovado")
        )

        _rascunhos_store[n["id"]] = {
            "id": n["id"],
            "pedido_id": n["id"],
            "valor_bruto": float(calc["valor_bruto"]),
            "base_iss": float(calc["base_iss"]),
            "aliquota_iss": float(calc["aliquota_iss"]),
            "valor_iss": float(calc["valor_iss"]),
            "iss_retido": True,
            "valor_inss": float(calc["valor_inss"]),
            "valor_ir": float(calc["valor_ir"]),
            "valor_pis": float(calc["valor_pis"]),
            "valor_cofins": float(calc["valor_cofins"]),
            "valor_csll": float(calc["valor_csll"]),
            "total_retencoes_federais": float(calc["total_retencoes_federais"]),
            "cbs_valor": float(calc["cbs_valor"]),
            "ibs_estadual_valor": float(calc["ibs_estadual_valor"]),
            "valor_liquido": float(calc["valor_liquido"]),
            "codigo_ibge_prestacao": n["ibge"],
            "codigo_ibge_incidencia": n["ibge"],
            "item_lc116": "7.05",
            "codigo_tributacao_nacional": "070501",
            "codigo_tributacao_municipal": "001",
            "codigo_interno_contribuinte": "4221903",
            "nbs": "101024220",
            "indicador_operacao": "020201",
            "classificacao_tributaria": "000001",
            "descricao_analitica": calc["descricao_analitica"],
            "descricao_sintetica": calc["descricao_sintetica"],
            "divergencias": alertas,
            "aprovado": (status == "Aprovado")
        }

from nfse.empresas import listar_empresas, salvar_empresa, obter_empresa, obter_empresa_padrao

@router.get("/boletim-cidades/nfse", response_class=HTMLResponse)
async def get_nfse_dashboard(request: Request, empresa_id: Optional[str] = None):
    empresas = listar_empresas()
    empresa_ativa = obter_empresa(empresa_id) if empresa_id else obter_empresa_padrao()

    from boletim_cidades.services.nfse_service import obter_ambiente_operacional
    nfse_ambiente, nfse_provedor = obter_ambiente_operacional()

    emissoes = []
    auditoria = []
    if fiscal_db.is_configured():
        try:
            emissoes = fiscal_db.listar_emissoes_nfse(limit=300) or []
            auditoria = fiscal_db.listar_auditoria(limit=200) or []
        except Exception as exc:
            print(f"Aviso Neon ao carregar Painel NFS-e: {exc}")
    else:
        _init_demo_data()
        emissoes = list(_nfse_store.values())
        auditoria = list(_auditoria_store)

    return templates.TemplateResponse(
        request=request,
        name="index_nfse.html",
        context={
            "page_title": f"Painel NFS-e - {empresa_ativa.get('razao_social', 'Multi-Empresa')}",
            "emissoes_json": json.dumps(emissoes, ensure_ascii=False),
            "auditoria_json": json.dumps(auditoria, ensure_ascii=False),
            "empresas_json": json.dumps(empresas, ensure_ascii=False),
            "empresa_ativa_json": json.dumps(empresa_ativa, ensure_ascii=False),
            "emissor_cnpj": empresa_ativa.get("cnpj"),
            "emissor_razao": empresa_ativa.get("razao_social"),
            "ambiente": nfse_ambiente,
            "provedor": nfse_provedor,
            "neon_ativo": fiscal_db.is_configured(),
        }
    )

@router.get("/api/empresas")
async def api_listar_empresas():
    return JSONResponse(content=listar_empresas())

@router.post("/api/empresas")
async def api_salvar_empresa(payload: dict):
    if not payload.get("razao_social") or not payload.get("cnpj"):
        raise HTTPException(status_code=400, detail="Razão Social e CNPJ são obrigatórios.")
    empresa_salva = salvar_empresa(payload)
    return JSONResponse(content={"sucesso": True, "empresa": empresa_salva})

@router.get("/api/empresas/{empresa_id}")
async def api_obter_empresa(empresa_id: str):
    emp = obter_empresa(empresa_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return JSONResponse(content=emp)

@router.get("/api/nfse/pedidos")
async def api_listar_pedidos():
    _init_demo_data()
    return JSONResponse(content=_pedidos_store)

@router.get("/api/nfse/rascunhos/{pedido_id}")
async def api_obter_rascunho(pedido_id: int):
    _init_demo_data()
    if pedido_id not in _rascunhos_store:
        raise HTTPException(status_code=404, detail="Rascunho não encontrado.")
    return JSONResponse(content=_rascunhos_store[pedido_id])

@router.post("/api/nfse/rascunhos/{pedido_id}/aprovar")
async def api_aprovar_rascunho(pedido_id: int, request: Request):
    usuario = _require_test_auth(request)
    _init_demo_data()
    if pedido_id not in _rascunhos_store:
        raise HTTPException(status_code=404, detail="Rascunho não encontrado.")
    
    _rascunhos_store[pedido_id]["aprovado"] = True
    _rascunhos_store[pedido_id]["divergencias"] = [
        d for d in _rascunhos_store[pedido_id]["divergencias"] if "sem aprovação humana" not in d
    ]
    
    for p in _pedidos_store:
        if p["id"] == pedido_id:
            p["status"] = "Aprovado"
            _sync_pedido_firestore(p)
            break
            
    log_entry = {
        "id": len(_auditoria_store) + 1,
        "acao": "APROVACAO_HUMANA_NFSE",
        "entidade": "Pedido",
        "entidade_id": pedido_id,
        "usuario": usuario,
        "timestamp": datetime.utcnow().isoformat()
    }
    _auditoria_store.append(log_entry)
    _sync_rascunho_firestore(pedido_id, _rascunhos_store[pedido_id])
    _sync_auditoria_firestore(log_entry)

    return JSONResponse(content={"sucesso": True, "mensagem": "NFS-e aprovada para emissão."})

@router.post("/api/nfse/emitir")
async def api_emitir_nfse(payload: dict, request: Request):
    usuario = _require_test_auth(request)
    _init_demo_data()
    pedido_id = payload.get("pedido_id")
    
    if pedido_id not in _rascunhos_store:
        raise HTTPException(status_code=404, detail="Rascunho não encontrado.")
        
    rascunho = _rascunhos_store[pedido_id]
    if not rascunho.get("aprovado"):
        raise HTTPException(status_code=400, detail="A emissão requer aprovação humana prévia.")

    provider = get_nfse_provider("mock")
    res = provider.emitir_sincrono(rascunho, {"pedido_id": pedido_id})
    
    if res.get("sucesso"):
        pedido = None
        for p in _pedidos_store:
            if p["id"] == pedido_id:
                p["status"] = "Simulado"
                p["faturado"] = False
                p["nf_numero"] = res.get("numero_nfse")
                pedido = p
                break
                
        log_entry = {
            "id": len(_auditoria_store) + 1,
            "acao": "SIMULACAO_NFSE_SUCESSO",
            "entidade": "NFSe",
            "entidade_id": pedido_id,
            "usuario": usuario,
            "timestamp": datetime.utcnow().isoformat()
        }
        _auditoria_store.append(log_entry)
        res["status"] = "Simulado"
        res["simulado"] = True
        res["sem_validade_juridica"] = True
        res["mensagem"] = "NFS-e simulada localmente. Nenhum dado foi enviado ao municipio."
        if not pedido:
            pedido = next(p for p in _pedidos_store if p["id"] == pedido_id)
        nota_salva = {
            **res,
            **rascunho,
            "pedido_numero": pedido["numero_pedido"],
            "municipio_nome": pedido["municipio_nome"],
            "emissor_razao": nfse_settings.EMISSOR_RAZAO,
            "emissor_cnpj": nfse_settings.EMISSOR_CNPJ,
        }
        _nfse_store[res["numero_nfse"]] = nota_salva

        if pedido:
            _sync_pedido_firestore(pedido)
        _sync_auditoria_firestore(log_entry)
        _sync_nfse_firestore(res["numero_nfse"], nota_salva)
        return JSONResponse(content=res)
    else:
        for p in _pedidos_store:
            if p["id"] == pedido_id:
                p["status"] = "Rejeitado"
                break
        raise HTTPException(status_code=400, detail=res.get("mensagem", "Erro na transmissão"))

@router.get("/api/nfse/auditoria")
async def api_listar_auditoria():
    if fiscal_db.is_configured():
        try:
            sql_logs = fiscal_db.listar_auditoria(limit=200)
            if sql_logs is not None:
                return JSONResponse(content=sql_logs)
        except Exception:
            pass
    return JSONResponse(content=_auditoria_store)


@router.get("/api/nfse/emissoes")
async def api_listar_emissoes(limit: int = Query(default=200, ge=1, le=1000)):
    """Lista todas as NFS-e emitidas/simuladas salvas no Neon SQL."""
    if fiscal_db.is_configured():
        try:
            items = fiscal_db.listar_emissoes_nfse(limit=limit)
            if items is not None:
                return JSONResponse(content={"ok": True, "fonte": "neon_sql", "emissoes": items})
        except Exception as exc:
            return JSONResponse(content={"ok": False, "mensagem": str(exc)}, status_code=500)
    return JSONResponse(content={"ok": True, "fonte": "memoria", "emissoes": list(_nfse_store.values())})

@router.get("/api/nfse/homologacao/status")
async def api_status_homologacao(request: Request):
    _require_test_auth(request)
    cert_path = Path(nfse_settings.CERTIFICADO_PFX_PATH) if nfse_settings.CERTIFICADO_PFX_PATH else None
    checks = {
        "ambiente_exclusivo_teste": nfse_settings.NFSE_ENV == "homologacao",
        "producao_bloqueada": not nfse_settings.ALLOW_PRODUCTION_EMISSION,
        "url_homologacao_configurada": bool(nfse_settings.PATO_BRANCO_TEST_API_BASE),
        "inscricao_municipal_configurada": bool(nfse_settings.EMISSOR_IM),
        "certificado_encontrado": bool(cert_path and cert_path.is_file()),
        "senha_certificado_configurada": bool(nfse_settings.CERTIFICADO_PFX_PASSWORD),
        "xml_dps_implementado": True,
        "assinatura_digital_implementada": True,
        "gzip_base64_implementado": True,
    }
    return JSONResponse(content={
        "ambiente": "HOMOLOGACAO PMPB/CIDADE360",
        "pronto_para_transmitir": all(checks.values()),
        "checks": checks,
        "transmissao_real": False,
    })

@router.get("/api/nfse/danfse/{chave_acesso}")
async def api_baixar_danfse_oficial(chave_acesso: str):
    """Baixa o PDF oficial (DANFSe) na Prefeitura/Cidade360 usando o certificado A1 do servidor."""
    from nfse.providers.patobranco_provider import PatoBrancoCidade360Provider
    provider = PatoBrancoCidade360Provider()
    ok, pdf_bytes, err = provider.baixar_pdf(chave_acesso)
    if not ok:
        raise HTTPException(status_code=502, detail=f"Nao foi possivel baixar DANFSe: {err}")
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="danfse-{chave_acesso}.pdf"'},
    )


@router.get("/api/nfse/pdf-simulado/{numero_nfse}")
async def api_baixar_pdf_simulado(numero_nfse: str, request: Request):
    _require_test_auth(request)
    nota = _nfse_store.get(numero_nfse)
    if not nota:
        raise HTTPException(status_code=404, detail="Simulacao de NFS-e nao encontrada nesta sessao.")
    pdf = gerar_pdf_nfse_simulada(nota)
    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="nfse-simulada-{numero_nfse}.pdf"'},
    )
