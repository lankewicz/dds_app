"""Cadastro de empresas emissoras do modulo Fiscal (100% Neon SQL, fallback local JSON)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from nfse import db as fiscal_db

_BASE_DIR = Path(__file__).resolve().parent.parent
_DATA_DIR = _BASE_DIR / "data"
_EMPRESAS_JSON = _DATA_DIR / "empresas.json"

DEFAULT_EMPRESAS = [
    {
        "id": "puton",
        "cnpj": "85482594000177",
        "razao_social": "PUTON & DAL MOLIN LTDA",
        "nome_fantasia": "Puton & Dal Molin",
        "inscricao_municipal": "3090167501",
        "codigo_ibge": "4118501",
        "municipio": "PATO BRANCO",
        "uf": "PR",
        "regime_tributario": "Simples Nacional",
        "logradouro": "Rua Arariboia",
        "numero": "1000",
        "bairro": "Centro",
        "cep": "85501000",
        "tipo_autenticacao": "certificado_a1",
        "provedor_padrao": "patobranco_cidade360",
        "ativa": True,
    }
]

_empresas_cache: Optional[Dict[str, Dict[str, Any]]] = None


def _load_empresas_local() -> Dict[str, Dict[str, Any]]:
    try:
        if _EMPRESAS_JSON.exists():
            with open(_EMPRESAS_JSON, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass

    initial_dict = {e["id"]: dict(e) for e in DEFAULT_EMPRESAS}
    _save_empresas_local(initial_dict)
    return initial_dict


def _save_empresas_local(empresas: Dict[str, Dict[str, Any]]) -> None:
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(_EMPRESAS_JSON, "w", encoding="utf-8") as f:
            json.dump(empresas, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Erro ao salvar empresas.json local: {e}")


def carregar_empresas() -> Dict[str, Dict[str, Any]]:
    global _empresas_cache
    if _empresas_cache is not None:
        return _empresas_cache

    if fiscal_db.is_configured():
        try:
            db_data = fiscal_db.load_empresas()
            if db_data is not None:
                if not db_data:
                    for default_emp in DEFAULT_EMPRESAS:
                        fiscal_db.upsert_empresa(default_emp)
                        db_data[default_emp["id"]] = dict(default_emp)
                else:
                    for default_emp in DEFAULT_EMPRESAS:
                        if default_emp["id"] not in db_data:
                            fiscal_db.upsert_empresa(default_emp)
                            db_data[default_emp["id"]] = dict(default_emp)
                _empresas_cache = db_data
                return db_data
        except Exception as e:
            print(f"Aviso Neon para empresas: {e}")

    local_data = _load_empresas_local()
    _empresas_cache = local_data
    return local_data


def salvar_empresa(empresa_data: Dict[str, Any]) -> Dict[str, Any]:
    global _empresas_cache
    empresas = carregar_empresas()

    emp_id = empresa_data.get("id") or empresa_data.get("cnpj") or f"emp_{len(empresas) + 1}"
    empresa_data["id"] = emp_id
    empresas[emp_id] = empresa_data

    if fiscal_db.is_configured():
        try:
            fiscal_db.upsert_empresa(empresa_data)
        except Exception as e:
            print(f"Erro ao salvar empresa no Neon: {e}")
    else:
        _save_empresas_local(empresas)

    _empresas_cache = empresas
    return empresa_data


def obter_empresa(empresa_id: str) -> Optional[Dict[str, Any]]:
    empresas = carregar_empresas()
    if empresa_id in empresas:
        return empresas[empresa_id]
    for e in empresas.values():
        if e.get("cnpj") == empresa_id:
            return e
    return None


def obter_empresa_padrao() -> Dict[str, Any]:
    empresas = carregar_empresas()
    if "puton" in empresas:
        return empresas["puton"]
    if empresas:
        return next(iter(empresas.values()))
    return dict(DEFAULT_EMPRESAS[0])


def listar_empresas() -> List[Dict[str, Any]]:
    empresas = carregar_empresas()
    return list(empresas.values())
