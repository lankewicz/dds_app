-- PostgreSQL 18. Datas de início inclusivas e de fim exclusivas.
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA IF NOT EXISTS operacao;
CREATE SCHEMA producao;

CREATE TABLE operacao.municipios (
    ibge integer PRIMARY KEY CHECK (ibge BETWEEN 1000000 AND 9999999),
    nome text NOT NULL CHECK (btrim(nome) <> '')
);
CREATE TABLE operacao.equipes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    referencia text NOT NULL UNIQUE CHECK (btrim(referencia) <> ''),
    criada_em timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE operacao.veiculos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    codigo text NOT NULL UNIQUE CHECK (codigo ~ '^[A-Z0-9_-]+$'),
    frota360_id bigint UNIQUE,
    placa text
);
CREATE TABLE operacao.alocacoes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    equipe_id uuid NOT NULL REFERENCES operacao.equipes,
    veiculo_id uuid NOT NULL REFERENCES operacao.veiculos,
    municipio_ibge integer REFERENCES operacao.municipios,
    inicio date NOT NULL CHECK (isfinite(inicio)),
    fim_exclusivo date,
    periodo daterange GENERATED ALWAYS AS (daterange(inicio,fim_exclusivo,'[)')) STORED,
    CHECK (fim_exclusivo IS NULL OR (isfinite(fim_exclusivo) AND fim_exclusivo > inicio)),
    CONSTRAINT equipe_exclusiva EXCLUDE USING gist (equipe_id WITH =, periodo WITH &&),
    CONSTRAINT veiculo_exclusivo EXCLUDE USING gist (veiculo_id WITH =, periodo WITH &&)
);
CREATE TABLE operacao.integrantes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    equipe_id uuid NOT NULL REFERENCES operacao.equipes,
    colaborador_ref text NOT NULL CHECK (btrim(colaborador_ref) <> ''),
    inicio date NOT NULL,
    fim_exclusivo date,
    CHECK (fim_exclusivo IS NULL OR fim_exclusivo > inicio),
    EXCLUDE USING gist (equipe_id WITH =, colaborador_ref WITH =,
                        daterange(inicio, fim_exclusivo, '[)') WITH &&)
);
CREATE TABLE producao.mensal (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    documento_origem text NOT NULL UNIQUE CHECK (btrim(documento_origem) <> ''),
    competencia date NOT NULL CHECK (extract(day FROM competencia) = 1),
    veiculo_id uuid NOT NULL REFERENCES operacao.veiculos,
    contrato text NOT NULL CHECK (btrim(contrato) <> ''),
    quantidade_us numeric(18,6) NOT NULL,
    faturamento numeric(18,6),
    dias_trabalhados numeric(10,4),
    metricas jsonb NOT NULL DEFAULT '{}',
    UNIQUE (competencia, veiculo_id, contrato)
);
-- Uma linha por lançamento. Sem decisão explícita, um mês ambíguo não entra em duas equipes.
CREATE TABLE producao.decisoes (
    mensal_id uuid PRIMARY KEY REFERENCES producao.mensal,
    alocacao_id uuid NOT NULL REFERENCES operacao.alocacoes,
    justificativa text NOT NULL CHECK (btrim(justificativa) <> '')
);
CREATE VIEW producao.atribuicoes AS
SELECT m.id AS mensal_id, m.competencia, m.veiculo_id, m.contrato, m.quantidade_us,
       m.faturamento, m.dias_trabalhados, a.equipe_id, a.municipio_ibge, a.id AS alocacao_id,
       CASE WHEN d.mensal_id IS NOT NULL AND a.id IS NULL THEN 'revisar'
            WHEN d.mensal_id IS NOT NULL THEN 'manual'
            WHEN cardinality(c.ids) = 0 THEN 'sem_vinculo'
            WHEN cardinality(c.ids) > 1 THEN 'pendente'
            ELSE 'automatica' END AS situacao
FROM producao.mensal m
CROSS JOIN LATERAL (
    SELECT ARRAY(SELECT v.id FROM operacao.alocacoes v WHERE v.veiculo_id=m.veiculo_id
        AND v.periodo && daterange(m.competencia,(m.competencia + interval '1 month')::date,'[)')) AS ids
) c
LEFT JOIN producao.decisoes d ON d.mensal_id=m.id
LEFT JOIN operacao.alocacoes a ON a.id=ANY(c.ids)
    AND a.id=CASE WHEN d.mensal_id IS NOT NULL THEN d.alocacao_id
                  WHEN cardinality(c.ids)=1 THEN c.ids[1] END;

CREATE TABLE operacao.movimentacoes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    instante timestamptz NOT NULL DEFAULT clock_timestamp(),
    transacao xid8 NOT NULL DEFAULT pg_current_xact_id(),
    responsavel text NOT NULL,
    tabela text NOT NULL,
    acao text NOT NULL,
    antes jsonb,
    depois jsonb
);
CREATE FUNCTION operacao.registrar() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    INSERT INTO operacao.movimentacoes(responsavel,tabela,acao,antes,depois)
    VALUES (coalesce(nullif(current_setting('dds.usuario',true),''),session_user),
            TG_TABLE_SCHEMA||'.'||TG_TABLE_NAME,TG_OP,to_jsonb(OLD),to_jsonb(NEW));
    RETURN NULL;
END $$;
DO $$
DECLARE alvo regclass;
BEGIN
    FOREACH alvo IN ARRAY ARRAY['operacao.equipes'::regclass,'operacao.veiculos'::regclass,
        'operacao.alocacoes'::regclass,'operacao.integrantes'::regclass,
        'producao.mensal'::regclass,'producao.decisoes'::regclass]
    LOOP
        EXECUTE format('CREATE TRIGGER historico AFTER INSERT OR UPDATE OR DELETE ON %s
                        FOR EACH ROW EXECUTE FUNCTION operacao.registrar()', alvo);
    END LOOP;
END $$;

