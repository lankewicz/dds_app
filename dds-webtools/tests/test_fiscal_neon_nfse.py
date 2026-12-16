import os
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

WEBTOOLS_DIR = Path(__file__).resolve().parent.parent
if str(WEBTOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(WEBTOOLS_DIR))

from boletim_cidades.services import nfse_service
from nfse import db as fiscal_db
from nfse.dps import DpsData, gerar_id_dps, gerar_xml_dps


def test_normalize_sqlalchemy_url():
    assert fiscal_db._normalize_sqlalchemy_url("postgres://u:p@h/fiscal").startswith("postgresql+psycopg://")
    assert fiscal_db._normalize_sqlalchemy_url("postgresql://u:p@h/fiscal").startswith("postgresql+psycopg://")
    assert fiscal_db._normalize_sqlalchemy_url("postgresql+psycopg://u:p@h/fiscal") == "postgresql+psycopg://u:p@h/fiscal"


def test_dps_homologacao_e_bloqueio_producao():
    dps_h = DpsData(
        cnpj_prestador="85482594000177",
        inscricao_municipal="3090167501",
        serie="1",
        numero=1,
        competencia="2026-12-01",
        municipio_emissao_ibge="3542404",
        municipio_prestacao_ibge="4100608",
        tomador_cnpj="04370282000170",
        tomador_razao="COPEL DISTRIBUICAO S.A.",
        codigo_tributacao_nacional="070501",
        codigo_tributacao_municipal="001",
        codigo_interno_contribuinte="4221903",
        descricao_servico="SERVICOS PRESTADOS CONFORME CONTRATO 4600026988",
        valor_servico=Decimal("5942.00"),
        ambiente=2,
    )
    dps_id = gerar_id_dps(dps_h)
    assert dps_id.startswith("DPS354240428548259400017700001")
    xml = gerar_xml_dps(dps_h)
    assert b"<tpAmb>2</tpAmb>" in xml
    assert b"<vServ>5942.00</vServ>" in xml

    dps_p = DpsData(**{**dps_h.__dict__, "ambiente": 1})
    with pytest.raises(ValueError, match="ALLOW_PRODUCTION_EMISSION"):
        gerar_xml_dps(dps_p, allow_producao=False)
    xml_p = gerar_xml_dps(dps_p, allow_producao=True)
    assert b"<tpAmb>1</tpAmb>" in xml_p


def test_emitir_nfse_mock_persiste_emissao_e_auditoria(monkeypatch):
    monkeypatch.setenv("DEFAULT_PROVIDER", "mock")
    monkeypatch.setenv("NFSE_ENV", "homologacao")

    saved_emissoes = []
    saved_auditoria = []

    with (
        patch.object(fiscal_db, "registrar_emissao_nfse", side_effect=lambda rec: saved_emissoes.append(rec)),
        patch.object(fiscal_db, "registrar_auditoria", side_effect=lambda **kw: saved_auditoria.append(kw)),
    ):
        res = nfse_service.emitir_nfse(
            {
                "boletim_registro_id": 1,
                "boletim": "0000043722",
                "contrato": "4600026988",
                "pedido": "4504651582",
                "municipio": "ALTO PARANA",
                "codigo_municipio": "4100608",
                "valor_servicos": 5942.00,
                "aliquota_iss": 2.0,
                "tomador_cnpj": "04.370.282/0001-70",
                "tomador_razao": "COPEL DISTRIBUICAO S.A.",
                "item_lista_servico": "07.05",
                "discriminacao": "SERVICOS PRESTADOS CONFORME CONTRATO 4600026988",
                "usuario": "operador@chicoeletro.com.br",
            }
        )

    assert res["ok"] is True
    assert res["ambiente"] == "simulacao"
    assert res["valor_servicos"] == 5942.0
    assert res["valor_iss"] == 118.84
    assert len(saved_emissoes) == 1
    assert saved_emissoes[0]["boletim"] == "0000043722"
    assert saved_emissoes[0]["codigo_ibge"] == "4100608"
    assert saved_emissoes[0]["tomador_cnpj"] == "04370282000170"
    assert len(saved_auditoria) == 1
    assert saved_auditoria[0]["acao"] == "EMISSAO_NFSE_SUCESSO"


def test_emitir_nfse_pato_branco_valida_certificado_antes_de_enviar(monkeypatch):
    monkeypatch.setenv("DEFAULT_PROVIDER", "pato_branco")
    monkeypatch.setenv("NFSE_ENV", "homologacao")
    monkeypatch.delenv("CERTIFICADO_PFX_PATH", raising=False)
    monkeypatch.delenv("CERTIFICADO_PFX_PASSWORD", raising=False)

    res = nfse_service.emitir_nfse(
        {
            "boletim": "0000043722",
            "contrato": "4600026988",
            "pedido": "4504651582",
            "municipio": "ALTO PARANA",
            "codigo_municipio": "4100608",
            "valor_servicos": 5942.00,
            "aliquota_iss": 2.0,
        }
    )

    assert res["ok"] is False
    assert res["status"] == "Configuracao Pendente"
    assert "CERTIFICADO_PFX_PATH" in res["mensagem"]
