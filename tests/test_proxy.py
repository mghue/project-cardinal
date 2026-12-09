"""Behavioral checks for real adapter failures and privacy-preserving fallback."""
import json
from pathlib import Path
import tempfile
import unittest

from a3_assistant.proxy import ProviderFailure, Router, Settings, classify, encode_response


class Reply:
    def __init__(self, status, data):
        self.status_code, self.data = status, data

    def json(self):
        return self.data


def completion(model, content="ok"):
    return Reply(200, {"id": "test", "model": model, "created": 0,
                       "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                    "finish_reason": "stop"}]})


class Client:
    def __init__(self, replies, local_online=True):
        self.replies, self.local_online, self.calls = list(replies), local_online, []

    def get(self, url, **kwargs):
        return Reply(200, {"data": [{"id": "gemma-test"}] if self.local_online else []})

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        value = self.replies.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = Settings("nim-test", "gemma-test", "http://127.0.0.1:11434/v1",
                                 "fake-cloud-key", "fake-local-key", Path(self.tmp.name))

    def payload(self, model="cardinal-auto", text="Plan a synthetic schedule"):
        return {"model": model, "messages": [{"role": "user", "content": text}], "max_tokens": 256}

    def test_cloud_429_falls_back_and_records_both_attempts(self):
        cloud, local = Client([Reply(429, {})]), Client([completion("gemma-test")])
        router = Router(self.settings, cloud_client=cloud, local_client=local)
        self.assertEqual(router.complete(self.payload())["model"], "gemma-test")
        rows = [json.loads(line) for line in (self.settings.state_dir / "audit/router.jsonl").read_text().splitlines()]
        self.assertEqual([row["succeeded"] for row in rows], [False, True])
        self.assertEqual(rows[-1]["actual_model"], "gemma-test")

    def test_local_only_request_never_reaches_cloud_on_failure(self):
        cloud, local = Client([completion("nim-test")]), Client([Reply(500, {})])
        router = Router(self.settings, cloud_client=cloud, local_client=local)
        with self.assertRaises(ProviderFailure):
            router.complete(self.payload("cardinal-local"))
        self.assertEqual(cloud.calls, [])

    def test_local_offline_blocks_private_request_before_inference(self):
        cloud, local = Client([]), Client([], local_online=False)
        router = Router(self.settings, cloud_client=cloud, local_client=local)
        with self.assertRaises(ProviderFailure):
            router.complete(self.payload("cardinal-local"))
        self.assertEqual(cloud.calls + local.calls, [])

    def test_local_failure_can_use_cloud_for_nonprivate_short_task(self):
        cloud, local = Client([completion("nim-test")]), Client([Reply(500, {})])
        router = Router(self.settings, cloud_client=cloud, local_client=local)
        self.assertEqual(router.complete(self.payload("cardinal-short"))["model"], "nim-test")

    def test_http_success_with_error_body_is_not_inference_success(self):
        cloud, local = Client([Reply(200, {"error": {"message": "provider failed"}})]), Client([completion("gemma-test")])
        router = Router(self.settings, cloud_client=cloud, local_client=local)
        self.assertEqual(router.complete(self.payload())["model"], "gemma-test")

    def test_explicit_private_model_survives_cloud_text_hint(self):
        task = classify(self.payload("cardinal-local", "Compare these notes using the cloud"), 65536)
        self.assertTrue(task.local_only)

    def test_input_estimate_includes_tool_definitions(self):
        payload = self.payload()
        before = classify(payload, 65536).estimated_input_tokens
        payload["tools"] = [{"description": "x" * 10000}]
        self.assertGreater(classify(payload, 65536).estimated_input_tokens, before + 9900)

    def test_sse_preserves_actual_model_and_structured_tool_call(self):
        data = completion("gemma-test", None).data
        data["choices"][0]["message"]["tool_calls"] = [{"id": "test-call", "type": "function",
                "function": {"name": "read_file", "arguments": "{\"path\":\"/fixture\"}"}}]
        data["choices"][0]["finish_reason"] = "tool_calls"
        kind, body = encode_response(data, True)
        self.assertEqual(kind, "text/event-stream")
        events = [json.loads(line[6:]) for line in body.decode().splitlines()
                  if line.startswith("data: ") and line != "data: [DONE]"]
        self.assertEqual(events[0]["model"], "gemma-test")
        self.assertEqual(events[0]["choices"][0]["delta"]["tool_calls"][0]["index"], 0)
        self.assertTrue(body.endswith(b"data: [DONE]\n\n"))
