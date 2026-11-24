"""Cadastro manual de equipe, com criação exclusiva e auditoria atômica."""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid

from google.cloud import firestore
from services.firestore_client import db
from services.teams_service import (
    get_team, clear_teams_cache, _read_equipment_map, _resolve_equipment_for_save,
)


class TeamAlreadyExists(ValueError):
    pass


def prepare_team(payload: dict) -> dict:
    empresa = str(payload.get('empresa') or '').strip()
    if empresa.casefold() != os.getenv('ROTALOG_EMPRESA', 'ChicoEletro').casefold():
        raise ValueError('Empresa sem cadastro manual configurado.')
    team = dict(payload.get('team') or {})
    key = str(team.get('teamKey') or '').strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{1,39}', key):
        raise ValueError('Informe um código de equipe com 2 a 40 letras, números, hífen ou sublinhado.')
    name = str(team.get('displayName') or key).strip()
    if not name or len(name) > 120:
        raise ValueError('Nome da equipe inválido.')
    allowed_types = {'STC', 'STC_CESTO', 'EP', 'LINHA_VIVA', 'ROCADA', 'CONSTRUCAO'}
    if team.get('teamType') and team['teamType'] not in allowed_types:
        raise ValueError('Tipo de equipe inválido.')
    electricians = []
    for person in payload.get('electricians') or []:
        full_name = str(person.get('fullName') or '').strip()
        registration = str(person.get('registration') or '').strip()
        if not full_name and not registration:
            continue
        if not full_name or len(full_name) > 200 or len(registration) > 40:
            raise ValueError('Confira o nome e a matrícula dos eletricistas.')
        electricians.append({'fullName': full_name, 'registration': registration})
    members = [p['fullName'] for p in electricians] if electricians else [str(m).strip() for m in team.get('members', []) if str(m).strip()]
    if len(members) > 20 or any(len(name) > 200 for name in members) or len({name.casefold() for name in members}) != len(members):
        raise ValueError('Confira os integrantes: nomes duplicados ou inválidos.')
    registrations = [person['registration'] for person in electricians if person['registration']]
    if len(set(registrations)) != len(registrations):
        raise ValueError('Há matrículas repetidas na equipe.')
    incoming = _read_equipment_map(team)
    for equipment in incoming.values():
        equipment['changeReason'] = 'Cadastro manual de equipe'
    equipment = _resolve_equipment_for_save(_read_equipment_map({}), incoming)
    result = {key: team[key] for key in ('contract', 'agency', 'city', 'tracker', 'licensePlate', 'vehicleBlock', 'insurance') if team.get(key) is not None}
    result = {key: str(value).strip() for key, value in result.items()}
    result.update({'teamKey': key, 'displayName': name, 'members': members, 'electricians': electricians,
                   'active': bool(team.get('active', True)), 'teamType': team.get('teamType'),
                   'equipment': equipment, 'tablet': equipment['tablet']['summary'] or None,
                   'cameraCopel': equipment['cameraCopel']['summary'] or None,
                   'cameraVeicular': equipment['cameraVeicular']['summary'] or None,
                   'coringas': [], 'empresa': empresa})
    schedule = team.get('workSchedule')
    if isinstance(schedule, dict):
        result['workSchedule'] = schedule
    elif schedule:
        result['workScheduleNote'] = str(schedule).strip()
    vehicle = str(payload.get('vehicleCode') or '').strip().upper()
    if vehicle:
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{1,39}', vehicle):
            raise ValueError('Código de veículo inválido.')
        result['vehicleCode'] = vehicle
    return result


def create_team(payload: dict, actor: str) -> dict:
    request_id = str(uuid.UUID(str(payload.get('requestId') or '')))
    prepared = prepare_team(payload)
    key = prepared['teamKey']
    digest_payload = {k: v for k, v in prepared.items() if k != 'equipment'}
    digest_payload['equipment'] = payload['team'].get('equipment') or {}
    digest = hashlib.sha256(json.dumps(digest_payload, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    # Compatibilidade com documentos antigos que tenham diferenças de maiúsculas.
    existing = get_team(key)
    if existing and (existing.get('creationRequestId') != request_id or existing.get('creationDigest') != digest or existing.get('createdByEmail') != actor):
        raise TeamAlreadyExists('Já existe uma equipe com esse código. Use Editar manualmente ou Atualizar com Orange Pi.')
    ref = db.collection('dds_teams').document(key)
    trash_ref = db.collection('monitor/trash/dds_teams').document(key)

    @firestore.transactional
    def commit(transaction):
        current = ref.get(transaction=transaction)
        trash = trash_ref.get(transaction=transaction)
        if current.exists:
            data = current.to_dict() or {}
            if data.get('creationRequestId') == request_id and data.get('creationDigest') == digest and data.get('createdByEmail') == actor:
                return {'ok': True, 'alreadyCreated': True, 'teamKey': key}
            raise TeamAlreadyExists('Já existe uma equipe com esse código. Nenhum dado existente foi alterado.')
        if trash.exists:
            raise TeamAlreadyExists('Este código está na lixeira. Restaure a equipe existente antes de reutilizá-lo.')
        created = {**prepared, 'teamId': 'DDS-' + uuid.uuid4().hex.upper(), 'creationRequestId': request_id,
                   'creationDigest': digest, 'createdByEmail': actor, 'createdAt': firestore.SERVER_TIMESTAMP,
                   'updatedAt': firestore.SERVER_TIMESTAMP, 'updatedByEmail': actor, 'origin': 'manual_catalog'}
        transaction.create(ref, created)
        transaction.set(ref.collection('history').document(request_id), {
            'action': 'CREATE', 'beforeMembers': [], 'afterMembers': prepared['members'],
            'changedByEmail': actor, 'changedByName': actor, 'changedAt': firestore.SERVER_TIMESTAMP,
            'origin': 'manual_catalog', 'after': prepared})
        return {'ok': True, 'teamKey': key}
    result = commit(db.transaction())
    clear_teams_cache()
    return result
