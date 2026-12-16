"""Extrai apenas campos necessários para conciliação local. Sem escrita remota."""
import json
import os
from pathlib import Path
import requests
from google.cloud.firestore_v1._helpers import decode_dict
from google.cloud.firestore_v1.types import Document

OUT = Path(__file__).resolve().parents[2] / "saida_equipes" / "pre_migracao"
URL = "https://firestore.googleapis.com/v1/projects/dds-treinamentos/databases/(default)/documents:runQuery"


def extract():
    auth = {"Authorization": "Bearer " + os.environ.pop("DDS_READ_TOKEN")}
    result = {}
    for collection, fields in {
        "dds_teams": "teamKey active city cityBase licensePlate plate contract",
        "dds_producao_mensal": "teamKey year monthNumber monthKey contract cityBase plate metrics.totalUs metrics.totalValue metrics.workDays assignmentTeamDocumentId",
        "assignment_months": "monthKey status effectiveFrom values.city values.contract values.licensePlate closingValues.city closingValues.licensePlate",
        "assignment_decisions": "monthKey effectiveFrom before.city after.city before.licensePlate after.licensePlate decision",
    }.items():
        query = {"from": [{"collectionId": collection, "allDescendants": collection.startswith("assignment_")}],
                 "select": {"fields": [{"fieldPath": f} for f in fields.split()]}}
        payload = {"structuredQuery": query}
        if "readTime" in result:
            payload["readTime"] = result["readTime"]
        r = requests.post(URL, headers=auth, json=payload, timeout=120)
        if not r.ok:
            raise RuntimeError((collection,r.status_code,r.json().get("error",{}).get("message","")[:200]))
        rows = r.json()
        result.setdefault("readTime", rows[-1]["readTime"])
        data = []
        for row in rows:
            if "document" not in row:
                continue
            doc = Document.from_json(json.dumps(row["document"]))
            path = doc.name.split("/documents/")[1]
            if collection.startswith("assignment_") and not path.startswith("dds_teams/"):
                continue
            data.append(dict(decode_dict(doc.fields, None), path=path))
        print(collection,len(data),flush=True)
        result[collection] = data
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"firestore.json").write_text(json.dumps(result,ensure_ascii=False),encoding="utf8")


if __name__ == "__main__":
    extract()
