"""Bind a review opened from an import to the month and teams in that file."""
import os
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


def _serializer():
    secret = os.getenv('APP_SECRET_KEY', '').strip()
    if not secret:
        raise RuntimeError('Assinatura da conferência indisponível.')
    return URLSafeTimedSerializer(secret, salt='team-import-context-v1')


def issue_context(analysis: dict, file_digest: str) -> str:
    return _serializer().dumps({'monthKey': analysis['detectedCompetencia']['monthKey'],
        'fileName': analysis['fileName'], 'fileDigest': file_digest,
        'teams': [item['teamKey'].upper() for item in analysis['reviewTeams']]})


def read_context(token: str, team_key: str, month: str | None) -> dict:
    try:
        context = _serializer().loads(token, max_age=28800)
    except (BadSignature, SignatureExpired) as exc:
        raise ValueError('A análise do arquivo expirou ou é inválida. Analise o arquivo novamente.') from exc
    if team_key.upper() not in context['teams']:
        raise ValueError('Esta equipe não consta no arquivo analisado.')
    if month and month != context['monthKey']:
        raise ValueError('A competência deve ser a identificada no arquivo importado.')
    return {k: context[k] for k in ('monthKey', 'fileName', 'fileDigest')}
