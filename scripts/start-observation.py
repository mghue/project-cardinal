#!/usr/bin/env python3
"""Start the explicitly approved real 48-hour observation; never claim it elapsed.
AI attribution: Codex, November 6 2026.
"""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT.parents[1]/'work/private'
marker=ROOT/'evidence/observation_start.json'
if marker.exists():raise SystemExit('A window is already recorded. Inspect that evidence; do not reset its start.')
key=(PRIVATE/'cloud-gateway.key').read_text().strip()
request=Request('https://cardinal-a3-demo-453342228305.us-west1.run.app/status',headers={'Authorization':'Bearer '+key})
with urlopen(request,timeout=30) as response:status=json.load(response)
if not (status.get('ready') and status.get('gateway_state')=='running' and status.get('platform_states',{}).get('discord')=='connected' and status.get('local_endpoint_available')):
    raise SystemExit('Gateway, Discord, and local endpoint must all be available to begin.')
start=datetime.now(timezone.utc);end=start+timedelta(hours=48)
image=json.loads((PRIVATE/'cloud-deployment.json').read_text())['immutable_image']
record={'started_utc':start.isoformat(),'earliest_finish_utc':end.isoformat(),
        'started_pacific':start.astimezone(ZoneInfo('America/Los_Angeles')).isoformat(),
        'earliest_finish_pacific':end.astimezone(ZoneInfo('America/Los_Angeles')).isoformat(),
        'image':image,'initial_status':status,'state':'in_progress',
        'student_authorized_start':True,'completion_verified':False}
if sys.platform=='darwin' and Path('/usr/bin/caffeinate').exists():
    process=subprocess.Popen(['/usr/bin/caffeinate','-i','-t','172920'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    record['idle_sleep_inhibitor_pid']=process.pid
    record['idle_sleep_inhibitor_seconds']=172920
marker.write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
