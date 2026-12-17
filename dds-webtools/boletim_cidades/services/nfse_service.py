# dds-webtools/boletim_cidades/services/nfse_service.py
from __future__ import annotations

import os
import re
import time
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from nfse import db as fiscal_db
from nfse.calculator import calcular_tributos_nfse
from nfse.config import nfse_settings
from nfse.dps import DpsData, assinar_xml_dps, criar_lote_json, gerar_id_dps, gerar_xml_dps
from nfse.empresas import obter_empresa, obter_empresa_padrao
from nfse.providers.factory import get_nfse_provider

PRESTADOR_CNPJ = os.environ.get("PRESTADOR_CNPJ", nfse_settings.EMISSOR_CNPJ)
DEFAULT_TOMADOR_CNPJ = "04370282000170"
DEFAULT_TOMADOR_RAZAO = "COPEL DISTRIBUICAO S.A."


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _normalizar_competencia(periodo: str) -> str:
    txt = str(periodo or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", txt):
        return txt
    m = re.search(r"(\d{4})[-/](\d{2})", txt)
    if m:
        return f"{m.group(1)}-{m.group(2)}-01"
    return date.today().isoformat()


def _item_lc116_para_ctrib_nac(item_lc116: str) -> str:
    digits = _digits(item_lc116)
    if len(digits) == 6:
        return digits
    if len(digits) == 4:
        return digits + "01"
    if len(digits) == 3:
        return "0" + digits + "01"
    return "070501"


def obter_ambiente_operacional() -> tuple[str, str]:
    provider_name = (os.getenv("DEFAULT_PROVIDER") or nfse_settings.DEFAULT_PROVIDER or "mock").strip().lower()
    env_name = (os.getenv("NFSE_ENV") or nfse_settings.NFSE_ENV or "homologacao").strip().lower()
    if provider_name == "mock":
        return "simulacao", "mock"
    return env_name, provider_name


def emitir_nfse(payload_dados: dict[str, Any]) -> dict[str, Any]:
    """
    Emissao unificada de NFS-e a partir do Boletim Cidades.
    - Calcula tributos com Decimal;
    - Quando o provedor ativo e real (pato_branco/cidade360), gera nDPS sequencial no Neon,
      monta XML DPS v1.01, assina com certificado A1 (.pfx) e envia loteXmlGZipB64;
    - Persiste o historico da emissao e auditoria no Neon para gestao no Painel NFS-e.
    """
    ref = payload_dados.get("referencia") or f"BOLETIM_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    val_bruto = payload_dados.get("valor_servicos", 0.0)
    aliq_iss = payload_dados.get("aliquota_iss", 5.0)
    municipio_nome = str(payload_dados.get("municipio") or "PATO BRANCO").strip()
    codigo_ibge = _digits(payload_dados.get("codigo_municipio") or nfse_settings.EMISSOR_MUNICIPIO_IBGE)
    if len(codigo_ibge) != 7:
        codigo_ibge = nfse_settings.EMISSOR_MUNICIPIO_IBGE

    empresa = (
        obter_empresa(payload_dados["empresa_id"])
        if payload_dados.get("empresa_id")
        else None
    ) or obter_empresa_padrao()

    tomador_cnpj = _digits(payload_dados.get("tomador_cnpj") or DEFAULT_TOMADOR_CNPJ) or DEFAULT_TOMADOR_CNPJ
    tomador_razao = str(payload_dados.get("tomador_razao") or DEFAULT_TOMADOR_RAZAO).strip() or DEFAULT_TOMADOR_RAZAO
    item_lc116 = str(payload_dados.get("item_lista_servico") or "07.05").strip() or "07.05"
    boletim = str(payload_dados.get("boletim") or "").strip()
    contrato = str(payload_dados.get("contrato") or "").strip()
    pedido = str(payload_dados.get("pedido") or "").strip()
    periodo = str(payload_dados.get("periodo") or "").strip()
    usuario = str(payload_dados.get("usuario") or "").strip()

    calc = calcular_tributos_nfse(
        valor_bruto=val_bruto,
        aliquota_iss_perc=aliq_iss,
        iss_retido=bool(payload_dados.get("iss_retido", True)),
        contrato_numero=contrato,
        municipio_nome=municipio_nome,
        codigo_ibge_prestacao=codigo_ibge,
    )

    discriminacao = str(payload_dados.get("discriminacao") or calc.get("descricao_sintetica") or "").strip()
    ambiente, provider_name = obter_ambiente_operacional()
    provider = get_nfse_provider(provider_name)

    serie = str(payload_dados.get("serie") or os.getenv("NFSE_SERIE_DPS", "1")).strip() or "1"
    numero_dps: int | None = None
    id_dps = ""
    xml_dps_str = ""
    dps_payload: dict[str, Any] = calc

    if provider_name != "mock":
        im = _digits(os.getenv("EMISSOR_IM") or empresa.get("inscricao_municipal") or nfse_settings.EMISSOR_IM)
        pfx_path = (os.getenv("CERTIFICADO_PFX_PATH") or nfse_settings.CERTIFICADO_PFX_PATH or "").strip()
        if not pfx_path and Path("/secrets/nfse/certificado.pfx").is_file():
            pfx_path = "/secrets/nfse/certificado.pfx"
        pfx_password = os.getenv("CERTIFICADO_PFX_PASSWORD") or nfse_settings.CERTIFICADO_PFX_PASSWORD or ""

        if not im:
            return {
                "ok": False,
                "status": "Configuracao Pendente",
                "referencia": ref,
                "ambiente": ambiente,
                "provedor": provider_name,
                "mensagem": "Inscricao Municipal (EMISSOR_IM) nao configurada para gerar a DPS.",
            }
        if not pfx_path or not Path(pfx_path).is_file():
            return {
                "ok": False,
                "status": "Configuracao Pendente",
                "referencia": ref,
                "ambiente": ambiente,
                "provedor": provider_name,
                "mensagem": "Certificado digital A1 (.pfx) nao encontrado em CERTIFICADO_PFX_PATH.",
            }
        if not pfx_password:
            return {
                "ok": False,
                "status": "Configuracao Pendente",
                "referencia": ref,
                "ambiente": ambiente,
                "provedor": provider_name,
                "mensagem": "Senha do certificado A1 (CERTIFICADO_PFX_PASSWORD) nao configurada.",
            }

        numero_dps = fiscal_db.proximo_numero_dps(
            empresa_id=str(empresa.get("id") or "puton"),
            ambiente=ambiente,
            serie=serie,
        )
        if numero_dps is None:
            numero_dps = int(time.time())

        allow_prod = (
            os.getenv("ALLOW_PRODUCTION_EMISSION", "").lower() == "true"
            or nfse_settings.ALLOW_PRODUCTION_EMISSION
        )
        tp_amb = 1 if ambiente == "producao" else 2
        ibge_emissao = (
            nfse_settings.PATO_BRANCO_TEST_IBGE
            if ambiente == "homologacao" and provider_name in ("pato_branco", "cidade360")
            else _digits(empresa.get("codigo_ibge") or nfse_settings.EMISSOR_MUNICIPIO_IBGE)
        )

        dps_data = DpsData(
            cnpj_prestador=_digits(empresa.get("cnpj") or PRESTADOR_CNPJ),
            inscricao_municipal=im,
            serie=serie,
            numero=numero_dps,
            competencia=_normalizar_competencia(periodo),
            municipio_emissao_ibge=ibge_emissao,
            municipio_prestacao_ibge=codigo_ibge,
            tomador_cnpj=tomador_cnpj,
            tomador_razao=tomador_razao,
            codigo_tributacao_nacional=_item_lc116_para_ctrib_nac(item_lc116),
            codigo_tributacao_municipal=str(payload_dados.get("codigo_tributacao_municipal") or "001"),
            codigo_interno_contribuinte=str(payload_dados.get("codigo_interno_contribuinte") or "10705"),
            descricao_servico=discriminacao,
            valor_servico=Decimal(str(calc["valor_bruto"])),
            aliquota_iss=Decimal(str(calc["aliquota_iss"])),
            ambiente=tp_amb,
        )

        try:
            id_dps = gerar_id_dps(dps_data, allow_producao=allow_prod)
            xml_dps = gerar_xml_dps(dps_data, allow_producao=allow_prod)
            xml_assinado = assinar_xml_dps(xml_dps, pfx_path, pfx_password)
            xml_dps_str = xml_assinado.decode("utf-8", errors="replace")
            dps_payload = criar_lote_json(xml_assinado)
        except Exception as exc:
            return {
                "ok": False,
                "status": "Erro DPS",
                "referencia": ref,
                "ambiente": ambiente,
                "provedor": provider_name,
                "mensagem": f"Falha ao montar/assinar XML DPS: {exc}",
            }

    try:
        res = provider.emitir_sincrono(
            dps_payload,
            {
                "referencia": ref,
                "boletim": boletim,
                "contrato": contrato,
                "pedido": pedido,
                "municipio": municipio_nome,
            },
        )
    except PermissionError as exc:
        return {
            "ok": False,
            "status": "Bloqueado",
            "referencia": ref,
            "ambiente": ambiente,
            "provedor": provider_name,
            "mensagem": str(exc),
        }

    ok = bool(res.get("sucesso", False))
    status = str(res.get("status") or ("Autorizado" if ok else "Rejeitado"))
    numero_nfse = str(res.get("numero_nfse") or "")
    pdf_url = str(res.get("pdf_url") or "")
    if provider_name == "mock" and ok and not pdf_url:
        pdf_url = f"/boletim-cidades/api/nfse/pdf-simulado/{ref}"
    mensagem = str(
        res.get("mensagem")
        or (
            "NFS-e simulada localmente e registrada no Painel NFS-e."
            if provider_name == "mock" and ok
            else "Processamento concluido pelo provedor NFS-e."
        )
    )

    registro = {
        "referencia": ref,
        "boletim_registro_id": payload_dados.get("boletim_registro_id"),
        "empresa_id": str(empresa.get("id") or "puton"),
        "emissor_cnpj": _digits(empresa.get("cnpj") or PRESTADOR_CNPJ),
        "emissor_razao": str(empresa.get("razao_social") or nfse_settings.EMISSOR_RAZAO),
        "tomador_cnpj": tomador_cnpj,
        "tomador_razao": tomador_razao,
        "boletim": boletim,
        "contrato": contrato,
        "pedido": pedido,
        "municipio": municipio_nome,
        "codigo_ibge": codigo_ibge,
        "periodo": periodo,
        "ambiente": ambiente,
        "provedor": provider_name,
        "serie": serie if provider_name != "mock" else "",
        "numero_dps": numero_dps,
        "id_dps": id_dps,
        "numero_nfse": numero_nfse,
        "chave_acesso": str(res.get("chave_acesso_nacional") or ""),
        "codigo_verificacao": str(res.get("codigo_verificacao") or ""),
        "status": status,
        "valor_bruto": float(calc["valor_bruto"]),
        "aliquota_iss": float(calc["aliquota_iss"]),
        "valor_iss": float(calc["valor_iss"]),
        "valor_inss": float(calc["valor_inss"]),
        "valor_ir": float(calc["valor_ir"]),
        "valor_pis": float(calc["valor_pis"]),
        "valor_cofins": float(calc["valor_cofins"]),
        "valor_csll": float(calc["valor_csll"]),
        "valor_liquido": float(calc["valor_liquido"]),
        "discriminacao": discriminacao,
        "pdf_url": pdf_url,
        "xml_url": str(res.get("xml_url") or ""),
        "xml_dps": xml_dps_str,
        "mensagem": mensagem,
        "resposta_raw": str(res.get("resposta_api_raw") or ""),
        "usuario": usuario,
    }
    try:
        fiscal_db.registrar_emissao_nfse(registro)
        fiscal_db.registrar_auditoria(
            acao="EMISSAO_NFSE_SUCESSO" if ok else "EMISSAO_NFSE_ERRO",
            entidade="NFSe",
            entidade_id=numero_nfse or ref,
            usuario=usuario,
            detalhes={
                "referencia": ref,
                "boletim": boletim,
                "pedido": pedido,
                "municipio": municipio_nome,
                "ambiente": ambiente,
                "provedor": provider_name,
                "status": status,
                "mensagem": mensagem,
            },
        )
    except Exception as exc:
        print(f"Aviso Neon ao registrar emissao NFS-e: {exc}")

    return {
        "ok": ok,
        "status": status,
        "ambiente": ambiente,
        "provedor": provider_name,
        "referencia": ref,
        "numero_dps": numero_dps,
        "id_dps": id_dps,
        "numero_nf": numero_nfse,
        "chave_acesso": str(res.get("chave_acesso_nacional") or ""),
        "codigo_verificacao": str(res.get("codigo_verificacao") or ""),
        "valor_servicos": float(calc["valor_bruto"]),
        "aliquota_iss": float(calc["aliquota_iss"]),
        "valor_iss": float(calc["valor_iss"]),
        "valor_liquido": float(calc["valor_liquido"]),
        "pdf_url": pdf_url,
        "xml_url": str(res.get("xml_url") or ""),
        "mensagem": mensagem,
        "data_emissao": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def consultar_status_nfse(chave_acesso: str) -> dict[str, Any]:
    """Consulta o status de uma NFS-e no provedor configurado."""
    ambiente, provider_name = obter_ambiente_operacional()
    provider = get_nfse_provider(provider_name)
    res = provider.consultar_nfse(chave_acesso)
    return {
        "ok": bool(res.get("sucesso", False)),
        "ambiente": ambiente,
        "provedor": provider_name,
        "chave_acesso": chave_acesso,
        **res,
    }
