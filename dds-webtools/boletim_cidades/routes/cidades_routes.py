# D:\programas\DDS\dds-webtools\boletim_cidades\routes\cidades_routes.py
from __future__ import annotations
import asyncio
import os
import json
import re
import io
import time
import uuid
import zipfile
from typing import List, Optional
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Request, UploadFile, File, Form, Response, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pypdf import PdfReader, PdfWriter
from pydantic import BaseModel, Field, ValidationError
from boletim_cidades.services import reservas
from nfse import db as fiscal_db

# --- paths ---
_MODULE_DIR = Path(__file__).resolve().parent.parent
_DATA_DIR = _MODULE_DIR / "data"
_ISS_CSV = _DATA_DIR / "iss.csv"
_ISS_OVERRIDES = _DATA_DIR / "iss_overrides.json"
_PARQUET = _DATA_DIR / "_dados.parquet"

# --- templates (Jinja2) ---
templates = Jinja2Templates(directory=str(_MODULE_DIR / "templates"))

router = APIRouter()
_EMISSAO_QUEUE_LOCK = asyncio.Lock()


# =====================================================================
# Helpers
# =====================================================================
def _load_overrides_local() -> dict:
    try:
        if _ISS_OVERRIDES.exists():
            with open(_ISS_OVERRIDES, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def _save_overrides_local(overrides: dict):
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(_ISS_OVERRIDES, "w", encoding="utf-8") as f:
            json.dump(overrides, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


_overrides_cache = None
_overrides_cache_time = 0.0


def _load_overrides() -> dict:
    global _overrides_cache, _overrides_cache_time
    import time
    now = time.time()

    # 1. Neon SQL (fonte primaria)
    if fiscal_db.is_configured():
        try:
            sql_overrides = fiscal_db.load_iss_overrides()
            if sql_overrides is not None:
                _overrides_cache = sql_overrides
                _overrides_cache_time = now
                return sql_overrides
        except Exception as e:
            print(f"Aviso Neon overrides: {e}")

    # 2. Fallback local (apenas quando Neon nao configurado)
    local_data = _load_overrides_local()
    _overrides_cache = local_data
    _overrides_cache_time = now
    return local_data


def _save_overrides(overrides: dict):
    global _overrides_cache, _overrides_cache_time
    import time
    _overrides_cache = overrides
    _overrides_cache_time = time.time()

    if fiscal_db.is_configured():
        try:
            fiscal_db.replace_iss_overrides(overrides)
            return
        except Exception as e:
            print(f"Aviso Neon ao salvar overrides: {e}")

    _save_overrides_local(overrides)


def _load_parquet_local() -> pd.DataFrame:
    if _PARQUET.exists():
        try:
            df = pd.read_parquet(_PARQUET)
            if "Copiado" in df.columns:
                df["Copiado"] = df["Copiado"].astype(bool)
            if "NF_Emitida" in df.columns:
                df["NF_Emitida"] = df["NF_Emitida"].astype(bool)
            return df
        except Exception:
            pass
    return pd.DataFrame()


def _save_parquet_local(df: pd.DataFrame):
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        df.to_parquet(_PARQUET, index=False)
    except Exception as e:
        print(f"Erro ao salvar parquet local: {e}")


_parquet_cache = None
_parquet_cache_time = 0.0


def _load_parquet() -> pd.DataFrame:
    global _parquet_cache, _parquet_cache_time
    import time
    now = time.time()

    # 1. Neon SQL (fonte primaria)
    if fiscal_db.is_configured():
        try:
            df_sql = fiscal_db.load_boletim_df()
            if df_sql is not None:
                return df_sql
        except Exception as e:
            print(f"Aviso Neon: falha ao carregar boletins SQL: {e}")

    # 2. Fallback local (apenas quando Neon nao configurado)
    df = _load_parquet_local()
    _parquet_cache = df
    _parquet_cache_time = now
    return df.copy()


def _save_parquet(df: pd.DataFrame):
    global _parquet_cache, _parquet_cache_time
    import time
    _parquet_cache = df.copy()
    _parquet_cache_time = time.time()

    if fiscal_db.is_configured():
        try:
            fiscal_db.replace_boletim_df(df)
            return
        except Exception as e:
            print(f"Aviso Neon: falha ao salvar lote no SQL: {e}")

    _save_parquet_local(df)


def _df_to_rows(df: pd.DataFrame, overrides: dict) -> list[dict]:
    """Converte DataFrame para lista de dicts serializáveis para o frontend."""
    rows = []
    for _, row in df.iterrows():
        codigo = str(row.get("CodigoMunicipio", "")).strip()
        if not codigo and isinstance(row.get("d_fiscal", ""), str):
            m = re.search(r"(\d{7})", row["d_fiscal"])
            if m:
                codigo = m.group(1)

        aliq_default = "0"
        municipio_name = str(row.get("Municipio") or "").strip()
        
        if codigo and codigo in overrides:
            val = overrides[codigo]
            if isinstance(val, dict):
                aliq_default = str(val.get("aliq", "0"))
                if val.get("municipio"):
                    municipio_name = str(val["municipio"]).strip()
            else:
                aliq_default = str(val)
        elif row.get("ALIQ_ISS") is not None and not pd.isna(row.get("ALIQ_ISS")):
            aliq_default = str(row["ALIQ_ISS"])

        val_num = float(row["Valor_num"]) if pd.notna(row.get("Valor_num")) else 0.0

        rows.append({
            "id": int(row["ID"]),
            "row_key": reservas.chave_linha(row),
            "boletim": str(row.get("Boletim") or ""),
            "contrato": str(row.get("Contrato") or ""),
            "municipio": municipio_name,
            "pedido": str(row.get("Pedido") or ""),
            "valor": val_num,
            "copiado": bool(row.get("Copiado", False)),
            "codigo": codigo,
            "aliq": aliq_default,
            "nf_emitida": bool(row.get("NF_Emitida", False)),
            "nf_numero": str(row.get("NF_Numero") or ""),
            "nf_pdf_url": str(row.get("NF_PdfUrl") or ""),
            "nf_status": str(row.get("NF_Status") or "pendente"),
            "periodo": str(row.get("Periodo") or ""),
        })
    return rows


# =====================================================================
# Routes
# =====================================================================

from nfse.empresas import listar_empresas, obter_empresa, obter_empresa_padrao


class ReservaPayload(BaseModel):
    id: int
    row_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    session_id: str = Field(pattern=r"^[a-zA-Z0-9-]{16,64}$")
    previous_key: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    renew: bool = False


class LiberarPayload(BaseModel):
    row_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    session_id: str = Field(pattern=r"^[a-zA-Z0-9-]{16,64}$")


def _operador(request):
    user = getattr(request.state, "portal_user", None) or {}
    if not user.get("email"):
        raise HTTPException(401, "Entre no portal DDS para reservar uma linha.")
    return user["email"], user.get("name") or user["email"]


def _linha_reservada(df, body, request, exigir=True):
    usuario, nome = _operador(request)
    try:
        payload = ReservaPayload(**body)
    except ValidationError as exc:
        raise HTTPException(422, "Selecione a linha novamente para confirmar a reserva.") from exc
    found = df.loc[df["ID"] == payload.id] if not df.empty else pd.DataFrame()
    if found.empty:
        raise HTTPException(404, "Registro não encontrado.")
    if reservas.chave_linha(found.iloc[0]) != payload.row_key:
        raise HTTPException(409, "A lista de pedidos mudou. Atualize a página.")
    try:
        return reservas.reservar(reservas.cliente(), payload.row_key, usuario, nome, payload.session_id,
                                 payload.previous_key, exigir_existente=exigir)
    except reservas.ReservaOcupada as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, "Não foi possível confirmar a reserva. Tente novamente.") from exc


@router.post("/boletim-cidades/api/reservas")
def reservar_linha(payload: ReservaPayload, request: Request):
    data = _linha_reservada(_load_parquet(), payload.model_dump(), request, exigir=payload.renew)
    return {"ok": True, "expires_at": data["expires_at"].isoformat()}


@router.post("/boletim-cidades/api/reservas/liberar")
def liberar_linha(payload: LiberarPayload, request: Request):
    usuario, _ = _operador(request)
    try:
        reservas.liberar(reservas.cliente(), payload.row_key, usuario, payload.session_id)
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(503, "Não foi possível liberar a reserva.") from exc


@router.get("/boletim-cidades/api/reservas")
def listar_reservas(request: Request):
    usuario, _ = _operador(request)
    try:
        locks = reservas.listar(reservas.cliente(), usuario, request.headers.get("X-Fiscal-Session", ""))
        df = _load_parquet()
        rows = _df_to_rows(df, _load_overrides()) if not df.empty else []
        return {"ok": True, "reservas": locks, "rows": rows}
    except Exception as exc:
        raise HTTPException(503, "Não foi possível consultar as reservas.") from exc

@router.get("/boletim-cidades", response_class=HTMLResponse)
async def get_dashboard(request: Request, empresa_id: Optional[str] = None):
    """Renderiza a página principal do Boletim Cidades."""
    df = _load_parquet()
    overrides = _load_overrides()

    rows = _df_to_rows(df, overrides) if not df.empty else []
    total_files = len(df["Arquivo"].unique()) if not df.empty else 0
    total_rows = len(df) if not df.empty else 0
    copied_rows = int(df["Copiado"].sum()) if not df.empty else 0

    active_boletim = rows[0]["boletim"] if rows else ""
    active_contrato = rows[0]["contrato"] if rows else ""

    empresas = listar_empresas()
    empresa_ativa = obter_empresa(empresa_id) if empresa_id else obter_empresa_padrao()

    # Load universal counters (Neon SQL)
    counters = {"nf_emitidas": 0, "boletins_processados": 0}
    if fiscal_db.is_configured():
        try:
            sql_cnt = fiscal_db.get_counters()
            if sql_cnt is not None:
                counters = sql_cnt
        except Exception:
            pass

    from boletim_cidades.services.nfse_service import obter_ambiente_operacional
    nfse_ambiente, nfse_provedor = obter_ambiente_operacional()

    return templates.TemplateResponse(
        request=request,
        name="index_cidades.html",
        context={
            "page_title": f"Boletim Cidades - {empresa_ativa.get('razao_social', 'Multi-Empresa')}",
            "rows_json": json.dumps(rows, ensure_ascii=False),
            "overrides_json": json.dumps(overrides, ensure_ascii=False),
            "empresas_json": json.dumps(empresas, ensure_ascii=False),
            "empresa_ativa_json": json.dumps(empresa_ativa, ensure_ascii=False),
            "total_files": total_files,
            "total_rows": total_rows,
            "copied_rows": copied_rows,
            "pending_rows": total_rows - copied_rows,
            "counters": counters,
            "active_boletim": active_boletim,
            "active_contrato": active_contrato,
            "nfse_ambiente": nfse_ambiente,
            "nfse_provedor": nfse_provedor,
        }
    )


@router.post("/boletim-cidades/api/processar")
async def processar_pdfs(request: Request, files: list[UploadFile] = File(...)):
    """Recebe boletins PDF e pedidos BMD em XLS/XLSX e salva no historico de lotes."""
    try:
        from boletim_cidades.extrator.importacao import processar_arquivos
        from starlette.concurrency import run_in_threadpool

        arquivos = [(f.filename or "", await f.read()) for f in files]
        df_new = await run_in_threadpool(processar_arquivos, arquivos, iss_csv_path=_ISS_CSV)

        if df_new.empty:
            return JSONResponse({"ok": False, "message": "Nenhum dado extraído dos arquivos."})

        user = getattr(request.state, "portal_user", None) or {}
        importado_por = str(user.get("email") or user.get("name") or "")
        nomes_arquivos = [nome for nome, _ in arquivos if nome]

        if fiscal_db.is_configured():
            fiscal_db.replace_boletim_df(df_new, arquivos=nomes_arquivos, importado_por=importado_por)
        else:
            _save_parquet(df_new)
        overrides = _load_overrides()
        rows = _df_to_rows(df_new, overrides)

        return JSONResponse({
            "ok": True,
            "message": f"{len(files)} arquivos processados, {len(df_new)} registros extraídos.",
            "rows": rows,
            "total_files": len(df_new["Arquivo"].unique()),
            "total_rows": len(df_new),
            "copied_rows": int(df_new["Copiado"].sum()),
            "pending_rows": int((~df_new["Copiado"]).sum()),
        })
    except ValueError as e:
        return JSONResponse({"ok": False, "message": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"ok": False, "message": f"Erro: {str(e)}"}, status_code=500)


@router.get("/boletim-cidades/api/lotes")
async def listar_lotes_boletim(limit: int = 50):
    """Retorna o histórico de boletins importados salvo no Neon SQL."""
    if not fiscal_db.is_configured():
        return JSONResponse({"ok": True, "lotes": [], "fonte": "parquet"})
    try:
        lotes = fiscal_db.listar_lotes(limit=limit) or []
        return JSONResponse({"ok": True, "lotes": lotes, "fonte": "neon_sql"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@router.post("/boletim-cidades/api/lotes/{lote_id}/ativar")
async def ativar_lote_boletim(lote_id: int):
    """Reativa um lote anterior do histórico para consulta ou continuação de emissão."""
    if not fiscal_db.is_configured():
        return JSONResponse({"ok": False, "message": "Banco Neon SQL não configurado."}, status_code=400)
    try:
        total = fiscal_db.ativar_lote(lote_id)
        if total <= 0:
            return JSONResponse({"ok": False, "message": "Lote não encontrado."}, status_code=404)
        df = _load_parquet()
        overrides = _load_overrides()
        rows = _df_to_rows(df, overrides) if not df.empty else []
        return JSONResponse({
            "ok": True,
            "message": f"Lote #{lote_id} reativado com {total} registros.",
            "rows": rows,
            "total_rows": len(df),
            "copied_rows": int(df["Copiado"].sum()) if not df.empty else 0,
            "pending_rows": int((~df["Copiado"]).sum()) if not df.empty else 0,
        })
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@router.get("/boletim-cidades/api/dados")
async def get_dados():
    """Retorna os dados atuais em JSON."""
    df = _load_parquet()
    overrides = _load_overrides()
    rows = _df_to_rows(df, overrides) if not df.empty else []
    total_files = len(df["Arquivo"].unique()) if not df.empty else 0
    return JSONResponse({
        "ok": True,
        "rows": rows,
        "total_files": total_files,
        "total_rows": len(df),
        "copied_rows": int(df["Copiado"].sum()) if not df.empty else 0,
        "pending_rows": int((~df["Copiado"]).sum()) if not df.empty else 0,
    })


@router.post("/boletim-cidades/api/marcar-copiado")
async def marcar_copiado(request: Request):
    """Marca um registro como copiado e salva override de alíquota."""
    body = await request.json()
    row_id = body.get("id")
    override_codigo = body.get("override_codigo")
    override_value = body.get("override_value")

    df = _load_parquet()
    if df.empty:
        return JSONResponse({"ok": False, "message": "Sem dados."})

    _linha_reservada(df, body, request)
    if fiscal_db.is_configured():
        fiscal_db.update_boletim_copiado(int(row_id), True)
    else:
        df.loc[df["ID"] == row_id, "Copiado"] = True
        _save_parquet(df)

    # Salvar override se fornecido
    if override_codigo and override_value:
        overrides = _load_overrides()
        overrides[str(override_codigo)] = str(override_value)
        _save_overrides(overrides)

    return JSONResponse({"ok": True})


@router.post("/boletim-cidades/api/marcar-pendente")
async def marcar_pendente(request: Request):
    """Marca um registro como pendente."""
    body = await request.json()
    row_id = body.get("id")

    df = _load_parquet()
    if df.empty:
        return JSONResponse({"ok": False, "message": "Sem dados."})

    _linha_reservada(df, body, request)
    if fiscal_db.is_configured():
        fiscal_db.update_boletim_copiado(int(row_id), False)
    else:
        df.loc[df["ID"] == row_id, "Copiado"] = False
        _save_parquet(df)

    return JSONResponse({"ok": True})


@router.post("/boletim-cidades/api/overrides")
async def salvar_override(request: Request):
    """Salva uma alíquota override para um código de município."""
    body = await request.json()
    codigo = str(body.get("codigo", "")).strip()
    valor = body.get("valor")
    municipio = body.get("municipio")

    if not codigo:
        return JSONResponse({"ok": False, "message": "Código inválido."})

    overrides = _load_overrides()
    
    if valor == "delete" or valor == "" or valor is None:
        overrides.pop(codigo, None)
    else:
        if isinstance(valor, dict):
            overrides[codigo] = {
                "aliq": str(valor.get("aliq", "0")).strip(),
                "municipio": str(valor.get("municipio", "")).strip()
            }
        else:
            # Get existing or create new dict
            existing = overrides.get(codigo)
            if not isinstance(existing, dict):
                existing = {"aliq": str(valor).strip(), "municipio": ""}
            else:
                existing["aliq"] = str(valor).strip()
            
            if municipio is not None:
                existing["municipio"] = str(municipio).strip()
                
            overrides[codigo] = existing

    _save_overrides(overrides)
    return JSONResponse({"ok": True})


@router.get("/boletim-cidades/api/counters")
async def get_counters():
    """Retorna os contadores universais (Neon SQL)."""
    if fiscal_db.is_configured():
        try:
            sql_cnt = fiscal_db.get_counters()
            if sql_cnt is not None:
                return JSONResponse({"ok": True, "counters": sql_cnt})
        except Exception:
            pass
    return JSONResponse({
        "ok": True,
        "counters": {
            "nf_emitidas": 0,
            "boletins_processados": 0
        }
    })


@router.post("/boletim-cidades/api/counters/increment")
async def increment_counter(request: Request):
    """Incrementa de forma atômica um contador no Neon SQL."""
    body = await request.json()
    counter = body.get("counter")
    amount = int(body.get("amount", 1))
    
    if counter not in ("nf_emitidas", "boletins_processados"):
        return JSONResponse({"ok": False, "message": "Contador inválido."})

    if fiscal_db.is_configured():
        try:
            updated = fiscal_db.increment_counter(counter, amount)
            if updated is not None:
                return JSONResponse({"ok": True, "counters": updated})
        except Exception as ex:
            return JSONResponse({"ok": False, "message": str(ex)}, status_code=500)

    return JSONResponse({"ok": False, "message": "Banco Neon SQL indisponível."}, status_code=503)


@router.post("/boletim-cidades/api/emitir-nfe")
async def emitir_nfe(request: Request):
    """Processa a emissão de NFS-e para um registro de boletim em fila sequencial com trava anti-duplicidade."""
    try:
        from boletim_cidades.services.nfse_service import emitir_nfse
        from starlette.concurrency import run_in_threadpool
    except ImportError:
        return JSONResponse({"ok": False, "message": "Módulo de serviço NFS-e não disponível."}, status_code=500)

    body = await request.json()
    row_id = body.get("id")
    if row_id is None:
        return JSONResponse({"ok": False, "message": "ID do registro não fornecido."}, status_code=400)

    # Fila sequencial (FIFO): garante que em instância única cada emissão conclua antes da próxima iniciar
    async with _EMISSAO_QUEUE_LOCK:
        df = _load_parquet()
        if df.empty or row_id not in df["ID"].values:
            return JSONResponse({"ok": False, "message": "Registro não encontrado."}, status_code=404)

        # Localizar a linha do DataFrame
        mask = df["ID"] == row_id
        row_data = df[mask].iloc[0]
        _linha_reservada(df, body, request)

        # Bloqueio definitivo contra reemissão da mesma linha ou duplo clique
        if bool(row_data.get("NF_Emitida", False)):
            nf_existente = str(row_data.get("NF_Numero") or "").strip()
            return JSONResponse(
                {
                    "ok": False,
                    "message": f"Esta linha já possui NFS-e emitida{f' (Nº {nf_existente})' if nf_existente else ''}.",
                },
                status_code=409,
            )

        if fiscal_db.is_configured():
            claimed, claim_msg = fiscal_db.claim_boletim_emissao(int(row_id))
            if not claimed:
                return JSONResponse({"ok": False, "message": claim_msg}, status_code=409)

        overrides = _load_overrides()
        codigo_muni = str(row_data.get("CodigoMunicipio", "")).strip()
        if not codigo_muni and isinstance(row_data.get("d_fiscal", ""), str):
            m = re.search(r"(\d{7})", row_data["d_fiscal"])
            if m:
                codigo_muni = m.group(1)
        aliq_val = float(body.get("aliquota_iss") or row_data.get("ALIQ_ISS") or 0.0)
        usuario_email, _ = _operador(request)

        payload_dados = {
            "boletim_registro_id": int(row_id),
            "boletim": str(row_data.get("Boletim", "")),
            "contrato": str(row_data.get("Contrato", "")),
            "pedido": str(row_data.get("Pedido", "")),
            "municipio": str(row_data.get("Municipio", "")),
            "periodo": str(row_data.get("Periodo", "")),
            "valor_servicos": float(body.get("valor") or row_data.get("Valor_num") or 0.0),
            "aliquota_iss": aliq_val,
            "codigo_municipio": codigo_muni,
            "tomador_cnpj": str(body.get("tomador_cnpj", "")).strip(),
            "tomador_razao": str(body.get("tomador_razao", "")).strip(),
            "item_lista_servico": str(body.get("item_lista_servico", "07.05")).strip(),
            "discriminacao": str(body.get("discriminacao") or f"Prestação de Serviços referente ao Boletim: {row_data.get('Boletim', '')} / Pedido: {row_data.get('Pedido', '')}").strip(),
            "usuario": usuario_email,
        }

        try:
            res_nfse = await run_in_threadpool(emitir_nfse, payload_dados)
        except Exception as exc:
            if fiscal_db.is_configured():
                fiscal_db.marcar_boletim_emissao_erro(int(row_id), "erro")
            return JSONResponse({"ok": False, "message": f"Erro ao processar emissão: {exc}"}, status_code=500)

        if res_nfse.get("ok"):
            # Atualizar no DataFrame (para retorno imediato) e persistir atomicamente no Neon SQL
            for col in ["NF_Emitida", "NF_Numero", "NF_PdfUrl", "NF_Status", "Copiado"]:
                if col not in df.columns:
                    df[col] = None

            df.loc[mask, "NF_Emitida"] = True
            df.loc[mask, "NF_Numero"] = str(res_nfse.get("numero_nf", ""))
            df.loc[mask, "NF_PdfUrl"] = str(res_nfse.get("pdf_url", ""))
            df.loc[mask, "NF_Status"] = str(res_nfse.get("status", "autorizada"))
            df.loc[mask, "Copiado"] = True

            if fiscal_db.is_configured():
                fiscal_db.update_boletim_nfse(
                    int(row_id),
                    nf_emitida=True,
                    nf_numero=str(res_nfse.get("numero_nf", "")),
                    nf_pdf_url=str(res_nfse.get("pdf_url", "")),
                    nf_status=str(res_nfse.get("status", "autorizada")),
                    copiado=True,
                )
            else:
                _save_parquet(df)

            # Incrementa contador universal no Neon SQL
            updated_counters = {}
            if fiscal_db.is_configured():
                try:
                    updated_counters = fiscal_db.increment_counter("nf_emitidas", 1) or {}
                except Exception:
                    pass

            rows = _df_to_rows(df, overrides)
            updated_row = next((r for r in rows if r["id"] == row_id), None)

            return JSONResponse({
                "ok": True,
                "message": res_nfse.get("mensagem", "NFS-e emitida com sucesso!"),
                "row": updated_row,
                "result": res_nfse,
                "counters": updated_counters
            })
        else:
            if fiscal_db.is_configured():
                fiscal_db.marcar_boletim_emissao_erro(int(row_id), str(res_nfse.get("status") or "rejeitada"))
            return JSONResponse({
                "ok": False,
                "message": res_nfse.get("mensagem", "Falha ao emitir NFS-e.")
            }, status_code=400)


@router.get("/boletim-cidades/api/nfse/pdf-simulado/{ref}", response_class=HTMLResponse)
async def ver_pdf_simulado(ref: str, empresa_id: Optional[str] = None):
    """Exibe um modelo espelho visual de DANFE NFS-e para ambiente de simulação/teste."""
    empresa = obter_empresa(empresa_id) if empresa_id else obter_empresa_padrao()
    razao_social = empresa.get("razao_social", "PUTON & DAL MOLIN LTDA")
    cnpj_prestador = empresa.get("cnpj", "85482594000177")

    html_content = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <title>NFS-e Simulação - {ref}</title>
        <style>
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #0f172a; color: #f8fafc; padding: 30px; margin: 0; }}
            .card {{ max-width: 800px; margin: 0 auto; background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }}
            .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #38bdf8; padding-bottom: 16px; margin-bottom: 20px; }}
            .badge {{ background: #0284c7; color: white; padding: 6px 12px; border-radius: 6px; font-weight: bold; font-size: 0.85rem; }}
            .section {{ background: #0f172a; border-radius: 8px; padding: 16px; margin-bottom: 16px; border: 1px solid #1e293b; }}
            .section h3 {{ margin-top: 0; color: #38bdf8; font-size: 1rem; border-bottom: 1px solid #334155; padding-bottom: 8px; }}
            .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; font-size: 0.9rem; }}
            .val-box {{ background: #0369a1; padding: 12px; border-radius: 8px; text-align: center; margin-top: 12px; }}
            .val-box h2 {{ margin: 0; font-size: 1.5rem; color: #ffffff; }}
            .footer {{ text-align: center; font-size: 0.75rem; color: #94a3b8; margin-top: 20px; }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="header">
                <div>
                    <h2 style="margin:0; color:#f8fafc;">NOTA FISCAL DE SERVIÇOS ELETRÔNICA - NFS-e</h2>
                    <small style="color:#94a3b8;">Documento de Simulação / Homologação Local</small>
                </div>
                <span class="badge">AUTORIZADA</span>
            </div>
            
            <div class="section">
                <h3>Dados da Nota Fiscal</h3>
                <div class="grid">
                    <div><strong>Número da NFS-e:</strong> NF-SIM-{ref[-6:].upper()}</div>
                    <div><strong>Data de Emissão:</strong> {time.strftime('%d/%m/%Y %H:%M:%S')}</div>
                    <div><strong>Código de Verificação:</strong> {uuid.uuid4().hex[:8].upper()}</div>
                    <div><strong>Ambiente:</strong> Simulação Integrada</div>
                </div>
            </div>

            <div class="section">
                <h3>Prestador de Serviços</h3>
                <div class="grid">
                    <div><strong>Razão Social:</strong> {razao_social}</div>
                    <div><strong>CNPJ:</strong> {cnpj_prestador}</div>
                </div>
            </div>

            <div class="section">
                <h3>Serviço & Tributação (ISS)</h3>
                <p><strong>Discriminação:</strong> Prestação de serviços de engenharia e manutenção de redes elétricas / boletim de cidades.</p>
                <div class="val-box">
                    <span>Valor Total da Nota Fiscal</span>
                    <h2>R$ 1.250,00</h2>
                </div>
            </div>

            <div class="footer">
                Documento gerado pelo Sistema Fiscal Multi-Empresas ({razao_social}).
            </div>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


@router.post("/boletim-cidades/api/juntar-lote-nfs")
async def juntar_lote_nfs(
    boletim_file: UploadFile = File(...),
    nf_files: List[UploadFile] = File(...),
    ordem: str = Form("nf_primeiro"),
    nome_zip: str = Form("NFs_com_Boletim.zip")
):
    """
    Recebe um único arquivo de Boletim e uma lista com centenas de arquivos de NFs.
    Para cada NF, junta com o Boletim mantendo o nome original da NF e empacota em um arquivo ZIP.
    """
    try:
        # Ler conteúdo do Boletim
        boletim_bytes = await boletim_file.read()
        if not boletim_bytes:
            raise HTTPException(status_code=400, detail="O arquivo de Boletim enviado está vazio.")

        try:
            boletim_reader = PdfReader(io.BytesIO(boletim_bytes))
            if len(boletim_reader.pages) == 0:
                raise ValueError("O PDF do Boletim não possui páginas legíveis.")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Erro ao processar PDF do Boletim: {str(e)}")

        # Filtrar apenas arquivos PDF
        valid_nfs = [f for f in nf_files if f.filename and f.filename.lower().endswith(".pdf")]
        if not valid_nfs:
            raise HTTPException(status_code=400, detail="Nenhum arquivo PDF de NF válido foi encontrado na seleção.")

        zip_buffer = io.BytesIO()
        used_names = set()
        processados = 0
        falhas = []

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for nf in valid_nfs:
                try:
                    nf_bytes = await nf.read()
                    if not nf_bytes:
                        falhas.append(f"{nf.filename}: arquivo vazio")
                        continue

                    nf_reader = PdfReader(io.BytesIO(nf_bytes))
                    if len(nf_reader.pages) == 0:
                        falhas.append(f"{nf.filename}: sem páginas")
                        continue

                    writer = PdfWriter()

                    # Ordem selecionada pelo usuário
                    if ordem == "boletim_primeiro":
                        writer.append(boletim_reader)
                        writer.append(nf_reader)
                    else:
                        writer.append(nf_reader)
                        writer.append(boletim_reader)

                    out_stream = io.BytesIO()
                    writer.write(out_stream)
                    out_bytes = out_stream.getvalue()

                    # Sanitizar nome mantendo o nome original da NF
                    base_name = Path(nf.filename).name
                    if not base_name.lower().endswith(".pdf"):
                        base_name += ".pdf"

                    # Evitar colisões caso existam arquivos com mesmo nome em subpastas
                    final_name = base_name
                    counter = 1
                    stem = Path(base_name).stem
                    while final_name in used_names:
                        final_name = f"{stem}_{counter}.pdf"
                        counter += 1
                    used_names.add(final_name)

                    zf.writestr(final_name, out_bytes)
                    processados += 1
                except Exception as err:
                    print(f"Erro ao processar {nf.filename}: {err}")
                    falhas.append(f"{nf.filename}: {str(err)}")
                    continue

        if processados == 0:
            raise HTTPException(
                status_code=400,
                detail=f"Não foi possível processar nenhum dos {len(valid_nfs)} arquivos enviados. Motivos: {'; '.join(falhas[:5])}"
            )

        zip_buffer.seek(0)
        zip_bytes = zip_buffer.getvalue()

        # Nome limpo do arquivo ZIP
        safe_zip_name = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', nome_zip.strip() or "NFs_com_Boletim.zip")
        if not safe_zip_name.lower().endswith(".zip"):
            safe_zip_name += ".zip"

        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_zip_name}"',
                "Content-Length": str(len(zip_bytes)),
                "X-Processados-Count": str(processados),
                "X-Falhas-Count": str(len(falhas))
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        return JSONResponse(status_code=500, content={"detail": f"Erro interno ao juntar lote: {str(e)}"})


