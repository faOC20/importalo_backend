import requests
import time
from typing import Optional
import phonenumbers
from phonenumbers import NumberParseException


def _digits_only(s) -> str:
    return "".join(c for c in str(s) if c.isdigit())


def _strip_trunk_zero(digits: str) -> str:
    if digits.startswith("0") and len(digits) > 10:
        return digits.lstrip("0")
    return digits


def _parse_with_cc(phone: str):
    """Parse phone assuming it has a country code indicator (+ or 00)."""
    if not phone:
        return None
    s = str(phone).strip()
    if not s:
        return None
    if s.startswith("00"):
        s = "+" + s[2:]
    if not s.startswith("+"):
        return None
    try:
        p = phonenumbers.parse(s, None)
        if phonenumbers.is_valid_number(p):
            return p
    except NumberParseException:
        return None
    return None


def normalize_phone(phone: str) -> str:
    """Returns digit-only string if phone has >=7 digits, else ''. Used as validity check."""
    d = _digits_only(phone)
    if len(d) < 7:
        return ""
    return d


def phones_match(phone1, phone2) -> bool:
    """Compare two phones across international formats with progressive strictness."""
    if not phone1 or not phone2:
        return False

    s1 = str(phone1).strip()
    s2 = str(phone2).strip()
    if not s1 or not s2:
        return False

    # Tier 1: NSN + same country code (handles CC variations when both have +)
    p1 = _parse_with_cc(s1)
    p2 = _parse_with_cc(s2)
    if p1 and p2:
        nsn1 = phonenumbers.national_significant_number(p1)
        nsn2 = phonenumbers.national_significant_number(p2)
        if nsn1 == nsn2 and p1.country_code == p2.country_code:
            return True

    # Tier 2: digit-only comparison with multi-length match
    d1 = _digits_only(s1)
    d2 = _digits_only(s2)
    if not d1 or not d2:
        return False

    d1 = _strip_trunk_zero(d1)
    d2 = _strip_trunk_zero(d2)

    if d1 == d2:
        return True

    # Last 10 digits (covers VE/MX/US/CO/AR/CL and CC variations)
    if len(d1) >= 10 and len(d2) >= 10 and d1[-10:] == d2[-10:]:
        return True

    # Last 9 digits (covers AU/ES/IT-mobile with 9-digit subscriber)
    if len(d1) >= 9 and len(d2) >= 9 and d1[-9:] == d2[-9:]:
        return True

    return False


class KommoService:
    def __init__(self, subdomain: str, access_token: str):
        self.subdomain = subdomain
        self.access_token = access_token
        self.base_url = f"https://{subdomain}.kommo.com/api/v4"
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        })

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        url = f"{self.base_url}{path}"
        resp = self.session.get(url, params=params)
        if resp.status_code == 429:
            retry_after = resp.headers.get('Retry-After', '5')
            print(f"Rate limit exceeded. Waiting {retry_after} seconds...")
            time.sleep(int(retry_after))
            resp = self.session.get(url, params=params)
        if resp.status_code >= 400:
            print(f"API Error {resp.status_code}: {resp.text}")
            return {}
        if not resp.content:
            return {}
        return resp.json()

    def _post(self, path: str, json: dict) -> dict:
        url = f"{self.base_url}{path}"
        resp = self.session.post(url, json=json)
        if resp.status_code == 429:
            retry_after = resp.headers.get('Retry-After', '5')
            print(f"Rate limit exceeded. Waiting {retry_after} seconds...")
            time.sleep(int(retry_after))
            resp = self.session.post(url, json=json)
        if resp.status_code >= 400:
            print(f"API Error {resp.status_code}: {resp.text}")
            return []
        if not resp.content:
            return []
        return resp.json()

    def _patch(self, path: str, json: dict) -> dict:
        url = f"{self.base_url}{path}"
        resp = self.session.patch(url, json=json)
        if resp.status_code >= 400:
            print(f"API Error {resp.status_code}: {resp.text}")
            return {}
        if not resp.content:
            return {}
        return resp.json()

    def search_leads_by_name(self, query: str, pipeline_id: Optional[int] = None, limit: int = 50) -> list:
        params = {"query": query, "limit": limit, "with": "contacts"}
        if pipeline_id:
            params["filter[pipeline_id]"] = pipeline_id
        try:
            data = self._get("/leads", params=params)
            if not data:
                return []
            result = data if isinstance(data, list) else data.get("_embedded", {}).get("leads", [])
            return result if result else []
        except Exception as e:
            print(f"Error searching leads: {e}")
            return []

    def get_lead_by_id(self, lead_id: int) -> Optional[dict]:
        try:
            return self._get(f"/leads/{lead_id}")
        except Exception:
            return None

    def search_contacts_by_phone(self, phone: str, pipeline_id: Optional[int] = None, limit: int = 50) -> dict:
        cleaned = "".join(c for c in str(phone) if c.isdigit())
        if len(cleaned) < 7:
            return {"leads": [], "orphan_contacts": []}
        try:
            params = {"query": cleaned, "limit": limit, "with": "leads"}
            if pipeline_id:
                params["filter[pipeline_id]"] = pipeline_id
            data = self._get("/contacts", params=params)
            if not data:
                return {"leads": [], "orphan_contacts": []}
            contacts = data if isinstance(data, list) else (data.get("_embedded", {}).get("contacts") or [])

            seen_leads: set = set()
            leads: list = []
            orphan_contacts: list = []
            for contact in contacts:
                if not self._any_phone_matches(contact.get("custom_fields_values", []), phone):
                    continue
                contact_leads = contact.get("_embedded", {}).get("leads") or []
                if contact_leads:
                    for lead in contact_leads:
                        lid = lead.get("id")
                        if lid and lid not in seen_leads:
                            seen_leads.add(lid)
                            leads.append(lead)
                else:
                    orphan_contacts.append(contact)
            return {"leads": leads, "orphan_contacts": orphan_contacts}
        except Exception as e:
            print(f"Error searching contacts by phone: {e}")
            return {"leads": [], "orphan_contacts": []}

    def _any_phone_matches(self, custom_fields: list, target: str) -> bool:
        for field in custom_fields:
            if field.get("field_code") == "PHONE":
                for v in field.get("values", []):
                    if phones_match(v.get("value", ""), target):
                        return True
        return False

    def create_contact(self, name: str, phone: str, email: Optional[str] = None) -> Optional[dict]:
        has_plus = phone.strip().startswith("+")
        cleaned = "".join(c for c in phone if c.isdigit())
        if has_plus:
            cleaned = "+" + cleaned
        else:
            cleaned = "+" + cleaned
        custom_fields_values = [
            {
                "field_code": "PHONE",
                "values": [{"value": f'{cleaned}', "enum_code": "WORK"}],
            }
        ]
        if email and str(email).strip():
            custom_fields_values.append({
                "field_code": "EMAIL",
                "values": [{"value": str(email).strip(), "enum_code": "WORK"}],
            })
        payload = [{
            "name": name,
            "custom_fields_values": custom_fields_values,
        }]
        try:
            result = self._post("/contacts", json=payload)
            if result and isinstance(result, dict):
                contacts = result.get("_embedded", {}).get("contacts", [])
                if contacts:
                    return contacts[0]
            return None
        except Exception as e:
            print(f"Error creating contact: {e}")
            return None

    def create_lead(self, name: str, pipeline_id: int, status_id: int,
                    custom_fields_values: Optional[list] = None,
                    contact_id: Optional[int] = None,
                    tags: Optional[list] = None) -> Optional[dict]:
        payload = {
            "name": name,
            "pipeline_id": pipeline_id,
            "status_id": status_id,
        }
        if custom_fields_values:
            payload["custom_fields_values"] = custom_fields_values
        if tags or contact_id:
            payload["_embedded"] = {}
            if tags:
                payload["_embedded"]["tags"] = [{"name": tag} for tag in tags]
            if contact_id:
                payload["_embedded"]["contacts"] = [{"id": contact_id}]
        try:
            result = self._post("/leads", json=[payload])
            if result and isinstance(result, dict):
                leads = result.get("_embedded", {}).get("leads", [])
                if leads:
                    return leads[0]
            return None
        except Exception as e:
            print(f"Error creating lead: {e}")
            return None
        except Exception as e:
            print(f"Error creating lead: {e}")
            return None

    def attach_contact_to_lead(self, lead_id: int, contact_id: int) -> bool:
        try:
            payload = [{
                "id": lead_id,
                "_embedded": {
                    "contacts": [{"id": contact_id}]
                }
            }]
            result = self._patch("/leads", json=payload)
            return bool(result)
        except Exception as e:
            print(f"Error attaching contact to lead: {e}")
            return False

    def get_contact_by_id(self, contact_id: int) -> Optional[dict]:
        try:
            return self._get(f"/contacts/{contact_id}")
        except Exception:
            return None
