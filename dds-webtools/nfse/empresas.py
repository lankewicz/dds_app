# d:\programas\fiscal\nfse\empresas.py
from __future__ import annotations
import json
import os
from pathlib import Path
from typing import Dict, Any, List, Optional
from google.cloud import firestore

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
        "tipo_autenticacao": "certificado_a1",  # certificado_a1 | govbr_token | mock
        "provedor_padrao": "patobranco_cidade360",
        "ativa": True
    }
]

_empresas_cache: Optional[Dict[str, Dict[str, Any]]] = None

def _get_firestore_db():
    try:
        return firestore.Client(project=os.getenv("FISCAL_FIRESTORE_PROJECT") or None)
    except Exception:
        return None

def _load_empresas_local() -> Dict[str, Dict[str, Any]]:
    try:
        if _EMPRESAS_JSON.exists():
            with open(_EMPRESAS_JSON, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    
    # Retorna padrão inicial se não houver arquivo local
    initial_dict = {e["id"]: e for e in DEFAULT_EMPRESAS}
    _save_empresas_local(initial_dict)
    return initial_dict

def _save_empresas_local(empresas: Dict[str, Dict[str, Any]]):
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

    local_data = _load_empresas_local()

    try:
        db = _get_firestore_db()
        if db:
            docs = db.collection("empresas").stream()
            db_data = {}
            for doc in docs:
                d = doc.to_dict()
                if d and "id" in d:
                    db_data[d["id"]] = d
            if db_data:
                # Garante que a empresa padrão puton esteja presente
                for default_emp in DEFAULT_EMPRESAS:
                    if default_emp["id"] not in db_data:
                        db_data[default_emp["id"]] = default_emp
                        try:
                            db.collection("empresas").document(default_emp["id"]).set(default_emp, merge=True)
                        except Exception:
                            pass
                _save_empresas_local(db_data)
                _empresas_cache = db_data
                return db_data
    except Exception as e:
        print(f"Firestore indisponível para empresas: {e}")

    _empresas_cache = local_data
    return local_data

def salvar_empresa(empresa_data: Dict[str, Any]) -> Dict[str, Any]:
    global _empresas_cache
    empresas = carregar_empresas()
    
    emp_id = empresa_data.get("id") or empresa_data.get("cnpj") or f"emp_{len(empresas)+1}"
    empresa_data["id"] = emp_id
    empresas[emp_id] = empresa_data

    _save_empresas_local(empresas)
    _empresas_cache = empresas

    try:
        db = _get_firestore_db()
        if db:
            db.collection("empresas").document(emp_id).set(empresa_data, merge=True)
    except Exception as e:
        print(f"Erro ao sincronizar empresa no Firestore: {e}")

    return empresa_data

def obter_empresa(empresa_id: str) -> Optional[Dict[str, Any]]:
    empresas = carregar_empresas()
    if empresa_id in empresas:
        return empresas[empresa_id]
    # Tenta buscar por CNPJ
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
    return DEFAULT_EMPRESAS[0]

def listar_empresas() -> List[Dict[str, Any]]:
    empresas = carregar_empresas()
    return list(empresas.values())
