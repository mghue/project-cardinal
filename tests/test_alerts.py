from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from a3_assistant.alerts import check


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'state.db'
        self.now = datetime(2026, 11, 7, 4, tzinfo=timezone.utc)
        self.reader = Mock()
        self.events, self.messages = [], []
        self.reader.calendar.side_effect = lambda **_: {'events': self.events}
        self.reader.email.side_effect = lambda **_: {'messages': self.messages}

    def event(self, hours=12):
        return {'id': 'event-one', 'summary': 'Synthetic check-in',
                'start': {'dateTime': (self.now + timedelta(hours=hours)).isoformat()},
                'end': {'dateTime': (self.now + timedelta(hours=hours + 1)).isoformat()}}

    def test_existing_data_baselines_quietly_and_new_event_alerts_once(self):
        self.assertEqual(check(self.reader, self.db, self.now), '')
        self.events.append(self.event())
        self.assertIn('Synthetic check-in', check(self.reader, self.db, self.now))
        self.assertEqual(check(self.reader, self.db, self.now), '')
        # New process/database connection reuses persisted deduplication state.
        self.assertEqual(check(self.reader, self.db, self.now), '')

    def test_changed_event_time_alerts_but_distant_events_do_not(self):
        self.events.append(self.event())
        self.assertEqual(check(self.reader, self.db, self.now), '')
        self.events[0] = self.event(13)
        self.assertIn('Upcoming test event', check(self.reader, self.db, self.now))
        self.events[0] = self.event(30)
        self.assertEqual(check(self.reader, self.db, self.now), '')

    def test_urgent_email_notices_are_deduplicated_and_mentions_sanitized(self):
        check(self.reader, self.db, self.now)
        self.messages.append({'id': 'mail-one', 'subject': 'URGENT @everyone <@123>\x1b', 'snippet': 'Synthetic'})
        result = check(self.reader, self.db, self.now)
        self.assertIn('Urgent/starred synthetic email', result)
        self.assertNotIn('@everyone', result)
        self.assertNotIn('<@', result)
        self.assertNotIn('\x1b', result)
        self.assertEqual(check(self.reader, self.db, self.now), '')

    def test_source_failure_does_not_consume_a_pending_event(self):
        check(self.reader, self.db, self.now)
        self.events.append(self.event())
        self.reader.email.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            check(self.reader, self.db, self.now)
        self.reader.email.side_effect = lambda **_: {'messages': []}
        self.assertIn('Synthetic check-in', check(self.reader, self.db, self.now))
