#!/usr/bin/env python3
"""Laptop-only human-approved sender; never included in the cloud image.

AI attribution: Codex, November 6 2026. Gmail REST reference:
https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send
"""
import argparse
import base64
from contextlib import closing
from dataclasses import dataclass
from email.message import EmailMessage
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import time
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT.parents[1] / 'work/private'
SENDER_SCOPES = {'https://www.googleapis.com/auth/gmail.send',
                 'https://www.googleapis.com/auth/gmail.metadata'}
ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z")


@dataclass(frozen=True)
class Draft:
    to: tuple
    subject: str
    body: str

    @classmethod
    def load(cls, value, allowlist):
        if not isinstance(value, dict) or set(value) != {'to', 'subject', 'body'}:
            raise ValueError('Draft must contain only to, subject, and body; Cc/Bcc/attachments are unsupported')
        recipients = value['to']
        if not isinstance(recipients, list) or not 1 <= len(recipients) <= 3:
            raise ValueError('Provide 1–3 explicit recipients')
        clean = []
        for address in recipients:
            if not isinstance(address, str) or not ADDRESS.fullmatch(address):
                raise ValueError('Each recipient must be one plain email address')
            address = address.lower()
            if address not in {x.lower() for x in allowlist}:
                raise PermissionError('Recipient is outside the operator allowlist')
            clean.append(address)
        subject, body = value['subject'], value['body']
        if not isinstance(subject, str) or not 1 <= len(subject) <= 200 or any(unicodedata.category(c) in {'Cc', 'Cf'} for c in subject):
            raise ValueError('Subject must be a single line, 1–200 characters')
        if not isinstance(body, str) or not 1 <= len(body) <= 10000 or any(unicodedata.category(c) in {'Cc', 'Cf'} and c not in '\n\t' for c in body):
            raise ValueError('Body must be 1–10000 plain-text characters')
        return cls(tuple(sorted(set(clean))), subject, body)

    def digest(self):
        return hashlib.sha256(json.dumps({'to': self.to, 'subject': self.subject, 'body': self.body},
                                        sort_keys=True, ensure_ascii=True).encode()).hexdigest()

    def raw(self, sender):
        message = EmailMessage()
        message['From'], message['To'], message['Subject'] = sender, ', '.join(self.to), self.subject
        message.set_content(self.body)
        return base64.urlsafe_b64encode(message.as_bytes()).decode()


def approve_and_send(draft, allowlist, sender, ledger_path, transport, *, tty, read=input,
                     clock=time.monotonic, challenge_factory=lambda: secrets.token_hex(4)):
    """One fresh human review per send; no reusable approval flag or HTTP approval API."""
    # Revalidate the immutable draft at the boundary, before any network call.
    checked = Draft.load({'to': list(draft.to), 'subject': draft.subject, 'body': draft.body}, allowlist)
    if not tty:
        raise PermissionError('Approval requires the operator to run this in a local interactive Terminal')
    digest = checked.digest()
    print('\nTO:', ', '.join(checked.to))
    print('SUBJECT:', checked.subject)
    print('\n' + checked.body)
    print('\nDRAFT SHA256:', digest)
    challenge = 'SEND ' + challenge_factory() + ' ' + digest[:12]
    began = clock()
    answer = read('Review the exact message above. To send, type ' + challenge + ': ')
    if clock() - began > 300 or not hmac.compare_digest(answer, challenge):
        raise PermissionError('Approval declined or expired; no send attempted')
    # Claim BEFORE network send. An ambiguous timeout stays blocked for review;
    # no automatic retries that might deliver the same message twice.
    Path(ledger_path).touch(mode=0o600, exist_ok=True)
    Path(ledger_path).chmod(0o600)
    with closing(sqlite3.connect(ledger_path)) as ledger:
        ledger.execute('CREATE TABLE IF NOT EXISTS sends (digest TEXT PRIMARY KEY, status TEXT, message_id TEXT)')
        try:
            ledger.execute('INSERT INTO sends VALUES (?, ?, ?)', (digest, 'attempted', None))
            ledger.commit()
        except sqlite3.IntegrityError:
            raise PermissionError('This exact draft was already attempted; inspect the mailbox before any retry')
        result = transport(checked, sender)
        message_id = result.get('id')
        if not message_id:
            raise RuntimeError('No message ID returned; inspect the mailbox before any retry')
        ledger.execute('UPDATE sends SET status=?, message_id=? WHERE digest=?', ('sent', message_id, digest))
        ledger.commit()
        return {'draft_sha256': digest, 'status': 'sent', 'message_id': message_id}


def gmail_transport(draft, sender):
    # This credential exists only on the human operator's laptop.
    credentials = json.loads((PRIVATE / 'google-send.json').read_text())
    readonly = json.loads((PRIVATE / 'google-readonly.json').read_text())
    if set(credentials.get('scopes', [])) != SENDER_SCOPES or credentials['client_id'] == readonly['client_id']:
        raise PermissionError('Expected separate sender client with exact sender scopes')
    fields = {key: credentials[key] for key in ('client_id', 'client_secret', 'refresh_token')}
    fields['grant_type'] = 'refresh_token'
    with urlopen(Request('https://oauth2.googleapis.com/token', data=urlencode(fields).encode(),
                         headers={'Content-Type': 'application/x-www-form-urlencoded'}), timeout=30) as response:
        access = json.load(response)
    granted = set(access.get('scope', '').split())
    if granted and granted != SENDER_SCOPES:
        raise PermissionError('Refreshed sender token has unexpected scopes')
    token = access['access_token']
    headers = {'Authorization': 'Bearer ' + token}
    with urlopen(Request('https://gmail.googleapis.com/gmail/v1/users/me/profile', headers=headers), timeout=30) as response:
        profile = json.load(response)
    if profile['emailAddress'].lower() != sender.lower():
        raise PermissionError('Sender account mismatch')
    headers['Content-Type'] = 'application/json'
    with urlopen(Request('https://gmail.googleapis.com/gmail/v1/users/me/messages/send',
                         data=json.dumps({'raw': draft.raw(sender)}).encode(), headers=headers), timeout=30) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('draft_json', type=Path)
    args = parser.parse_args()
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise PermissionError('Run manually in an interactive Terminal; piped approval is refused')
        meta = json.loads((PRIVATE / 'google-integration.json').read_text())
        allowlist = json.loads((PRIVATE / 'email-allowlist.json').read_text())
        draft = Draft.load(json.loads(args.draft_json.read_text()), allowlist)
        if not (PRIVATE / 'google-send.json').exists():
            raise PermissionError('Sender authorization is not configured; sending remains disabled')
        result = approve_and_send(draft, allowlist, meta['test_account'], PRIVATE / 'email-send-ledger.sqlite',
                                  gmail_transport, tty=True)
        print(json.dumps(result))
    except PermissionError as error:
        print('PermissionError: ' + str(error))
        raise SystemExit(1)
    except Exception as error:
        # Never print credential/HTTP bodies. An attempted-send timeout is ambiguous.
        print(type(error).__name__ + ': Send not confirmed. No automatic retry. Review the gate configuration and mailbox.')
        raise SystemExit(1)


if __name__ == '__main__':
    main()
