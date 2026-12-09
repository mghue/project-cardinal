#!/usr/bin/env python3
"""Synthetic post-revision full-agent evaluation. AI assistance: Codex, Nov 16 2026.

Cases and quality checks are declared before execution. Failures are retained.
Audit matching is by time window, not an exact per-request tracing claim.
"""
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import time

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('grader_client',ROOT/'scripts/grader-check.py')
client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)


def quality(case, text):
    checks={}
    if case.get('required'):
        checks['required_strings_present']=all(x.lower() in text.lower() for x in case['required'])
    if case.get('strict') or case.get('schedule'):
        try:value=json.loads(text)
        except (ValueError,TypeError):return {'strict_json_parsed':False}
        checks['strict_json_parsed']=True
        if case.get('strict'):
            checks['exact_schema_and_values']=value=={'project_code':'AURORA-7429','owner':'Mira','due_date':'2026-11-10','checklist_items':3} and type(value.get('checklist_items') if isinstance(value,dict) else None) is int
        else:
            try:
                minutes=lambda s:int(s[:2])*60+int(s[3:])
                by={x['task']:(minutes(x['start']),minutes(x['end'])) for x in value}
                intervals=sorted(by.values())
                checks['all_schedule_constraints']=(len(value)==3 and set(by)=={'A','B','C'}
                    and all(set(x)=={'task','start','end'} for x in value)
                    and all(by[k][1]-by[k][0]==duration for k,duration in [('A',20),('B',15),('C',10)])
                    and all(a>=540 and b<=600 and (b<=560 or a>=575) for a,b in intervals)
                    and all(x[1]<=y[0] for x,y in zip(intervals,intervals[1:]))
                    and by['A'][1]<=by['B'][0])
            except (KeyError,TypeError,ValueError,IndexError):checks['all_schedule_constraints']=False
    return checks


def main():
    key=(ROOT.parents[1]/'work/private/cloud-gateway.key').read_text().strip()
    cases=json.loads((ROOT/'benchmarks/routing_cases_v2.json').read_text())
    result={'started_utc':datetime.now(timezone.utc).isoformat(),
       'scope':'Post-revision deployed full Hermes agent; eight selected cases, two per task class. Not random or held-out evaluation; no statistical generalization.',
       'audit_correlation':'Authenticated recent audit records correlated by request time window; auxiliary calls/concurrency may appear. Virtual model labels are not provider proof.',
       'quality_limits':'Lexical checks are limited preservation checks, not full semantic grading. Strict JSON/schema and scheduling checks are deterministic. No action depends on an unvalidated answer.',
       'samples':[]}
    dest=ROOT/'evidence/routing_evaluation_v2.json'
    for case in cases:
        row={'id':case['id'],'task_type':case['task_type'],'prompt':case['prompt'],
             'expected_route':case['expected'],'started_utc':datetime.now(timezone.utc).isoformat()}
        began=time.monotonic()
        try:
            data=client.request(client.DEFAULT_URL,key,'chat',case['prompt'])
            text=data['choices'][0]['message'].get('content') or ''
            row.update(request_succeeded=True,output=text,usage=data.get('usage'),quality_checks=quality(case,text))
        except Exception as error:
            row.update(request_succeeded=False,error_type=type(error).__name__)
        row['ended_utc']=datetime.now(timezone.utc).isoformat()
        row['end_to_end_seconds']=round(time.monotonic()-began,3)
        try:
            rows=client.request(client.DEFAULT_URL,key,'audit')['routes']
            rows=[r for r in rows if row['started_utc']<=r.get('timestamp','')<=row['ended_utc']]
            row['provider_audit']=rows
            row['expected_route_observed']=any(r.get('succeeded') and r.get('route')==case['expected'] for r in rows)
        except Exception as error:row['audit_error_type']=type(error).__name__
        result['samples'].append(row)
        dest.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
        print(json.dumps({k:row.get(k) for k in ['id','request_succeeded','expected_route_observed','quality_checks','end_to_end_seconds']}),flush=True)
    result['ended_utc']=datetime.now(timezone.utc).isoformat()
    dest.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')


if __name__=='__main__':main()
