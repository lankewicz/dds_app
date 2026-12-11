"""Canonical plate formats accepted by team forms and monthly confirmations."""
import re


def normalize_plate(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('Informe uma placa brasileira válida.')
    raw = re.sub(r'[\s-]+', '', value).upper()
    if not raw:
        return ''
    if re.fullmatch(r'[A-Z]{3}\d{4}', raw):
        return raw[:3] + '-' + raw[3:]
    if re.fullmatch(r'[A-Z]{3}\d[A-Z]\d{2}', raw):
        return raw
    raise ValueError('Placa inválida. Use ABC-1234 ou ABC1D23.')
