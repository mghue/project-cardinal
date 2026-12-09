"""Readiness must reflect the dispatcher and required platform, not a static API."""
import unittest
from unittest.mock import Mock, patch
import urllib.error

from a3_assistant.runtime import availability_detail, gateway_is_ready


class RuntimeTests(unittest.TestCase):
    @patch('a3_assistant.runtime.gateway_detail')
    def test_availability_reports_discord_disconnect_without_private_detail(self, detail):
        detail.return_value = {"gateway_state": "running", "private_example": "not-for-logs",
            "platforms": {"discord": {"state": "disconnected", "private_example": "not-for-logs"}}}
        router = Mock()
        router.local_available.return_value = True
        result = availability_detail({"A3_DISCORD_ENABLED": "true"}, router)
        self.assertFalse(result['gateway_ready'])
        self.assertEqual(result['platform_states']['discord'], 'disconnected')
        self.assertNotIn('not-for-logs', str(result))

    @patch('a3_assistant.runtime.gateway_detail', side_effect=urllib.error.URLError('unavailable'))
    def test_live_process_does_not_hide_an_unreachable_gateway(self, detail):
        router = Mock()
        router.local_available.return_value = False
        result = availability_detail({"A3_DISCORD_ENABLED": "true"}, router)
        self.assertFalse(result['gateway_ready'])
        self.assertFalse(result['local_endpoint_available'])

    def test_listening_api_does_not_make_a_starting_gateway_ready(self):
        self.assertFalse(gateway_is_ready({"gateway_state": "starting",
            "platforms": {"api_server": {"state": "connected"}}}, False))

    def test_discord_enabled_must_actually_connect(self):
        self.assertFalse(gateway_is_ready({"gateway_state": "running",
            "platforms": {"discord": {"state": "connecting"}}}, True))

    def test_connected_dispatcher_and_discord_are_ready(self):
        self.assertTrue(gateway_is_ready({"gateway_state": "running",
            "platforms": {"discord": {"state": "connected"}}}, True))


class AuditAccessTests(unittest.TestCase):
    def test_audit_requires_auth_and_excludes_unrelated_fields(self):
        import json
        from pathlib import Path
        import tempfile
        import threading
        from urllib.request import Request, urlopen
        from a3_assistant.runtime import facade
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home/'audit').mkdir()
            (home/'audit/router.jsonl').write_text(json.dumps({
                'event':'model_route_result','route':'local','actual_model':'gemma-test',
                'private_fixture':'must-not-leak','task':{'kind':'summary','messages':'must-not-leak'}})+'\n')
            router=Mock()
            router.settings.state_dir=home
            server=facade(router, {'API_SERVER_KEY':'test-only-key','PORT':'0'}, threading.Event(), threading.Event())
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                url='http://127.0.0.1:'+str(server.server_port)+'/routing-audit'
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urlopen(url)
                self.assertEqual(error.exception.code,401)
                with urlopen(Request(url,headers={'Authorization':'Bearer test-only-key'})) as response:
                    data=json.load(response)
                self.assertEqual(data['routes'][0]['actual_model'],'gemma-test')
                self.assertNotIn('must-not-leak',json.dumps(data))
            finally:
                server.shutdown();server.server_close();thread.join()
