from datetime import date
from unittest.mock import Mock, patch

import pytest

from bdo.services.rhid_service import ErroConsultaRhid, consultar_dia, consultar_periodo, ler_batidas, listar_pessoas, login_rhid


DIA = date(2026, 11, 30)


def test_espelho_mensal_solicita_um_relatorio_e_preserva_dias_distintos():
    arquivo = relatorio("08:00 17:00").replace(
        b"</table>", b"<tr><td>29/11/2026</td><td></td></tr></table>"
    )
    with patch("bdo.services.rhid_service.requests.Session") as fabrica:
        sessao = fabrica.return_value.__enter__.return_value
        sessao.request.side_effect = [
            Mock(status_code=200, **{"json.return_value": {"guid": "abc", "numPeople": 1}}),
            Mock(status_code=200, **{"json.return_value": {"percent": 100}}),
            Mock(status_code=200, content=arquivo),
        ]
        dias = consultar_periodo(17, DIA.replace(day=1), DIA, "token")
        pedido = sessao.request.call_args_list[0].kwargs["json"]
        assert (pedido["ini"], pedido["fim"]) == ("20261101", "20261130")
        assert sessao.request.call_count == 3
        assert dias["2026-11-29"]["batidas"] == []
        assert dias["2026-11-30"]["batidas"] == ["08:00", "17:00"]


def test_login_com_mais_de_um_dominio():
    with patch("bdo.services.rhid_service.requests.post") as post:
        post.return_value.json.return_value = {"listCustomer": [{"domain": "empresa"}]}
        with pytest.raises(ErroConsultaRhid, match="empresa"):
            login_rhid("teste@example.com", "teste", "")
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"accessToken": "token"}
        assert login_rhid("teste@example.com", "teste", "empresa") == "token"
        assert post.call_args.kwargs["json"]["domain"] == "empresa"


def test_lista_preserva_homonimos_e_percorre_paginas():
    with patch("bdo.services.rhid_service.requests.get") as get:
        get.side_effect = [
            Mock(status_code=200, **{"json.return_value": {"recordsFiltered": 2, "data": [{"id": i, "name": "Ana", "cpf": f"123.456.789-0{i}"}]}})
            for i in (1, 2)
        ]
        assert listar_pessoas("token") == [
            {"id": 1, "nome": "Ana", "cpf": "12345678901"},
            {"id": 2, "nome": "Ana", "cpf": "12345678902"},
        ]
        assert get.call_args.kwargs["params"]["start"] == 1


def relatorio(horas):
    return f"<table><tr><th>Data</th><th>Entradas/Saídas</th></tr><tr><td>30/11/2026</td><td>{horas}</td></tr></table>".encode()


def test_consulta_individual_com_virada_de_dia():
    with patch("bdo.services.rhid_service.requests.Session") as fabrica:
        sessao = fabrica.return_value.__enter__.return_value
        sessao.request.side_effect = [
            Mock(status_code=200, **{"json.return_value": dados})
            for dados in ({"guid": "abc", "numPeople": 1}, {"percent": 100})
        ] + [Mock(status_code=200, content=relatorio("22:00 06:00"))]
        resultado = consultar_dia(17, DIA, "token")
        pedido = sessao.request.call_args_list[0].kwargs["json"]
        assert pedido["pdfCartaoPontoParameters"]["listIdStr"] == [17]
        assert pedido["ini"] == pedido["fim"] == "20261130"
        assert resultado["entrada"] == "2026-11-30T22:00:00"
        assert resultado["saida"] == "2026-12-01T06:00:00"


def test_batida_sem_par():
    resultado = ler_batidas(relatorio("07:10"), DIA)
    assert resultado == {"batidas": ["07:10"], "entrada": None, "saida": None}


def test_layout_desconhecido():
    with pytest.raises(ErroConsultaRhid):
        ler_batidas(b"<p>Relatorio</p>", DIA)


def test_leitura_com_declaracao_xml_e_zip():
    import io
    import zipfile

    com_xml = b'<?xml version="1.0" encoding="utf-8"?>\n' + relatorio("07:30 16:30")
    assert ler_batidas(com_xml, DIA)["batidas"] == ["07:30", "16:30"]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("espelho.html", com_xml)
    assert ler_batidas(buf.getvalue(), DIA)["batidas"] == ["07:30", "16:30"]

