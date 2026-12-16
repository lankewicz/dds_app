"""Reservas distribuidas de linhas, com exclusao mutua via Neon SQL (fallback memoria local)."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from threading import Lock

from sqlalchemy import text

from nfse import db as fiscal_db

LEASE_SECONDS = 90
_MEM_LOCKS: dict[str, dict] = {}
_MEM_GUARD = Lock()


class ReservaOcupada(Exception):
    def __init__(self, nome="outro usuário", mensagem=None):
        self.nome = nome
        super().__init__(mensagem or f"Linha em trabalho por {nome}.")


def chave_linha(row):
    campos = ("Contrato", "Boletim", "Periodo", "Pedido", "CodigoMunicipio")
    values = [str(row.get(k, "") or "").strip() for k in campos]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def ativa(data, agora):
    return bool(data and data.get("expires_at") and data["expires_at"] > agora)


def cliente():
    return "NEON_SQL" if fiscal_db.is_configured() else "MEMORY"


def reservar(db, key, usuario, nome, sessao, anterior=None, exigir_existente=False, agora=None):
    agora = agora or datetime.now(timezone.utc)
    nova_exp = agora + timedelta(seconds=LEASE_SECONDS)

    if db == "NEON_SQL" or fiscal_db.is_configured():
        fiscal_db.ensure_schema()
        engine = fiscal_db.get_engine()
        if engine is None:
            raise RuntimeError("Neon SQL indisponível para reservas.")
        with engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT usuario, nome, sessao, expires_at
                    FROM fiscal_row_locks
                    WHERE row_key = :key
                    FOR UPDATE
                    """
                ),
                {"key": key},
            ).mappings().first()
            atual = dict(row) if row else {}
            minha = atual.get("usuario") == usuario and atual.get("sessao") == sessao
            if ativa(atual, agora) and not minha:
                raise ReservaOcupada(atual.get("nome", "outro usuário"))
            if exigir_existente and (not minha or not ativa(atual, agora)):
                raise ReservaOcupada(mensagem="Sua reserva expirou. Selecione a linha novamente.")

            conn.execute(
                text(
                    """
                    INSERT INTO fiscal_row_locks (row_key, usuario, nome, sessao, expires_at, updated_at)
                    VALUES (:key, :usuario, :nome, :sessao, :expires_at, NOW())
                    ON CONFLICT (row_key) DO UPDATE SET
                        usuario = EXCLUDED.usuario,
                        nome = EXCLUDED.nome,
                        sessao = EXCLUDED.sessao,
                        expires_at = EXCLUDED.expires_at,
                        updated_at = NOW()
                    """
                ),
                {
                    "key": key,
                    "usuario": usuario,
                    "nome": nome,
                    "sessao": sessao,
                    "expires_at": nova_exp,
                },
            )
            if anterior and anterior != key:
                conn.execute(
                    text(
                        """
                        DELETE FROM fiscal_row_locks
                        WHERE row_key = :anterior AND usuario = :usuario AND sessao = :sessao
                        """
                    ),
                    {"anterior": anterior, "usuario": usuario, "sessao": sessao},
                )
        return {"usuario": usuario, "nome": nome, "sessao": sessao, "expires_at": nova_exp}

    with _MEM_GUARD:
        atual = _MEM_LOCKS.get(key) or {}
        minha = atual.get("usuario") == usuario and atual.get("sessao") == sessao
        if ativa(atual, agora) and not minha:
            raise ReservaOcupada(atual.get("nome", "outro usuário"))
        if exigir_existente and (not minha or not ativa(atual, agora)):
            raise ReservaOcupada(mensagem="Sua reserva expirou. Selecione a linha novamente.")
        data = {"usuario": usuario, "nome": nome, "sessao": sessao, "expires_at": nova_exp}
        _MEM_LOCKS[key] = data
        if anterior and anterior != key:
            ant = _MEM_LOCKS.get(anterior)
            if ant and ant.get("usuario") == usuario and ant.get("sessao") == sessao:
                _MEM_LOCKS.pop(anterior, None)
        return data


def liberar(db, key, usuario, sessao):
    if db == "NEON_SQL" or fiscal_db.is_configured():
        fiscal_db.ensure_schema()
        engine = fiscal_db.get_engine()
        if engine is None:
            return
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    DELETE FROM fiscal_row_locks
                    WHERE row_key = :key AND usuario = :usuario AND sessao = :sessao
                    """
                ),
                {"key": key, "usuario": usuario, "sessao": sessao},
            )
        return

    with _MEM_GUARD:
        atual = _MEM_LOCKS.get(key)
        if atual and atual.get("usuario") == usuario and atual.get("sessao") == sessao:
            _MEM_LOCKS.pop(key, None)


def listar(db, usuario, sessao):
    agora = datetime.now(timezone.utc)
    if db == "NEON_SQL" or fiscal_db.is_configured():
        fiscal_db.ensure_schema()
        engine = fiscal_db.get_engine()
        if engine is None:
            return {}
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM fiscal_row_locks WHERE expires_at <= :agora"),
                {"agora": agora},
            )
            rows = conn.execute(
                text(
                    """
                    SELECT row_key, usuario, nome, sessao, expires_at
                    FROM fiscal_row_locks
                    WHERE expires_at > :agora
                    """
                ),
                {"agora": agora},
            ).mappings().all()
        return {
            r["row_key"]: {
                "nome": r["nome"] or "outro usuário",
                "minha": r["usuario"] == usuario and r["sessao"] == sessao,
                "expires_at": r["expires_at"].isoformat(),
            }
            for r in rows
        }

    with _MEM_GUARD:
        expirados = [k for k, v in _MEM_LOCKS.items() if not ativa(v, agora)]
        for k in expirados:
            _MEM_LOCKS.pop(k, None)
        return {
            k: {
                "nome": v.get("nome", "outro usuário"),
                "minha": v.get("usuario") == usuario and v.get("sessao") == sessao,
                "expires_at": v["expires_at"].isoformat(),
            }
            for k, v in _MEM_LOCKS.items()
            if ativa(v, agora)
        }
