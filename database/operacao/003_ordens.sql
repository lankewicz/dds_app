-- A chave da OS é global. Mudança de contrato, mês ou placa exige conferência.
CREATE TABLE producao.ordens (
    numero_os text PRIMARY KEY CHECK (numero_os ~ '^[1-9][0-9]{0,39}$'),
    competencia date NOT NULL CHECK (extract(day FROM competencia)=1),
    contrato text NOT NULL CHECK (contrato <> ''),
    bmd text NOT NULL CHECK (bmd <> ''),
    placa text,
    inicio timestamp NOT NULL,
    servico text NOT NULL,
    us numeric NOT NULL,
    valor numeric NOT NULL,
    km numeric NOT NULL,
    arquivo_sha256 text NOT NULL,
    responsavel text NOT NULL,
    recebido_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ordens_competencia ON producao.ordens (competencia, contrato, placa);
CREATE TABLE producao.ajustes_ordens (
    competencia date NOT NULL CHECK (extract(day FROM competencia)=1),
    contrato text NOT NULL,
    bmd text NOT NULL,
    descricao text NOT NULL,
    us numeric NOT NULL,
    valor numeric NOT NULL,
    km numeric NOT NULL,
    arquivo_sha256 text NOT NULL,
    responsavel text NOT NULL,
    recebido_em timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (competencia, contrato, bmd, descricao)
);
CREATE VIEW producao.preliminar_por_placa AS
SELECT competencia, contrato, placa, count(*) AS ordens, count(DISTINCT inicio::date) AS dias,
       sum(us) AS us, sum(valor) AS valor, sum(km) AS km
FROM producao.ordens GROUP BY competencia, contrato, placa;
