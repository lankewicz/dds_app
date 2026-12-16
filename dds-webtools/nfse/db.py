"""Camada de persistencia SQL (Neon PostgreSQL) do modulo Fiscal."""
from __future__ import annotations

import json
import os
from decimal import Decimal
from typing import Any, Optional

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

_ENGINE: Optional[Engine] = None
_ENGINE_URL: Optional[str] = None
_SCHEMA_READY = False

_CORE_DF_COLUMNS = {
    "ID",
    "Arquivo",
    "Boletim",
    "Contrato",
    "Municipio",
    "CodigoMunicipio",
    "Pedido",
    "Periodo",
    "d_fiscal",
    "Valor_num",
    "ALIQ_ISS",
    "Copiado",
    "NF_Emitida",
    "NF_Numero",
    "NF_PdfUrl",
    "NF_Status",
}

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS fiscal_boletim_lotes (
        id BIGSERIAL PRIMARY KEY,
        boletim TEXT NOT NULL DEFAULT '',
        contrato TEXT NOT NULL DEFAULT '',
        periodo TEXT NOT NULL DEFAULT '',
        arquivos JSONB NOT NULL DEFAULT '[]'::jsonb,
        total_registros INTEGER NOT NULL DEFAULT 0,
        valor_total NUMERIC(14, 2) NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'ativo',
        importado_por TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_fiscal_lotes_created ON fiscal_boletim_lotes (created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS fiscal_boletim_lote_itens (
        uid BIGSERIAL PRIMARY KEY,
        lote_id BIGINT NOT NULL REFERENCES fiscal_boletim_lotes(id) ON DELETE CASCADE,
        linha_id INTEGER NOT NULL,
        arquivo TEXT NOT NULL DEFAULT '',
        boletim TEXT NOT NULL DEFAULT '',
        contrato TEXT NOT NULL DEFAULT '',
        municipio TEXT NOT NULL DEFAULT '',
        codigo_municipio TEXT NOT NULL DEFAULT '',
        pedido TEXT NOT NULL DEFAULT '',
        periodo TEXT NOT NULL DEFAULT '',
        d_fiscal TEXT NOT NULL DEFAULT '',
        valor_num NUMERIC(14, 2) NOT NULL DEFAULT 0,
        aliq_iss NUMERIC(6, 3),
        copiado BOOLEAN NOT NULL DEFAULT FALSE,
        nf_emitida BOOLEAN NOT NULL DEFAULT FALSE,
        nf_numero TEXT NOT NULL DEFAULT '',
        nf_pdf_url TEXT NOT NULL DEFAULT '',
        nf_status TEXT NOT NULL DEFAULT 'pendente',
        extra_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (lote_id, linha_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_fiscal_lote_itens_lote ON fiscal_boletim_lote_itens (lote_id, linha_id)",
    """
    CREATE TABLE IF NOT EXISTS fiscal_boletim_registros (
        id INTEGER PRIMARY KEY,
        lote_id BIGINT REFERENCES fiscal_boletim_lotes(id),
        arquivo TEXT NOT NULL DEFAULT '',
        boletim TEXT NOT NULL DEFAULT '',
        contrato TEXT NOT NULL DEFAULT '',
        municipio TEXT NOT NULL DEFAULT '',
        codigo_municipio TEXT NOT NULL DEFAULT '',
        pedido TEXT NOT NULL DEFAULT '',
        periodo TEXT NOT NULL DEFAULT '',
        d_fiscal TEXT NOT NULL DEFAULT '',
        valor_num NUMERIC(14, 2) NOT NULL DEFAULT 0,
        aliq_iss NUMERIC(6, 3),
        copiado BOOLEAN NOT NULL DEFAULT FALSE,
        nf_emitida BOOLEAN NOT NULL DEFAULT FALSE,
        nf_numero TEXT NOT NULL DEFAULT '',
        nf_pdf_url TEXT NOT NULL DEFAULT '',
        nf_status TEXT NOT NULL DEFAULT 'pendente',
        extra_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "ALTER TABLE fiscal_boletim_registros ADD COLUMN IF NOT EXISTS lote_id BIGINT REFERENCES fiscal_boletim_lotes(id)",
    "CREATE INDEX IF NOT EXISTS idx_fiscal_boletim_pedido ON fiscal_boletim_registros (boletim, pedido)",
    """
    CREATE TABLE IF NOT EXISTS fiscal_iss_overrides (
        codigo_ibge TEXT PRIMARY KEY,
        aliq TEXT NOT NULL DEFAULT '0',
        municipio TEXT NOT NULL DEFAULT '',
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fiscal_counters (
        chave TEXT PRIMARY KEY,
        valor BIGINT NOT NULL DEFAULT 0,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    INSERT INTO fiscal_counters (chave, valor)
    VALUES ('nf_emitidas', 0), ('boletins_processados', 0)
    ON CONFLICT (chave) DO NOTHING
    """,
    """
    CREATE TABLE IF NOT EXISTS fiscal_nfse_sequencias (
        empresa_id TEXT NOT NULL,
        ambiente TEXT NOT NULL,
        serie TEXT NOT NULL,
        ultimo_numero BIGINT NOT NULL DEFAULT 0,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (empresa_id, ambiente, serie)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fiscal_nfse_emissoes (
        id BIGSERIAL PRIMARY KEY,
        referencia TEXT NOT NULL UNIQUE,
        boletim_registro_id INTEGER,
        empresa_id TEXT NOT NULL DEFAULT 'puton',
        emissor_cnpj TEXT NOT NULL DEFAULT '',
        emissor_razao TEXT NOT NULL DEFAULT '',
        tomador_cnpj TEXT NOT NULL DEFAULT '',
        tomador_razao TEXT NOT NULL DEFAULT '',
        boletim TEXT NOT NULL DEFAULT '',
        contrato TEXT NOT NULL DEFAULT '',
        pedido TEXT NOT NULL DEFAULT '',
        municipio TEXT NOT NULL DEFAULT '',
        codigo_ibge TEXT NOT NULL DEFAULT '',
        periodo TEXT NOT NULL DEFAULT '',
        ambiente TEXT NOT NULL DEFAULT 'simulacao',
        provedor TEXT NOT NULL DEFAULT 'mock',
        serie TEXT NOT NULL DEFAULT '',
        numero_dps BIGINT,
        id_dps TEXT NOT NULL DEFAULT '',
        numero_nfse TEXT NOT NULL DEFAULT '',
        chave_acesso TEXT NOT NULL DEFAULT '',
        codigo_verificacao TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pendente',
        valor_bruto NUMERIC(14, 2) NOT NULL DEFAULT 0,
        aliquota_iss NUMERIC(6, 3) NOT NULL DEFAULT 0,
        valor_iss NUMERIC(14, 2) NOT NULL DEFAULT 0,
        valor_inss NUMERIC(14, 2) NOT NULL DEFAULT 0,
        valor_ir NUMERIC(14, 2) NOT NULL DEFAULT 0,
        valor_pis NUMERIC(14, 2) NOT NULL DEFAULT 0,
        valor_cofins NUMERIC(14, 2) NOT NULL DEFAULT 0,
        valor_csll NUMERIC(14, 2) NOT NULL DEFAULT 0,
        valor_liquido NUMERIC(14, 2) NOT NULL DEFAULT 0,
        discriminacao TEXT NOT NULL DEFAULT '',
        pdf_url TEXT NOT NULL DEFAULT '',
        xml_url TEXT NOT NULL DEFAULT '',
        xml_dps TEXT NOT NULL DEFAULT '',
        mensagem TEXT NOT NULL DEFAULT '',
        resposta_raw TEXT NOT NULL DEFAULT '',
        usuario TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_fiscal_nfse_emissoes_created ON fiscal_nfse_emissoes (created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_fiscal_nfse_emissoes_boletim ON fiscal_nfse_emissoes (boletim, pedido)",
    """
    CREATE TABLE IF NOT EXISTS fiscal_auditoria (
        id BIGSERIAL PRIMARY KEY,
        acao TEXT NOT NULL,
        entidade TEXT NOT NULL,
        entidade_id TEXT NOT NULL DEFAULT '',
        usuario TEXT NOT NULL DEFAULT '',
        detalhes JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_fiscal_auditoria_created ON fiscal_auditoria (created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS fiscal_row_locks (
        row_key TEXT PRIMARY KEY,
        usuario TEXT NOT NULL,
        nome TEXT NOT NULL,
        sessao TEXT NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_fiscal_row_locks_expires ON fiscal_row_locks (expires_at)",
    """
    CREATE TABLE IF NOT EXISTS fiscal_empresas (
        id TEXT PRIMARY KEY,
        cnpj TEXT NOT NULL DEFAULT '',
        razao_social TEXT NOT NULL DEFAULT '',
        dados JSONB NOT NULL DEFAULT '{}'::jsonb,
        ativa BOOLEAN NOT NULL DEFAULT TRUE,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
)


def _raw_database_url() -> str:
    return (
        os.getenv("FISCAL_DATABASE_URL", "").strip()
        or os.getenv("NEON_FISCAL_DATABASE_URL", "").strip()
    )


def _normalize_sqlalchemy_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def is_configured() -> bool:
    return bool(_raw_database_url())


def get_engine() -> Optional[Engine]:
    global _ENGINE, _ENGINE_URL, _SCHEMA_READY
    raw = _raw_database_url()
    if not raw:
        return None
    normalized = _normalize_sqlalchemy_url(raw)
    if _ENGINE is None or _ENGINE_URL != normalized:
        if _ENGINE is not None:
            try:
                _ENGINE.dispose()
            except Exception:
                pass
        _ENGINE = create_engine(
            normalized,
            pool_pre_ping=True,
            pool_recycle=300,
            future=True,
        )
        _ENGINE_URL = normalized
        _SCHEMA_READY = False
    return _ENGINE


def reset_engine() -> None:
    global _ENGINE, _ENGINE_URL, _SCHEMA_READY
    if _ENGINE is not None:
        try:
            _ENGINE.dispose()
        except Exception:
            pass
    _ENGINE = None
    _ENGINE_URL = None
    _SCHEMA_READY = False


def ensure_schema() -> bool:
    global _SCHEMA_READY
    engine = get_engine()
    if engine is None:
        return False
    if _SCHEMA_READY:
        return True
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            for stmt in _SCHEMA_STATEMENTS:
                conn.execute(text(stmt))
    _SCHEMA_READY = True
    return True


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    try:
        if pd.isna(val):
            return ""
    except Exception:
        pass
    return str(val).strip()


def _clean_float(val: Any, default: Optional[float] = 0.0) -> Optional[float]:
    if val is None:
        return default
    try:
        if pd.isna(val):
            return default
        return float(val)
    except Exception:
        return default


def _clean_bool(val: Any) -> bool:
    if val is None:
        return False
    try:
        if pd.isna(val):
            return False
    except Exception:
        pass
    return bool(val)


def _serialize_extra(row: pd.Series) -> str:
    extra: dict[str, Any] = {}
    for col in row.index:
        if col in _CORE_DF_COLUMNS:
            continue
        val = row[col]
        try:
            if pd.isna(val):
                continue
        except Exception:
            pass
        if isinstance(val, Decimal):
            extra[col] = float(val)
        elif isinstance(val, (str, int, float, bool)):
            extra[col] = val
        else:
            extra[col] = str(val)
    return json.dumps(extra, ensure_ascii=False)


def load_boletim_df() -> Optional[pd.DataFrame]:
    """Carrega todos os registros de boletim do Neon como DataFrame."""
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT
                    id, arquivo, boletim, contrato, municipio, codigo_municipio,
                    pedido, periodo, d_fiscal, valor_num, aliq_iss,
                    copiado, nf_emitida, nf_numero, nf_pdf_url, nf_status, extra_json
                FROM fiscal_boletim_registros
                ORDER BY id ASC
                """
            )
        ).mappings().all()
    if not rows:
        return pd.DataFrame()

    records: list[dict[str, Any]] = []
    for r in rows:
        extra = r["extra_json"] or {}
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except Exception:
                extra = {}
        rec = dict(extra) if isinstance(extra, dict) else {}
        rec.update(
            {
                "ID": int(r["id"]),
                "Arquivo": r["arquivo"] or "",
                "Boletim": r["boletim"] or "",
                "Contrato": r["contrato"] or "",
                "Municipio": r["municipio"] or "",
                "CodigoMunicipio": r["codigo_municipio"] or "",
                "Pedido": r["pedido"] or "",
                "Periodo": r["periodo"] or "",
                "d_fiscal": r["d_fiscal"] or "",
                "Valor_num": float(r["valor_num"]) if r["valor_num"] is not None else 0.0,
                "ALIQ_ISS": float(r["aliq_iss"]) if r["aliq_iss"] is not None else None,
                "Copiado": bool(r["copiado"]),
                "NF_Emitida": bool(r["nf_emitida"]),
                "NF_Numero": r["nf_numero"] or "",
                "NF_PdfUrl": r["nf_pdf_url"] or "",
                "NF_Status": r["nf_status"] or "pendente",
            }
        )
        records.append(rec)
    return pd.DataFrame(records)


def replace_boletim_df(
    df: pd.DataFrame,
    *,
    arquivos: Optional[list[str]] = None,
    importado_por: str = "",
) -> int:
    """Salva novo lote no historico (fiscal_boletim_lotes + itens) e ativa em fiscal_boletim_registros."""
    if not ensure_schema():
        return 0
    engine = get_engine()
    if engine is None:
        return 0
    params: list[dict[str, Any]] = []
    valor_total = 0.0
    boletim_ref = ""
    contrato_ref = ""
    periodo_ref = ""
    arquivos_detectados: list[str] = []

    for idx, row in df.iterrows():
        row_id = int(row["ID"]) if "ID" in row and pd.notna(row["ID"]) else idx + 1
        arq = _clean_str(row.get("Arquivo", ""))
        bol = _clean_str(row.get("Boletim", ""))
        con = _clean_str(row.get("Contrato", ""))
        per = _clean_str(row.get("Periodo", ""))
        val = _clean_float(row.get("Valor_num"), 0.0) or 0.0
        valor_total += val
        if not boletim_ref and bol:
            boletim_ref = bol
        if not contrato_ref and con:
            contrato_ref = con
        if not periodo_ref and per:
            periodo_ref = per
        if arq and arq not in arquivos_detectados:
            arquivos_detectados.append(arq)

        params.append(
            {
                "id": row_id,
                "arquivo": arq,
                "boletim": bol,
                "contrato": con,
                "municipio": _clean_str(row.get("Municipio", "")),
                "codigo_municipio": _clean_str(row.get("CodigoMunicipio", "")),
                "pedido": _clean_str(row.get("Pedido", "")),
                "periodo": per,
                "d_fiscal": _clean_str(row.get("d_fiscal", "")),
                "valor_num": val,
                "aliq_iss": _clean_float(row.get("ALIQ_ISS"), None),
                "copiado": _clean_bool(row.get("Copiado", False)),
                "nf_emitida": _clean_bool(row.get("NF_Emitida", False)),
                "nf_numero": _clean_str(row.get("NF_Numero", "")),
                "nf_pdf_url": _clean_str(row.get("NF_PdfUrl", "")),
                "nf_status": _clean_str(row.get("NF_Status", "pendente")) or "pendente",
                "extra_json": _serialize_extra(row),
            }
        )

    arquivos_lista = [a for a in (arquivos or arquivos_detectados) if a]

    with engine.begin() as conn:
        # Arquiva lotes anteriores sem apagar o historico
        conn.execute(
            text(
                """
                UPDATE fiscal_boletim_lotes
                SET status = 'arquivado', updated_at = NOW()
                WHERE status = 'ativo'
                """
            )
        )
        lote_row = conn.execute(
            text(
                """
                INSERT INTO fiscal_boletim_lotes (
                    boletim, contrato, periodo, arquivos, total_registros,
                    valor_total, status, importado_por, created_at, updated_at
                ) VALUES (
                    :boletim, :contrato, :periodo, CAST(:arquivos AS jsonb), :total_registros,
                    :valor_total, 'ativo', :importado_por, NOW(), NOW()
                )
                RETURNING id
                """
            ),
            {
                "boletim": boletim_ref,
                "contrato": contrato_ref,
                "periodo": periodo_ref,
                "arquivos": json.dumps(arquivos_lista, ensure_ascii=False),
                "total_registros": len(params),
                "valor_total": round(valor_total, 2),
                "importado_por": importado_por or "",
            },
        ).fetchone()
        lote_id = int(lote_row[0])

        for p in params:
            p["lote_id"] = lote_id

        conn.execute(text("DELETE FROM fiscal_boletim_registros"))
        if params:
            conn.execute(
                text(
                    """
                    INSERT INTO fiscal_boletim_lote_itens (
                        lote_id, linha_id, arquivo, boletim, contrato, municipio, codigo_municipio,
                        pedido, periodo, d_fiscal, valor_num, aliq_iss,
                        copiado, nf_emitida, nf_numero, nf_pdf_url, nf_status, extra_json, updated_at
                    ) VALUES (
                        :lote_id, :id, :arquivo, :boletim, :contrato, :municipio, :codigo_municipio,
                        :pedido, :periodo, :d_fiscal, :valor_num, :aliq_iss,
                        :copiado, :nf_emitida, :nf_numero, :nf_pdf_url, :nf_status,
                        CAST(:extra_json AS jsonb), NOW()
                    )
                    """
                ),
                params,
            )
            conn.execute(
                text(
                    """
                    INSERT INTO fiscal_boletim_registros (
                        id, lote_id, arquivo, boletim, contrato, municipio, codigo_municipio,
                        pedido, periodo, d_fiscal, valor_num, aliq_iss,
                        copiado, nf_emitida, nf_numero, nf_pdf_url, nf_status, extra_json, updated_at
                    ) VALUES (
                        :id, :lote_id, :arquivo, :boletim, :contrato, :municipio, :codigo_municipio,
                        :pedido, :periodo, :d_fiscal, :valor_num, :aliq_iss,
                        :copiado, :nf_emitida, :nf_numero, :nf_pdf_url, :nf_status,
                        CAST(:extra_json AS jsonb), NOW()
                    )
                    """
                ),
                params,
            )

        conn.execute(
            text(
                """
                INSERT INTO fiscal_auditoria (acao, entidade, entidade_id, usuario, detalhes, created_at)
                VALUES ('IMPORTACAO_BOLETIM', 'BoletimLote', :entidade_id, :usuario, CAST(:detalhes AS jsonb), NOW())
                """
            ),
            {
                "entidade_id": str(lote_id),
                "usuario": importado_por or "",
                "detalhes": json.dumps(
                    {
                        "boletim": boletim_ref,
                        "contrato": contrato_ref,
                        "periodo": periodo_ref,
                        "arquivos": arquivos_lista,
                        "total_registros": len(params),
                        "valor_total": round(valor_total, 2),
                    },
                    ensure_ascii=False,
                ),
            },
        )
    return len(params)


def listar_lotes(limit: int = 50) -> Optional[list[dict[str, Any]]]:
    """Lista o historico de boletins importados com progresso de emissao/copia."""
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT
                    l.id,
                    l.boletim,
                    l.contrato,
                    l.periodo,
                    l.arquivos,
                    l.total_registros,
                    l.valor_total,
                    l.status,
                    l.importado_por,
                    l.created_at,
                    l.updated_at,
                    COALESCE(SUM(CASE WHEN i.copiado THEN 1 ELSE 0 END), 0) AS copiados,
                    COALESCE(SUM(CASE WHEN i.nf_emitida THEN 1 ELSE 0 END), 0) AS nf_emitidas
                FROM fiscal_boletim_lotes l
                LEFT JOIN fiscal_boletim_lote_itens i ON i.lote_id = l.id
                GROUP BY l.id
                ORDER BY l.created_at DESC, l.id DESC
                LIMIT :limit
                """
            ),
            {"limit": int(limit)},
        ).mappings().all()
    out = []
    for r in rows:
        item = dict(r)
        item["valor_total"] = float(item["valor_total"] or 0.0)
        item["copiados"] = int(item["copiados"] or 0)
        item["nf_emitidas"] = int(item["nf_emitidas"] or 0)
        item["pendentes"] = max(0, int(item["total_registros"] or 0) - item["copiados"])
        for dt_col in ("created_at", "updated_at"):
            if item.get(dt_col) is not None:
                item[dt_col] = item[dt_col].isoformat()
        out.append(item)
    return out


def ativar_lote(lote_id: int) -> int:
    """Reativa um lote do historico na tabela de trabalho fiscal_boletim_registros."""
    if not ensure_schema():
        return 0
    engine = get_engine()
    if engine is None:
        return 0
    with engine.begin() as conn:
        exists = conn.execute(
            text("SELECT id FROM fiscal_boletim_lotes WHERE id = :id"),
            {"id": int(lote_id)},
        ).fetchone()
        if not exists:
            return 0
        conn.execute(
            text("UPDATE fiscal_boletim_lotes SET status = 'arquivado', updated_at = NOW() WHERE status = 'ativo'")
        )
        conn.execute(
            text("UPDATE fiscal_boletim_lotes SET status = 'ativo', updated_at = NOW() WHERE id = :id"),
            {"id": int(lote_id)},
        )
        conn.execute(text("DELETE FROM fiscal_boletim_registros"))
        res = conn.execute(
            text(
                """
                INSERT INTO fiscal_boletim_registros (
                    id, lote_id, arquivo, boletim, contrato, municipio, codigo_municipio,
                    pedido, periodo, d_fiscal, valor_num, aliq_iss,
                    copiado, nf_emitida, nf_numero, nf_pdf_url, nf_status, extra_json, updated_at
                )
                SELECT
                    linha_id, lote_id, arquivo, boletim, contrato, municipio, codigo_municipio,
                    pedido, periodo, d_fiscal, valor_num, aliq_iss,
                    copiado, nf_emitida, nf_numero, nf_pdf_url, nf_status, extra_json, updated_at
                FROM fiscal_boletim_lote_itens
                WHERE lote_id = :id
                ORDER BY linha_id ASC
                """
            ),
            {"id": int(lote_id)},
        )
        return int(res.rowcount or 0)


def update_boletim_copiado(row_id: int, copiado: bool) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    with engine.begin() as conn:
        res = conn.execute(
            text(
                """
                UPDATE fiscal_boletim_registros
                SET copiado = :copiado, updated_at = NOW()
                WHERE id = :id
                RETURNING lote_id
                """
            ),
            {"id": int(row_id), "copiado": bool(copiado)},
        ).fetchone()
        if not res:
            return False
        if res[0] is not None:
            conn.execute(
                text(
                    """
                    UPDATE fiscal_boletim_lote_itens
                    SET copiado = :copiado, updated_at = NOW()
                    WHERE lote_id = :lote_id AND linha_id = :id
                    """
                ),
                {"lote_id": int(res[0]), "id": int(row_id), "copiado": bool(copiado)},
            )
        return True


def claim_boletim_emissao(row_id: int) -> tuple[bool, str]:
    """
    Trava atomicamente uma linha para emissao de NFS-e, impedindo reemissao ou duplo clique.
    Retorna (True, "") se reservada para emissao, ou (False, motivo) caso ja emitida/em andamento.
    """
    if not ensure_schema():
        return True, ""
    engine = get_engine()
    if engine is None:
        return True, ""
    with engine.begin() as conn:
        claimed = conn.execute(
            text(
                """
                UPDATE fiscal_boletim_registros
                SET nf_status = 'emitindo', updated_at = NOW()
                WHERE id = :id
                  AND COALESCE(nf_emitida, FALSE) = FALSE
                  AND COALESCE(nf_status, 'pendente') <> 'emitindo'
                RETURNING lote_id
                """
            ),
            {"id": int(row_id)},
        ).fetchone()
        if claimed:
            if claimed[0] is not None:
                conn.execute(
                    text(
                        """
                        UPDATE fiscal_boletim_lote_itens
                        SET nf_status = 'emitindo', updated_at = NOW()
                        WHERE lote_id = :lote_id AND linha_id = :id
                        """
                    ),
                    {"lote_id": int(claimed[0]), "id": int(row_id)},
                )
            return True, ""

        atual = conn.execute(
            text(
                """
                SELECT nf_emitida, nf_numero, nf_status
                FROM fiscal_boletim_registros
                WHERE id = :id
                """
            ),
            {"id": int(row_id)},
        ).mappings().first()
        if not atual:
            return False, "Registro não encontrado."
        if atual["nf_emitida"]:
            num = atual["nf_numero"] or ""
            return False, f"Esta linha já possui NFS-e emitida{f' (Nº {num})' if num else ''}."
        if (atual["nf_status"] or "") == "emitindo":
            return False, "Esta linha já está sendo transmitida neste momento. Aguarde a conclusão."
        return False, "Não foi possível iniciar a emissão desta linha."


def marcar_boletim_emissao_erro(row_id: int, nf_status: str = "rejeitada") -> None:
    """Libera o estado 'emitindo' caso a Prefeitura rejeite ou ocorra erro, permitindo nova tentativa."""
    if not ensure_schema():
        return
    engine = get_engine()
    if engine is None:
        return
    with engine.begin() as conn:
        row = conn.execute(
            text(
                """
                UPDATE fiscal_boletim_registros
                SET nf_status = :status, updated_at = NOW()
                WHERE id = :id AND COALESCE(nf_emitida, FALSE) = FALSE
                RETURNING lote_id
                """
            ),
            {"id": int(row_id), "status": nf_status or "rejeitada"},
        ).fetchone()
        if row and row[0] is not None:
            conn.execute(
                text(
                    """
                    UPDATE fiscal_boletim_lote_itens
                    SET nf_status = :status, updated_at = NOW()
                    WHERE lote_id = :lote_id AND linha_id = :id AND COALESCE(nf_emitida, FALSE) = FALSE
                    """
                ),
                {"lote_id": int(row[0]), "id": int(row_id), "status": nf_status or "rejeitada"},
            )


def update_boletim_nfse(
    row_id: int,
    *,
    nf_emitida: bool,
    nf_numero: str,
    nf_pdf_url: str,
    nf_status: str,
    copiado: bool = True,
) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    params = {
        "id": int(row_id),
        "nf_emitida": bool(nf_emitida),
        "nf_numero": nf_numero or "",
        "nf_pdf_url": nf_pdf_url or "",
        "nf_status": nf_status or "pendente",
        "copiado": bool(copiado),
    }
    with engine.begin() as conn:
        res = conn.execute(
            text(
                """
                UPDATE fiscal_boletim_registros
                SET nf_emitida = :nf_emitida,
                    nf_numero = :nf_numero,
                    nf_pdf_url = :nf_pdf_url,
                    nf_status = :nf_status,
                    copiado = :copiado,
                    updated_at = NOW()
                WHERE id = :id
                RETURNING lote_id
                """
            ),
            params,
        ).fetchone()
        if not res:
            return False
        if res[0] is not None:
            conn.execute(
                text(
                    """
                    UPDATE fiscal_boletim_lote_itens
                    SET nf_emitida = :nf_emitida,
                        nf_numero = :nf_numero,
                        nf_pdf_url = :nf_pdf_url,
                        nf_status = :nf_status,
                        copiado = :copiado,
                        updated_at = NOW()
                    WHERE lote_id = :lote_id AND linha_id = :id
                    """
                ),
                {**params, "lote_id": int(res[0])},
            )
        return True


def load_iss_overrides() -> Optional[dict[str, dict[str, str]]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT codigo_ibge, aliq, municipio FROM fiscal_iss_overrides")
        ).mappings().all()
    return {
        str(r["codigo_ibge"]): {
            "aliq": str(r["aliq"] or "0"),
            "municipio": str(r["municipio"] or ""),
        }
        for r in rows
    }


def upsert_iss_override(codigo_ibge: str, aliq: str, municipio: str = "") -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO fiscal_iss_overrides (codigo_ibge, aliq, municipio, updated_at)
                VALUES (:codigo_ibge, :aliq, :municipio, NOW())
                ON CONFLICT (codigo_ibge) DO UPDATE
                SET aliq = EXCLUDED.aliq,
                    municipio = CASE
                        WHEN EXCLUDED.municipio <> '' THEN EXCLUDED.municipio
                        ELSE fiscal_iss_overrides.municipio
                    END,
                    updated_at = NOW()
                """
            ),
            {"codigo_ibge": codigo_ibge, "aliq": str(aliq), "municipio": municipio or ""},
        )
    return True


def delete_iss_override(codigo_ibge: str) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM fiscal_iss_overrides WHERE codigo_ibge = :codigo_ibge"),
            {"codigo_ibge": codigo_ibge},
        )
    return True


def replace_iss_overrides(overrides: dict[str, Any]) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    params = []
    for codigo, val in overrides.items():
        if isinstance(val, dict):
            aliq = str(val.get("aliq", "0")).strip()
            muni = str(val.get("municipio", "")).strip()
        else:
            aliq = str(val).strip()
            muni = ""
        params.append({"codigo_ibge": str(codigo).strip(), "aliq": aliq, "municipio": muni})
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM fiscal_iss_overrides"))
        if params:
            conn.execute(
                text(
                    """
                    INSERT INTO fiscal_iss_overrides (codigo_ibge, aliq, municipio, updated_at)
                    VALUES (:codigo_ibge, :aliq, :municipio, NOW())
                    """
                ),
                params,
            )
    return True


def get_counters() -> Optional[dict[str, int]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT chave, valor FROM fiscal_counters")).mappings().all()
    data = {"nf_emitidas": 0, "boletins_processados": 0}
    for r in rows:
        data[str(r["chave"])] = int(r["valor"] or 0)
    return data


def increment_counter(chave: str, amount: int = 1) -> Optional[dict[str, int]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO fiscal_counters (chave, valor, updated_at)
                VALUES (:chave, :amount, NOW())
                ON CONFLICT (chave) DO UPDATE
                SET valor = fiscal_counters.valor + :amount,
                    updated_at = NOW()
                """
            ),
            {"chave": chave, "amount": int(amount)},
        )
    return get_counters()


def proximo_numero_dps(empresa_id: str, ambiente: str, serie: str = "1") -> Optional[int]:
    """Incrementa e retorna atomicamente o proximo numero sequencial de DPS."""
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.begin() as conn:
        row = conn.execute(
            text(
                """
                INSERT INTO fiscal_nfse_sequencias (empresa_id, ambiente, serie, ultimo_numero, updated_at)
                VALUES (:empresa_id, :ambiente, :serie, 1, NOW())
                ON CONFLICT (empresa_id, ambiente, serie) DO UPDATE
                SET ultimo_numero = fiscal_nfse_sequencias.ultimo_numero + 1,
                    updated_at = NOW()
                RETURNING ultimo_numero
                """
            ),
            {"empresa_id": empresa_id, "ambiente": ambiente, "serie": str(serie)},
        ).fetchone()
    return int(row[0]) if row else None


def registrar_emissao_nfse(record: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Insere ou atualiza um registro de emissao de NFS-e no Neon."""
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    params = {
        "referencia": _clean_str(record.get("referencia")),
        "boletim_registro_id": record.get("boletim_registro_id"),
        "empresa_id": _clean_str(record.get("empresa_id", "puton")) or "puton",
        "emissor_cnpj": _clean_str(record.get("emissor_cnpj", "")),
        "emissor_razao": _clean_str(record.get("emissor_razao", "")),
        "tomador_cnpj": _clean_str(record.get("tomador_cnpj", "")),
        "tomador_razao": _clean_str(record.get("tomador_razao", "")),
        "boletim": _clean_str(record.get("boletim", "")),
        "contrato": _clean_str(record.get("contrato", "")),
        "pedido": _clean_str(record.get("pedido", "")),
        "municipio": _clean_str(record.get("municipio", "")),
        "codigo_ibge": _clean_str(record.get("codigo_ibge", "")),
        "periodo": _clean_str(record.get("periodo", "")),
        "ambiente": _clean_str(record.get("ambiente", "simulacao")) or "simulacao",
        "provedor": _clean_str(record.get("provedor", "mock")) or "mock",
        "serie": _clean_str(record.get("serie", "")),
        "numero_dps": record.get("numero_dps"),
        "id_dps": _clean_str(record.get("id_dps", "")),
        "numero_nfse": _clean_str(record.get("numero_nfse", "")),
        "chave_acesso": _clean_str(record.get("chave_acesso", "")),
        "codigo_verificacao": _clean_str(record.get("codigo_verificacao", "")),
        "status": _clean_str(record.get("status", "pendente")) or "pendente",
        "valor_bruto": _clean_float(record.get("valor_bruto"), 0.0),
        "aliquota_iss": _clean_float(record.get("aliquota_iss"), 0.0),
        "valor_iss": _clean_float(record.get("valor_iss"), 0.0),
        "valor_inss": _clean_float(record.get("valor_inss"), 0.0),
        "valor_ir": _clean_float(record.get("valor_ir"), 0.0),
        "valor_pis": _clean_float(record.get("valor_pis"), 0.0),
        "valor_cofins": _clean_float(record.get("valor_cofins"), 0.0),
        "valor_csll": _clean_float(record.get("valor_csll"), 0.0),
        "valor_liquido": _clean_float(record.get("valor_liquido"), 0.0),
        "discriminacao": _clean_str(record.get("discriminacao", "")),
        "pdf_url": _clean_str(record.get("pdf_url", "")),
        "xml_url": _clean_str(record.get("xml_url", "")),
        "xml_dps": record.get("xml_dps") or "",
        "mensagem": _clean_str(record.get("mensagem", "")),
        "resposta_raw": record.get("resposta_raw") or "",
        "usuario": _clean_str(record.get("usuario", "")),
    }
    with engine.begin() as conn:
        row = conn.execute(
            text(
                """
                INSERT INTO fiscal_nfse_emissoes (
                    referencia, boletim_registro_id, empresa_id, emissor_cnpj, emissor_razao,
                    tomador_cnpj, tomador_razao, boletim, contrato, pedido,
                    municipio, codigo_ibge, periodo, ambiente, provedor,
                    serie, numero_dps, id_dps, numero_nfse, chave_acesso,
                    codigo_verificacao, status, valor_bruto, aliquota_iss, valor_iss,
                    valor_inss, valor_ir, valor_pis, valor_cofins, valor_csll,
                    valor_liquido, discriminacao, pdf_url, xml_url, xml_dps,
                    mensagem, resposta_raw, usuario, created_at, updated_at
                ) VALUES (
                    :referencia, :boletim_registro_id, :empresa_id, :emissor_cnpj, :emissor_razao,
                    :tomador_cnpj, :tomador_razao, :boletim, :contrato, :pedido,
                    :municipio, :codigo_ibge, :periodo, :ambiente, :provedor,
                    :serie, :numero_dps, :id_dps, :numero_nfse, :chave_acesso,
                    :codigo_verificacao, :status, :valor_bruto, :aliquota_iss, :valor_iss,
                    :valor_inss, :valor_ir, :valor_pis, :valor_cofins, :valor_csll,
                    :valor_liquido, :discriminacao, :pdf_url, :xml_url, :xml_dps,
                    :mensagem, :resposta_raw, :usuario, NOW(), NOW()
                )
                ON CONFLICT (referencia) DO UPDATE SET
                    numero_nfse = EXCLUDED.numero_nfse,
                    chave_acesso = EXCLUDED.chave_acesso,
                    codigo_verificacao = EXCLUDED.codigo_verificacao,
                    status = EXCLUDED.status,
                    pdf_url = EXCLUDED.pdf_url,
                    xml_url = EXCLUDED.xml_url,
                    xml_dps = EXCLUDED.xml_dps,
                    mensagem = EXCLUDED.mensagem,
                    resposta_raw = EXCLUDED.resposta_raw,
                    updated_at = NOW()
                RETURNING id, referencia, numero_nfse, status, created_at
                """
            ),
            params,
        ).mappings().first()
    if not row:
        return None
    out = dict(row)
    if out.get("created_at") is not None:
        out["created_at"] = out["created_at"].isoformat()
    return out


def listar_emissoes_nfse(limit: int = 200) -> Optional[list[dict[str, Any]]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT
                    id, referencia, boletim_registro_id, empresa_id, emissor_cnpj, emissor_razao,
                    tomador_cnpj, tomador_razao, boletim, contrato, pedido,
                    municipio, codigo_ibge, periodo, ambiente, provedor,
                    serie, numero_dps, id_dps, numero_nfse, chave_acesso,
                    codigo_verificacao, status, valor_bruto, aliquota_iss, valor_iss,
                    valor_inss, valor_ir, valor_pis, valor_cofins, valor_csll,
                    valor_liquido, discriminacao, pdf_url, xml_url,
                    mensagem, usuario, created_at, updated_at
                FROM fiscal_nfse_emissoes
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
                """
            ),
            {"limit": int(limit)},
        ).mappings().all()
    result = []
    for r in rows:
        item = dict(r)
        for num_col in (
            "valor_bruto",
            "aliquota_iss",
            "valor_iss",
            "valor_inss",
            "valor_ir",
            "valor_pis",
            "valor_cofins",
            "valor_csll",
            "valor_liquido",
        ):
            if item.get(num_col) is not None:
                item[num_col] = float(item[num_col])
        for dt_col in ("created_at", "updated_at"):
            if item.get(dt_col) is not None:
                item[dt_col] = item[dt_col].isoformat()
        result.append(item)
    return result


def load_empresas() -> Optional[dict[str, dict[str, Any]]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, cnpj, razao_social, dados, ativa FROM fiscal_empresas ORDER BY id ASC")
        ).mappings().all()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        dados = r["dados"] or {}
        if isinstance(dados, str):
            try:
                dados = json.loads(dados)
            except Exception:
                dados = {}
        item = dict(dados) if isinstance(dados, dict) else {}
        item["id"] = str(r["id"])
        if r["cnpj"] and not item.get("cnpj"):
            item["cnpj"] = str(r["cnpj"])
        if r["razao_social"] and not item.get("razao_social"):
            item["razao_social"] = str(r["razao_social"])
        item.setdefault("ativa", bool(r["ativa"]))
        out[item["id"]] = item
    return out


def upsert_empresa(empresa: dict[str, Any]) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    emp_id = _clean_str(empresa.get("id"))
    if not emp_id:
        return False
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO fiscal_empresas (id, cnpj, razao_social, dados, ativa, updated_at)
                VALUES (:id, :cnpj, :razao_social, CAST(:dados AS jsonb), :ativa, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    cnpj = EXCLUDED.cnpj,
                    razao_social = EXCLUDED.razao_social,
                    dados = EXCLUDED.dados,
                    ativa = EXCLUDED.ativa,
                    updated_at = NOW()
                """
            ),
            {
                "id": emp_id,
                "cnpj": _clean_str(empresa.get("cnpj", "")),
                "razao_social": _clean_str(empresa.get("razao_social", "")),
                "dados": json.dumps(empresa, ensure_ascii=False),
                "ativa": bool(empresa.get("ativa", True)),
            },
        )
    return True



def registrar_auditoria(
    acao: str,
    entidade: str,
    entidade_id: str,
    usuario: str = "",
    detalhes: Optional[dict[str, Any]] = None,
) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO fiscal_auditoria (acao, entidade, entidade_id, usuario, detalhes, created_at)
                VALUES (:acao, :entidade, :entidade_id, :usuario, CAST(:detalhes AS jsonb), NOW())
                """
            ),
            {
                "acao": acao,
                "entidade": entidade,
                "entidade_id": str(entidade_id),
                "usuario": usuario or "",
                "detalhes": json.dumps(detalhes or {}, ensure_ascii=False),
            },
        )
    return True


def listar_auditoria(limit: int = 200) -> Optional[list[dict[str, Any]]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT id, acao, entidade, entidade_id, usuario, detalhes, created_at
                FROM fiscal_auditoria
                ORDER BY id DESC
                LIMIT :limit
                """
            ),
            {"limit": int(limit)},
        ).mappings().all()
    result = []
    for r in rows:
        item = dict(r)
        if item.get("created_at") is not None:
            item["created_at"] = item["created_at"].isoformat()
        result.append(item)
    return result


def load_empresas() -> Optional[dict[str, dict[str, Any]]]:
    if not ensure_schema():
        return None
    engine = get_engine()
    if engine is None:
        return None
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, cnpj, razao_social, dados, ativa FROM fiscal_empresas ORDER BY id ASC")
        ).mappings().all()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        dados = r["dados"] or {}
        if isinstance(dados, str):
            try:
                dados = json.loads(dados)
            except Exception:
                dados = {}
        item = dict(dados) if isinstance(dados, dict) else {}
        item["id"] = str(r["id"])
        if r["cnpj"] and not item.get("cnpj"):
            item["cnpj"] = str(r["cnpj"])
        if r["razao_social"] and not item.get("razao_social"):
            item["razao_social"] = str(r["razao_social"])
        item.setdefault("ativa", bool(r["ativa"]))
        out[item["id"]] = item
    return out


def upsert_empresa(empresa: dict[str, Any]) -> bool:
    if not ensure_schema():
        return False
    engine = get_engine()
    if engine is None:
        return False
    emp_id = _clean_str(empresa.get("id"))
    if not emp_id:
        return False
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO fiscal_empresas (id, cnpj, razao_social, dados, ativa, updated_at)
                VALUES (:id, :cnpj, :razao_social, CAST(:dados AS jsonb), :ativa, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    cnpj = EXCLUDED.cnpj,
                    razao_social = EXCLUDED.razao_social,
                    dados = EXCLUDED.dados,
                    ativa = EXCLUDED.ativa,
                    updated_at = NOW()
                """
            ),
            {
                "id": emp_id,
                "cnpj": _clean_str(empresa.get("cnpj", "")),
                "razao_social": _clean_str(empresa.get("razao_social", "")),
                "dados": json.dumps(empresa, ensure_ascii=False),
                "ativa": bool(empresa.get("ativa", True)),
            },
        )
    return True

