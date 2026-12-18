"""Run on a trusted machine with the OFFLINE age key, not in GitHub Actions.

Restores into a brand-new disposable PostgreSQL Docker container with no
published ports. It cannot target or overwrite the production database.
"""
import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4

from common import client,bucket,sha_file,remote_sha,get_json,put_json,manifest_key,run,PREFIX,MARKER


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--object',required=True,help='Full verified .dump.age object key')
    parser.add_argument('--identity',required=True,type=Path,help='Local age private identity file')
    parser.add_argument('--mark-verified',action='store_true',help='Write R2 restore-test marker after checks succeed')
    args=parser.parse_args()
    s3=client();m=get_json(s3,manifest_key(args.object))
    if m['status']!='VERIFIED' or m['object']!=args.object:raise RuntimeError('Backup not verified')
    major=int(m['postgres_major'])
    if not 10<=major<=29:raise ValueError('Unsupported major')
    name='dairyai-restore-'+uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix='dairyai-restore-') as temp:
        work=Path(temp);encrypted=work/'database.dump.age';archive=work/'database.dump'
        if remote_sha(s3,args.object,encrypted)!=(m['encrypted_sha256'],m['encrypted_bytes']):
            raise RuntimeError('Encrypted backup checksum mismatch')
        run(['age','-d','-i',str(args.identity.resolve()),'-o',str(archive),str(encrypted)])
        if sha_file(archive)!=m['sha256']:raise RuntimeError('Plain archive checksum mismatch')
        # Never expose the restore container to the internet or use a
        # production connection URL. Its local trust auth is isolated.
        run(['docker','run','-d','--name',name,'--network','none','-e','POSTGRES_HOST_AUTH_METHOD=trust',
             '-e','POSTGRES_DB=dairyai_restore',f'postgres:{major}'])
        try:
            for _ in range(60):
                try:
                    run(['docker','exec',name,'pg_isready','-U','postgres','-d','dairyai_restore']);break
                except RuntimeError:time.sleep(1)
            else:raise RuntimeError('Restore database did not start')
            run(['docker','cp',str(archive),name+':/tmp/database.dump'])
            run(['docker','exec',name,'pg_restore','--list','/tmp/database.dump'])
            run(['docker','exec',name,'pg_restore','--exit-on-error','--no-owner','--no-acl',
                 '-U','postgres','-d','dairyai_restore','/tmp/database.dump'])
            def sql(query):
                return run(['docker','exec',name,'psql','-X','-At','-v','ON_ERROR_STOP=1','-U','postgres',
                            '-d','dairyai_restore','-c',query],capture=True)
            tables=('dairies','customers','v3_milk_collections','billing_periods','customer_bills','ledger_entries')
            counts={t:int(sql('SELECT count(*) FROM '+t)) for t in tables}
            revisions=sql('SELECT version_num FROM alembic_version')
            extensions=sql('SELECT extname FROM pg_extension ORDER BY extname').splitlines()
            invalid=sql("""SELECT count(*) FROM v3_milk_collections m
                LEFT JOIN customers c ON c.id=m.farmer_id AND c.dairy_id=m.dairy_id
                WHERE c.id IS NULL""")
            duplicates=sql("""SELECT count(*) FROM (SELECT dairy_id,client_request_id
                FROM v3_milk_collections GROUP BY dairy_id,client_request_id HAVING count(*)>1) d""")
            invalid_bills=sql("""SELECT count(*) FROM customer_bills b
                LEFT JOIN customers c ON c.id=b.customer_id AND c.dairy_id=b.dairy_id
                LEFT JOIN billing_periods p ON p.id=b.period_id AND p.dairy_id=b.dairy_id
                WHERE c.id IS NULL OR p.id IS NULL""")
            invalid_constraints=sql("SELECT count(*) FROM pg_constraint WHERE NOT convalidated")
            if not revisions or any(int(x) for x in (invalid,duplicates,invalid_bills,invalid_constraints)):
                raise RuntimeError('Restored DairyAI integrity check failed')
            print(json.dumps({'record_counts':counts,'alembic_revision':revisions,'extensions':extensions},indent=2))
            if args.mark_verified:
                put_json(s3,MARKER,{'status':'RESTORE_VERIFIED','database_identifier':m['database_identifier'],
                    'object':args.object,'encrypted_sha256':m['encrypted_sha256'],
                    'tested_at':datetime.now(timezone.utc).isoformat(),'postgres_major':major,
                    'schema_revision':revisions})
            print('Restore completed into isolated database; verification passed.')
        finally:
            run(['docker','rm','-f','-v',name])


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(f'Restore test failed: {type(exc).__name__}',file=sys.stderr);sys.exit(1)
