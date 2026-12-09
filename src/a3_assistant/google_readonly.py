"""Bounded read-only Google integration for the dedicated synthetic account.

AI attribution: drafted with Codex, November 6, 2026. REST endpoints follow
Google's Gmail users.messages and Calendar events reference documentation.
Only fixed GET routes exist; OAuth refresh is the sole POST.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

SCOPES = {
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/calendar.events.readonly',
    'https://www.googleapis.com/auth/calendar.calendarlist.readonly',
}


class GoogleReader:
    def __init__(self, bundle):
        self.credentials = bundle['credentials']
        self.calendar_id = bundle['calendar_id']
        scopes = set(self.credentials.get('scopes', []))
        if scopes != SCOPES or not self.calendar_id or bundle.get('calendar_name') != 'A3 Cardinal Test':
            raise ValueError('Expected exact read-only scopes and dedicated test calendar')
        self.token = None

    def access_token(self):
        if not self.token:
            data = {key: self.credentials[key] for key in ('client_id', 'client_secret', 'refresh_token')}
            data['grant_type'] = 'refresh_token'
            request = Request('https://oauth2.googleapis.com/token', data=urlencode(data).encode(),
                              headers={'Content-Type': 'application/x-www-form-urlencoded'})
            with urlopen(request, timeout=30) as response:
                self.token = json.load(response)['access_token']
        return self.token

    def get(self, route, params):
        if not route.startswith(('https://gmail.googleapis.com/gmail/v1/users/me/messages',
                                 'https://www.googleapis.com/calendar/v3/calendars/')):
            raise ValueError('Unsupported read-only route')
        request = Request(route + '?' + urlencode(params, doseq=True),
                          headers={'Authorization': 'Bearer ' + self.access_token()})
        with urlopen(request, timeout=30) as response:
            return json.load(response)

    def calendar(self, days=7):
        if not 1 <= days <= 14:
            raise ValueError('days must be 1 through 14')
        start = datetime.now(timezone.utc)
        result = self.get('https://www.googleapis.com/calendar/v3/calendars/' +
                          quote(self.calendar_id, safe='') + '/events',
                          {'timeMin': start.isoformat(), 'timeMax': (start + timedelta(days=days)).isoformat(),
                           'singleEvents': 'true', 'orderBy': 'startTime', 'maxResults': 50})
        return {'calendar': 'A3 Cardinal Test', 'events': [
            {key: event.get(key) for key in ('id', 'summary', 'start', 'end', 'description')}
            for event in result.get('items', [])], 'truncated': bool(result.get('nextPageToken'))}

    def email(self, query='newer_than:7d', limit=5):
        if not 1 <= limit <= 10 or len(query) > 500:
            raise ValueError('limit must be 1 through 10 and query at most 500 characters')
        base = 'https://gmail.googleapis.com/gmail/v1/users/me/messages'
        listing = self.get(base, {'q': query, 'maxResults': limit})
        messages = []
        for item in listing.get('messages', []):
            message = self.get(base + '/' + quote(item['id'], safe=''),
                               {'format': 'metadata', 'metadataHeaders': ['Subject', 'From', 'Date']})
            headers = {h['name'].lower(): h['value'] for h in message.get('payload', {}).get('headers', [])}
            messages.append({'id': item['id'], 'subject': headers.get('subject'),
                             'from': headers.get('from'), 'date': headers.get('date'),
                             'snippet': message.get('snippet', '')})
        return {'messages': messages, 'truncated': bool(listing.get('nextPageToken')),
                'capabilities': 'read-only; no sending, modification, or Gmail draft creation'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['calendar', 'email'])
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--query', default='newer_than:7d')
    parser.add_argument('--limit', type=int, default=5)
    args = parser.parse_args()
    try:
        reader = GoogleReader(json.loads(os.environ['A3_GOOGLE_READONLY']))
        result = reader.calendar(args.days) if args.operation == 'calendar' else reader.email(args.query, args.limit)
        print(json.dumps(result))
    except Exception as error:
        # OAuth and HTTP exceptions may contain credentials or mailbox content.
        print(json.dumps({'error': type(error).__name__, 'message': 'Read-only Google request failed; ask the operator to check authorization.'}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
