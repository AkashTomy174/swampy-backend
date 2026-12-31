"""Sends Django's emails through Resend's HTTPS API, because Railway blocks SMTP on its smaller plans."""
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class EmailBackend(BaseEmailBackend):
    # ponytail: plain text only, no attachments, cc or bcc; add them here when an email needs one.
    def send_messages(self, messages):
        for m in messages:
            body = {'from': m.from_email, 'to': m.to, 'subject': m.subject, 'text': m.body}
            req = Request('https://api.resend.com/emails', json.dumps(body).encode(), {
                'Authorization': f'Bearer {settings.RESEND_API_KEY}',
                'Content-Type': 'application/json',
                'User-Agent': 'saamvy-api/1.0',  # Resend refuses requests without one
            })
            try:
                urlopen(req, timeout=10).close()
            except HTTPError as e:
                raise OSError(f'Resend answered {e.code}: {e.read(500).decode(errors="replace")}') from e
        return len(messages)
