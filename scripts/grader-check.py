#!/usr/bin/env python3
"""Portable grader client; standard library only. AI assistance: Codex, Nov 16 2026.

The bearer key is read privately, never accepted as a command-line value.
"""
import argparse
import getpass
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

DEFAULT_URL = 'https://cardinal-a3-demo-453342228305.us-west1.run.app'


def request(base, key, check, prompt=None):
    parsed = urlsplit(base)
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Use the supplied HTTPS base URL without credentials or query parameters.')
    path = ('/routing-audit' if check == 'audit' else '/status') if check in {'status','audit'} else '/v1/chat/completions' if check == 'chat' else '/probe/' + check
    payload = None if check in {'status', 'audit'} else {}
    if check == 'chat':
        payload = {'model': 'cardinal-auto', 'stream': False,
                   'messages': [{'role': 'user', 'content': prompt}]}
    req = Request(base.rstrip('/') + path,
                  data=None if payload is None else json.dumps(payload).encode(),
                  headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    with urlopen(req, timeout=240) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('check', choices=['status', 'audit', 'local', 'cloud', 'fallback', 'chat'])
    parser.add_argument('--url', default=DEFAULT_URL)
    parser.add_argument('--key-file', type=Path, help='Optional private key file, outside this submission')
    parser.add_argument('--prompt', help='Synthetic test message for chat; otherwise prompted interactively')
    args = parser.parse_args()
    key = args.key_file.read_text().strip() if args.key_file else getpass.getpass('Private Brightspace gateway key (hidden): ').strip()
    if not key:
        parser.error('A private gateway key is required.')
    prompt = args.prompt
    if args.check == 'chat' and not prompt:
        prompt = input('Synthetic test message: ')
    try:
        result = request(args.url, key, args.check, prompt)
    except HTTPError as error:
        print('Gateway HTTP', error.code, '(401: check the privately supplied key; 503: dependency unavailable).', file=sys.stderr)
        return 1
    except (URLError, TimeoutError, ValueError, OSError):
        print('Request failed; check the URL, runtime, network and local model availability.', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
