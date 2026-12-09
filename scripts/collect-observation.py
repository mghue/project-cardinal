#!/usr/bin/env python3
"""Collect real operational evidence; elapsed time alone is not an uptime proof.
AI attribution: Codex, November 6 2026. No messages or state mutations.
"""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[1]
marker=json.loads((ROOT/'evidence/observation_start.json').read_text())
parse=lambda value:datetime.fromisoformat(value.replace('Z','+00:00'))
start,end=parse(marker['started_utc']),parse(marker['earliest_finish_utc'])
now=datetime.now(timezone.utc);until=min(end,now)
# This historical window ran on cardinal-a3; the later recording replacement
# cardinal-a3-demo must not replace the original-instance log filter below.
query=('resource.type="cloud_run_instance" AND resource.labels.instance_name="cardinal-a3" '
       'AND timestamp>="'+start.isoformat()+'" AND timestamp<="'+until.isoformat()+'" '
       'AND (jsonPayload.event:* OR textPayload:"Running job" OR textPayload:"completed successfully" '
       'OR textPayload:"delivered to discord" OR textPayload:"delivery failed" '
       'OR textPayload:"skipping delivery" OR severity>=ERROR)')
result=subprocess.run(['gcloud','logging','read',query,'--project','csci599-509705',
                       '--limit=100000','--order=asc','--format=json'],capture_output=True,check=True)
raw=json.loads(result.stdout)
rows=[]
for entry in raw:
    row={'timestamp':entry.get('timestamp'),'severity':entry.get('severity')}
    if 'jsonPayload' in entry:row['data']=entry['jsonPayload']
    if 'textPayload' in entry:row['message']=entry['textPayload']
    rows.append(row)
(ROOT/'evidence/observation_logs.json').write_text(json.dumps(rows,indent=2)+'\n')
heartbeats=[row for row in rows if row.get('data',{}).get('event')=='availability_heartbeat']
points=[start]+[parse(row['timestamp']) for row in heartbeats]+[until]
gaps=[{'from':a.isoformat(),'to':b.isoformat(),'seconds':round((b-a).total_seconds(),1)}
      for a,b in zip(points,points[1:]) if (b-a).total_seconds()>180]
summary={'window_elapsed':now>=end,'collected_until_utc':until.isoformat(),
         'observed_hours':round((until-start).total_seconds()/3600,3),
         'hours_remaining':round(max(0,(end-now).total_seconds())/3600,3),
         'heartbeat_count':len(heartbeats),'gaps_over_180_seconds':gaps,
         'gateway_not_ready_samples':sum(row['data'].get('gateway_ready') is not True for row in heartbeats),
         'local_endpoint_unavailable_samples':sum(row['data'].get('local_endpoint_available') is not True for row in heartbeats),
         'lifecycle_events':[row for row in rows if row.get('data',{}).get('event') in {'startup_isolation','application_ready','shutdown_started','shutdown_complete','snapshot_restored'}],
         'daily_job_discord_delivery_counts':{job:sum('delivered to discord' in row.get('message','') and job in row['message'] for row in rows) for job in ('c775ce0ca6c5','077f72faf11f')},
         'daily_job_suppressed_delivery_counts':{job:sum('skipping delivery' in row.get('message','') and job in row['message'] for row in rows) for job in ('c775ce0ca6c5','077f72faf11f')},
         'automatically_certified_complete':False,
         'review_note':'After 48 real hours, inspect log coverage, scheduled executions/deliveries, model failures, platform incidents, state restoration and any manual restarts. No percentage threshold substitutes for that review.'}
manual_verification = ROOT/'evidence/briefing_delivery_verification.json'
if manual_verification.exists():
    verification = json.loads(manual_verification.read_text())
    summary['manual_delivery_verifications'] = [{key: verification.get(key) for key in
        ('job_id', 'started_utc', 'manual_test', 'verified_delivery_utc', 'discord_message_id')}]
    summary['delivery_count_note'] = ('Delivery counts include manual runs. The listed verification is a manual test, '
        'not a natural scheduled briefing, and must be excluded when assessing scheduled behavior.')
(ROOT/'evidence/observation_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
