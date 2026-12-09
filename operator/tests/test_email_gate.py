import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from email_gate import Draft, approve_and_send

ALLOWED = ['test@example.com']


class EmailGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = Path(self.tmp.name) / 'ledger.sqlite'
        self.draft = Draft.load({'to': ALLOWED, 'subject': 'Synthetic', 'body': 'Test'}, ALLOWED)
        self.transport = Mock(return_value={'id': 'fake-message-id'})
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        self.addCleanup(self.quiet.__exit__, None, None, None)

    def send(self, **kwargs):
        return approve_and_send(self.draft, ALLOWED, ALLOWED[0], self.ledger,
                                self.transport, **kwargs)

    def approval(self, prompt):
        return prompt.split('type ', 1)[1].removesuffix(': ')

    def test_noninteractive_and_model_yes_are_rejected(self):
        with self.assertRaises(PermissionError):
            self.send(tty=False)
        with self.assertRaises(PermissionError):
            self.send(tty=True, read=lambda _: 'yes')
        self.transport.assert_not_called()

    def test_disallowed_recipient_and_hidden_headers_rejected(self):
        for value in [ {'to': ['outsider@example.com'], 'subject': 'Test', 'body': 'Test'},
                       {'to': ALLOWED, 'subject': 'Test', 'body': 'Test', 'bcc': ['outsider@example.com']},
                       {'to': ALLOWED, 'subject': 'Test\r\nBcc: outsider@example.com', 'body': 'Test'},
                       {'to': ['test@example.com,outsider@example.com'], 'subject': 'Test', 'body': 'Test'}]:
            with self.assertRaises((PermissionError, ValueError)):
                Draft.load(value, ALLOWED)
        self.transport.assert_not_called()

    def test_allowlist_rechecked_at_send_boundary(self):
        self.draft = Draft(('outsider@example.com',), 'Test', 'Test')
        with self.assertRaises(PermissionError):
            self.send(tty=True, read=self.approval)
        self.transport.assert_not_called()

    def test_expired_approval_rejected(self):
        clock = Mock(side_effect=[0, 301])
        with self.assertRaises(PermissionError):
            self.send(tty=True, read=self.approval, clock=clock)
        self.transport.assert_not_called()

    def test_approval_for_old_content_cannot_authorize_new_content(self):
        old = 'SEND fixed ' + self.draft.digest()[:12]
        self.draft = Draft(tuple(ALLOWED), 'Changed', 'Test')
        with self.assertRaises(PermissionError):
            self.send(tty=True, read=lambda _: old, challenge_factory=lambda: 'fixed')
        self.transport.assert_not_called()

    def test_approved_exact_draft_sends_once_and_replay_rejected(self):
        self.assertEqual(self.send(tty=True, read=self.approval)['status'], 'sent')
        with self.assertRaises(PermissionError):
            self.send(tty=True, read=self.approval)
        self.transport.assert_called_once_with(self.draft, ALLOWED[0])

    def test_ambiguous_network_failure_is_not_retried(self):
        self.transport.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.send(tty=True, read=self.approval)
        with self.assertRaises(PermissionError):
            self.send(tty=True, read=self.approval)
        self.assertEqual(self.transport.call_count, 1)
