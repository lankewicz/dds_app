import pandas as pd

from bdo.services.leitor_ponto import extrair_ponto_dataframe
from bdo.services.parquet_repository import DATASETS, ParquetStorageRepository
from bdo.services.rotalog_service import listar_funcionarios_rotalog, montar_espelho_rotalog


def test_compara_turnos_separados_com_batidas_importadas():
    arquivo = (
        "Nome;Data;CPF;Entrada 1;Saída 1;Entrada 2;Saída 2\n"
        "Ana Lima;20/07/2026;123;07:30;12:00;13:00;16:30\n"
    ).encode()
    ponto = extrair_ponto_dataframe(arquivo, "ponto.csv")
    equipes = pd.DataFrame([
        {
            "Data Referência - Turno": "20/07/2026 | (20/07) 07:12 - (20/07) 11:59",
            "Eletricista 1": "123 - Ana Lima",
            "Veículo": "ABC1234",
        },
        {
            "Data Referência - Turno": "20/07/2026 | (20/07) 13:00 - (20/07) 16:48",
            "Eletricista 2": "123 - Ana Lima",
            "Veículo": "DEF5678",
        },
    ])

    dia = montar_espelho_rotalog(equipes, pd.DataFrame(), ponto, "ANA LIMA")["20/07/2026"]

    assert [turno["veiculo"] for turno in dia["turnos"]] == ["ABC1234", "DEF5678"]
    assert dia["diferenca_entrada"] == -18
    assert dia["diferenca_saida"] == 18


def test_atividade_sem_turno_e_cartao_antigo_sem_batidas():
    eventos = pd.DataFrame([{
        "Data": pd.Timestamp("2026-07-20"),
        "Eletricista 1": "Ana Lima",
        "Inicio Exec": "20/07/2026 08:00",
        "Fim Exec": "20/07/2026 09:00",
    }])
    ponto = pd.DataFrame([{"Data": pd.Timestamp("2026-07-20"), "Total Normais": 8}])

    dia = montar_espelho_rotalog(pd.DataFrame(), eventos, ponto, "Ana Lima")["20/07/2026"]

    assert dia["turnos"] == []
    assert dia["primeira_atividade"] == "2026-07-20T08:00:00"
    assert dia["ultima_atividade"] == "2026-07-20T09:00:00"
    assert dia["cartao_importado"]
    assert not dia["batidas_disponiveis"]
    assert dia["diferenca_entrada"] is None
    assert dia["diferenca_saida"] is None


def test_turno_sem_fechamento_preserva_abertura():
    equipes = pd.DataFrame([{
        "Data Referência - Turno": "20/07/2026 | (20/07) 07:12 -",
        "Eletricista 1": "Ana Lima",
    }])

    dia = montar_espelho_rotalog(equipes, pd.DataFrame(), pd.DataFrame(), "Ana Lima")["20/07/2026"]

    assert dia["turnos"][0]["inicio"] == "2026-07-20T07:12:00"
    assert dia["turnos"][0]["fim"] is None
    assert not dia["cartao_importado"]


def test_reimportacao_so_de_totais_preserva_batidas():
    atual = pd.DataFrame([{
        "chave_unica": "123__2026-07-20",
        "Total Normais": 8,
        "Entrada registrada": "2026-07-20T07:30:00",
        "Saída registrada": "2026-07-20T16:30:00",
    }])
    reimportado = pd.DataFrame([{
        "chave_unica": "123__2026-07-20",
        "Total Normais": 7,
    }])

    resultado, stats = ParquetStorageRepository._upsert_frame(atual, reimportado, DATASETS["ponto"])

    assert stats.updated == 1
    assert resultado.loc[0, "Total Normais"] == 7
    assert resultado.loc[0, "Entrada registrada"] == atual.loc[0, "Entrada registrada"]
    assert resultado.loc[0, "Saída registrada"] == atual.loc[0, "Saída registrada"]


def test_vinculo_por_registro_rotalog_casa_mesmo_com_nome_diferente():
    equipes = pd.DataFrame([
        {
            "Data Referência - Turno": "20/07/2026 | (20/07) 07:15 - (20/07) 16:45",
            "Eletricista 1 (Matrícula e Nome)": "00456 - JOAO S PEREIRA",
            "Veículo": "E3100",
        }
    ])

    funcionarios = listar_funcionarios_rotalog(equipes)
    assert funcionarios == [{"registro": "456", "nome": "JOAO S PEREIRA", "label": "456 - JOAO S PEREIRA"}]

    espelho = montar_espelho_rotalog(
        equipes,
        pd.DataFrame(),
        pd.DataFrame(),
        "JOAO SILVA PEREIRA",
        rotalog_registro="456",
        rotalog_nome="JOAO S PEREIRA",
    )
    assert "20/07/2026" in espelho
    assert espelho["20/07/2026"]["turnos"][0]["inicio"] == "2026-07-20T07:15:00"
    assert espelho["20/07/2026"]["turnos"][0]["fim"] == "2026-07-20T16:45:00"

