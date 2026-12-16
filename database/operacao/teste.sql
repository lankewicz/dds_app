DO $$
DECLARE
    eq1 uuid; eq2 uuid; k uuid; a uuid; s uuid; lanc uuid; vinc uuid;
BEGIN
    PERFORM set_config('dds.usuario','teste-operacao',true);
    INSERT INTO operacao.equipes(referencia) VALUES ('EQ001') RETURNING id INTO eq1;
    INSERT INTO operacao.equipes(referencia) VALUES ('EQ002') RETURNING id INTO eq2;
    INSERT INTO operacao.veiculos(codigo) VALUES ('E3K61') RETURNING id INTO k;
    INSERT INTO operacao.veiculos(codigo) VALUES ('E3A59') RETURNING id INTO a;
    INSERT INTO operacao.veiculos(codigo) VALUES ('E3S03') RETURNING id INTO s;
    INSERT INTO operacao.alocacoes(equipe_id,veiculo_id,municipio_ibge,inicio,fim_exclusivo) VALUES
        (eq1,k,4118501,'2026-01-01','2026-10-20'),
        (eq1,a,4118501,'2026-10-20',NULL),
        (eq2,s,NULL,'2026-01-01','2026-11-10'),
        (eq2,k,NULL,'2026-11-10',NULL);
    IF EXISTS (SELECT FROM operacao.alocacoes WHERE veiculo_id=k AND periodo @> date '2026-11-09')
        THEN RAISE EXCEPTION 'Vínculo indevido no intervalo livre'; END IF;
    BEGIN
        INSERT INTO operacao.alocacoes(equipe_id,veiculo_id,municipio_ibge,inicio,fim_exclusivo)
        VALUES (eq1,k,4124400,'2026-10-21','2026-10-22');
        RAISE EXCEPTION 'Equipe simultânea em duas cidades';
    EXCEPTION WHEN exclusion_violation THEN NULL; END;
    BEGIN
        INSERT INTO operacao.alocacoes(equipe_id,veiculo_id,inicio,fim_exclusivo) VALUES (eq2,k,'2025-12-31','2026-01-01');
        UPDATE operacao.alocacoes SET inicio='2025-12-30' WHERE equipe_id=eq1 AND veiculo_id=k;
        RAISE EXCEPTION 'Veículo duplicado';
    EXCEPTION WHEN exclusion_violation THEN NULL; END;
    INSERT INTO producao.mensal(documento_origem,competencia,veiculo_id,contrato,quantidade_us)
    VALUES ('t1','2026-10-01',k,'C',650),('t2','2026-10-01',a,'C',350);
    IF (SELECT sum(quantidade_us) FROM producao.atribuicoes WHERE equipe_id=eq1) IS DISTINCT FROM 1000
        THEN RAISE EXCEPTION 'Total incorreto'; END IF;
    UPDATE operacao.alocacoes SET fim_exclusivo='2026-12-15' WHERE veiculo_id=k AND equipe_id=eq2;
    INSERT INTO operacao.alocacoes(equipe_id,veiculo_id,municipio_ibge,inicio)
        VALUES(eq2,k,4124400,'2026-12-15') RETURNING id INTO vinc;
    INSERT INTO producao.mensal(documento_origem,competencia,veiculo_id,contrato,quantidade_us)
        VALUES('t3','2026-12-01',k,'C',250) RETURNING id INTO lanc;
    IF (SELECT situacao FROM producao.atribuicoes WHERE mensal_id=lanc) IS DISTINCT FROM 'pendente'
        THEN RAISE EXCEPTION 'Mês ambíguo'; END IF;
    INSERT INTO producao.decisoes VALUES(lanc,vinc,'Escolha de teste');
    IF (SELECT municipio_ibge FROM producao.atribuicoes WHERE mensal_id=lanc) IS DISTINCT FROM 4124400
        THEN RAISE EXCEPTION 'Escolha manual'; END IF;
    IF NOT EXISTS (SELECT FROM operacao.movimentacoes WHERE responsavel='teste-operacao' AND acao='UPDATE')
        THEN RAISE EXCEPTION 'Auditoria'; END IF;
END $$;

