import unittest
from unittest.mock import Mock
from a3_assistant.google_readonly import GoogleReader, SCOPES


def bundle():
    return {'credentials': {'scopes': list(SCOPES)}, 'calendar_id': 'test@group.calendar.google.com',
            'calendar_name': 'A3 Cardinal Test'}


class GoogleTests(unittest.TestCase):
    def test_broader_credentials_rejected(self):
        value = bundle()
        value['credentials']['scopes'].append('https://www.googleapis.com/auth/gmail.send')
        with self.assertRaises(ValueError):
            GoogleReader(value)

    def test_calendar_uses_fixed_selected_calendar(self):
        reader = GoogleReader(bundle())
        reader.get = Mock(return_value={'items': [{'id': 'a', 'summary': 'Synthetic test'}]})
        result = reader.calendar(2)
        self.assertEqual(result['events'][0]['summary'], 'Synthetic test')
        self.assertIn('test%40group.calendar.google.com/events', reader.get.call_args.args[0])
        with self.assertRaises(ValueError):
            reader.calendar(365)

    def test_mail_is_bounded_metadata_only(self):
        reader = GoogleReader(bundle())
        reader.get = Mock(side_effect=[{'messages': [{'id': 'abc'}]},
            {'payload': {'headers': [{'name': 'Subject', 'value': 'Synthetic'}]}, 'snippet': 'Test'}])
        result = reader.email(limit=1)
        self.assertEqual(result['messages'][0]['subject'], 'Synthetic')
        self.assertEqual(reader.get.call_args.args[1]['format'], 'metadata')
        with self.assertRaises(ValueError):
            reader.email(limit=11)

    def test_arbitrary_url_rejected_before_auth(self):
        reader = GoogleReader(bundle())
        with self.assertRaises(ValueError):
            reader.get('https://attacker.example', {})
