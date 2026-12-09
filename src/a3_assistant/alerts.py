"""Change-based synthetic alerts, invoked by native Hermes cron (no sleep loop).

AI attribution: Codex, November 6 2026. Read-only Google data only. First run
establishes a quiet baseline; later relevant changes produce a concise notice.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import unicodedata
from zoneinfo import ZoneInfo

from .google_readonly import GoogleReader


def display(value):
    text = ''.join(c for c in str(value) if unicodedata.category(c) not in {'Cc', 'Cf'})
    return text.replace('@', '＠').replace('<', '‹').replace('>', '›')[:160]


def relevant_events(events, now):
    upcoming = []
    for event in events:
        start = event.get('start') or {}
        raw = start.get('dateTime')
        if raw:
            when = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if when.tzinfo is None:
                continue  # never assume a zone for an ambiguous timestamp
        elif start.get('date'):
            when = datetime.fromisoformat(start['date']).replace(tzinfo=ZoneInfo('America/Los_Angeles'))
        else:
            continue
        if now <= when <= now + timedelta(hours=24):
            upcoming.append((event, when))
    return upcoming


def check(reader, database, now=None):
    now = now or datetime.now(timezone.utc)
    # Fetch completely BEFORE changing deduplication state. One failed source
    # cannot mark other source changes as delivered or reset the baseline.
    calendar = reader.calendar(days=2)
    email = reader.email(query='subject:A3-SYNTHETIC {is:starred subject:urgent}', limit=10)
    current = []
    for event, when in relevant_events(calendar['events'], now):
        content = {key: event.get(key) for key in ('summary', 'start', 'end')}
        detail = display(event.get('summary') or '(untitled)') + ' — ' + when.astimezone(
            ZoneInfo('America/Los_Angeles')).strftime('%a %b %d, %I:%M %p %Z')
        current.append(('event:' + event['id'], content, 'Upcoming test event: ' + detail))
    for message in email['messages']:
        content = {key: message.get(key) for key in ('subject', 'snippet')}
        current.append(('email:' + message['id'], content,
                        'Urgent/starred synthetic email: ' + display(message.get('subject') or '(no subject)')))
    database = Path(database)
    database.parent.mkdir(parents=True, exist_ok=True)
    database.touch(mode=0o600, exist_ok=True)
    database.chmod(0o600)
    notices = []
    with closing(sqlite3.connect(database, timeout=5)) as db:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, fingerprint TEXT)')
            initialized = db.execute("SELECT value FROM meta WHERE key='initialized'").fetchone() is not None
            for key, content, notice in sorted(current, key=lambda item: item[0]):
                fingerprint = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
                previous = db.execute('SELECT fingerprint FROM seen WHERE key=?', (key,)).fetchone()
                if initialized and (previous is None or previous[0] != fingerprint):
                    notices.append(notice)
                db.execute('INSERT OR REPLACE INTO seen VALUES (?, ?)', (key, fingerprint))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('initialized', 'true')")
    if not notices:
        return ''
    return ('**Cardinal test alert**\n' + '\n'.join('- ' + notice for notice in notices) +
            '\nAction: review the event or email before acting. No email was sent.')


def main():
    try:
        reader = GoogleReader(json.loads(os.environ['A3_GOOGLE_READONLY']))
        message = check(reader, Path(os.environ.get('HERMES_HOME', '/opt/data')) / 'workspace/alert-state.db')
        if message:
            print(message)
    except Exception as error:
        print('ALERT_CHECK_FAILED: ' + type(error).__name__, file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
