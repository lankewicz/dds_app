"""Transferências de cidade sem rateio dos totais mensais."""
from produtividade.services.city_names import canonical_city
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo

from monitor.services.team_assignment_history import (
    SUBCOLLECTION, build_month_record, month_values, record_version, validate_effective_date,
)


def today():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()


def plan(records, production, registry, day, city=None, allocation=None, actor=None):
    month = day[:7]
    validate_effective_date(month, day)
    if day > today():
        raise ValueError("Informe uma data até hoje.")
    previous = max((r for k, r in records.items() if k <= month),
                   key=lambda r: r["monthKey"], default=None)
    current = month_values(previous, month, registry)
    exact = records.get(month, {})
    periods = exact.get("periods") or []
    if city is not None and any(p["from"] >= day and p["from"] != month + "-01" for p in periods):
        raise ValueError("Já há uma alteração nessa data ou depois dela no mesmo mês. Confira o histórico.")
    if periods:
        current = deepcopy(next((p["values"] for p in reversed(periods) if p["from"] <= day), current))
    elif not exact and month in production:
        doc = production[month]
        current["city"] = doc.get("cityBase") or (current.get("city") if previous else "")
        current["contract"] = doc.get("contract") or current.get("contract")
    old = canonical_city(current.get("city"))
    if city is None:
        return old
    city = canonical_city(city, strict=True)
    if not city or city.casefold() in (old.casefold(), "sem localização"):
        raise ValueError("Informe uma cidade diferente da origem.")
    if not old or day.endswith("-01"):
        allocation = "new"
    if allocation not in ("old", "new"):
        raise ValueError("Escolha a cidade que receberá a produção mensal.")
    credited = old if allocation == "old" else city
    note = (f"Transferência de {old} para {city}. Produção do mês em {credited}."
            if old else f"Primeira localização em {city}. Produção do mês em {credited}.")
    pending = not current.get("contract") or (previous or {}).get("status") != "confirmed"
    record = build_month_record(month=month, effective_from=day, current=current,
                                changes={"city": city}, previous=previous, actor=actor,
                                note=note, observation={}, pending=pending)
    record["values"]["city"] = credited
    # Uma transferência não substitui a conferência da composição exigida na importação.
    record["baseTransfer"] = day
    updates = {month: {**exact, **record}}
    cities = {month: credited}
    for key in sorted(set(records) | set(production)):
        if key <= month:
            continue
        later = records.get(key)
        if later:
            values = [later["values"], later.get("closingValues") or later["values"]]
            values.extend(p["values"] for p in later.get("periods", []))
            if later.get("baseTransfer", "")[:7] == key or any(
                    canonical_city(v.get("city")).casefold() != old.casefold() for v in values):
                break
            changed = deepcopy(later)
            for v in [changed["values"], changed.get("closingValues") or changed["values"],
                      *(p["values"] for p in changed.get("periods", []))]:
                v["city"] = city
            updates[key] = changed
        elif canonical_city(production[key].get("cityBase") or old).casefold() != old.casefold():
            break
        cities[key] = city
    else:
        return updates, cities, True
    # Não reescreva a competência seguinte. Complete o cadastro vazio apenas
    # quando a última base conhecida confirmar a mesma cidade.
    latest = max(set(records) | set(production))
    last = records.get(latest, {})
    closing = last.get("closingValues") or last.get("values") or {}
    last_city = closing.get("city") or production.get(latest, {}).get("cityBase") or ""
    return updates, cities, not registry.get("city") and canonical_city(last_city).casefold() == city.casefold()


def transfer(key, day, *, city=None, allocation=None, version=None, actor=None):
    from google.cloud import firestore
    from services.teams_service import get_team, clear_teams_cache
    from services.team_orange_review import current_values
    from monitor.services.firestore_client import db
    from produtividade.services.productivity_service import TARGET_COLLECTION

    if city is not None:
        city = canonical_city(city, strict=True)
    team = get_team(key)
    if not team:
        raise ValueError("Equipe não encontrada no cadastro.")
    ref = db.collection("dds_teams").document(team["teamKey"])

    @firestore.transactional
    def run(tx):
        snap = ref.get(transaction=tx)
        if not snap.exists:
            raise ValueError("Cadastro indisponível.")
        registry = current_values(snap.to_dict())
        records = {d.id: d.to_dict() for d in ref.collection(SUBCOLLECTION).stream(transaction=tx)}
        docs = list(db.collection(TARGET_COLLECTION).where("teamKey", "==", key).stream(transaction=tx))
        production = {d.to_dict()["monthKey"].replace("_", "-"): d.to_dict() for d in docs}
        stamp = record_version([snap.update_time, records, sorted((d.id, d.update_time) for d in docs)])
        origin = plan(records, production, registry, day)
        if city is None:
            return dict(origin=origin, version=stamp, city=canonical_city(registry["city"]), plate=registry["licensePlate"],
                        members=[p["fullName"] for p in registry["electricians"]], today=today())
        if version != stamp:
            raise ValueError("Cadastro ou produção alterados. Reabra a equipe para conferir.")
        updates, cities, active = plan(records, production, registry, day, city, allocation, actor)
        month = day[:7]
        record = updates[month]
        record["confirmedAt"] = firestore.SERVER_TIMESTAMP
        for mk, value in updates.items():
            tx.set(ref.collection(SUBCOLLECTION).document(mk), value)
        for doc in docs:
            data = doc.to_dict()
            mk = data["monthKey"].replace("_", "-")
            if mk in cities:
                patch = {"cityBase": cities[mk]}
                if mk in updates:
                    patch["assignmentSnapshot"] = updates[mk]
                tx.update(doc.reference, patch)
        patch = {"assignmentReviewedAt": firestore.SERVER_TIMESTAMP}
        if active:
            patch.update(city=city, cityBase=city)
        tx.update(ref, patch)
        tx.set(ref.collection("assignment_decisions").document(), {
            "before": {"city": origin}, "after": {"city": city}, "decision": "confirmed",
            "actorEmail": actor, "effectiveFrom": day, "monthKey": month,
            "note": record["note"], "decidedAt": firestore.SERVER_TIMESTAMP})
        return {"ok": True, "message": record["note"]}

    result = run(db.transaction())
    if city is not None:
        clear_teams_cache()
    return result
