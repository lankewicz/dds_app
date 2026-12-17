"""Conector oficial Cidade360 / PRONIM (Pato Branco - PR) - Padrao Nota Nacional."""
from __future__ import annotations

import base64
import gzip
import os
import re
import ssl
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12

from nfse.config import nfse_settings
from nfse.providers.base import NfseProvider

_DEFAULT_MOUNTED_PFX = "/secrets/nfse/certificado.pfx"


def _resolve_pfx_credentials() -> tuple[str, str]:
    pfx_path = (os.getenv("CERTIFICADO_PFX_PATH") or nfse_settings.CERTIFICADO_PFX_PATH or "").strip()
    if not pfx_path and Path(_DEFAULT_MOUNTED_PFX).is_file():
        pfx_path = _DEFAULT_MOUNTED_PFX
    pfx_password = os.getenv("CERTIFICADO_PFX_PASSWORD") or nfse_settings.CERTIFICADO_PFX_PASSWORD or ""
    return pfx_path, pfx_password


def _extrair_numero_nfse_do_xml_b64(xml_gzip_b64: str) -> tuple[str, str]:
    """Decodifica xmlGZipB64 retornado pela Cidade360 e extrai <nNFSe> e XML texto."""
    if not xml_gzip_b64:
        return "", ""
    try:
        xml_bytes = gzip.decompress(base64.b64decode(xml_gzip_b64))
        xml_text = xml_bytes.decode("utf-8", errors="replace")
        m = re.search(r"<(?:\w+:)?nNFSe>(\d+)</(?:\w+:)?nNFSe>", xml_text)
        return (m.group(1) if m else ""), xml_text
    except Exception:
        return "", ""


@contextmanager
def _mtls_httpx_client(timeout: float = 30.0) -> Iterator[httpx.Client]:
    """Cria httpx.Client configurado com mTLS usando o certificado A1 (.pfx)."""
    pfx_path, pfx_password = _resolve_pfx_credentials()
    if not pfx_path or not Path(pfx_path).is_file():
        raise PermissionError(
            "Certificado digital A1 (.pfx) nao encontrado. "
            "Configure CERTIFICADO_PFX_PATH ou monte o secret /secrets/nfse/certificado.pfx."
        )
    if not pfx_password:
        raise PermissionError("Senha do certificado A1 (CERTIFICADO_PFX_PASSWORD) nao configurada.")

    private_key, certificate, chain = pkcs12.load_key_and_certificates(
        Path(pfx_path).read_bytes(), pfx_password.encode("utf-8")
    )
    if private_key is None or certificate is None:
        raise ValueError("O arquivo PFX nao contem chave privada e certificado validos.")

    cert_pem = certificate.public_bytes(serialization.Encoding.PEM)
    if chain:
        for ca_cert in chain:
            cert_pem += ca_cert.public_bytes(serialization.Encoding.PEM)
    key_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    cert_tmp: Optional[Path] = None
    key_tmp: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pem") as cf:
            cf.write(cert_pem)
            cert_tmp = Path(cf.name)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".key") as kf:
            kf.write(key_pem)
            key_tmp = Path(kf.name)

        ssl_ctx = ssl.create_default_context()
        ssl_ctx.load_cert_chain(certfile=str(cert_tmp), keyfile=str(key_tmp))

        with httpx.Client(verify=ssl_ctx, timeout=timeout) as client:
            yield client
    finally:
        for tmp in (cert_tmp, key_tmp):
            if tmp and tmp.exists():
                try:
                    tmp.unlink()
                except Exception:
                    pass


class PatoBrancoCidade360Provider(NfseProvider):
    """
    Conector oficial para a API do Municipio de Pato Branco / Cidade360 PRONIM.
    - Homologacao: https://reformatributaria.cidade360.cloud/nfse.api.teste/NotaNacional
    - Producao:    https://webapp1-patobranco.cidade360.cloud/Nfse.Api/NotaNacional
    Exige mTLS (certificado digital A1 do prestador na requisicao HTTPS).
    """

    def __init__(self):
        self.env = (os.getenv("NFSE_ENV") or nfse_settings.NFSE_ENV or "homologacao").strip().lower()
        self.allow_prod = (
            os.getenv("ALLOW_PRODUCTION_EMISSION", "").lower() == "true"
            or nfse_settings.ALLOW_PRODUCTION_EMISSION
        )
        self.production_url = (
            os.getenv("PATO_BRANCO_API_BASE") or nfse_settings.PATO_BRANCO_API_BASE
        ).rstrip("/")
        self.test_url = (
            os.getenv("PATO_BRANCO_TEST_API_BASE") or nfse_settings.PATO_BRANCO_TEST_API_BASE
        ).rstrip("/")
        self.base_url = self.test_url if self.env == "homologacao" else self.production_url

    def _check_safety(self):
        if self.env == "homologacao":
            if not self.test_url:
                raise PermissionError(
                    "Homologacao PMPB bloqueada: falta PATO_BRANCO_TEST_API_BASE."
                )
            if self.test_url.lower() == self.production_url.lower():
                raise PermissionError(
                    "Homologacao PMPB bloqueada: a URL de testes nao pode ser igual a URL de producao."
                )
        if self.env == "producao" and not self.allow_prod:
            raise PermissionError(
                "Protecao de Producao Ativada: chamada para API de producao bloqueada. "
                "Defina ALLOW_PRODUCTION_EMISSION=true para liberar emissoes reais."
            )

    @staticmethod
    def _parse_retorno_lote(data: Dict[str, Any], raw_text: str) -> Dict[str, Any]:
        """Interpreta RetornoLoteDTO oficial do Swagger Cidade360."""
        lote = data.get("lote") if isinstance(data, dict) else None
        if isinstance(lote, list) and lote:
            item = lote[0] or {}
            status_proc = str(item.get("statusProcessamento") or "").upper()
            chave = str(item.get("chaveAcesso") or "").strip()
            cod_auth = str(item.get("codAutenticidade") or "").strip()
            xml_b64 = str(item.get("xmlGZipB64") or "").strip()
            erros = item.get("erros") or []
            erros_fmt = "; ".join(
                f"[{e.get('codigo', '')}] {e.get('descricao', '')}".strip()
                for e in erros
                if isinstance(e, dict)
            )
            num_nfse, _ = _extrair_numero_nfse_do_xml_b64(xml_b64)
            sucesso = status_proc == "SUCESSO"
            return {
                "sucesso": sucesso,
                "status": "Autorizado" if sucesso else "Rejeitado",
                "numero_nfse": num_nfse,
                "chave_acesso_nacional": chave,
                "codigo_verificacao": cod_auth,
                "pdf_url": f"/api/nfse/danfse/{chave}" if sucesso and chave else "",
                "xml_url": "",
                "protocolo": str(data.get("protocolo") or ""),
                "tipo_ambiente": str(data.get("tipoAmbiente") or ""),
                "mensagem": (
                    f"NFS-e autorizada pela Prefeitura ({data.get('tipoAmbiente', '')})."
                    if sucesso
                    else (erros_fmt or f"Rejeitada pela Prefeitura (status={status_proc or 'ERRO'}).")
                ),
                "resposta_api_raw": raw_text,
            }

        # Fallback caso retorne formato legado/simplificado
        sucesso_legado = bool(data.get("Sucesso")) if isinstance(data, dict) else False
        return {
            "sucesso": sucesso_legado,
            "status": "Autorizado" if sucesso_legado else "Rejeitado",
            "numero_nfse": str(data.get("NumeroNfse", "")) if isinstance(data, dict) else "",
            "chave_acesso_nacional": str(data.get("ChaveAcesso", "")) if isinstance(data, dict) else "",
            "codigo_verificacao": str(data.get("CodigoVerificacao", "")) if isinstance(data, dict) else "",
            "pdf_url": str(data.get("UrlDanfse", "")) if isinstance(data, dict) else "",
            "xml_url": str(data.get("UrlXml", "")) if isinstance(data, dict) else "",
            "mensagem": raw_text[:500] if not sucesso_legado else "Autorizado.",
            "resposta_api_raw": raw_text,
        }

    def emitir_sincrono(self, dps_payload: Dict[str, Any], rascunho_dados: Dict[str, Any]) -> Dict[str, Any]:
        self._check_safety()
        if "loteXmlGZipB64" not in dps_payload:
            return {
                "sucesso": False,
                "status": "Payload Incompleto",
                "mensagem": (
                    "A API Cidade360 exige XML DPS assinado, compactado em GZip e convertido para Base64 "
                    "dentro de loteXmlGZipB64. Nenhuma requisicao foi enviada."
                ),
            }

        url = f"{self.base_url}/EnviarSincrono"
        headers = {"Content-Type": "application/json", "Accept": "application/json"}

        try:
            with _mtls_httpx_client(timeout=45.0) as client:
                response = client.post(url, json=dps_payload, headers=headers)
                if response.status_code == 200:
                    data = response.json()
                    return self._parse_retorno_lote(data, response.text)
                return {
                    "sucesso": False,
                    "status": "Rejeitado",
                    "mensagem": f"Erro HTTP {response.status_code} na API Cidade360: {response.text[:600]}",
                    "resposta_api_raw": response.text,
                }
        except PermissionError:
            raise
        except Exception as ex:
            return {
                "sucesso": False,
                "status": "Erro Conexao",
                "mensagem": f"Falha ao conectar a API Cidade360 ({url}): {str(ex)}",
            }

    def emitir_assincrono(self, dps_payload: Dict[str, Any], rascunho_dados: Dict[str, Any]) -> Dict[str, Any]:
        self._check_safety()
        url = f"{self.base_url}/EnviarAssincrono"
        headers = {"Content-Type": "application/json", "Accept": "application/json"}

        try:
            with _mtls_httpx_client(timeout=45.0) as client:
                response = client.post(url, json=dps_payload, headers=headers)
                data = response.json() if response.status_code == 200 else {}
                return {
                    "sucesso": response.status_code == 200,
                    "protocolo": data.get("protocolo") or data.get("Protocolo") or "",
                    "resposta_api_raw": response.text,
                }
        except Exception as ex:
            return {"sucesso": False, "mensagem": str(ex)}

    def consultar_nfse(self, chave_acesso: str) -> Dict[str, Any]:
        url = f"{self.base_url}/ConsultarNFSe/{chave_acesso}"
        try:
            with _mtls_httpx_client(timeout=20.0) as client:
                response = client.get(url)
                return {
                    "sucesso": response.status_code == 200,
                    "resposta_api_raw": response.text,
                }
        except Exception as ex:
            return {"sucesso": False, "mensagem": str(ex)}

    def consultar_eventos(self, chave_acesso: str) -> Dict[str, Any]:
        url = f"{self.base_url}/ConsultarEventos/{chave_acesso}"
        try:
            with _mtls_httpx_client(timeout=20.0) as client:
                response = client.get(url)
                return {
                    "sucesso": response.status_code == 200,
                    "resposta_api_raw": response.text,
                }
        except Exception as ex:
            return {"sucesso": False, "mensagem": str(ex)}

    def baixar_pdf(self, chave_acesso: str) -> tuple[bool, bytes, str]:
        """Baixa o PDF oficial da DANFSe via /DownloadPDFChave/{chave} usando mTLS."""
        url = f"{self.base_url}/DownloadPDFChave/{chave_acesso}"
        try:
            with _mtls_httpx_client(timeout=30.0) as client:
                response = client.get(url)
                if response.status_code == 200 and response.content:
                    return True, response.content, ""
                return False, b"", f"Erro HTTP {response.status_code}: {response.text[:300]}"
        except Exception as ex:
            return False, b"", str(ex)

    def cancelar_nfse(self, chave_acesso: str, motivo: str) -> Dict[str, Any]:
        self._check_safety()
        return {
            "sucesso": False,
            "mensagem": "Cancelamento sincrono Cidade360 requer assinatura digital de evento de cancelamento.",
        }
