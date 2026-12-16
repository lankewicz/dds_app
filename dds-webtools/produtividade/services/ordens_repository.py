"""Persistência isolada da produção preliminar. Nenhuma escrita no fechamento."""
from datetime import date
import os

from psycopg import connect


def configured():
    return bool(os.getenv("DDS_PRODUCAO_DATABASE_URL"))


def connection():
    return connect(os.environ["DDS_PRODUCAO_DATABASE_URL"], connect_timeout=12,
                   options="-c statement_timeout=30000 -c lock_timeout=12000")


def reconcile(conn, data, details, digest, actor=None):
    """O chamador controla a transação. Revalidar sob bloqueio ao confirmar."""
    month = date(data["year"], data["month"], 1)
    batch = (month, data["contract"], data["bmd"])
    incoming = {row[0]: (*batch, *row[1:]) for row in details}
    if len(incoming) != len(details) or not details:
        raise ValueError("Lista de OS vazia ou repetida.")
    adjustments = {}
    for item in data["adjustments"]:
        label = " ".join(item["label"].upper().split())
        if label in adjustments:
            raise ValueError("Há ajustes com descrição repetida no mesmo BMD. Confira o arquivo.")
        adjustments[label] = (item["us"], item["amount"], item["km"])
    if actor:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('dds-producao-ordens'))")
    saved = {key: tuple(values) for key,*values in conn.execute("""
        SELECT numero_os, competencia, contrato, bmd, placa, inicio, servico, us, valor, km
        FROM producao.ordens WHERE numero_os = ANY(%s::text[])
    """, (list(incoming),))}
    existing = {key: tuple(values) for key,*values in conn.execute("""
        SELECT descricao, us, valor, km FROM producao.ajustes_ordens
        WHERE competencia=%s AND contrato=%s AND bmd=%s
    """, batch)}
    conflicts = sorted(k for k in saved if saved[k] != incoming[k])
    changed = sorted(k for k in adjustments if k in existing and existing[k] != adjustments[k])
    new = incoming.keys() - saved.keys()
    extra = adjustments.keys() - existing.keys()
    result = dict(new=len(new), repeated=len(saved)-len(conflicts), newAdjustments=len(extra),
                  conflicts=conflicts, changedAdjustments=changed)
    if actor:
        if conflicts or changed:
            raise ValueError("Dados divergentes. Nenhuma gravação realizada. Refaça a prévia.")
        with conn.cursor() as cur:
            if new:
                with cur.copy("""COPY producao.ordens
                    (numero_os, competencia, contrato, bmd, placa, inicio, servico, us, valor, km,
                     arquivo_sha256, responsavel) FROM STDIN""") as stream:
                    for key in new:
                        stream.write_row((key, *incoming[key], digest, actor))
            if extra:
                cur.executemany("""INSERT INTO producao.ajustes_ordens
                    (competencia, contrato, bmd, descricao, us, valor, km, arquivo_sha256, responsavel)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    [(*batch, label, *adjustments[label], digest, actor) for label in extra])
    return result


def summarize(result):
    msg = (f"{result['new']} OS novas · {result['repeated']} já gravadas · "
           f"{result['newAdjustments']} ajustes novos.")
    conflicts = result["conflicts"]
    if conflicts:
        msg += f" {len(conflicts)} OS divergentes. Confira " + ", ".join(conflicts[:10]) + "."
    if result["changedAdjustments"]:
        msg += " Ajustes divergentes no BMD. Confira os valores."
    return msg


def process(data, details, digest, commit, actor):
    if commit and not actor:
        raise ValueError("Sessão necessária para gravar as ordens.")
    if not configured():
        if commit:
            raise ValueError("Conexão da produção preliminar não configurada.")
        data["notice"] = "Somente leitura. A conexão de produção preliminar não foi configurada."
        return
    import psycopg
    try:
        with connection() as conn:
            result = reconcile(conn, data, details, digest, actor if commit else None)
    except psycopg.Error as exc:
        raise ValueError("Falha ao consultar ou gravar as ordens. Confira a conexão e refaça a prévia.") from exc
    data.update(check=result, notice=summarize(result), saved=commit)
    data["canImport"] = bool(not commit and not result["conflicts"] and not result["changedAdjustments"]
                             and (result["new"] or result["newAdjustments"]))


def registered(year, contract="", number=""):
    from psycopg.rows import dict_row
    with connection() as db, db.cursor(row_factory=dict_row) as cur:
        if number:
            cur.execute("""SELECT numero_os, competencia, contrato, bmd, placa, inicio, servico, us, valor, km
                           FROM producao.ordens WHERE numero_os=%s""", (number,))
            return cur.fetchall()
        cur.execute("""
            SELECT * FROM (
                SELECT competencia, contrato, placa, ordens, dias, us, valor, km, false AS ajuste
                FROM producao.preliminar_por_placa
                UNION ALL
                SELECT competencia, contrato, NULL, 0, NULL, sum(us), sum(valor), sum(km), true
                FROM producao.ajustes_ordens GROUP BY competencia, contrato
            ) AS dados
            WHERE competencia >= %s AND competencia < %s AND (%s='' OR contrato=%s)
            ORDER BY competencia DESC, contrato, ajuste, placa
        """, (date(year,1,1),date(year+1,1,1),contract,contract))
        return cur.fetchall()


def compare(rows, official, plate_identity):
    from collections import defaultdict
    from decimal import Decimal
    def identity(month, contract, plate):
        return str(month).replace("_","-"), str(contract), plate_identity(plate.strip().upper())
    closed = defaultdict(Decimal)
    for doc in official:
        if doc.get("plate") and doc.get("metrics",{}).get("totalUs") is not None:
            key = identity(doc["monthKey"], doc["contract"], doc["plate"])
            closed[key] += Decimal(str(doc["metrics"]["totalUs"]))
    for row in rows:
        if not row["placa"]:
            continue
        key = identity(row["competencia"].strftime("%Y-%m"),row["contrato"],row["placa"])
        if key in closed:
            row.update(definitiva=closed[key], diferenca=closed[key]-row["us"])
    return rows
