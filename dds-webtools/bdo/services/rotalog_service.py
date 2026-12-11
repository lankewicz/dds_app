"""Regras puras de presença do ROTALOG, sem dependências de interface."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd
from bdo.services.veiculos_service import _coluna, _data_hora, _data_turno, _detalhes_turno


COLUNAS_NOME = (
    "Eletricista 1 (Matrícula e Nome)",
    "Eletricista 2 (Matrícula e Nome)",
    "Eletricista 1",
    "Eletricista 2",
    "Eletricista",
)


def extrair_registro_e_nome_rotalog(valor) -> tuple[str, str]:
    texto = "" if valor is None else str(valor).strip()
    if not texto:
        return "", ""
    encontrado = re.match(r"^\s*(\d{2,10})\s*(?:[-–—]\s*|\s+)(.+?)\s*$", texto)
    if encontrado:
        return encontrado.group(1).lstrip("0") or encontrado.group(1), encontrado.group(2).strip()
    if re.fullmatch(r"\d{2,10}", texto):
        return texto.lstrip("0") or texto, ""
    return "", texto


def normalizar_registro_rotalog(valor) -> str:
    digitos = re.sub(r"\D+", "", str(valor or ""))
    if not digitos:
        return ""
    return digitos.lstrip("0") or "0"


def normalizar_nome_rotalog(valor) -> str:
    _, nome = extrair_registro_e_nome_rotalog(valor)
    if not nome:
        nome = "" if valor is None else str(valor).strip()
        nome = re.sub(r"^\s*\d+\s*[-–—]\s*", "", nome)
    nome = unicodedata.normalize("NFKD", nome)
    nome = "".join(ch for ch in nome if not unicodedata.combining(ch))
    nome = re.sub(r"[^A-Z0-9]+", " ", nome.upper())
    return " ".join(nome.split())


def _corresponde_funcionario_rotalog(
    valor,
    alvo_nome: str,
    alvo_registro: str = "",
) -> bool:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return False
    reg, nome = extrair_registro_e_nome_rotalog(valor)
    if alvo_registro:
        reg_norm = normalizar_registro_rotalog(reg)
        if reg_norm and reg_norm == alvo_registro:
            return True
    if alvo_nome:
        nome_norm = normalizar_nome_rotalog(nome or valor)
        if nome_norm and nome_norm == alvo_nome:
            return True
    return False


def listar_funcionarios_rotalog(*dfs: pd.DataFrame) -> list[dict[str, str]]:
    por_chave: dict[str, dict[str, str]] = {}
    for df in dfs:
        if df is None or df.empty:
            continue
        for coluna in COLUNAS_NOME:
            if coluna not in df.columns:
                continue
            for valor in df[coluna].dropna():
                registro, nome = extrair_registro_e_nome_rotalog(valor)
                reg_norm = normalizar_registro_rotalog(registro)
                nome_norm = normalizar_nome_rotalog(nome or valor)
                if not reg_norm and not nome_norm:
                    continue
                chave = f"reg:{reg_norm}" if reg_norm else f"nome:{nome_norm}"
                existente = por_chave.get(chave)
                if not existente:
                    por_chave[chave] = {
                        "registro": registro,
                        "nome": nome or str(valor).strip(),
                    }
                elif not existente["nome"] and nome:
                    existente["nome"] = nome

    # Se algum funcionário apareceu sem registro e também com registro com o mesmo nome, mantém a versão com registro
    nomes_com_registro = {
        normalizar_nome_rotalog(item["nome"])
        for item in por_chave.values()
        if item["registro"] and item["nome"]
    }
    resultado = []
    for chave, item in por_chave.items():
        if chave.startswith("nome:") and normalizar_nome_rotalog(item["nome"]) in nomes_com_registro:
            continue
        reg = item["registro"]
        nome = item["nome"]
        label = f"{reg} - {nome}" if reg and nome else (nome or reg)
        resultado.append({"registro": reg, "nome": nome, "label": label})
    resultado.sort(key=lambda item: (normalizar_nome_rotalog(item["nome"]), item["registro"]))
    return resultado


def mapear_presenca_funcionario_por_data(
    df_equipes: pd.DataFrame,
    funcionario: str,
    rotalog_registro: str | None = None,
    rotalog_nome: str | None = None,
) -> dict[pd.Timestamp, str]:
    if df_equipes is None or df_equipes.empty:
        return {}
    alvo = normalizar_nome_rotalog(rotalog_nome or funcionario)
    alvo_reg = normalizar_registro_rotalog(rotalog_registro)
    if not alvo and not alvo_reg:
        return {}

    df = df_equipes.copy()
    date_column = next(
        (column for column in ("Data", "Data Referência - Turno") if column in df.columns),
        None,
    )
    if not date_column:
        return {}
    if date_column == "Data Referência - Turno":
        raw_dates = df[date_column].astype(str).str.extract(
            r"(\d{2}/\d{2}/\d{4})", expand=False
        )
        df["_data_rotalog"] = pd.to_datetime(
            raw_dates, format="%d/%m/%Y", errors="coerce"
        ).dt.floor("D")
    else:
        df["_data_rotalog"] = pd.to_datetime(
            df[date_column], errors="coerce", dayfirst=True
        ).dt.floor("D")
    df = df.dropna(subset=["_data_rotalog"])

    name_columns = [
        column
        for column in COLUNAS_NOME
        if column in df.columns
    ]
    result = {}
    for day, group in df.groupby("_data_rotalog"):
        found = any(
            _corresponde_funcionario_rotalog(value, alvo, alvo_reg)
            for column in name_columns
            for value in group[column].dropna()
        )
        result[pd.Timestamp(day).floor("D")] = "✓" if found else "✕"
    return result


def nomes_rotalog(df: pd.DataFrame) -> list[str]:
    nomes = {}
    for coluna in COLUNAS_NOME:
        if coluna in df:
            for valor in df[coluna].dropna():
                nome = re.sub(r"^\s*\d+\s*[-–—]\s*", "", str(valor)).strip()
                chave = normalizar_nome_rotalog(nome)
                if chave:
                    nomes.setdefault(chave, nome)
    return list(nomes.values())


def montar_espelho_rotalog(
    equipes,
    eventos,
    ponto,
    funcionario,
    rotalog_registro: str | None = None,
    rotalog_nome: str | None = None,
):
    alvo = normalizar_nome_rotalog(rotalog_nome or funcionario)
    alvo_reg = normalizar_registro_rotalog(rotalog_registro)
    espelho = {}
    atividades = {}
    batidas = {}
    for _, row in ponto.iterrows():
        dia = pd.Timestamp(row["Data"]).strftime("%d/%m/%Y")
        batidas[dia] = row

    for origem, eh_turno in ((equipes, True), (eventos, False)):
        colunas = [coluna for coluna in COLUNAS_NOME if coluna in origem]
        if (not alvo and not alvo_reg) or not colunas:
            continue
        turno_col = _coluna(origem, "Data Referência - Turno")
        veiculo_col = _coluna(origem, "Veículo", "Veiculo", "Placa")
        for _, row in origem.iterrows():
            if not any(_corresponde_funcionario_rotalog(row[coluna], alvo, alvo_reg) for coluna in colunas if pd.notna(row[coluna])):
                continue
            texto = row.get(turno_col, "")
            dia = pd.to_datetime(row.get("Data"), errors="coerce")
            if pd.isna(dia):
                dia = _data_turno(texto)
            if pd.isna(dia):
                continue
            chave = dia.strftime("%d/%m/%Y")
            item = espelho.setdefault(chave, {"turnos": [], "primeira_atividade": None, "ultima_atividade": None})
            if eh_turno:
                turno = _detalhes_turno(texto if pd.notna(texto) else "", dia)
                turno["veiculo"] = str(row[veiculo_col]) if veiculo_col and pd.notna(row[veiculo_col]) else ""
                turno["equipe"] = nomes_rotalog(row.to_frame().T)
                if turno not in item["turnos"]:
                    item["turnos"].append(turno)
            else:
                for coluna in ("Inicio Deslo", "Inicio Exec", "Fim Exec", "Retorno"):
                    valor = row.get(coluna)
                    horario = _data_hora(valor) if pd.notna(valor) else pd.NaT
                    if pd.notna(horario):
                        atividades.setdefault(chave, []).append(horario.isoformat())

    for chave, item in espelho.items():
        horarios = atividades.get(chave, [])
        if horarios:
            item["primeira_atividade"] = min(horarios)
            item["ultima_atividade"] = max(horarios)
        turnos = item["turnos"]
        turnos.sort(key=lambda turno: turno["inicio"] or "")
        inicio = min((turno["inicio"] for turno in turnos), default=None) if all(t["inicio"] for t in turnos) else None
        fim = max((turno["fim"] for turno in turnos), default=None) if all(t["fim"] for t in turnos) else None
        ponto_dia = batidas.get(chave, {})
        entrada = ponto_dia.get("Entrada registrada")
        saida = ponto_dia.get("Saída registrada")
        item.update(
            entrada_ponto=entrada if pd.notna(entrada) else None,
            saida_ponto=saida if pd.notna(saida) else None,
            cartao_importado=chave in batidas,
            batidas_disponiveis=pd.notna(entrada) or pd.notna(saida),
            diferenca_entrada=_diferenca_minutos(inicio, entrada),
            diferenca_saida=_diferenca_minutos(fim, saida),
        )
    return espelho


def _diferenca_minutos(rotalog, ponto):
    if rotalog and pd.notna(ponto) and ponto:
        return int((pd.Timestamp(rotalog) - pd.Timestamp(ponto)).total_seconds() / 60)
    return None
