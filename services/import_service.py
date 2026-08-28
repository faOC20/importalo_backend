import time
from datetime import datetime
from typing import Optional
from services.kommo_service import KommoService, normalize_phone


def find_existing_lead(row: dict, column_map: dict, kommo: KommoService, pipeline_id: int) -> dict:
    lead_name = str(row.get("Lead Name", "")).strip()
    phone = str(row.get("Phone Number", "")).strip()
    empty = {
        "found": False,
        "lead_id": None,
        "existing_contact_id": None,
        "lead_name": lead_name,
        "kommo_name": "",
        "kommo_phone": "",
    }
    if not phone or not normalize_phone(phone):
        return empty

    result = kommo.search_contacts_by_phone(phone, pipeline_id=pipeline_id)
    leads = result.get("leads", [])
    orphan_contacts = result.get("orphan_contacts", [])

    if leads:
        lead = leads[0]
        return {
            "found": True,
            "lead_id": lead.get("id"),
            "existing_contact_id": None,
            "lead_name": lead_name,
            "kommo_name": lead.get("name", ""),
            "kommo_phone": phone,
        }

    if orphan_contacts:
        contact = orphan_contacts[0]
        return {
            "found": True,
            "lead_id": None,
            "existing_contact_id": contact.get("id"),
            "lead_name": lead_name,
            "kommo_name": contact.get("name", ""),
            "kommo_phone": phone,
        }

    return empty


def analyze_rows(rows: list, column_map: dict, subdomain: str, token: str, pipeline_id: int) -> list:
    kommo = KommoService(subdomain, token)
    results = []
    for i, row in enumerate(rows):
        match = find_existing_lead(row, column_map, kommo, pipeline_id)
        results.append({
            "found": match["found"],
            "lead_id": match["lead_id"],
            "existing_contact_id": match["existing_contact_id"],
            "lead_name": match["lead_name"],
            "kommo_name": match["kommo_name"],
            "kommo_phone": match["kommo_phone"],
            "row": row,
        })
        if i < len(rows) - 1:
            time.sleep(0.5)
    return results


def create_new_contact(lead_name: str, phone: str, kommo: KommoService, email: Optional[str] = None) -> Optional[int]:
    if not lead_name or not phone:
        return None

    name_parts = str(lead_name).strip().split()
    contact_name = name_parts[0] if name_parts else str(lead_name)

    contact = kommo.create_contact(contact_name, str(phone), email=email)
    if contact:
        return contact.get("id")
    return None


def build_custom_fields(row: dict, column_map: dict) -> list:
    cfvs = []
    for col_name, field_id in column_map.items():
        if col_name in ("Lead Name", "Phone Number", "Work email"):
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
        if item["found"] and item.get("lead_id"):
            results.append({
                "status": "skipped",
                "lead_name": item["lead_name"],
                "reason": "Lead already exists",
            })
            continue

        lead_name = row.get("Lead Name", "").strip()
        phone = row.get("Phone Number", "").strip()
        email = row.get("Work email", "").strip()

        if not lead_name:
            results.append({
                "status": "error",
                "lead_name": "",
                "reason": "Missing Lead Name",
            })
            continue

        existing_contact_id = item.get("existing_contact_id")
        if existing_contact_id:
            contact_id = existing_contact_id
        else:
            contact_id = create_new_contact(lead_name, phone, kommo, email=email)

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
                "reused_contact": bool(existing_contact_id),
            })
        else:
            results.append({
                "status": "error",
                "lead_name": lead_name,
                "reason": "Failed to create lead in Kommo",
            })

    return results