#!/usr/bin/env python3
"""Install the synthetic change monitor in native Hermes cron, without sending a test message.

AI attribution: Codex, November 6 2026.
"""
import json
import os
from pathlib import Path
import time
from urllib.request import Request, urlopen
root = Path(__file__).resolve().parents[1]
private = Path(os.environ.get('A3_WORK_DIR', str(root.parents[1] / 'work'))).expanduser().resolve() / 'private'
info = json.loads((private / 'cloud-deployment.json').read_text())
key = (private / 'cloud-gateway.key').read_text().strip()
spec = {'name': 'Cardinal change alerts', 'schedule': '*/15 * * * *',
        'timezone': 'America/Los_Angeles', 'script': 'scripts/cardinal-alerts.py',
        'no_agent': True, 'catch_up': False, 'failure_deliver': 'local',
        'deliver': 'discord:' + info['discord_home_channel'], 'enabled_toolsets': []}
prompt = ('Set up the assignment synthetic change monitor. First run this exact command once with a terminal timeout of 90 seconds: '
          '/opt/hermes/.venv/bin/python /opt/data/scripts/cardinal-alerts.py . '
          'Its first run must establish a quiet baseline (exit code 0, empty stdout). If it fails or prints an alert, stop and report it; do not schedule or send anything. '
          'If baseline succeeds, use native cronjob_manage to list existing jobs, update a job with the exact name or create it if missing using this specification: ' + json.dumps(spec) +
          '. No agent is used in this job: its empty stdout sends nothing and relevant changes generate a concise alert. '
          'Do not manually run the scheduled job or send any immediate Discord test message. Do not alter the morning or evening jobs. '
          'Finally list jobs and return baseline exit/output status and the monitor job ID, script, no_agent flag, schedule, destination and next run. '
          'Do not read or print credentials, environment variables, or unrelated files.')
started = time.monotonic()
body = {'model': 'cardinal-cloud', 'stream': False, 'messages': [{'role': 'user', 'content': prompt}]}
request = Request(json.loads((root/'config/cloud-plan.json').read_text())['instance_url'].rstrip('/')+'/v1/chat/completions', data=json.dumps(body).encode(),
                  headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
with urlopen(request, timeout=240) as response:
    result = json.load(response)
evidence = {'specification': spec, 'reply': result['choices'][0]['message'].get('content'),
            'latency_seconds': round(time.monotonic() - started, 2)}
(root / 'evidence/alert_installation.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(evidence['reply'])
