# -----------------------------------------------------------------------------
# Arquivo : routes/team_form_routes.py
# Objetivo: Expor o GET/PUT do formulário combinado da equipe.
# -----------------------------------------------------------------------------

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder

from schemas.team_form_schema import TeamFormPayload, TeamBasePayload
from services.team_form_service import get_team_form_data, save_team_form_data


router = APIRouter()


class OrangeReviewPayload(BaseModel):
    reviewToken: str = Field(min_length=1, max_length=60000)
    changes: dict = Field(default_factory=dict)
    effectiveFrom: str | None = None
    note: str = Field(default='', max_length=2000)
    decision: str = 'confirmed'


class ManualElectrician(BaseModel):
    fullName: str = Field(default='', max_length=200)
    registration: str = Field(default='', max_length=40)


class ManualTeamPayload(BaseModel):
    requestId: str = Field(min_length=36, max_length=36)
    empresa: str = Field(min_length=1, max_length=120)
    team: TeamBasePayload
    electricians: list[ManualElectrician] = Field(default_factory=list, max_length=20)
    vehicleCode: str | None = Field(default=None, max_length=40)


@router.post('/api/teams/catalog')
def create_manual_team(payload: ManualTeamPayload, request: Request):
    from services.team_catalog_create import TeamAlreadyExists, create_team
    actor = getattr(request.state, 'portal_user', None) or {}
    if not actor.get('email'):
        raise HTTPException(status_code=401, detail='Sessão de usuário necessária.')
    try:
        return create_team(payload.model_dump(), actor['email'])
    except TeamAlreadyExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        from google.api_core.exceptions import AlreadyExists
        if isinstance(exc, AlreadyExists):
            raise HTTPException(status_code=409, detail='Este código de equipe já está cadastrado.') from exc
        import logging
        logging.getLogger(__name__).warning('Falha ao cadastrar equipe: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Não foi possível confirmar o cadastro. Tente novamente com o mesmo formulário.') from exc


@router.get('/api/teams/{team_key}/orange-review')
def read_orange_review(team_key: str, empresa: str = Query(...), month: str | None = Query(None),
                       importContext: str | None = Query(None, max_length=12000)):
    from services.team_orange_review import create_review
    try:
        return JSONResponse(jsonable_encoder(create_review(team_key.strip(), empresa.strip(), month, importContext)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Falha na leitura da comparação Orange: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Não foi possível consultar os dados do Orange Pi. O cadastro foi preservado.') from exc


@router.post('/api/teams/orange-review')
def update_orange_review(payload: OrangeReviewPayload, request: Request):
    from services.team_orange_review import ReviewConflict, save_review
    actor = getattr(request.state, 'portal_user', None) or {}
    if not actor.get('email'):
        raise HTTPException(status_code=401, detail='Sessão de usuário necessária.')
    try:
        return save_review(payload.reviewToken, payload.changes, actor['email'],
                           effective_from=payload.effectiveFrom, note=payload.note, decision=payload.decision)
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Falha ao salvar revisão Orange: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Não foi possível confirmar o salvamento. Tente novamente com a mesma revisão.') from exc


@router.get("/api/teams/catalog")
def read_team_catalog():
    """Cadastro compartilhado já utilizado pelo formulário de equipes do monitor."""
    from services.teams_service import list_teams_map

    fields = ("teamKey", "displayName", "active", "members", "teamType", "contract",
              "agency", "city", "workSchedule", "workScheduleNote", "tracker", "licensePlate", "vehicleBlock", "insurance", "vehicleCode", "equipment")
    teams = list_teams_map()
    items = [{key: team.get(key) for key in fields} for team in teams.values()]
    items.sort(key=lambda item: str(item.get("teamKey") or "").upper())
    return JSONResponse(jsonable_encoder({"items": items}))


@router.get('/api/teams/{team_key}/history')
def read_team_history(team_key: str, cursor: str | None = Query(None, max_length=200),
                      limit: int = Query(30, ge=1, le=100)):
    from services.team_history_service import read_history
    try:
        return JSONResponse(jsonable_encoder(read_history(team_key.strip(), cursor, limit)), headers={'Cache-Control': 'no-store'})
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Falha no histórico da equipe: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Não foi possível consultar o histórico. Tente novamente.') from exc


@router.get('/api/teams/{team_key}/history/rotalog')
def read_team_rtl_history(team_key: str, start: str = Query(..., pattern=r'^\d{4}-\d{2}-\d{2}$'),
                          end: str = Query(..., pattern=r'^\d{4}-\d{2}-\d{2}$')):
    from services.team_history_service import read_rtl_history
    try:
        return JSONResponse(jsonable_encoder(read_rtl_history(team_key.strip(), start, end)), headers={'Cache-Control': 'no-store'})
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Falha no histórico RTL: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Fonte RTL indisponível. As atualizações confirmadas continuam disponíveis na outra aba.') from exc


@router.get("/api/teams/{team_key}/details")
def read_team_details(
    team_key: str,
    empresa: str = Query(...),
):
    team_key = team_key.strip()
    empresa = empresa.strip()
    if not team_key:
        raise HTTPException(status_code=400, detail="teamKey é obrigatório.")
    if not empresa:
        raise HTTPException(status_code=400, detail="empresa é obrigatória.")
    return JSONResponse(jsonable_encoder(get_team_form_data(empresa, team_key)))


@router.get("/api/team-form")
def read_team_form(
    empresa: str = Query(...),
    teamKey: str = Query(...),
):
    team_key = teamKey.strip()
    empresa = empresa.strip()
    if not team_key:
        raise HTTPException(status_code=400, detail="teamKey é obrigatório.")
    if not empresa:
        raise HTTPException(status_code=400, detail="empresa é obrigatória.")
    return JSONResponse(jsonable_encoder(get_team_form_data(empresa, team_key)))


@router.put("/api/team-form")
def update_team_form(payload: TeamFormPayload):
    try:
        data = save_team_form_data(payload.model_dump())
        return JSONResponse(jsonable_encoder(data))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
