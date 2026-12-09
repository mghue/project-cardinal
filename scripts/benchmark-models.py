#!/usr/bin/env python3
"""Controlled synthetic model-only comparison; not an agent/route benchmark.

AI attribution: Codex, November 6 2026. Calls the official OpenAI-compatible
NVIDIA and Ollama APIs. Never exports provider keys or internal reasoning.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT.parents[1] / 'work'
EVIDENCE = ROOT / 'evidence/model_benchmark.json'


def key_from_private_env():
    for raw in (WORK/'hermes-data/.env').read_text().splitlines():
        line = raw.strip().removeprefix('export ')
        if line.startswith('NVIDIA_API_KEY='):
            return shlex.split(line.split('=', 1)[1], comments=True)[0]
    raise RuntimeError('NVIDIA credential missing')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true', help='Continue incomplete cases without repeating completed samples')
    args = parser.parse_args()
    cases = json.loads((ROOT/'benchmarks/cases.json').read_text())
    result = json.loads(EVIDENCE.read_text()) if args.resume and EVIDENCE.exists() else {
        'method': 'One synthetic sample per task/model, sequential model-only HTTP requests from the laptop; no agent tools, Discord, Cloud Run proxy or Tailscale in this measurement path.',
        'temperature': 0, 'max_tokens': 4096, 'local_context_configured': 65536,
        'reasoning_effort': {'local': 'low', 'cloud': 'medium'},
        'samples': []}
    key = key_from_private_env()
    providers = [('local', 'http://127.0.0.1:11434/v1', 'gemma4:e2b-it-q4_K_M', None),
                 ('cloud', 'https://integrate.api.nvidia.com/v1', 'nvidia/nemotron-3.5-lightning-30b-a3b', key)]
    for case in cases:
        for route, base, model, credential in providers:
            if any(s['task'] == case['id'] and s['requested_route'] == route for s in result['samples']):
                continue
            payload = {'model': model, 'stream': False, 'temperature': 0, 'max_tokens': 4096,
                       'reasoning_effort': result['reasoning_effort'][route],
                       'messages': [{'role':'system','content':'You are an assistant completing a synthetic evaluation. Follow the requested output format and do not use tools.'},
                                    {'role':'user','content':case['prompt']}]}
            headers = {'Content-Type':'application/json'}
            if credential:
                headers['Authorization'] = 'Bearer ' + credential
            sample = {'task':case['id'], 'requested_route':route, 'requested_model':model,
                      'started_utc':datetime.now(timezone.utc).isoformat()}
            started = time.monotonic()
            try:
                request = Request(base+'/chat/completions',data=json.dumps(payload).encode(),headers=headers)
                with urlopen(request,timeout=240) as response:
                    data = json.load(response)
                choice = data['choices'][0]
                sample.update(actual_model=data.get('model'), output=choice['message'].get('content',''),
                              usage=data.get('usage'), finish_reason=choice.get('finish_reason'),
                              response_valid=bool(data.get('model') and choice['message'].get('content')) and
                                  choice.get('finish_reason') not in {'length','content_filter'})
            except Exception as error:
                sample.update(response_valid=False, error_type=type(error).__name__)
            sample['latency_seconds'] = round(time.monotonic()-started,3)
            result['samples'].append(sample)
            EVIDENCE.write_text(json.dumps(result,indent=2)+'\n')
            print(json.dumps({k:sample.get(k) for k in ('task','requested_route','actual_model','latency_seconds','response_valid','error_type')}),flush=True)


if __name__ == '__main__':
    main()
