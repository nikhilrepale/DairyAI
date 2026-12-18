"""Private R2 backup helpers; never log connection URLs, tokens or key material."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

PREFIX = 'dairyai-backups/production/'
MANIFESTS = PREFIX + 'manifests/'
MARKER = PREFIX + 'restore-test.json'
NAME = re.compile(r'^dairyai-backups/production/\d{4}/\d{2}/dairyai-(\d{4}-\d{2}-\d{2})T\d{6}Z-[0-9]+-[0-9]+\.dump\.age$')


def client():
    return boto3.client('s3', endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'], aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
        region_name='auto', config=Config(connect_timeout=10, read_timeout=120, retries={'max_attempts':3},
                                         request_checksum_calculation='when_required',
                                         response_checksum_validation='when_required'))


def bucket():
    return os.environ['R2_BUCKET_NAME']


def run(args, *, env=None, capture=False):
    # Command errors can contain database identifiers/URLs. Suppress their raw
    # stderr in CI, but make the failing operation and exit code visible.
    result = subprocess.run(args, env=env, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise RuntimeError(f'{Path(args[0]).name} stage failed (exit {result.returncode})')
    return result.stdout.decode().strip() if capture else ''


def tls_url(raw):
    parsed = urlsplit(raw)
    if parsed.scheme not in ('postgresql','postgres') or not parsed.hostname or not parsed.path.strip('/'):
        raise ValueError('Expected PostgreSQL external connection URL')
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    # Never downgrade a stronger configured TLS policy.
    if params.get('sslmode') not in ('require','verify-ca','verify-full'):
        params['sslmode'] = 'require'
    params['connect_timeout'] = '15'
    return urlunsplit(parsed._replace(query=urlencode(params)))


def sha_file(path):
    with open(path,'rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def remote_sha(s3,key,destination=None):
    result=s3.get_object(Bucket=bucket(),Key=key)
    sha=hashlib.sha256(); size=0
    out=open(destination,'wb') if destination else None
    try:
        for chunk in result['Body'].iter_chunks(chunk_size=1024*1024):
            sha.update(chunk); size+=len(chunk)
            if out:out.write(chunk)
    finally:
        result['Body'].close()
        if out:out.close()
    return sha.hexdigest(),size


def put_json(s3,key,data):
    raw=json.dumps(data,sort_keys=True,separators=(',',':')).encode()
    s3.put_object(Bucket=bucket(),Key=key,Body=raw,ContentType='application/json')
    if get_json(s3,key)!=data:raise RuntimeError('Manifest verification failed')


def get_json(s3,key,optional=False):
    try:
        res=s3.get_object(Bucket=bucket(),Key=key)
        try:return json.loads(res['Body'].read(65536))
        finally:res['Body'].close()
    except ClientError as exc:
        if optional and exc.response['Error']['Code'] in ('NoSuchKey','404','NotFound'):return None
        raise


def list_objects(s3,prefix=''):
    for page in s3.get_paginator('list_objects_v2').paginate(Bucket=bucket(),Prefix=prefix):
        yield from page.get('Contents',[])


def manifest_key(key):
    if not NAME.fullmatch(key):raise ValueError('Unexpected backup object key')
    return MANIFESTS + key.rsplit('/',1)[1] + '.json'


def verified_manifests(s3):
    result=[]
    for item in list_objects(s3,MANIFESTS):
        m=get_json(s3,item['Key'])
        key=m.get('object','')
        if (m.get('status')=='VERIFIED' and NAME.fullmatch(key)
                and item['Key']==manifest_key(key)
                and m.get('backup_day')==NAME.fullmatch(key).group(1)):
            # If a prior cleanup was interrupted after deleting the snapshot,
            # don't count the orphaned manifest as a successful retained backup.
            try:head=s3.head_object(Bucket=bucket(),Key=key)
            except ClientError as exc:
                if exc.response['Error']['Code'] in ('NoSuchKey','404','NotFound'):continue
                raise
            if head['ContentLength']==m.get('encrypted_bytes'):
                result.append(m)
    return sorted(result,key=lambda m:(m['timestamp_utc'],m['object']),reverse=True)


def plan_retention(manifests, keep=7):
    """Newest verified object per UTC day, then latest seven days."""
    retained=[]; removed=[]; days=set()
    for m in sorted(manifests,key=lambda m:(m['timestamp_utc'],m['object']),reverse=True):
        day=m['backup_day']
        if day not in days and len(retained)<keep:
            retained.append(m);days.add(day)
        else:removed.append(m)
    return retained,removed


def docker_pg(major, work, command, *, env=None):
    # The URL is in the runner process environment only, never a command arg.
    args=['docker','run','--rm','--user',f'{os.getuid()}:{os.getgid()}',
          '-v',f'{work}:/backup','-w','/backup']
    if env is not None:args+=['-e','PGDATABASE']
    args += [f'postgres:{major}',*command]
    return run(args,env=env,capture=True)


def retention_ready(manifests,marker,identifier):
    if len({m['backup_day'] for m in manifests})<3 or not isinstance(marker,dict):
        return False
    if (marker.get('status')!='RESTORE_VERIFIED' or marker.get('database_identifier')!=identifier
        or not NAME.fullmatch(str(marker.get('object','')))
        or not re.fullmatch(r'[a-f0-9]{64}',str(marker.get('encrypted_sha256','')))
        or not marker.get('schema_revision')):
        return False
    from datetime import datetime,timezone,timedelta
    try: age=datetime.now(timezone.utc)-datetime.fromisoformat(marker['tested_at'])
    except (ValueError,TypeError,KeyError):return False
    # Monthly restore testing: stop deleting if verification is stale.
    if not timedelta(0)<=age<=timedelta(days=40):return False
    # The marker can refer to a backup already rotated out after verification.
    matching=[m for m in manifests if m['object']==marker['object']]
    return not matching or matching[0]['encrypted_sha256']==marker['encrypted_sha256']
