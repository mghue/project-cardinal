#!/usr/bin/env python3
"""Operator-only native cron staging for a silent demo; no credentials in code.
AI attribution: Codex, November 16 2026. Uses the platform's own cron API.
Run in the cloud workspace with HERMES_HOME=/opt/data, never via system crontab.
"""
import json
from datetime import datetime, timedelta, timezone
import sys
sys.path.insert(0, '/opt/hermes')
from cron.jobs import list_jobs, get_job
from tools.cronjob_tools import cronjob

NAMES = ['DEMO SILENT morning briefing', 'DEMO SILENT evening recap',
         'DEMO SILENT proactive check A', 'DEMO SILENT proactive check B']
REGULAR = {'c775ce0ca6c5', '077f72faf11f', '38b64858be61'}
DELIVER = 'discord:1567995838603722832'
OFFSETS = [10, 240, 165, 225]

def call(**kwargs):
    result = json.loads(cronjob(**kwargs))
    if not result.get('success'):
        raise RuntimeError(json.dumps(result))
    return result

def view(job):
    return {key: job.get(key) for key in ['id', 'name', 'enabled', 'state',
        'next_run_at', 'last_run_at', 'last_status', 'deliver', 'no_agent', 'script']}

def find():
    jobs = list_jobs(include_disabled=True)
    found = []
    for name in NAMES:
        matches = [job for job in jobs if job.get('name') == name]
        if len(matches) != 1:
            raise RuntimeError('Expected exactly one staged job: ' + name)
        found.append(matches[0])
    return found

def prepare():
    # Retain failed staging output; pause only known demo jobs, never regular jobs.
    jobs = list_jobs(include_disabled=True)
    for job in jobs:
        if job.get('name', '').startswith('DEMO 20261117-053258') and job.get('enabled'):
            call(action='pause', job_id=job['id'])
    existing = {job.get('name'): job for job in jobs}
    for index, name in enumerate(NAMES):
        if name in existing:
            if existing[name].get('enabled'):
                call(action='pause', job_id=existing[name]['id'])
            continue
        spec = dict(name=name, schedule='2099-01-01T00:00:00-08:00',
                    timezone='America/Los_Angeles', repeat=1, deliver=DELIVER,
                    failure_deliver='local', catch_up=False, paused=True,
                    paused_reason='Prepared; awaiting an explicit recording start time')
        if index < 2:
            original = get_job('c775ce0ca6c5' if index == 0 else '077f72faf11f')
            label = 'morning briefing' if index == 0 else 'evening recap'
            spec.update(skills=original.get('skills', []), prompt=original['prompt'] +
                ' This is a one-time user-approved silent-video DEMO, not a natural daily firing.'
                ' Start the final report with DEMO — ' + label + '. Use the actual Pacific date/time.'
                ' Return a report for automatic delivery. Do not create jobs or send a separate message.')
        else:
            spec.update(prompt='', script='cardinal-alerts.py', no_agent=True,
                        enabled_toolsets=[])
        call(action='create', **spec)
    staged = find()
    assert all(not job.get('enabled') for job in staged)
    assert all(job['id'] not in REGULAR for job in staged)
    print(json.dumps({'prepared_paused': True, 'jobs': [view(job) for job in staged]}))

def arm(value):
    start = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if start.tzinfo is None:
        raise ValueError('Recording start requires an explicit timezone')
    seconds = (start - datetime.now(timezone.utc)).total_seconds()
    if not 90 <= seconds <= 1800:
        raise ValueError('Choose a start 90 seconds to 30 minutes in the future')
    jobs = find()
    assert all(not job.get('enabled') for job in jobs), 'Pause before rearming'
    try:
        for job, offset in zip(jobs, OFFSETS):
            call(action='update', job_id=job['id'], schedule=(start + timedelta(seconds=offset)).isoformat())
        for job in jobs:
            call(action='resume', job_id=job['id'])
    except BaseException:
        for job in jobs:
            try:
                call(action='pause', job_id=job['id'])
            except Exception:
                pass
        raise
    current = find()
    assert all(job.get('enabled') for job in current)
    print(json.dumps({'armed': True, 'recording_start': start.isoformat(),
                      'jobs': [view(job) for job in current]}))

if __name__ == '__main__':
    action = sys.argv[1]
    if action == 'prepare':
        prepare()
    elif action == 'arm':
        arm(sys.argv[2])
    elif action == 'status':
        print(json.dumps({'jobs': [view(job) for job in find()]}))
    else:
        raise SystemExit('Expected prepare, arm <ISO time>, or status')
