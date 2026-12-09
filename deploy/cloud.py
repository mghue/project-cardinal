#!/usr/bin/env python3
"""Prepare/build/deploy the assignment's Cloud Run INSTANCE.

AI attribution: initially drafted using Codex, November 6, 2026.
Instance REST fields follow Google's v2 discovery document and instance guide:
https://docs.cloud.google.com/run/docs/instances/create-and-manage-instances
All credentials enter Secret Manager via stdin, never command arguments/images.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import tempfile
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get('A3_WORK_DIR', str(ROOT.parents[1] / 'work'))).expanduser().resolve()
PLAN = json.loads((ROOT / 'config/cloud-plan.json').read_text())
PROJECT, REGION = PLAN['project_id'], PLAN['region']
RUNTIME_ID, BUILDER_ID = 'cardinal-a3-runtime', 'cardinal-a3-build'
RUNTIME = RUNTIME_ID + '@' + PROJECT + '.iam.gserviceaccount.com'
BUILDER = BUILDER_ID + '@' + PROJECT + '.iam.gserviceaccount.com'
REPO = 'cardinal-a3'
BUCKET = PROJECT + '-cardinal-state-usw1'
SOURCE_BUCKET = PROJECT + '-cardinal-build-usw1'
INFO = WORK / 'private/cloud-deployment.json'


def gcloud(*args, data=None, optional=False):
    result = subprocess.run(['gcloud', *args, '--project', PROJECT, '--quiet', '--format=json'],
                            input=data, capture_output=True, cwd=ROOT)
    if result.returncode:
        if optional:
            return None
        raise RuntimeError('gcloud ' + ' '.join(args[:3]) + ': ' + result.stderr.decode(errors='replace')[:1800])
    text = result.stdout.decode().strip()
    return json.loads(text) if text else {}


def local_secrets():
    values = {}
    for raw in (WORK / 'hermes-data/.env').read_text().splitlines():
        line = raw.strip().removeprefix('export ')
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        parts = shlex.split(value, comments=True)
        values[key.strip()] = parts[0] if parts else ''
    private = WORK / 'private'
    private.mkdir(exist_ok=True)
    os.chmod(private, 0o700)
    gateway = private / 'cloud-gateway.key'
    if not gateway.exists():
        fd = os.open(gateway, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as out:
            out.write(secrets.token_urlsafe(40) + '\n')
    return values, {
        'cardinal-a3-nvidia': values['NVIDIA_API_KEY'],
        'cardinal-a3-discord': values['DISCORD_BOT_TOKEN'],
        'cardinal-a3-tailscale': (private / 'tailscale-auth.key').read_text().strip(),
        'cardinal-a3-gateway': gateway.read_text().strip(),
    }


def save(info):
    INFO.parent.mkdir(exist_ok=True)
    fd = os.open(INFO, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as out:
        out.write(json.dumps(info, indent=2) + '\n')


def prepare():
    values, keys = local_secrets()
    # Read before mutations so a missing required integration fails early.
    if any(not value for value in keys.values()):
        raise RuntimeError('Missing local credentials')
    for identity in (RUNTIME_ID, BUILDER_ID):
        email = identity + '@' + PROJECT + '.iam.gserviceaccount.com'
        if gcloud('iam', 'service-accounts', 'describe', email, optional=True) is None:
            gcloud('iam', 'service-accounts', 'create', identity, '--display-name', identity)
            print('Created service account:', identity, flush=True)
    for name in (BUCKET, SOURCE_BUCKET):
        if gcloud('storage', 'buckets', 'describe', 'gs://' + name, optional=True) is None:
            gcloud('storage', 'buckets', 'create', 'gs://' + name, '--location', REGION,
                   '--uniform-bucket-level-access', '--public-access-prevention')
            print('Created private bucket:', name, flush=True)
    gcloud('storage', 'buckets', 'add-iam-policy-binding', 'gs://' + BUCKET,
           '--member', 'serviceAccount:' + RUNTIME, '--role', 'roles/storage.objectAdmin')
    gcloud('storage', 'buckets', 'add-iam-policy-binding', 'gs://' + SOURCE_BUCKET,
           '--member', 'serviceAccount:' + BUILDER, '--role', 'roles/storage.objectViewer')
    if gcloud('artifacts', 'repositories', 'describe', REPO, '--location', REGION, optional=True) is None:
        gcloud('artifacts', 'repositories', 'create', REPO, '--location', REGION,
               '--repository-format', 'docker', '--description', 'Assignment 3 container')
    gcloud('artifacts', 'repositories', 'add-iam-policy-binding', REPO, '--location', REGION,
           '--member', 'serviceAccount:' + BUILDER, '--role', 'roles/artifactregistry.writer')
    gcloud('projects', 'add-iam-policy-binding', PROJECT, '--member', 'serviceAccount:' + BUILDER,
           '--role', 'roles/logging.logWriter', '--condition=None')
    versions = {}
    for name, value in keys.items():
        if gcloud('secrets', 'describe', name, optional=True) is None:
            gcloud('secrets', 'create', name, '--replication-policy', 'automatic')
        version = gcloud('secrets', 'versions', 'add', name, '--data-file=-', data=value.encode())
        versions[name] = version['name'].rsplit('/', 1)[1]
        gcloud('secrets', 'add-iam-policy-binding', name, '--member', 'serviceAccount:' + RUNTIME,
               '--role', 'roles/secretmanager.secretAccessor')
        print('Stored protected runtime secret:', name, flush=True)
    info = {'project': PROJECT, 'region': REGION, 'runtime_service_account': RUNTIME,
            'builder_service_account': BUILDER, 'state_bucket': BUCKET,
            'source_bucket': SOURCE_BUCKET, 'secret_versions': versions,
            'discord_allowed_users': values['DISCORD_ALLOWED_USERS'],
            'discord_home_channel': values['DISCORD_HOME_CHANNEL']}
    save(info)
    print('Cloud prerequisites prepared; no instance has been created.', flush=True)


def google():
    """Upload only the separately authorized read-only grant, never the sender."""
    sys.path.insert(0, str(ROOT / 'src'))
    from a3_assistant.google_readonly import GoogleReader
    private = WORK / 'private'
    meta = json.loads((private / 'google-integration.json').read_text())
    bundle = {k: meta[k] for k in ('calendar_id', 'calendar_name')}
    bundle['credentials'] = json.loads((private / 'google-readonly.json').read_text())
    GoogleReader(bundle)  # exact scopes and dedicated calendar validated before upload
    name = 'cardinal-a3-google-readonly'
    if gcloud('secrets', 'describe', name, optional=True) is None:
        gcloud('secrets', 'create', name, '--replication-policy', 'automatic')
    version = gcloud('secrets', 'versions', 'add', name, '--data-file=-', data=json.dumps(bundle).encode())
    gcloud('secrets', 'add-iam-policy-binding', name, '--member', 'serviceAccount:' + RUNTIME,
           '--role', 'roles/secretmanager.secretAccessor')
    info = json.loads(INFO.read_text())
    info['secret_versions'][name] = version['name'].rsplit('/', 1)[1]
    save(info)
    print('Stored dedicated read-only integration; connect/update is needed to attach its new version.')


def connect():
    """Enable the previously configured allowlisted Discord and read-only tools."""
    info = json.loads(INFO.read_text())
    secret = 'cardinal-a3-google-readonly'
    if secret not in info['secret_versions']:
        raise RuntimeError('Run the read-only google action before connect.')
    name = 'projects/' + PROJECT + '/locations/' + REGION + '/instances/' + PLAN['instance_name']
    current = api('GET', name)
    containers = current['containers']
    variables = [x for x in containers[0]['env'] if x['name'] not in {'A3_DISCORD_ENABLED','A3_GOOGLE_READONLY'}]
    variables.extend([{'name':'A3_DISCORD_ENABLED','value':'true'},
        {'name':'A3_GOOGLE_READONLY','valueSource':{'secretKeyRef':{'secret':secret,'version':info['secret_versions'][secret]}}}])
    containers[0]['env'] = variables
    operation = api('PATCH', name + '?updateMask=containers', {'containers':containers})
    info['connect_operation'] = operation['name']
    save(info)
    print('Connecting configured Discord and read-only tools:', operation['name'])


def build():
    info = json.loads(INFO.read_text())
    tag = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ').lower()
    image = REGION + '-docker.pkg.dev/' + PROJECT + '/' + REPO + '/assistant:' + tag
    config = {'steps': [{'name': 'gcr.io/cloud-builders/docker',
                         'args': ['build', '-t', image, '.']}],
              'images': [image], 'timeout': '1200s',
              'options': {'logging': 'CLOUD_LOGGING_ONLY', 'machineType': 'E2_HIGHCPU_8'},
              'serviceAccount': 'projects/' + PROJECT + '/serviceAccounts/' + BUILDER}
    path = WORK / 'cloudbuild-config.json'
    path.write_text(json.dumps(config, indent=2))
    with tempfile.TemporaryDirectory(prefix='cardinal-build-context-', dir=WORK) as temporary:
        context = Path(temporary)
        for name in ('Dockerfile', '.dockerignore', '.gcloudignore'):
            shutil.copyfile(ROOT / name, context / name)
        for name in ('src', 'tests'):
            shutil.copytree(ROOT / name, context / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in ('SOUL.md', 'memories/USER.md'):
            target = context / 'config' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / 'config' / name, target)
        shutil.copytree(ROOT / 'config/skills', context / 'config/skills')
        shutil.copytree(ROOT / 'config/scripts', context / 'config/scripts')
        manifest = sorted(str(p.relative_to(context)) for p in context.rglob('*') if p.is_file())
        (ROOT / 'evidence/build_context_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        result = gcloud('builds', 'submit', str(context), '--config', str(path), '--region', REGION,
                        '--gcs-source-staging-dir', 'gs://' + SOURCE_BUCKET + '/source', '--async')
    info.update(image=image, build_id=result['id'])
    save(info)
    print(json.dumps({'build_id': result['id'], 'image': image, 'log_url': result.get('logUrl')}), flush=True)


def token():
    result = subprocess.run(['gcloud', 'auth', 'print-access-token'], capture_output=True, check=True)
    return result.stdout.decode().strip()


def api(method, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request('https://run.googleapis.com/v2/' + path, data=body,
                                     method=method, headers={'Authorization': 'Bearer ' + token(),
                                                             'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # API error responses identify configuration issues, never supplied secret values.
        raise RuntimeError('Cloud Run HTTP ' + str(error.code) + ': ' + error.read().decode()[:1800]) from error


def deploy():
    info = json.loads(INFO.read_text())
    build_info = gcloud('builds', 'describe', info['build_id'], '--region', REGION)
    if build_info['status'] != 'SUCCESS':
        raise RuntimeError('Build is not successful: ' + build_info['status'])
    image = build_info.get('results', {}).get('images', [{}])[0]
    if not image.get('digest'):
        raise RuntimeError('No immutable built image digest')
    immutable = info['image'].rsplit(':', 1)[0] + '@' + image['digest']
    env = {
        'NVIDIA_MODEL_ID': PLAN['cloud_provider']['model'],
        'OLLAMA_BASE_URL': PLAN['local_provider']['base_url'],
        'OLLAMA_MODEL': PLAN['local_provider']['model'],
        'DISCORD_ALLOWED_USERS': info['discord_allowed_users'],
        'DISCORD_HOME_CHANNEL': info['discord_home_channel'],
        'DISCORD_FREE_RESPONSE_CHANNELS': info['discord_home_channel'],
        'DISCORD_AUTO_THREAD': 'false', 'DISCORD_REACTIONS': 'false',
        'HERMES_TIMEZONE': 'America/Los_Angeles', 'A3_DISCORD_ENABLED': 'false',
    }
    variables = [{'name': key, 'value': value} for key, value in env.items()]
    for key, name in [('NVIDIA_API_KEY', 'cardinal-a3-nvidia'), ('TS_AUTHKEY', 'cardinal-a3-tailscale'),
                      ('DISCORD_BOT_TOKEN', 'cardinal-a3-discord'), ('API_SERVER_KEY', 'cardinal-a3-gateway')]:
        variables.append({'name': key, 'valueSource': {'secretKeyRef': {
            'secret': name, 'version': info['secret_versions'][name]}}})
    payload = {
        'launchStage': 'BETA', 'serviceAccount': RUNTIME, 'restartPolicy': 'ALWAYS',
        'ingress': 'INGRESS_TRAFFIC_ALL', 'invokerIamDisabled': True,
        'labels': {'assignment': 'a3', 'application': 'cardinal'},
        'volumes': [{'name': 'agent-state', 'gcs': {'bucket': BUCKET, 'readOnly': False,
            'mountOptions': ['uid=10000', 'gid=10000', 'file-mode=600', 'dir-mode=700']}}],
        'containers': [{'image': immutable, 'ports': [{'containerPort': 8080}],
            'resources': {'limits': {'cpu': '1', 'memory': '2Gi'}, 'startupCpuBoost': True},
            'env': variables, 'volumeMounts': [{'name': 'agent-state', 'mountPath': '/mnt/cardinal-state'}],
            'startupProbe': {'httpGet': {'path': '/healthz', 'port': 8080},
                             'periodSeconds': 10, 'timeoutSeconds': 5, 'failureThreshold': 24}}],
    }
    parent = 'projects/' + PROJECT + '/locations/' + REGION + '/instances'
    operation = api('POST', parent + '?instance_id=' + PLAN['instance_name'], payload)
    info.update(instance_operation=operation['name'], immutable_image=immutable)
    save(info)
    (ROOT / 'deploy/instance-template.json').write_text(json.dumps(payload, indent=2) + '\n')
    print('Created Cloud Run Instance operation:', operation['name'], flush=True)


def update():
    info = json.loads(INFO.read_text())
    build_info = gcloud('builds', 'describe', info['build_id'], '--region', REGION)
    if build_info['status'] != 'SUCCESS':
        raise RuntimeError('Build is not successful: ' + build_info['status'])
    digest = build_info['results']['images'][0]['digest']
    immutable = info['image'].rsplit(':', 1)[0] + '@' + digest
    name = 'projects/' + PROJECT + '/locations/' + REGION + '/instances/' + PLAN['instance_name']
    current = api('GET', name)
    containers = current['containers']
    containers[0]['image'] = immutable
    google_secret = 'cardinal-a3-google-readonly'
    if google_secret in info['secret_versions']:
        variables = [item for item in containers[0]['env'] if item['name'] != 'A3_GOOGLE_READONLY']
        variables.append({'name': 'A3_GOOGLE_READONLY', 'valueSource': {'secretKeyRef': {
            'secret': google_secret, 'version': info['secret_versions'][google_secret]}}})
        containers[0]['env'] = variables
    operation = api('PATCH', name + '?updateMask=containers', {'containers': containers})
    info.update(update_operation=operation['name'], immutable_image=immutable)
    save(info)
    (ROOT / 'deploy/instance-template.json').write_text(json.dumps(
        {key: current[key] for key in ('containers', 'volumes', 'serviceAccount', 'restartPolicy',
                                      'ingress', 'invokerIamDisabled')}, indent=2) + '\n')
    print('Updating existing instance:', operation['name'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'google', 'build', 'deploy', 'connect', 'update', 'status'])
    action = parser.parse_args().action
    if action == 'prepare':
        prepare()
    elif action == 'google':
        google()
    elif action == 'connect':
        connect()
    elif action == 'build':
        build()
    elif action == 'deploy':
        deploy()
    elif action == 'update':
        update()
    else:
        print(json.dumps(api('GET', 'projects/' + PROJECT + '/locations/' + REGION + '/instances/' + PLAN['instance_name']), indent=2))
