#!/usr/bin/env python3
"""Run synthetic checks without exposing the private gateway key.

AI attribution: drafted using Codex, November 6, 2026.
"""
import argparse
import json
from pathlib import Path
import urllib.error
import urllib.request

root = Path(__file__).resolve().parents[1]
private = root.parents[1] / 'work/private'
parser = argparse.ArgumentParser()
parser.add_argument('check', choices=['status', 'local', 'cloud', 'fallback'])
args = parser.parse_args()
url = 'https://cardinal-a3-demo-453342228305.us-west1.run.app'
key = (private / 'cloud-gateway.key').read_text().strip()
path = '/status' if args.check == 'status' else '/probe/' + args.check
req = urllib.request.Request(url + path, data=None if args.check == 'status' else b'{}',
    headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
try:
    with urllib.request.urlopen(req, timeout=240) as response:
        print(json.dumps(json.load(response), indent=2))
except urllib.error.HTTPError as error:
    print('HTTP', error.code, error.read().decode(errors='replace')[:600])
    raise SystemExit(1)
