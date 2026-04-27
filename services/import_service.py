import unicodedata
import time
from datetime import datetime
from typing import Optional
from thefuzz import fuzz
from services.kommo_service import KommoService


def normalize_name(name: str) -> str:
    if not name:
        return ""
    name = str(name).strip().lower()
    name = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode("ascii")
    name = "".join(c for c in name if c.isalnum() or c.isspace())
    name = " ".join(name.split())
    return name


def fuzzy_match_names(name1: str, name2: str, threshold: int = 85) -> bool:
    n1 = normalize_name(name1)
    n2 = normalize_name(name2)
    if not n1 or not n2:
        return False
    ratio = fuzz.ratio(n1, n2)
    if ratio >= threshold:
        return True
    tokens1 = set(n1.split())
    tokens2 = set(n2.split())
    if tokens1 & tokens2:
        partial = fuzz.partial_ratio(n1, n2)
        if partial >= threshold:
            return True
    return False


def find_existing_lead(row: dict, column_map: dict, kommo: KommoService, pipeline_id: int) -> dict:
    lead_name = row.get("Lead Name", "")
    if not lead_name:
        return {"found": False, "lead_id": None, "lead_name": lead_name, "kommo_name": ""}

    results = kommo.search_leads_by_name(lead_name, pipeline_id=pipeline_id, limit=50)
    for lead in results:
        kommo_name = lead.get("name", "")
        if fuzzy_match_names(lead_name, kommo_name):
            return {
                "found": True,
                "lead_id": lead.get("id"),
                "lead_name": lead_name,
                "kommo_name": kommo_name,
            }
        for cf in lead.get("custom_fields_values") or []:
            if cf.get("values"):
                for v in cf["values"]:
                    val = v.get("value", "")
                    if val and fuzzy_match_names(lead_name, val):
                        return {
                            "found": True,
                            "lead_id": lead.get("id"),
                            "lead_name": lead_name,
                            "kommo_name": kommo_name,
                        }

    return {"found": False, "lead_id": None, "lead_name": lead_name, "kommo_name": ""}


def analyze_rows(rows: list, column_map: dict, subdomain: str, token: str, pipeline_id: int) -> list:
    kommo = KommoService(subdomain, token)
    results = []
    for i, row in enumerate(rows):
        match = find_existing_lead(row, column_map, kommo, pipeline_id)
        results.append({
            "found": match["found"],
            "lead_id": match["lead_id"],
            "lead_name": match["lead_name"],
            "kommo_name": match["kommo_name"],
            "row": row,
        })
        if i < len(rows) - 1:
            time.sleep(0.5)
    return results


def create_new_contact(lead_name: str, phone: str, kommo: KommoService) -> Optional[int]:
    if not lead_name or not phone:
        return None

    name_parts = str(lead_name).strip().split()
    contact_name = name_parts[0] if name_parts else str(lead_name)

    contact = kommo.create_contact(contact_name, str(phone))
    if contact:
        return contact.get("id")
    return None

    name_parts = str(lead_name).strip().split()
    contact_name = name_parts[0] if name_parts else str(lead_name)

    contact = kommo.create_contact(contact_name, str(phone))
    if contact:
        return contact.get("id")
    return None


def build_custom_fields(row: dict, column_map: dict) -> list:
    cfvs = []
    for col_name, field_id in column_map.items():
        if col_name in ("Lead Name", "Phone Number"):
            continue
        value = row.get(col_name, "")
        if value is None or str(value).strip() == "":
            continue
        cfvs.append({
            "field_id": int(field_id),
            "values": [{"value": str(value)}],
        })
    return cfvs


def confirm_import(rows: list, column_map: dict, subdomain: str, token: str,
                   pipeline_id: int, status_id: int) -> list:
    kommo = KommoService(subdomain, token)
    results = []

    today = datetime.now().strftime("%d/%m/%Y")
    new_tag = f"New-{today}"

    for item in rows:
        row = item["row"]
        if item["found"]:
            results.append({
                "status": "skipped",
                "lead_name": item["lead_name"],
                "reason": "Lead already exists",
            })
            continue

        lead_name = row.get("Lead Name", "").strip()
        phone = row.get("Phone Number", "").strip()

        if not lead_name:
            results.append({
                "status": "error",
                "lead_name": "",
                "reason": "Missing Lead Name",
            })
            continue

        contact_id = create_new_contact(lead_name, phone, kommo)

        cfvs = build_custom_fields(row, column_map)

        lead = kommo.create_lead(
            name=lead_name,
            pipeline_id=pipeline_id,
            status_id=status_id,
            custom_fields_values=cfvs if cfvs else None,
            contact_id=contact_id,
            tags=[new_tag]
        )

        if lead:
            results.append({
                "status": "created",
                "lead_name": lead_name,
                "lead_id": lead.get("id"),
            })
        else:
            results.append({
                "status": "error",
                "lead_name": lead_name,
                "reason": "Failed to create lead in Kommo",
            })

    return results
