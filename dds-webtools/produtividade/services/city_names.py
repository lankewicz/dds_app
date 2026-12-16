"""Grafia do IBGE: https://servicodados.ibge.gov.br/api/v1/localidades/estados/41/municipios"""
from pathlib import Path
import unicodedata


def city_key(name):
    text = unicodedata.normalize("NFKD", (name or "").casefold())
    return "".join(c for c in text if c.isalnum())


CITIES = Path(__file__).with_name("municipios_pr.txt").read_text(encoding="utf-8-sig").splitlines()
_OFFICIAL = {city_key(name): name for name in CITIES}
_OFFICIAL["altoparaiso3"] = "Alto Paraíso"  # Nome na lista antiga do portal.


def canonical_city(name, *, strict=False):
    text = " ".join((name or "").split())
    official = _OFFICIAL.get(city_key(text))
    if strict and not official:
        raise ValueError("Selecione um município do Paraná na lista do IBGE.")
    return official or text
