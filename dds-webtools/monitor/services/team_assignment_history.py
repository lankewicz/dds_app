"""Confirmed monthly assignments, independent from today's team registry.

Monthly production is aggregated: periods document changes but never invent a
daily allocation of the spreadsheet's totals. `values` is the reviewed monthly
attribution; `closingValues` is what the next month inherits.
"""
from __future__ import annotations

from calendar import monthrange
from copy import deepcopy
from datetime import date
import hashlib
import json
import re

SUBCOLLECTION = 'assignment_months'


def record_version(record) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True, default=str).encode()).hexdigest()


def validate_month(month: str) -> str:
    if not isinstance(month, str) or not re.fullmatch(r'20\d{2}-\d{2}', month):
        raise ValueError('Informe a competência no formato AAAA-MM.')
    date.fromisoformat(month + '-01')
    return month


def validate_effective_date(month: str, effective_from: str) -> str:
    validate_month(month)
    try:
        parsed = date.fromisoformat(effective_from)
    except (TypeError, ValueError) as exc:
        raise ValueError('Informe a data de início da mudança.') from exc
    if parsed.isoformat() != effective_from or effective_from[:7] != month:
        raise ValueError('A data de início deve pertencer à competência conferida.')
    return effective_from


def latest_month(ref, month: str, *, transaction=None) -> dict | None:
    """Single-field index; no scan of operational ROTALOG files."""
    from google.cloud.firestore_v1.base_query import FieldFilter
    query = (ref.collection(SUBCOLLECTION)
             .where(filter=FieldFilter('monthKey', '<=', validate_month(month)))
             .order_by('monthKey', direction='DESCENDING').limit(1))
    snapshots = list(query.stream(transaction=transaction))
    return snapshots[0].to_dict() if snapshots else None


def month_values(record: dict | None, month: str, fallback: dict) -> dict:
    if not record:
        return deepcopy(fallback)
    return deepcopy(record['values'] if record['monthKey'] == month
                    else record.get('closingValues', record['values']))


def build_month_record(*, month: str, effective_from: str, current: dict,
                       changes: dict, previous: dict | None, actor: str,
                       note: str, observation: dict, pending: bool = False) -> dict:
    validate_effective_date(month, effective_from)
    first = month + '-01'
    values = {**deepcopy(current), **deepcopy(changes)}
    if not values.get('city') or (not pending and not values.get('contract')):
        raise ValueError('Confirme cidade/base e contrato antes de salvar o mês.')
    if effective_from != first and not note.strip():
        raise ValueError('Explique a atribuição da produção mensal quando a mudança ocorrer no meio do mês.')
    # Keep every previously reviewed period when adding another change in a month.
    periods = deepcopy(previous.get('periods', [])) if previous and previous['monthKey'] == month else []
    if not periods:
        periods = [{'from': first, 'values': deepcopy(current)}]
    periods = [p for p in periods if p['from'] != effective_from]
    periods.append({'from': effective_from, 'values': deepcopy(values)})
    periods.sort(key=lambda p: p['from'])
    last_day = f'{month}-{monthrange(int(month[:4]), int(month[5:]))[1]:02d}'
    for i, period in enumerate(periods):
        period['untilExclusive'] = periods[i + 1]['from'] if i + 1 < len(periods) else None
    return {'monthKey': month, 'status': 'pending' if pending else 'confirmed', 'effectiveFrom': effective_from,
            'values': values, 'closingValues': deepcopy(periods[-1]['values']),
            'periods': periods, 'monthLastDay': last_day, 'actorEmail': actor,
            'note': note.strip(), 'observation': observation}


def production_values(values: dict) -> dict:
    """One canonical schema for the review and the BMG importer."""
    return {**values, 'cityBase': values.get('city'),
            'plate': values.get('licensePlate'),
            'members': [p['fullName'] for p in values.get('electricians', [])] or values.get('members', [])}
