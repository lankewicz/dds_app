"""Reservas distribuídas de linhas, com exclusão mútua via Firestore."""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from google.cloud import firestore

LEASE_SECONDS = 90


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


@lru_cache(maxsize=1)
def cliente():
    return firestore.Client(project=os.getenv("FISCAL_FIRESTORE_PROJECT") or None)


def reservar(db, key, usuario, nome, sessao, anterior=None, exigir_existente=False, agora=None):
    agora = agora or datetime.now(timezone.utc)
    collection = db.collection("fiscal_row_locks")
    ref = collection.document(key)
    old_ref = collection.document(anterior) if anterior and anterior != key else None

    @firestore.transactional
    def executar(transaction):
        atual = ref.get(transaction=transaction).to_dict() or {}
        antiga = old_ref.get(transaction=transaction).to_dict() if old_ref else None
        minha = atual.get("usuario") == usuario and atual.get("sessao") == sessao
        if ativa(atual, agora) and not minha:
            raise ReservaOcupada(atual.get("nome", "outro usuário"))
        if exigir_existente and (not minha or not ativa(atual, agora)):
            raise ReservaOcupada(mensagem="Sua reserva expirou. Selecione a linha novamente.")
        data = {"usuario": usuario, "nome": nome, "sessao": sessao,
                "expires_at": agora + timedelta(seconds=LEASE_SECONDS)}
        transaction.set(ref, data)
        if antiga and antiga.get("usuario") == usuario and antiga.get("sessao") == sessao:
            transaction.delete(old_ref)
        return data

    return executar(db.transaction())


def liberar(db, key, usuario, sessao):
    ref = db.collection("fiscal_row_locks").document(key)

    @firestore.transactional
    def executar(transaction):
        data = ref.get(transaction=transaction).to_dict() or {}
        if data.get("usuario") == usuario and data.get("sessao") == sessao:
            transaction.delete(ref)
    executar(db.transaction())


def listar(db, usuario, sessao):
    agora = datetime.now(timezone.utc)
    query = db.collection("fiscal_row_locks").where("expires_at", ">", agora)
    return {doc.id: {"nome": data.get("nome", "outro usuário"),
                     "minha": data.get("usuario") == usuario and data.get("sessao") == sessao,
                     "expires_at": data["expires_at"].isoformat()}
            for doc in query.stream() if ativa(data := doc.to_dict(), agora)}
