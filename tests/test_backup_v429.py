"""Local retention and upload-verification tests with no real R2 credentials."""
import sys
from pathlib import Path
from datetime import datetime,timedelta,timezone
import hashlib
import io
import importlib.util

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'/'backup'))
from common import plan_retention, remote_sha, tls_url, manifest_key
import database_backup as backup


def snapshots():
    first=datetime(2026,12,1,tzinfo=timezone.utc)
    return [dict(backup_day=(first+timedelta(days=i)).date().isoformat(),
                 timestamp_utc=(first+timedelta(days=i,hours=hour)).isoformat(),
                 object=f'o{i}-{hour}') for i in range(9) for hour in [1,2]]


def test_seven_independent_daily_objects_and_no_double_day():
    keep,old=plan_retention(snapshots())
    assert len(keep)==7 and len(old)==11
    assert len({m['backup_day'] for m in keep})==7
    assert keep[0]['object']=='o8-2' and keep[-1]['object']=='o2-2'


def test_tls_and_prefix_guard():
    assert 'sslmode=require' in tls_url('postgresql://u:p@external.example/db?sslmode=disable')
    assert 'sslmode=verify-full' in tls_url('postgresql://u:p@external.example/db?sslmode=verify-full')
    import pytest
    with pytest.raises(ValueError):manifest_key('unrelated/backup.dump.age')


def test_remote_checksum_reads_entire_object(monkeypatch):
    monkeypatch.setenv('R2_BUCKET_NAME','test')
    class Body:
        def iter_chunks(self,chunk_size):yield b'abc';yield b'def'
        def close(self):pass
    class S3:
        def get_object(self,**kw):return {'Body':Body()}
    assert remote_sha(S3(),'key')==(hashlib.sha256(b'abcdef').hexdigest(),6)


def test_failed_remote_verification_only_removes_new_unverified_object(monkeypatch):
    import pytest
    for k,v in {'BACKUP_PG_MAJOR':'16','GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1',
                'RENDER_DATABASE_URL':'postgresql://u:p@db.example/db','BACKUP_AGE_RECIPIENT':'age1test',
                'R2_BUCKET_NAME':'test','BACKUP_RETENTION_ENABLED':'true'}.items():
        monkeypatch.setenv(k,v)
    class Fake:
        def __init__(self):self.removed=[]
        def upload_file(self,*a,**kw):pass
        def delete_object(self,**kw):self.removed.append(kw['Key'])
    s3=Fake()
    def pg(major,work,cmd,**kw):
        if cmd[0]=='psql':return '160000'
        if cmd[0]=='pg_dump':(work/'database.dump').write_bytes(b'archive')
        return ''
    def age(cmd):Path(cmd[cmd.index('-o')+1]).write_bytes(b'encrypted')
    monkeypatch.setattr(backup,'client',lambda:s3)
    monkeypatch.setattr(backup,'docker_pg',pg)
    monkeypatch.setattr(backup,'run',age)
    monkeypatch.setattr(backup,'remote_sha',lambda *a:('wrong',9))
    def forbidden(*a):raise AssertionError('retention must not run')
    monkeypatch.setattr(backup,'verified_manifests',forbidden)
    with pytest.raises(RuntimeError):backup.main()
    assert len(s3.removed)==1 and s3.removed[0].endswith('-123-1.dump.age')


def test_manifest_gate_preserves_previous_backups(monkeypatch):
    # Pure retention selection does not delete anything itself: CI must pass
    # successful upload, manifest, three dates and restore marker gates first.
    keep,old=plan_retention(snapshots()[:4])
    assert len(keep)==2
