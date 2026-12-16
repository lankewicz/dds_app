"""Aplica somente as migrações previamente testadas no Neon de desenvolvimento."""
import hashlib
import os
from pathlib import Path

import psycopg

PROD = "br-sparkling-waterfall-bd1v8gu6"
DEV = "br-still-cell-bdnjm5pd"
HERE = Path(__file__).resolve().parent


def check(conn, branch):
    target = conn.execute("SELECT current_database(), current_setting('neon.branch_id')").fetchone()
    if target != ("produtividade", branch):
        raise RuntimeError("Banco ou branch incorretos")
    if "-pooler" in conn.info.host:
        raise RuntimeError("Use a conexão direta para migrações")


def migrate():
    files = {}
    for f in sorted(HERE.glob("[0-9][0-9][0-9]_*.sql")):
        text = f.read_text(encoding="utf-8-sig")
        files[f.name] = (text, hashlib.sha256(text.encode()).hexdigest())
    if not files:
        raise RuntimeError("Sem migrações")
    with psycopg.connect(os.environ.pop("DDS_DEV_LINK"), connect_timeout=15) as dev:
        dev.execute("SET TRANSACTION READ ONLY")
        check(dev, DEV)
        tested = dict(dev.execute("SELECT arquivo,sha256 FROM operacao.migracoes"))
        if tested != {k:v[1] for k,v in files.items()}:
            raise RuntimeError("Migrações locais não coincidem com as testadas")
    print("Versões conferidas", list(tested))
    with psycopg.connect(os.environ.pop("DDS_ADMIN_LINK"), connect_timeout=15) as conn:
        check(conn, PROD)
        conn.execute("SET LOCAL lock_timeout='5s'")
        conn.execute("SET LOCAL statement_timeout='60s'")
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('dds-operacao'))")
        conn.execute("CREATE SCHEMA IF NOT EXISTS operacao")
        conn.execute("""CREATE TABLE IF NOT EXISTS operacao.migracoes (
            arquivo text PRIMARY KEY, sha256 text NOT NULL, aplicado_em timestamptz DEFAULT now())""")
        applied = dict(conn.execute("SELECT arquivo,sha256 FROM operacao.migracoes"))
        if any(tested.get(k)!=v for k,v in applied.items()):
            raise RuntimeError("Histórico de produção divergente")
        for name,(text,checksum) in files.items():
            if name not in applied:
                conn.execute(text)
                conn.execute("INSERT INTO operacao.migracoes(arquivo,sha256) VALUES (%s,%s)",(name,checksum))
        if conn.execute("SELECT count(*) FROM operacao.municipios WHERE ibge BETWEEN 4100000 AND 4199999").fetchone()[0] != 399:
            raise RuntimeError("Cadastro de municípios incompleto")
        print("Estrutura verificada", conn.execute("""SELECT
            (SELECT count(*) FROM operacao.municipios),
            (SELECT count(*) FROM producao.ordens),
            (SELECT count(*) FROM producao.ajustes_ordens),
            (SELECT count(*) FROM producao.preliminar_por_placa)""").fetchone())
    print("Transação confirmada")


if __name__ == "__main__":
    migrate()
