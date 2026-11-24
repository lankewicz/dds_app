"""Importação de boletins PDF e relatórios Excel de pedidos BMD."""
from __future__ import annotations

import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import pandas as pd

from .boletim_sumarizacao import processar_lista_boletins


def _texto(value) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value).is_integer():
            return str(int(value))
    return str(value).strip()


def _cabecalho(value) -> str:
    text = unicodedata.normalize("NFKD", re.sub(r"[º°]", "", _texto(value))).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


COLUNAS = {
    "ncontrato": "Contrato", "contrato": "Contrato", "numerocontrato": "Contrato",
    "periodo": "Periodo", "nbmd": "Boletim", "bmd": "Boletim", "boletim": "Boletim",
    "nrequisicaodecompras": "Requisicao", "domiciliofiscal": "d_fiscal",
    "descricaodomiciliofiscal": "Municipio", "municipio": "Municipio",
    "quantidadeus": "US_num", "valor": "Valor_num",
    "npedidodecompras": "Pedido", "pedido": "Pedido",
    "nbmdpfn": "BMD_PFN", "statusdoenvio": "Status_envio",
}
OBRIGATORIAS = {"Contrato", "Boletim", "d_fiscal", "Municipio", "Valor_num", "Pedido"}


def _numero(value, campo: str, local: str) -> Decimal:
    text = _texto(value).replace("R$", "").replace("\xa0", "").replace(" ", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        result = Decimal(text)
        if not result.is_finite() or result < 0:
            raise InvalidOperation
        return result
    except InvalidOperation:
        raise ValueError(f"{local}: {campo} inválido ({_texto(value)!r}).") from None


def _ler_planilha(nome: str, content: bytes, iss_csv_path=None) -> pd.DataFrame:
    engine = "xlrd" if Path(nome).suffix.lower() == ".xls" else "openpyxl"
    try:
        abas = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, dtype=object, engine=engine)
    except ImportError:
        raise ValueError(f"Leitor de Excel indisponível. Instale a dependência {engine}.") from None
    except Exception as exc:
        raise ValueError(f"Não foi possível ler a planilha {nome}: {exc}") from exc

    registros = []
    reconhecidas = 0
    for aba, frame in abas.items():
        mapping = None
        for pos in range(min(len(frame), 30)):
            candidate = {i: COLUNAS[key] for i, value in enumerate(frame.iloc[pos])
                         if (key := _cabecalho(value)) in COLUNAS}
            if OBRIGATORIAS.issubset(candidate.values()):
                if len(candidate.values()) != len(set(candidate.values())):
                    raise ValueError(f"{nome}, aba {aba}: cabeçalhos duplicados.")
                mapping, inicio = candidate, pos + 1
                break
        if mapping is None:
            continue
        reconhecidas += 1
        for pos in range(inicio, len(frame)):
            row = {field: _texto(frame.iloc[pos, col]) for col, field in mapping.items()}
            # Rodapés com somente o total não representam pedidos.
            if not any(row.get(k) for k in ("Contrato", "Boletim", "d_fiscal", "Municipio", "Pedido")):
                continue
            local = f"{nome}, aba {aba}, linha {pos + 1}"
            faltantes = sorted(k for k in OBRIGATORIAS if not row.get(k))
            if faltantes:
                raise ValueError(f"{local}: campos obrigatórios ausentes: {', '.join(faltantes)}.")
            code = re.search(r"(?<!\d)(\d{7})(?!\d)", row["d_fiscal"])
            if not code:
                raise ValueError(f"{local}: domicílio fiscal sem código IBGE de 7 dígitos.")
            valor = _numero(row["Valor_num"], "Valor", local).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            row.update({"CodigoMunicipio": code.group(1), "Valor_num": float(valor),
                        "Copiado": False, "Arquivo": nome, "ArquivoAbs": nome})
            row["US_num"] = float(_numero(row["US_num"], "Quantidade US", local)) if row.get("US_num") else None
            registros.append(row)
    if not reconhecidas:
        raise ValueError(f"{nome}: layout não reconhecido. Esperadas as colunas Contrato, BMD, Domicílio Fiscal, Descrição Domicílio Fiscal, Valor e Pedido de Compras.")
    if not registros:
        raise ValueError(f"{nome}: nenhum pedido encontrado na planilha.")
    df = pd.DataFrame(registros)
    df["ALIQ_ISS"] = None
    if iss_csv_path and Path(iss_csv_path).exists():
        taxas = pd.read_csv(iss_csv_path, sep=None, engine="python", dtype={"CodigoMunicipio": str})
        if {"CodigoMunicipio", "AliquotaISS"}.issubset(taxas.columns):
            lookup = taxas.drop_duplicates("CodigoMunicipio").set_index("CodigoMunicipio")["AliquotaISS"]
            df["ALIQ_ISS"] = df["CodigoMunicipio"].map(lookup)
    return df


def processar_arquivos(arquivos: list[tuple[str, bytes]], iss_csv_path=None) -> pd.DataFrame:
    """Converte uma seleção mista para o esquema usado pelo painel, sem persistir."""
    if not arquivos:
        raise ValueError("Selecione ao menos um arquivo PDF, XLS ou XLSX.")
    frames = []
    for nome, content in arquivos:
        suffix = Path(nome).suffix.lower()
        if suffix not in {".pdf", ".xls", ".xlsx"}:
            raise ValueError(f"{nome}: formato não suportado. Use PDF, XLS ou XLSX.")
        if not content:
            raise ValueError(f"{nome}: arquivo vazio.")
        if suffix == ".pdf":
            arq = io.BytesIO(content)
            arq.name = nome
            df = processar_lista_boletins([arq], iss_csv_path=iss_csv_path)
            if df.empty:
                raise ValueError(f"{nome}: nenhum registro extraído do PDF.")
        else:
            df = _ler_planilha(nome, content, iss_csv_path)
        frames.append(df)
    result = pd.concat(frames, ignore_index=True)
    result["ID"] = range(len(result))
    # Colunas exclusivas do Excel ficam vazias nas linhas vindas de PDF.
    for field in ("Periodo", "Requisicao", "BMD_PFN", "Status_envio"):
        if field in result:
            result[field] = result[field].fillna("")
    return result
