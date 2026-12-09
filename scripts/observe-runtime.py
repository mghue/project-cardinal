#!/usr/bin/env python3
"""Separate post-revision observation; never overwrites the original window.
AI assistance: Codex, November 16 2026. Elapsed time is not automatic certification.
"""
import argparse
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
WINDOW='v2'
MARKER=ROOT/'evidence/observation_v2_start.json'
CURRENT=ROOT/'config/observation-current.json'
parse=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))


def start():
    if MARKER.exists():raise SystemExit('A separate window already exists; inspect it rather than resetting its marker.')
    spec=importlib.util.spec_from_file_location('grader_client',ROOT/'scripts/grader-check.py')
    client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)
    private=ROOT.parents[1]/'work/private'
    key=(private/'cloud-gateway.key').read_text().strip()
    status=client.request(client.DEFAULT_URL,key,'status')
    if not (status.get('ready') and status.get('local_endpoint_available') and status.get('platform_states',{}).get('discord')=='connected'):
        raise SystemExit('Gateway, Discord and local endpoint must be healthy before starting.')
    now=datetime.now(timezone.utc)
    info=json.loads((private/'cloud-deployment.json').read_text())
    record={'started_utc':now.isoformat(),'earliest_finish_utc':(now+timedelta(hours=48)).isoformat(),
      'project':'csci599-509705','instance':'cardinal-a3-demo','image':info['immutable_image'],
      'initial_status':status,'state':'in_progress','completion_verified':False,
      'purpose':'Separate real 48-hour window after the final routing/public-data revisions and prior briefing repair; do not combine with the original Nov 6–8 run or an interrupted attempt.'}
    if sys.platform=='darwin' and Path('/usr/bin/caffeinate').exists():
        process=subprocess.Popen(['/usr/bin/caffeinate','-i','-t','172920'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        record['idle_sleep_inhibitor_pid']=process.pid
        record['idle_sleep_inhibitor_seconds']=172920
    with MARKER.open('x') as out:out.write(json.dumps(record,indent=2)+'\n')
    CURRENT.write_text(json.dumps({'window':WINDOW,'marker':str(MARKER.relative_to(ROOT)),'started_utc':record['started_utc'],'earliest_finish_utc':record['earliest_finish_utc']},indent=2)+'\n')
    print(json.dumps(record,indent=2))


def collect():
    marker=json.loads(MARKER.read_text())
    start,end=parse(marker['started_utc']),parse(marker['earliest_finish_utc'])
    now=datetime.now(timezone.utc);until=min(now,end)
    if marker.get('ended_utc'):
        until=min(until,parse(marker['ended_utc']))
    query=('resource.type="cloud_run_instance" AND resource.labels.instance_name="'+marker['instance']+'" '
      'AND timestamp>="'+start.isoformat()+'" AND timestamp<="'+until.isoformat()+'" '
      'AND (jsonPayload.event:* OR textPayload:"Running job" OR textPayload:"completed successfully" '
      'OR textPayload:"delivered to discord" OR textPayload:"delivery failed" OR textPayload:"skipping delivery" OR severity>=ERROR)')
    command=['gcloud','logging','read',query,'--project',marker['project'],'--limit=100000','--order=asc','--format=json']
    result=subprocess.run(command,capture_output=True,check=True)
    raw=json.loads(result.stdout)
    rows=[dict(timestamp=r.get('timestamp'),severity=r.get('severity'),
       **({'data':r['jsonPayload']} if 'jsonPayload' in r else {}),
       **({'message':r['textPayload']} if 'textPayload' in r else {})) for r in raw]
    rows.sort(key=lambda r:r['timestamp'])
    hb=[r for r in rows if r.get('data',{}).get('event')=='availability_heartbeat']
    points=[start]+[parse(r['timestamp']) for r in hb]+[until]
    gaps=[(b-a).total_seconds() for a,b in zip(points,points[1:])]
    summary={'collected_utc':now.isoformat(),'window_elapsed':now>=end and marker.get('state')!='interrupted','marker_state':marker.get('state'),'observed_hours':round((until-start).total_seconds()/3600,3),
      'earliest_finish_utc':end.isoformat(),'heartbeat_count':len(hb),'max_heartbeat_or_boundary_gap_seconds':round(max(gaps,default=0),3),
      'gateway_not_ready_samples':sum(r['data'].get('gateway_ready') is not True for r in hb),
      'local_endpoint_unavailable_samples':sum(r['data'].get('local_endpoint_available') is not True for r in hb),
      'failed_route_attempts':[r for r in rows if r.get('data',{}).get('event')=='model_route_result' and not r['data'].get('succeeded')],
      'lifecycle_events':[r for r in rows if r.get('data',{}).get('event') in {'startup_isolation','application_ready','shutdown_started','shutdown_complete','snapshot_restored'}],
      'daily_job_deliveries':{job:[r for r in rows if 'delivered to discord' in r.get('message','') and job in r['message']] for job in ['c775ce0ca6c5','077f72faf11f']},
      'suppressed_or_failed_deliveries':[r for r in rows if any(t in r.get('message','') for t in ['skipping delivery','delivery failed'])],
      'automatically_certified_complete':False,
      'review_note':'Inspect full coverage, expected natural jobs, errors and recovery; do not infer perfect operation from elapsed time or combine this with the older window.'}
    for name,data in [(f'observation_{WINDOW}_logs.json',rows),(f'observation_{WINDOW}_summary.json',summary)]:
        (ROOT/'evidence'/name).write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({k:summary[k] for k in ['window_elapsed','observed_hours','heartbeat_count','max_heartbeat_or_boundary_gap_seconds','gateway_not_ready_samples','local_endpoint_unavailable_samples']},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['start','collect'])
    parser.add_argument('--window',choices=['v2','v3'],help='Explicit window; defaults to the recorded current-window pointer or v2')
    args=parser.parse_args()
    WINDOW=args.window or (json.loads(CURRENT.read_text())['window'] if CURRENT.exists() else 'v2')
    MARKER=ROOT/f'evidence/observation_{WINDOW}_start.json'
    start() if args.action=='start' else collect()
