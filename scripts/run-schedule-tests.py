#!/usr/bin/env python3
"""Run the two daily jobs once only after explicit student approval.
AI attribution: Codex, November 6 2026.
"""
import json
from pathlib import Path
from urllib.request import Request, urlopen
root = Path(__file__).resolve().parents[1]
private = root.parents[1] / 'work/private'
key = (private / 'cloud-gateway.key').read_text().strip()
jobs = json.loads((root / 'config/scheduled-jobs.json').read_text())
prompt = ('The student explicitly approved one manual test run of each existing daily job, posting two test results to their configured Discord channel. '
          'Use cronjob_manage to list jobs first and identify Cardinal morning briefing and Cardinal evening recap by exact name. '
          'Before running, update ONLY their prompts to the specifications below, restricting email queries to synthetic messages. '
          'Preserve schedules, IDs, timezones, destinations and all other fields. Do not create jobs or touch Cardinal change alerts. '
          'Then run each identified job once with transient prompt: "This is a student-approved manual test outside the regular delivery time. '
          'Label the final message TEST — morning briefing or TEST — evening recap as appropriate. Use the actual current Pacific date/time; '
          'do not pretend it is 9 AM or 7 PM. Execute the real skills and report any failures honestly." '
          'Do not wait or poll for background runs; return the two launch results and IDs. Job prompts: ' + json.dumps(jobs))
body = {'model': 'cardinal-cloud', 'stream': False, 'messages': [{'role': 'user', 'content': prompt}]}
request = Request('https://cardinal-a3-demo-453342228305.us-west1.run.app/v1/chat/completions',data=json.dumps(body).encode(),
                  headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
try:
    with urlopen(request, timeout=240) as response: result = json.load(response)
    evidence = {'student_approval':'Explicit approval in chat to run both tests now',
                'reply':result['choices'][0]['message'].get('content')}
except TimeoutError:
    evidence = {'student_approval':'Explicit approval in chat to run both tests now',
                'reply':'Client timed out. Do not repeat the launch: inspect cron delivery logs before any retry.',
                'client_timeout':True}
(root/'evidence/schedule_test_launch.json').write_text(json.dumps(evidence,indent=2)+'\n')
print(evidence['reply'])
