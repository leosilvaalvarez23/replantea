import logging
import re

import httpx
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger("portal")
_BREVO_URL = "https://api.brevo.com/v3/smtp/email"
_FROM_RE = re.compile(r"^(.*?)\s*<(.+)>$")


def _parse_from(from_email: str) -> tuple[str, str]:
    m = _FROM_RE.match(from_email.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", from_email.strip()


class BrevoEmailBackend(BaseEmailBackend):
    """Backend de correo que usa la API transaccional de Brevo."""

    def send_messages(self, email_messages):
        api_key = getattr(settings, "BREVO_API_KEY", "")
        if not api_key:
            return 0

        sent = 0
        for msg in email_messages:
            nombre, email = _parse_from(msg.from_email or settings.DEFAULT_FROM_EMAIL)
            try:
                payload = {
                    "sender": {"email": email, "name": nombre},
                    "to": [{"email": addr} for addr in msg.to],
                    "subject": msg.subject,
                    "textContent": msg.body,
                }
                html = next((c for c, tipo in getattr(msg, "alternatives", []) if tipo == "text/html"), None)
                if html:
                    payload["htmlContent"] = html
                resp = httpx.post(
                    _BREVO_URL,
                    headers={"api-key": api_key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=15,
                )
                resp.raise_for_status()
                sent += 1
            except Exception as e:
                log.error("Brevo error enviando a %s: %s", msg.to, e)
                if not self.fail_silently:
                    raise
        return sent
