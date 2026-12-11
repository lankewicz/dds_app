"""Consulta o espelho de um funcionário no RHiD por dia de referência."""
import base64
import io
import json
import logging
import re
import time
import zipfile
from datetime import datetime, timedelta

import requests
from lxml import etree, html

from bdo.services.rotalog_service import normalizar_nome_rotalog

logger = logging.getLogger(__name__)


class ErroConsultaRhid(ValueError):
    pass


def _preparar_html_rhid(conteudo):
    if isinstance(conteudo, bytes):
        if conteudo.startswith(b"PK\x03\x04"):
            try:
                with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo_zip:
                    nomes = arquivo_zip.namelist()
                    alvo = next((n for n in nomes if n.lower().endswith((".html", ".htm"))), nomes[0] if nomes else None)
                    if not alvo:
                        raise ErroConsultaRhid("O RHiD devolveu um arquivo compactado vazio.")
                    conteudo = arquivo_zip.read(alvo)
            except zipfile.BadZipFile as erro:
                raise ErroConsultaRhid("O RHiD devolveu um arquivo compactado inválido.") from erro
        if conteudo.lstrip().startswith(b"%PDF-"):
            raise ErroConsultaRhid("O RHiD devolveu um PDF em vez de HTML.")
        try:
            conteudo = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            conteudo = conteudo.decode("latin-1", errors="replace")

    if not isinstance(conteudo, str) or not conteudo.strip():
        raise ErroConsultaRhid("O RHiD devolveu um relatório vazio.")

    texto = conteudo.strip()
    if texto.startswith("{") or texto.startswith('"'):
        try:
            decodificado = json.loads(texto)
        except json.JSONDecodeError:
            decodificado = None
        if isinstance(decodificado, dict):
            if decodificado.get("error"):
                raise ErroConsultaRhid(f"O RHiD informou erro: {decodificado['error']}")
            for chave in ("html", "content", "file", "data", "result"):
                valor = decodificado.get(chave)
                if isinstance(valor, str) and valor.strip():
                    texto = valor.strip()
                    break
        elif isinstance(decodificado, str) and decodificado.strip():
            texto = decodificado.strip()

    if texto and "<" not in texto and re.fullmatch(r"[A-Za-z0-9+/=\r\n]+", texto) and len(texto) > 40:
        try:
            bruto = base64.b64decode(texto, validate=True)
            if b"<" in bruto or bruto.startswith(b"PK\x03\x04"):
                return _preparar_html_rhid(bruto)
        except ValueError:
            pass

    # lxml rejeita strings Unicode contendo declaração <?xml ... encoding="..."?>
    texto = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", texto, flags=re.IGNORECASE)
    if not texto.strip():
        raise ErroConsultaRhid("O RHiD devolveu um relatório vazio.")
    return texto


def ler_batidas_periodo(conteudo, inicio, fim):
    texto = _preparar_html_rhid(conteudo)
    try:
        documento = html.fromstring(texto)
    except (etree.ParserError, ValueError) as erro:
        logger.warning("Falha ao interpretar HTML do RHiD (%s): inicio=%r", erro, texto[:200])
        raise ErroConsultaRhid("O RHiD devolveu um relatório ilegível.") from erro
    dias = {}
    for tabela in documento.xpath("//table"):
        indices = []
        for linha in tabela.xpath("./tr|./tbody/tr|./thead/tr"):
            celulas = [" ".join(c.itertext()).strip() for c in linha.xpath("./td|./th")]
            nomes = [normalizar_nome_rotalog(c) for c in celulas]
            colunas = [i for i, nome in enumerate(nomes) if nome in ("ENTRADAS SAIDAS", "ENTRADAS E SAIDAS")
                       or re.fullmatch(r"(ENTRADA|SAIDA)( \d+)?", nome)]
            if colunas:
                indices = colunas
                continue
            if not indices or not celulas:
                continue
            data = next((data for celula in celulas
                         if (data := re.match(r"\s*(\d{2}/\d{2}/\d{4})(?!\d)", celula))), None)
            if not data:
                continue
            dia = datetime.strptime(data[1], "%d/%m/%Y").date()
            if not inicio <= dia <= fim:
                continue
            if max(indices) >= len(celulas):
                continue
            valores = " ".join(celulas[i] for i in indices)
            horas = re.findall(r"(?<!\d)(?:[01]\d|2[0-3]):[0-5]\d(?!\d)", valores)
            if not horas and valores.strip(" -–—"):
                raise ErroConsultaRhid("Formato das batidas do RHiD não reconhecido.")
            # Uma lacuna ou par incompleto impede classificar as extremidades.
            completo = bool(horas) and len(horas) % 2 == 0 and "--:--" not in valores
            if len(indices) > 1:
                preenchidos = [bool(re.search(r"\d:\d", celulas[i])) for i in indices]
                usados = max((i + 1 for i, tem_hora in enumerate(preenchidos) if tem_hora), default=0)
                completo = completo and usados % 2 == 0 and all(preenchidos[:usados])
            instantes = []
            referencia = dia
            for hora in horas:
                instante = datetime.combine(referencia, datetime.strptime(hora, "%H:%M").time())
                if instantes and instante < instantes[-1]:
                    referencia += timedelta(days=1)
                    instante += timedelta(days=1)
                instantes.append(instante)
            registro = {"batidas": horas, "entrada": instantes[0].isoformat() if completo else None,
                        "saida": instantes[-1].isoformat() if completo else None}
            chave = dia.isoformat()
            if chave in dias and dias[chave] != registro:
                raise ErroConsultaRhid("O espelho contém registros diferentes para a mesma data.")
            dias[chave] = registro
    if not dias:
        raise ErroConsultaRhid("O espelho recebido não contém linhas reconhecidas para o período solicitado.")
    return dias


def ler_batidas(conteudo, dia):
    return ler_batidas_periodo(conteudo, dia, dia)[dia.isoformat()]


BASE = "https://www.rhid.com.br/v2/"

def login_rhid(email, senha, dominio):
    credenciais = {"email": email, "password": senha}
    if dominio:
        credenciais["domain"] = dominio
    resposta = requests.post(BASE + "login.svc/", json=credenciais, timeout=12, allow_redirects=False)
    dados = resposta.json()
    if dados.get("listCustomer") and not dados.get("accessToken"):
        raise ErroConsultaRhid("Informe o domínio: " + ", ".join(str(c["domain"]) for c in dados["listCustomer"]))
    if resposta.status_code != 200 or not dados.get("accessToken"):
        raise ErroConsultaRhid("Confira o e-mail, a senha e o domínio do RHiD.")
    return dados["accessToken"]


def _normalizar_cpf(valor) -> str:
    digitos = re.sub(r"\D+", "", str(valor or ""))
    if not digitos:
        return ""
    if len(digitos) < 11:
        digitos = digitos.zfill(11)
    return digitos


def listar_pessoas(token):
    pessoas = {}
    inicio = 0
    while True:
        resposta = requests.get(BASE + "customerdb/person.svc/a_status/ativo",
            headers={"Authorization": f"Bearer {token}"},
            params={"draw": 1, "start": inicio, "length": 100, "columns[0][data]": "id",
                    "columns[1][data]": "name", "order[0][column]": 1, "order[0][dir]": "asc"},
            timeout=12, allow_redirects=False)
        if resposta.status_code != 200:
            raise ErroConsultaRhid("Falha ao listar funcionários. Entre novamente no RHiD.")
        dados = resposta.json()
        linhas = dados["data"]
        anteriores = len(pessoas)
        for linha in linhas:
            pessoas[int(linha["id"])] = {
                "id": int(linha["id"]),
                "nome": str(linha.get("name") or "").strip(),
                "cpf": _normalizar_cpf(linha.get("cpf")),
            }
        inicio += len(linhas)
        total = dados.get("recordsFiltered", dados.get("recordsTotal"))
        if (total is not None and inicio >= int(total)) or (total is None and len(linhas) < 100):
            break
        if len(pessoas) == anteriores:
            raise ErroConsultaRhid("Paginação incompleta da lista de funcionários do RHiD.")
    return list(pessoas.values())


def consultar_dia(pessoa, dia, token):
    return consultar_periodo(pessoa, dia, dia, token)[dia.isoformat()]


def consultar_periodo(pessoa, inicio, fim, token):
    with requests.Session() as sessao:
        def chamar(metodo, rota, **kwargs):
            resposta = sessao.request(metodo, BASE + rota, timeout=12, allow_redirects=False, **kwargs)
            if resposta.status_code != 200:
                raise ErroConsultaRhid(f"O RHiD retornou HTTP {resposta.status_code}.")
            return resposta

        sessao.headers["Authorization"] = f"Bearer {token}"
        sessao.headers["Content-Type"] = "application/json"
        campos = ["ENTRADAS_SAIDAS"]
        pedido = {"ini": inicio.strftime("%Y%m%d"), "fim": fim.strftime("%Y%m%d"),
                  "formatoSaida": "HTML", "relatorio": "espelho",
                  "destinoRelatorio": "DOWNLOAD", "ordenacao": "Person", "listColumns": campos,
                  "pdfCartaoPontoParameters": {"listIdStr": [pessoa], "listPropertyStr": campos}}
        tarefa = chamar("POST", "report.svc/ponto", json=pedido).json()
        if tarefa.get("error") or not tarefa.get("guid") or tarefa.get("numPeople") != 1:
            raise ErroConsultaRhid("O RHiD não confirmou um relatório individual para o vínculo selecionado.")
        params = {"guid": tarefa["guid"]}
        limite = time.monotonic() + 30
        while time.monotonic() < limite:
            status = chamar("GET", "customerdb/notify.svc/specificGuid/", params=params).json()
            if status.get("error"):
                raise ErroConsultaRhid("O RHiD informou erro na geração do espelho.")
            if str(status.get("percent")) == "100":
                formato = status.get("format") or "HTML"
                arquivo = chamar("POST", "customerdb/notify.svc/save_file/", params={**params, "format": formato})
                if not arquivo.content:
                    logger.warning(
                        "RHiD save_file retornou corpo vazio (status=%s, content-type=%s, format=%s)",
                        arquivo.status_code,
                        arquivo.headers.get("Content-Type"),
                        formato,
                    )
                return ler_batidas_periodo(arquivo.content, inicio, fim)
            time.sleep(1)
        raise ErroConsultaRhid("O relatório do RHiD ainda está em processamento. Tente novamente.")
