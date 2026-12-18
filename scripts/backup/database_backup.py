"""Daily full snapshot; failed backup never invokes retention."""
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from common import (client,bucket,tls_url,sha_file,remote_sha,put_json,get_json,
                    list_objects,manifest_key,verified_manifests,plan_retention,docker_pg,
                    run,PREFIX,MARKER,retention_ready)


def main():
    start=time.monotonic()
    major=os.environ['BACKUP_PG_MAJOR']
    if not re.fullmatch(r'1[0-9]|2[0-9]',major):raise ValueError('Set BACKUP_PG_MAJOR to the actual server major version')
    now=datetime.now(timezone.utc)
    stamp=now.strftime('%Y-%m-%dT%H%M%SZ')
    run_id=os.environ['GITHUB_RUN_ID'];attempt=os.environ.get('GITHUB_RUN_ATTEMPT','1')
    if not all(s.isdigit() for s in (run_id,attempt)):raise ValueError('Invalid workflow run ID')
    key=f"{PREFIX}{now:%Y/%m}/dairyai-{stamp}-{run_id}-{attempt}.dump.age"
    identifier=os.getenv('BACKUP_DATABASE_IDENTIFIER','dairyai-production')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',identifier):raise ValueError('Invalid database identifier')
    s3=client()
    verified=False; uploaded=False
    with tempfile.TemporaryDirectory(prefix='dairyai-backup-') as directory:
        work=Path(directory)
        archive=work/'database.dump'; encrypted=work/'database.dump.age'
        env={**os.environ,'PGDATABASE':tls_url(os.environ['RENDER_DATABASE_URL'])}
        print('Checking PostgreSQL major version and TLS connection')
        version=docker_pg(major,work,['psql','-X','-At','-v','ON_ERROR_STOP=1','-c','SHOW server_version_num'],env=env)
        if int(version)//10000!=int(major):
            raise RuntimeError('BACKUP_PG_MAJOR must match production PostgreSQL major')
        print('Creating and validating full custom dump')
        docker_pg(major,work,['pg_dump','--format=custom','--compress=6','--file=/backup/database.dump'],env=env)
        docker_pg(major,work,['pg_restore','--list','/backup/database.dump'])
        checksum=sha_file(archive)
        print('Encrypting archive locally')
        run(['age','-r',os.environ['BACKUP_AGE_RECIPIENT'],'-o',str(encrypted),str(archive)])
        encrypted_sha=sha_file(encrypted); enc_size=encrypted.stat().st_size
        try:
            print('Uploading and verifying encrypted bytes')
            s3.upload_file(str(encrypted),bucket(),key,ExtraArgs={'ContentType':'application/octet-stream'})
            uploaded=True
            remote_hash,remote_size=remote_sha(s3,key)
            if (remote_hash,remote_size)!=(encrypted_sha,enc_size):
                raise RuntimeError('Encrypted upload checksum mismatch')
            manifest={'status':'VERIFIED','timestamp_utc':now.isoformat(),'backup_day':now.date().isoformat(),
                      'postgres_major':int(major),'database_identifier':identifier,'object':key,
                      'dump_bytes':archive.stat().st_size,'sha256':checksum,
                      'encrypted_bytes':enc_size,'encrypted_sha256':encrypted_sha,
                      'workflow_run_id':run_id,'workflow_run_attempt':attempt,
                      'duration_seconds':round(time.monotonic()-start,2)}
            put_json(s3,manifest_key(key),manifest)
            verified=True
            put_json(s3,PREFIX+'latest.json',manifest)
        except Exception:
            # A failed verification may only remove this run's new object,
            # never a previous successful snapshot or its manifest.
            if uploaded and not verified:
                try:s3.delete_object(Bucket=bucket(),Key=key)
                except Exception:pass
            raise
    manifests=verified_manifests(s3)
    print(f"Verified backup: {enc_size} encrypted bytes; {len(manifests)} verified objects before retention")
    # Explicit gate: 3 separate daily snapshots and successful offline restore.
    if os.getenv('BACKUP_RETENTION_ENABLED','false').lower()=='true':
        marker=get_json(s3,MARKER,optional=True)
        if not retention_ready(manifests,marker,identifier):
            print('Retention withheld: three successful days and offline restore marker required')
        else:
            keep,old=plan_retention(manifests)
            protected={m['object'] for m in keep}
            # Current new backup must be retained. Only verified manifests
            # belonging to this dedicated database identifier may be removed.
            if key not in protected or any(m['database_identifier']!=identifier for m in manifests):
                raise RuntimeError('Retention safety check failed')
            for m in old:
                s3.delete_object(Bucket=bucket(),Key=m['object'])
                s3.delete_object(Bucket=bucket(),Key=manifest_key(m['object']))
            print(f'Retained {len(keep)} successful daily snapshots; deleted {len(old)} older verified snapshots')
    objects=list(list_objects(s3))
    actual=sum(x['Size'] for x in objects)
    print(f'R2 bucket current bytes={actual}; backup duration seconds={time.monotonic()-start:.1f}')
    if actual>=8_000_000_000 or enc_size*8>=8_000_000_000:
        print('::warning::Backup bucket approaches the 10 GB-month Standard storage allowance; inspect account-wide usage')
    summary=os.getenv('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary,'a') as f:
            f.write(f'### Backup verified\n- UTC: {manifest["timestamp_utc"]}\n- Encrypted bytes: {enc_size}\n'
                    f'- R2 current bucket bytes: {actual}\n- Duration seconds: {time.monotonic()-start:.1f}\n')


if __name__=='__main__':
    try: main()
    except Exception as exc:
        print(f'Backup failed: {type(exc).__name__}; review workflow configuration. Previous verified snapshots are preserved before retention.',file=sys.stderr)
        # No stack trace or exception text that may contain credentials.
        sys.exit(1)
