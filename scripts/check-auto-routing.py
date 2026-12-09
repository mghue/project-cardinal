#!/usr/bin/env python3
"""Exercise deployed auto routing on three synthetic task types.
AI attribution: Codex, November 6 2026. Results require matching provider audit logs.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
root=Path(__file__).resolve().parents[1]
private=root.parents[1]/'work/private'
key=(private/'cloud-gateway.key').read_text().strip()
cases=json.loads((root/'benchmarks/cases.json').read_text())
result={'scope':'Full deployed Hermes agent through authenticated Cloud Run HTTPS facade, with its normal tools/context and automatic task router.', 'samples':[]}
for case in cases:
    prompt=case['prompt']
    if case['id']=='constrained_planning':prompt='Plan a feasible schedule. '+prompt
    sample={'task':case['id'],'prompt':prompt,'started_utc':datetime.now(timezone.utc).isoformat(),
            'expected_route':'cloud' if case['id']=='constrained_planning' else 'local'}
    body={'model':'cardinal-auto','stream':False,'messages':[{'role':'user','content':prompt}]}
    began=time.monotonic()
    try:
        req=Request('https://cardinal-a3-demo-453342228305.us-west1.run.app/v1/chat/completions',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        with urlopen(req,timeout=240) as response:data=json.load(response)
        sample.update(output=data['choices'][0]['message'].get('content'),gateway_model_label=data.get('model'),usage=data.get('usage'),request_succeeded=True)
    except Exception as error:sample.update(request_succeeded=False,error_type=type(error).__name__)
    sample.update(ended_utc=datetime.now(timezone.utc).isoformat(),end_to_end_seconds=round(time.monotonic()-began,3))
    result['samples'].append(sample)
    (root/'evidence/auto_routing_three_tasks.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:sample[k] for k in ('task','expected_route','request_succeeded','end_to_end_seconds')}),flush=True)
