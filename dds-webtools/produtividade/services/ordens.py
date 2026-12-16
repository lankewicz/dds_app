"""Prévia de ordens da Copel. Não altera o fechamento BMG."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

from jinja2 import Environment, FileSystemLoader

REQUIRED = ("BMD", "Período", "Contrato", "Ordem", "Descrição Serviço", "Data/Hora inicio",
            "Quant US", "Valor total", "Veículo", "KM Total")


def number(value, line):
    try:
        n = Decimal(str(value))
        if n.is_finite():
            return n
    except InvalidOperation:
        pass
    raise ValueError(f"Valor numérico inválido na linha {line}.")


def preview(sheet, history, plate_identity, *, details=None):
    rows = iter(sheet.values)
    headers = [str(x or "").strip() for x in next(rows)]
    for name in REQUIRED:
        if headers.count(name) != 1:
            raise ValueError(f"Coluna ausente ou repetida no relatório de ordens: {name}.")
    groups = {}
    seen = set()
    adjustments = []
    footer = None
    period = None
    external = 0
    for line, values in enumerate(rows, 2):
        if all(x in (None, "") for x in values):
            continue
        if footer is not None:
            raise ValueError("Há linhas após o total geral. Confira o arquivo.")
        row = dict(zip(headers, values))
        def text(name):
            return str(row[name] if row[name] is not None else "").strip()
        us, amount, km = (number(row[k], line) for k in ("Quant US", "Valor total", "KM Total"))
        order = text("Ordem")
        bmd = text("BMD")
        if not order:
            if bmd and text("Descrição Serviço").startswith("Z:") and not text("Veículo"):
                adjustments.append(dict(bmd=bmd, label=text("Descrição Serviço"), us=us, amount=amount, km=km))
            elif not any(text(k) for k in REQUIRED if k not in ("Quant US","Valor total","KM Total")):
                footer = (us, amount, km)
            else:
                raise ValueError(f"Linha {line} sem ordem, ajuste ou total reconhecido.")
            continue
        if not re.fullmatch(r"[0-9]{1,40}", order) or not int(order):
            raise ValueError(f"Número de OS inválido na linha {line}.")
        order = str(int(order))
        if order in seen:
            raise ValueError(f"Ordem repetida na linha {line}. Confira antes de somar.")
        seen.add(order)
        stamp = text("Período")
        if not re.fullmatch(r"(0[1-9]|1[0-2])\.20\d\d", stamp) or not bmd or not text("Contrato"):
            raise ValueError(f"Período, contrato ou BMD inválido na linha {line}.")
        identity = (stamp, text("Contrato"), bmd)
        if period and identity != period:
            raise ValueError("Envie um único período, contrato e BMD por arquivo.")
        period = identity
        start = row["Data/Hora inicio"]
        if not isinstance(start, datetime):
            try:
                start = datetime.strptime(str(start), "%d.%m.%Y %H:%M:%S")
            except ValueError as exc:
                raise ValueError(f"Data de início inválida na linha {line}.") from exc
        external += start.strftime("%m.%Y") != stamp
        plate = plate_identity(text("Veículo").upper().replace(" ", ""))
        if details is not None:
            details.append((order, plate or None, start, text("Descrição Serviço"), us, amount, km))
        group = groups.setdefault(plate, dict(plate=plate, orders=0, dates=set(), us=0, amount=0, km=0))
        group["orders"] += 1
        group["dates"].add(start.date())
        for k, v in zip(("us","amount","km"), (us,amount,km)):
            group[k] += v
    if not period or footer is None:
        raise ValueError("Relatório sem ordens ou sem a linha de total geral para conferência.")
    stamp, contract, bmd = period
    if any(a["bmd"] != bmd for a in adjustments):
        raise ValueError("Ajuste de outro BMD no relatório.")
    totals = {k:sum(g[k] for g in [*groups.values(),*adjustments]) for k in ("us","amount","km")}
    for key, expected in zip(totals,footer):
        if abs(totals[key]-expected) > Decimal("0.00005"):
            raise ValueError(f"O total de {key} não confere com o rodapé. Confira as linhas do relatório.")
    month, year = map(int, stamp.split("."))
    previous = f"{year - (month == 1)}-{month-1 or 12:02d}"
    refs = defaultdict(set)
    for item in history(previous):
        plate = str(item.get("plate") or "").strip().upper()
        if plate and item.get("teamKey"):
            refs[plate_identity(plate)].add(item["teamKey"])
    for g in groups.values():
        codes = refs[g["plate"]]
        g["reference"] = next(iter(codes)) if len(codes)==1 else ("Conferir" if codes else "—")
        g["days"] = len(g.pop("dates")) if g["plate"] else None
    return dict(kind="orders", canImport=False, month=month, year=year, contract=contract,
                bmd=bmd, previous=previous, orders=len(seen), external=external,
                vehicles=sum(bool(p) for p in groups), missing=groups.get("",{}).get("orders",0),
                groups=sorted(groups.values(),key=lambda g:(not g["plate"],-g["us"])),
                adjustments=adjustments, totals=totals)


def render_report(data):
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1]/"templates"),autoescape=True)
    env.filters["br"] = lambda value, digits=4: format(value, f",.{digits}f").translate(str.maketrans(",.", ".,"))
    return env.get_template("ordens.html").render(**data)
