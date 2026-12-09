#!/usr/bin/env python3
"""Install the student's explicitly selected native Hermes schedules.

AI attribution: Codex, November 6 2026. This creates future scheduled Discord
notifications; it does not manually run jobs or send email.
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
jobs = json.loads((root / 'config/scheduled-jobs.json').read_text())
for job in jobs:
    job['deliver'] = 'discord:' + info['discord_home_channel']
prompt = ('The student explicitly chose these two daily Discord deliveries. Use native cronjob_manage to install them. '
          'First list existing jobs, update jobs with the same name rather than creating duplicates, and create missing ones. '
          'Use the exact cron schedule, timezone, skills, catch_up, prompt and delivery fields supplied. '
          'Do not run jobs now, do not send an immediate message to Discord, and do not create any other schedule. '
          'After installation list the jobs and return each job ID, name, schedule, timezone, delivery and next run. '
          'Only manage these two jobs. Specifications: ' + json.dumps(jobs))
body = {'model': 'cardinal-cloud', 'stream': False, 'messages': [{'role': 'user', 'content': prompt}]}
started = time.monotonic()
request = Request(json.loads((root/'config/cloud-plan.json').read_text())['instance_url'].rstrip('/')+'/v1/chat/completions',
                  data=json.dumps(body).encode(), headers={'Authorization': 'Bearer ' + key,
                                                         'Content-Type': 'application/json'})
with urlopen(request, timeout=240) as response:
    result = json.load(response)
evidence = {'specifications': jobs, 'reply': result['choices'][0]['message'].get('content'),
            'latency_seconds': round(time.monotonic() - started, 2)}
(root / 'evidence/schedule_installation.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(evidence['reply'])
