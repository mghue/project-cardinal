#!/usr/bin/env python3
"""Authorize only the dedicated assignment mailbox/calendar, without printing tokens.

AI attribution: initially drafted using Codex, November 6, 2026.
Adapted from https://developers.google.com/workspace/gmail/api/quickstart/python
and https://developers.google.com/workspace/calendar/api/quickstart/python --
use the supported installed-app browser flow, with narrower read-only scopes,
account checks, calendar selection, and private credential storage.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/calendar.events.readonly',
    'https://www.googleapis.com/auth/calendar.calendarlist.readonly',
]
SENDER_SCOPES = ['https://www.googleapis.com/auth/gmail.send',
                 'https://www.googleapis.com/auth/gmail.metadata']
ROOT = Path(__file__).resolve().parents[1]
PRIVATE = Path(os.environ.get('A3_WORK_DIR', str(ROOT.parents[1] / 'work'))).expanduser().resolve() / 'private'


def save_private(path, data):
    PRIVATE.mkdir(parents=True, exist_ok=True)
    PRIVATE.chmod(0o700)
    with tempfile.NamedTemporaryFile(mode='w', dir=PRIVATE, delete=False) as out:
        temporary = Path(out.name)
        os.chmod(temporary, 0o600)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temporary, path)


def canonical_gmail(address):
    local, _, domain = address.strip().lower().partition('@')
    if domain in {'gmail.com', 'googlemail.com'}:
        return local.split('+', 1)[0].replace('.', '') + '@gmail.com'
    return address.strip().lower()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('client_json', type=Path, help='Desktop OAuth client JSON downloaded from Google')
    parser.add_argument('--calendar-name', default='A3 Cardinal Test')
    parser.add_argument('--sender', action='store_true', help='Laptop-only human sender with a separate Desktop client')
    args = parser.parse_args()
    config = json.loads(args.client_json.expanduser().read_text())
    installed = config.get('installed')
    if not isinstance(installed, dict) or not installed.get('client_id', '').endswith('.apps.googleusercontent.com'):
        raise SystemExit('Use a Desktop app OAuth client downloaded from Google Auth Platform.')
    if installed.get('token_uri') != 'https://oauth2.googleapis.com/token' or installed.get('auth_uri') not in {
        'https://accounts.google.com/o/oauth2/auth', 'https://accounts.google.com/o/oauth2/v2/auth'}:
        raise SystemExit('The OAuth file does not use the expected official Google authorization endpoints.')
    if args.sender:
        readonly = json.loads((PRIVATE / 'google-readonly.json').read_text())
        if installed['client_id'] == readonly['client_id']:
            raise SystemExit('Create a separate Desktop OAuth client for the human sender; do not reuse the cloud reader client.')
    scopes = SENDER_SCOPES if args.sender else SCOPES
    print('Use only the dedicated temporary Gmail account and synthetic assignment calendar.')
    expected = input('Dedicated assignment Gmail address: ').strip().lower()
    if not expected.endswith(('@gmail.com', '@googlemail.com')):
        raise SystemExit('This setup expects the dedicated temporary Gmail account, not a USC account.')
    if args.sender:
        meta = json.loads((PRIVATE / 'google-integration.json').read_text())
        if canonical_gmail(expected) != canonical_gmail(meta['test_account']):
            raise SystemExit('Sender must be the same dedicated assignment account previously verified.')
        print('This separate grant permits sending and metadata access. It stays on your laptop, never in the cloud.')
    flow = InstalledAppFlow.from_client_config(config, scopes, autogenerate_code_verifier=True)
    print('Complete the Google consent flow in the browser. Do not share any codes or tokens in chat.')
    credentials = flow.run_local_server(port=0, login_hint=expected, prompt='consent',
                                        access_type='offline', include_granted_scopes='false')
    granted = credentials.granted_scopes
    if granted is not None and set(granted) != set(scopes):
        raise SystemExit('Unexpected broader scopes were granted. Credentials were not saved; review this dedicated OAuth client.')
    gmail = build('gmail', 'v1', credentials=credentials, cache_discovery=False)
    profile = gmail.users().getProfile(userId='me').execute()
    actual = profile.get('emailAddress', '')
    if canonical_gmail(actual) != canonical_gmail(expected):
        # No mailbox messages were requested. Revoke this unexpected grant.
        import requests
        requests.post('https://oauth2.googleapis.com/revoke',
                      data={'token': credentials.refresh_token or credentials.token}, timeout=20)
        raise SystemExit('The browser selected a different account. Its grant was revoked and nothing was saved. Try again with the dedicated account.')
    if not credentials.refresh_token:
        raise SystemExit('No offline refresh token was returned. Revoke this app grant in the test account and authorize again.')
    if args.sender:
        save_private(PRIVATE / 'google-send.json', credentials.to_json() + '\n')
        save_private(PRIVATE / 'email-allowlist.json', json.dumps([actual.lower()]) + '\n')
        print('Dedicated sender verified. Local sender credential saved privately; allowlist contains only this test address.')
        print('No email was sent. Each send requires a fresh review and typed challenge in your local Terminal.')
        return
    calendar = build('calendar', 'v3', credentials=credentials, cache_discovery=False)
    calendars, page = [], None
    while True:
        response = calendar.calendarList().list(pageToken=page).execute()
        calendars.extend(response.get('items', []))
        page = response.get('nextPageToken')
        if not page:
            break
    matches = [item for item in calendars if not item.get('primary') and
               item.get('summary', '').strip().casefold() == args.calendar_name.strip().casefold()]
    if len(matches) != 1:
        raise SystemExit('Expected exactly one secondary calendar named "' + args.calendar_name +
                         '" in the test account. Create it in Google Calendar, then rerun. Credentials were not saved.')
    save_private(PRIVATE / 'google-client.json', json.dumps(config, indent=2) + '\n')
    save_private(PRIVATE / 'google-readonly.json', credentials.to_json() + '\n')
    metadata = {'test_account': actual, 'calendar_id': matches[0]['id'],
                'calendar_name': matches[0]['summary'], 'scopes_requested': SCOPES,
                'authorized_utc': datetime.now(timezone.utc).isoformat(),
                'oauth_testing_note': 'Testing-mode refresh grants for these scopes normally expire after 7 days; reauthorize shortly before the 48-hour run.'}
    save_private(PRIVATE / 'google-integration.json', json.dumps(metadata, indent=2) + '\n')
    print('Dedicated account verified. Read-only credentials and calendar selection saved privately.')
    print('No email was read or sent. The cloud integration has not been enabled yet.')


if __name__ == '__main__':
    main()
