import requests
import time
from typing import Optional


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

    def search_contacts_by_phone(self, phone: str) -> list:
        cleaned = "".join(c for c in phone if c.isdigit())
        if len(cleaned) == 11 and cleaned.startswith("1"):
            cleaned = cleaned[1:]
        if len(cleaned) < 10:
            return []
        try:
            params = {"query": cleaned, "limit": 50}
            data = self._get("/contacts", params=params)
            if not data:
                return []
            contacts = data if isinstance(data, list) else (data.get("_embedded", {}).get("contacts") or [])
            return [c for c in contacts if self._phone_match(c.get("custom_fields_values", []), cleaned)]
        except Exception as e:
            print(f"Error searching contacts by phone: {e}")
            return []

    def _phone_match(self, custom_fields: list, target: str) -> bool:
        for field in custom_fields:
            if field.get("field_code") == "PHONE":
                for val in field.get("values", []):
                    stored = "".join(c for c in val.get("value", "") if c.isdigit())
                    if len(stored) == 11 and stored.startswith("1"):
                        stored = stored[1:]
                    if stored == target or stored.endswith(target[-10:]) or target.endswith(stored[-10:]):
                        return True
        return False

    def create_contact(self, name: str, phone: str) -> Optional[dict]:
        has_plus = phone.strip().startswith("+")
        cleaned = "".join(c for c in phone if c.isdigit())
        if has_plus:
            cleaned = "+" + cleaned
        if len(cleaned.lstrip("+")) == 11 and cleaned.lstrip("+").startswith("1"):
            cleaned = "+" + cleaned.lstrip("+")[1:]
        payload = [{
            "name": name,
            "custom_fields_values": [
                {
                    "field_code": "PHONE",
                    "values": [{"value": cleaned, "enum_code": "WORK"}],
                }
            ],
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
