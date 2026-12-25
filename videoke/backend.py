"""Server-side access to Supabase and Resend. Secrets never reach the browser."""

import hashlib
import logging
import os

import httpx

log = logging.getLogger("videoke")


class BackendError(Exception):
    pass


class Backend:
    def __init__(self, env=os.environ, transport: httpx.BaseTransport | None = None):
        self.env = env
        self.transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.env.get("SUPABASE_URL") and self.env.get("SUPABASE_SECRET_KEY"))

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=10, transport=self.transport)

    def _db(self, method: str, path: str, **kwargs):
        key = self.env.get("SUPABASE_SECRET_KEY", "")
        headers = {"apikey": key, "Prefer": "return=representation"}
        if key.startswith("eyJ"):  # legacy service_role keys are JWTs
            headers["Authorization"] = f"Bearer {key}"
        url = f"{self.env.get('SUPABASE_URL', '').rstrip('/')}/rest/v1/{path}"
        try:
            with self._client() as client:
                response = client.request(method, url, headers=headers, **kwargs)
                response.raise_for_status()
                return response.json() if response.content else None
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:
            log.error("Database request %s %s failed: %s", method, path, e)
            raise BackendError("The database is unavailable.") from e

    def allow(self, scope: str, ip: str, per_ip: int, total: int, window: int = 600) -> bool:
        """Per-address limit plus a project-wide cap."""
        for key, limit in ((ip, per_ip), ("*all*", total)):
            allowed = self._db(
                "POST",
                "rpc/check_rate_limit",
                json={
                    "p_scope": scope,
                    "p_key_hash": sha256(key),
                    "p_max": limit,
                    "p_window_seconds": window,
                },
            )
            if allowed is not True:
                return False
        return True

    def find_code(self, code: str) -> dict | None:
        return self._code({"code_hash": f"eq.{sha256(code)}"})

    def get_code(self, code_id: str) -> dict | None:
        return self._code({"id": f"eq.{code_id}"})

    def _code(self, where: dict) -> dict | None:
        rows = self._db(
            "GET",
            "access_codes",
            params={"select": "id,label,expires_at", "is_active": "eq.true", **where},
        )
        return rows[0] if rows else None

    def save_report(self, kind: str, title: str, description: str) -> bool:
        """Saves first, then emails. Returns True if the email was sent."""
        rows = self._db(
            "POST",
            "feedback",
            json={"report_type": kind, "title": title, "description": description},
        )
        if not rows:
            raise BackendError("The report could not be saved.")
        report = rows[0]
        try:
            sent = self._email(report, kind, title, description)
            if sent:
                self._db(
                    "PATCH",
                    "feedback",
                    params={"id": f"eq.{report['id']}"},
                    json={"email_sent": True},
                )
        except (BackendError, httpx.HTTPError) as e:
            log.error("Report %s saved, email step failed: %s", report["id"], e)
            return False
        return sent

    def _email(self, report: dict, kind: str, title: str, description: str) -> bool:
        key, sender = self.env.get("RESEND_API_KEY"), self.env.get("EMAIL_FROM")
        rows = self._db(
            "GET", "developer_settings", params={"select": "developer_email", "id": "eq.1"}
        )
        if not (key and sender and rows):
            log.warning("Email is not configured; report saved only.")
            return False
        with self._client() as client:
            response = client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "from": sender,
                    "to": [rows[0]["developer_email"]],
                    "subject": "[Pinoy Videoke] " + " ".join(title.split()),
                    "text": "PINOY VIDEOKE 3.0 - NEW USER REPORT\n\n"
                    f"Report ID: {report['id']}\nType: {kind}\nTitle: {title}\n"
                    f"Date: {report.get('created_at', '')}\n\n{description}",
                },
            )
        if not response.is_success:
            log.error("Resend error %s: %s", response.status_code, response.text)
        return response.is_success


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
