from __future__ import annotations

import base64
import gzip
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import pkcs12
from lxml import etree


NFSE_NS = "http://www.sped.fazenda.gov.br/nfse"
DS_NS = "http://www.w3.org/2000/09/xmldsig#"
NSMAP = {None: NFSE_NS, "xsi": "http://www.w3.org/2001/XMLSchema-instance", "xsd": "http://www.w3.org/2001/XMLSchema"}


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _money(value: Decimal | str | float) -> str:
    return f"{Decimal(str(value)):.2f}"


def _tag(parent, name: str, value: object):
    node = etree.SubElement(parent, f"{{{NFSE_NS}}}{name}")
    node.text = str(value)
    return node


@dataclass(frozen=True)
class DpsData:
    cnpj_prestador: str
    inscricao_municipal: str
    serie: str
    numero: int
    competencia: str
    municipio_emissao_ibge: str
    municipio_prestacao_ibge: str
    tomador_cnpj: str
    tomador_razao: str
    codigo_tributacao_nacional: str
    codigo_tributacao_municipal: str
    codigo_interno_contribuinte: str
    descricao_servico: str
    valor_servico: Decimal
    nbs: str = "101024220"
    indicador_operacao: str = "020201"
    classificacao_tributaria: str = "000001"
    ambiente: int = 2
    optante_simples: int = 1
    regime_especial: int = 0
    tipo_retencao_iss: int = 2
    emitido_em: Optional[datetime] = None


def validar_dados_dps(data: DpsData, allow_producao: bool = False) -> None:
    if len(_digits(data.cnpj_prestador)) != 14:
        raise ValueError("CNPJ do prestador deve conter 14 digitos.")
    if not _digits(data.inscricao_municipal):
        raise ValueError("Inscricao Municipal real do prestador e obrigatoria.")
    if len(_digits(data.tomador_cnpj)) != 14:
        raise ValueError("CNPJ do tomador deve conter 14 digitos.")
    if len(_digits(data.municipio_emissao_ibge)) != 7 or len(_digits(data.municipio_prestacao_ibge)) != 7:
        raise ValueError("Codigos IBGE devem conter 7 digitos.")
    if data.ambiente not in (1, 2):
        raise ValueError("Ambiente DPS invalido (use 1=producao ou 2=homologacao).")
    if data.ambiente == 1 and not allow_producao:
        raise ValueError("Emissao em producao (tpAmb=1) bloqueada: ative ALLOW_PRODUCTION_EMISSION=true.")
    if not 1 <= len(data.serie) <= 5 or data.serie in {str(n) for n in range(49990, 50000)}:
        raise ValueError("Serie DPS invalida ou reservada.")
    if data.numero <= 0 or data.numero > 999999999999999:
        raise ValueError("Numero da DPS deve possuir de 1 a 15 digitos.")


def gerar_id_dps(data: DpsData, allow_producao: bool = False) -> str:
    validar_dados_dps(data, allow_producao=allow_producao)
    return (
        "DPS"
        + _digits(data.municipio_emissao_ibge)
        + "2"
        + _digits(data.cnpj_prestador)
        + data.serie.zfill(5)
        + str(data.numero).zfill(15)
    )


def gerar_xml_dps(data: DpsData, allow_producao: bool = False) -> bytes:
    validar_dados_dps(data, allow_producao=allow_producao)
    emitted = data.emitido_em or datetime.now().astimezone()
    root = etree.Element(f"{{{NFSE_NS}}}DPS", nsmap=NSMAP, versao="1.01")
    info = etree.SubElement(root, f"{{{NFSE_NS}}}infDPS", Id=gerar_id_dps(data, allow_producao=allow_producao))
    _tag(info, "tpAmb", data.ambiente)
    _tag(info, "dhEmi", emitted.isoformat(timespec="seconds"))
    _tag(info, "verAplic", "FISCAL-TESTE 1.0")
    _tag(info, "serie", data.serie)
    _tag(info, "nDPS", data.numero)
    _tag(info, "dCompet", data.competencia)
    _tag(info, "tpEmit", 1)
    _tag(info, "cLocEmi", _digits(data.municipio_emissao_ibge))

    prest = etree.SubElement(info, f"{{{NFSE_NS}}}prest")
    _tag(prest, "CNPJ", _digits(data.cnpj_prestador))
    _tag(prest, "IM", _digits(data.inscricao_municipal))
    reg = etree.SubElement(prest, f"{{{NFSE_NS}}}regTrib")
    _tag(reg, "opSimpNac", data.optante_simples)
    _tag(reg, "regEspTrib", data.regime_especial)

    toma = etree.SubElement(info, f"{{{NFSE_NS}}}toma")
    _tag(toma, "CNPJ", _digits(data.tomador_cnpj))
    _tag(toma, "xNome", data.tomador_razao)

    serv = etree.SubElement(info, f"{{{NFSE_NS}}}serv")
    loc = etree.SubElement(serv, f"{{{NFSE_NS}}}locPrest")
    _tag(loc, "cLocPrestacao", _digits(data.municipio_prestacao_ibge))
    cserv = etree.SubElement(serv, f"{{{NFSE_NS}}}cServ")
    _tag(cserv, "cTribNac", _digits(data.codigo_tributacao_nacional).zfill(6))
    _tag(cserv, "cTribMun", _digits(data.codigo_tributacao_municipal).zfill(3))
    _tag(cserv, "xDescServ", data.descricao_servico)
    _tag(cserv, "cNBS", _digits(data.nbs))
    _tag(cserv, "cIntContrib", _digits(data.codigo_interno_contribuinte))

    valores = etree.SubElement(info, f"{{{NFSE_NS}}}valores")
    serv_prest = etree.SubElement(valores, f"{{{NFSE_NS}}}vServPrest")
    _tag(serv_prest, "vServ", _money(data.valor_servico))
    trib = etree.SubElement(valores, f"{{{NFSE_NS}}}trib")
    trib_mun = etree.SubElement(trib, f"{{{NFSE_NS}}}tribMun")
    _tag(trib_mun, "tribISSQN", 1)
    _tag(trib_mun, "tpRetISSQN", data.tipo_retencao_iss)
    total = etree.SubElement(trib, f"{{{NFSE_NS}}}totTrib")
    _tag(total, "indTotTrib", 0)

    ibscbs = etree.SubElement(info, f"{{{NFSE_NS}}}IBSCBS")
    _tag(ibscbs, "finNFSe", 0)
    _tag(ibscbs, "indFinal", 0)
    _tag(ibscbs, "cIndOp", data.indicador_operacao)
    _tag(ibscbs, "indDest", 0)
    ibs_values = etree.SubElement(ibscbs, f"{{{NFSE_NS}}}valores")
    ibs_trib = etree.SubElement(ibs_values, f"{{{NFSE_NS}}}trib")
    g = etree.SubElement(ibs_trib, f"{{{NFSE_NS}}}gIBSCBS")
    _tag(g, "CST", "000")
    _tag(g, "cClassTrib", data.classificacao_tributaria)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def assinar_xml_dps(xml: bytes, pfx_path: str | Path, password: str) -> bytes:
    if not password:
        raise ValueError("A senha do certificado deve estar configurada localmente.")
    private_key, certificate, _ = pkcs12.load_key_and_certificates(
        Path(pfx_path).read_bytes(), password.encode("utf-8")
    )
    if private_key is None or certificate is None:
        raise ValueError("O arquivo PFX nao possui chave privada e certificado utilizaveis.")

    root = etree.fromstring(xml)
    info = root.find(f"{{{NFSE_NS}}}infDPS")
    if info is None or not info.get("Id"):
        raise ValueError("XML DPS sem infDPS/Id.")

    digest = hashes.Hash(hashes.SHA256())
    digest.update(etree.tostring(info, method="c14n", exclusive=False, with_comments=False))
    digest_value = base64.b64encode(digest.finalize()).decode("ascii")

    signature = etree.SubElement(root, f"{{{DS_NS}}}Signature", nsmap={None: DS_NS})
    signed_info = etree.SubElement(signature, f"{{{DS_NS}}}SignedInfo")
    etree.SubElement(signed_info, f"{{{DS_NS}}}CanonicalizationMethod", Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315")
    etree.SubElement(signed_info, f"{{{DS_NS}}}SignatureMethod", Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256")
    reference = etree.SubElement(signed_info, f"{{{DS_NS}}}Reference", URI=f"#{info.get('Id')}")
    transforms = etree.SubElement(reference, f"{{{DS_NS}}}Transforms")
    etree.SubElement(transforms, f"{{{DS_NS}}}Transform", Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature")
    etree.SubElement(transforms, f"{{{DS_NS}}}Transform", Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315")
    etree.SubElement(reference, f"{{{DS_NS}}}DigestMethod", Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
    _ds_digest = etree.SubElement(reference, f"{{{DS_NS}}}DigestValue")
    _ds_digest.text = digest_value

    canonical_signed_info = etree.tostring(signed_info, method="c14n", exclusive=False, with_comments=False)
    signature_bytes = private_key.sign(canonical_signed_info, padding.PKCS1v15(), hashes.SHA256())
    sig_value = etree.SubElement(signature, f"{{{DS_NS}}}SignatureValue")
    sig_value.text = base64.b64encode(signature_bytes).decode("ascii")
    key_info = etree.SubElement(signature, f"{{{DS_NS}}}KeyInfo")
    x509_data = etree.SubElement(key_info, f"{{{DS_NS}}}X509Data")
    x509_cert = etree.SubElement(x509_data, f"{{{DS_NS}}}X509Certificate")
    x509_cert.text = base64.b64encode(certificate.public_bytes(serialization.Encoding.DER)).decode("ascii")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=False)


def criar_lote_json(xml_assinado: bytes) -> dict:
    encoded = base64.b64encode(gzip.compress(xml_assinado, mtime=0)).decode("ascii")
    return {"loteXmlGZipB64": [encoded], "dadosExtras": []}


def decodificar_item_lote(encoded: str) -> bytes:
    return gzip.decompress(base64.b64decode(encoded))
