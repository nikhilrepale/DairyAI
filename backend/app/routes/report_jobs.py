"""Durable, bounded reports. Same builders and authorization as legacy exports.

No login token or plaintext bank file is stored in the job. The database is the
existing durable storage backend; encrypted, short-lived output is size-capped.
"""
import asyncio
import logging
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer
from starlette.concurrency import run_in_threadpool

from ..database import get_db, SessionLocal
from ..models import Dairy, DairyMembership, User, Customer, V3FarmerLogin, ReportJob
from ..security import EcosystemDep, TenantContext
from ..services.admission import report_slot
from . import experience, banking, payroll, ecosystem

router = APIRouter(prefix='/api/v3/report-jobs', tags=['report jobs'])
logger = logging.getLogger('dairyai.reports')
MAX_JOBS = 20
MAX_FILE_BYTES = 8 * 1024 * 1024
# Encrypted output size bound (including Fernet expansion). Never store
# unbounded files in the small PostgreSQL database.
MAX_TOTAL_BYTES = 24 * 1024 * 1024
RETENTION = timedelta(hours=6)
LEASE = timedelta(minutes=15)
KINDS = ('OWNER_BILLS', 'SETTLEMENT', 'BANK_EXPORT', 'PAYROLL_BANK', 'PAYROLL_PDF', 'FARMER_BILLS', 'ADVANCE_PDF')


class ReportIn(BaseModel):
    request_id: UUID
    kind: Literal['OWNER_BILLS','SETTLEMENT','BANK_EXPORT','PAYROLL_BANK','PAYROLL_PDF','FARMER_BILLS','ADVANCE_PDF']
    period_id: int | None = Field(None, gt=0)
    customer_id: int | None = Field(None, gt=0)
    customer_ids: list[int] | None = Field(None, max_length=2500)
    line_ids: list[int] | None = Field(None,max_length=2500)
    run_id: int | None = Field(None, gt=0)
    start: date | None = None
    end: date | None = None
    amount: Decimal | None = Field(None, gt=0, le=100000000)
    payment_date: date | None = None
    subscription_expected: Decimal | None = Field(None, ge=0)

    @model_validator(mode='after')
    def required(self):
        required = {'OWNER_BILLS': ('period_id',), 'SETTLEMENT': ('period_id',),
                    'BANK_EXPORT': ('period_id','payment_date','subscription_expected'),
                    'PAYROLL_BANK': ('run_id',), 'PAYROLL_PDF': ('run_id',), 'FARMER_BILLS': ('start','end'),
                    'ADVANCE_PDF': ('amount',)}
        if any(getattr(self,k) is None for k in required[self.kind]):
            raise ValueError('Missing report parameters')
        if self.kind == 'FARMER_BILLS' and (self.end < self.start or (self.end-self.start).days > 366):
            raise ValueError('Invalid report date range')
        if self.customer_ids is not None and (self.kind!='OWNER_BILLS' or self.customer_id is not None or not self.customer_ids or min(self.customer_ids)<=0):
            raise ValueError('Invalid farmer selection')
        if self.line_ids is not None and (self.kind!='PAYROLL_PDF' or not self.line_ids or min(self.line_ids)<=0):
            raise ValueError('Invalid salary selection')
        return self


def now():
    return datetime.now(timezone.utc)


def cipher():
    # Shared with the existing encrypted bank data by default. An independent
    # report-only key can be configured; retain it across API deploys.
    key = os.getenv('REPORT_OUTPUT_KEY') or os.getenv('BANK_DATA_KEY')
    try:
        return Fernet(key.encode('ascii'))
    except (AttributeError, ValueError, TypeError):
        raise HTTPException(503, 'Report encryption key not configured') from None


def authorize(role, kind):
    allowed = {'OWNER_BILLS': {'OWNER','MANAGER'}, 'SETTLEMENT': {'OWNER','MANAGER'},
               'BANK_EXPORT': {'OWNER'}, 'PAYROLL_BANK': {'OWNER'}, 'PAYROLL_PDF': {'OWNER'},
               'FARMER_BILLS': {'FARMER'}, 'ADVANCE_PDF': {'FARMER'}}
    if role not in allowed[kind]:
        raise HTTPException(403, 'Report not permitted for this role')


def query_jobs(db):
    return db.query(ReportJob).options(defer(ReportJob.output))


def lock_admission(db):
    # Transaction-level PostgreSQL lock: no extra connection or long-held
    # session advisory lock. SQLite tests use single process + serial requests.
    if db.bind.dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(429, 1)'))


def job_json(job):
    return {'id': job.id, 'kind': job.kind, 'status': job.status,
            'created_at': job.created_at.isoformat() if job.created_at else None,
            'error': job.error}


def owned(db, ctx, job_id):
    job = query_jobs(db).filter_by(id=str(job_id), dairy_id=ctx.dairy.id,
                                   user_id=ctx.user.id).first()
    if not job:
        raise HTTPException(404, 'Report not found')
    authorize(ctx.membership.role, job.kind)
    if job.role!=ctx.membership.role:
        raise HTTPException(403,'Report role changed')
    if job.role=='FARMER':
        link=db.query(V3FarmerLogin.farmer_id).filter_by(dairy_id=ctx.dairy.id,user_id=ctx.user.id).scalar()
        if link is None or job.parameters.get('_farmer_id')!=link:
            raise HTTPException(403,'Farmer report access changed')
    return job


def cleanup(db):
    # Only report jobs and encrypted outputs are deleted here, never dairy data.
    db.query(ReportJob).filter(ReportJob.finished_at < now()-RETENTION,
                               ReportJob.status.in_(['COMPLETED','FAILED'])).delete(synchronize_session=False)


@router.post('', status_code=202)
def submit(body: ReportIn, ctx: EcosystemDep, request: Request, db: Session = Depends(get_db)):
    authorize(ctx.membership.role, body.kind)
    cipher()
    key = str(body.request_id)
    params = body.model_dump(mode='json', exclude={'request_id','kind'}, exclude_none=True)
    if ctx.membership.role=='FARMER':
        params['_farmer_id']=ecosystem.farmer_scope(ctx,db)
    lock_admission(db)
    existing = query_jobs(db).filter_by(id=key).first()
    if existing:
        if (existing.dairy_id, existing.user_id, existing.kind, existing.parameters) != (
                ctx.dairy.id, ctx.user.id, body.kind, params):
            raise HTTPException(409, 'Report request ID already used')
        result = job_json(existing)
    else:
        # Bound total retained job count as well as pending count. All jobs
        # expire, and no new report is admitted when capacity is exhausted.
        cleanup(db)
        active = db.query(func.count(ReportJob.id)).filter(ReportJob.status.in_(['PENDING','PROCESSING'])).scalar()
        if active >= MAX_JOBS or db.query(func.count(ReportJob.id)).scalar() >= 200:
            raise HTTPException(429, 'Report queue is full; retry later', headers={'Retry-After':'30'})
        row = ReportJob(id=key, dairy_id=ctx.dairy.id, user_id=ctx.user.id,
                        role=ctx.membership.role, kind=body.kind, parameters=params, status='PENDING')
        db.add(row)
        try: db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'Report request ID already used') from None
        result = job_json(row)
    db.commit()
    wake(request)
    return result


@router.get('')
def list_recent(ctx: EcosystemDep, db: Session = Depends(get_db)):
    jobs=query_jobs(db).filter_by(dairy_id=ctx.dairy.id,user_id=ctx.user.id,
                                 role=ctx.membership.role).order_by(ReportJob.created_at.desc()).limit(20).all()
    result=[]
    farmer_id=ecosystem.farmer_scope(ctx,db) if ctx.membership.role=='FARMER' else None
    for job in jobs:
        if job.role=='FARMER' and job.parameters.get('_farmer_id')!=farmer_id:
            continue
        result.append(job_json(job))
    return {'jobs':result}


@router.get('/{job_id}')
def status(job_id: UUID, ctx: EcosystemDep, db: Session = Depends(get_db)):
    return job_json(owned(db,ctx,job_id))


@router.post('/{job_id}/retry', status_code=202)
def retry(job_id: UUID, ctx: EcosystemDep, request: Request, db: Session = Depends(get_db)):
    cipher()
    lock_admission(db)
    job = owned(db,ctx,job_id)
    if job.status == 'FAILED':
        active=db.query(func.count(ReportJob.id)).filter(ReportJob.status.in_(['PENDING','PROCESSING'])).scalar()
        if active>=MAX_JOBS: raise HTTPException(429,'Report queue is full',headers={'Retry-After':'30'})
        job.status='PENDING'; job.error=None; job.finished_at=None; job.started_at=None; job.claim_id=None
    result=job_json(job)
    db.commit(); wake(request)
    return result


@router.get('/{job_id}/file')
def file(job_id: UUID, ctx: EcosystemDep, db: Session = Depends(get_db)):
    job=owned(db,ctx,job_id)
    if job.status!='COMPLETED' or not job.output:
        raise HTTPException(409,'Report is not available')
    encrypted,media_type,disposition=job.output,job.media_type,job.disposition
    db.rollback()
    try: content=cipher().decrypt(encrypted)
    except InvalidToken: raise HTTPException(503,'Report encryption key changed') from None
    return Response(content,media_type=media_type,headers={
        'Content-Disposition':disposition, 'Cache-Control':'private, no-store',
        'X-Content-Type-Options':'nosniff'})


def worker_context(db, dairy_id, user_id, role, kind):
    user=db.get(User,user_id)
    dairy=db.query(Dairy).filter_by(id=dairy_id,active=True).first()
    membership=db.query(DairyMembership).filter_by(dairy_id=dairy_id,user_id=user_id,active=True,role=role).first()
    if not user or not user.active or not dairy or not membership:
        raise HTTPException(403,'Report permission no longer active')
    authorize(role,kind)
    if role=='FARMER':
        link=db.query(V3FarmerLogin).filter_by(dairy_id=dairy_id,user_id=user_id).first()
        customer=db.query(Customer).filter_by(dairy_id=dairy_id,id=link.farmer_id,active=True).first() if link else None
        if not customer or (customer.phone or '')!=(user.phone or ''):
            raise HTTPException(403,'Farmer access must be reverified')
    return TenantContext(user=user,dairy=dairy,membership=membership)


def claim_job():
    with SessionLocal() as db:
        lock_admission(db)
        cleanup(db)
        # In-flight job survives deploy. The lease is deliberately much longer
        # than normal generation. A stale bank job cannot commit against a
        # replaced claim, because its audit and job completion commit together.
        db.query(ReportJob).filter(ReportJob.status=='PROCESSING',
            ReportJob.started_at < now()-LEASE).update(
                {'status':'PENDING','claim_id':None,'started_at':None},synchronize_session=False)
        if db.query(ReportJob.id).filter_by(status='PROCESSING').first():
            db.commit(); return None
        job=query_jobs(db).filter_by(status='PENDING').order_by(ReportJob.created_at,ReportJob.id).first()
        if not job:
            db.commit(); return None
        job.status='PROCESSING'; job.started_at=now(); job.claim_id=str(uuid4())
        claimed=(job.id,job.claim_id,job.dairy_id,job.user_id,job.role,job.kind,job.parameters)
        db.commit()
        return claimed


def generate(db, ctx, kind, p):
    day=lambda k: date.fromisoformat(p[k])
    if kind=='OWNER_BILLS':
        return experience.download_finalized_bills_pdf(p['period_id'],ctx,p.get('customer_id'),db,customer_ids=','.join(map(str,p['customer_ids'])) if p.get('customer_ids') else None)
    if kind=='SETTLEMENT':
        return experience.download_settlement_excel(p['period_id'],ctx,db)
    if kind=='BANK_EXPORT':
        return banking.build_bank_export(p['period_id'],ctx,day('payment_date'),Decimal(p['subscription_expected']),db,commit=False)
    if kind=='PAYROLL_BANK':
        return payroll.build_salary_bank(db,ctx,p['run_id'])
    if kind=='PAYROLL_PDF':
        return payroll.payroll_slips_pdf(p['run_id'],ctx,line_ids=','.join(map(str,p['line_ids'])) if p.get('line_ids') else None,db=db)
    if kind=='FARMER_BILLS':
        return ecosystem.download_farmer_bills_pdf(ctx,day('start'),day('end'),db)
    return ecosystem.farmer_advance_request_pdf(ctx,Decimal(p['amount']),db)


def process_one():
    if not report_slot.acquire(blocking=False):
        return False
    try:
        claim=claim_job()
        if not claim: return False
        job_id,claim_id,dairy_id,user_id,role,kind,params=claim
        try:
            with SessionLocal() as db:
                ctx=worker_context(db,dairy_id,user_id,role,kind)
                if role=='FARMER' and ecosystem.farmer_scope(ctx,db)!=params.get('_farmer_id'):
                    raise HTTPException(403,'Farmer report access changed')
                response=generate(db,ctx,kind,params)
                if not response.body or len(response.body)>MAX_FILE_BYTES:
                    raise HTTPException(422,'Report exceeds size limit; select a smaller report')
                encrypted=cipher().encrypt(response.body)
                lock_admission(db)
                job=query_jobs(db).filter_by(id=job_id,claim_id=claim_id,status='PROCESSING').with_for_update().first()
                if not job: return True  # Stale lease: session close rolls back bank export too.
                total=db.query(func.coalesce(func.sum(func.length(ReportJob.output)),0)).scalar()
                if total+len(encrypted)>MAX_TOTAL_BYTES:
                    raise HTTPException(429,'Report storage full; retry after older reports expire')
                job.output=encrypted;job.media_type=response.media_type
                job.disposition=response.headers.get('Content-Disposition','attachment')
                job.status='COMPLETED';job.finished_at=now();job.error=None
                db.commit()  # Bank export audit/remittance + job output are atomic.
            logger.info('report completed kind=%s bytes=%d',kind,len(response.body))
        except Exception as exc:
            # No request parameters, bank fields, traceback messages or output logged.
            logger.warning('report failed kind=%s error_type=%s',kind,type(exc).__name__)
            with SessionLocal() as db:
                job=query_jobs(db).filter_by(id=job_id,claim_id=claim_id,status='PROCESSING').with_for_update().first()
                if job:
                    job.status='FAILED'; job.finished_at=now()
                    job.error=(f'Report failed (HTTP {exc.status_code}); check details or retry'
                               if isinstance(exc,HTTPException) else 'Report generation failed; retry')
                    db.commit()
        return True
    finally:
        report_slot.release()


def wake(request):
    # threading.Event is safe from sync FastAPI endpoints. Worker observes it
    # via loop.call_soon_threadsafe, so idle operation does not poll the DB.
    loop=getattr(request.app.state,'report_loop',None)
    event=getattr(request.app.state,'report_wakeup',None)
    if loop and event: loop.call_soon_threadsafe(event.set)


def install_worker(app):
    @app.on_event('startup')
    async def start():
        app.state.report_loop=asyncio.get_running_loop()
        app.state.report_wakeup=asyncio.Event()
        app.state.report_wakeup.set()
        if os.getenv('REPORT_WORKER_ENABLED','1')!='1' or not (os.getenv('REPORT_OUTPUT_KEY') or os.getenv('BANK_DATA_KEY')): return

        async def worker():
            while True:
                try:
                    await asyncio.wait_for(app.state.report_wakeup.wait(),timeout=300)
                except asyncio.TimeoutError: pass
                app.state.report_wakeup.clear()
                try:
                    # A single bounded thread; sleep between jobs so milk
                    # writes need not compete with a continuous report burst.
                    while True:
                        gate = getattr(app.state, 'admission_gate', None)
                        if gate:
                            accepted, _ = await gate.acquire('report')
                            if not accepted:
                                await asyncio.sleep(5)
                                continue
                        try:
                            processed = await run_in_threadpool(process_one)
                        finally:
                            if gate:
                                gate.release('report')
                        if processed:
                            await asyncio.sleep(1)
                        elif not report_slot.acquire(blocking=False):
                            await asyncio.sleep(5)
                        else:
                            report_slot.release();break
                except Exception as exc:
                    logger.warning('report worker unavailable error_type=%s',type(exc).__name__)
        app.state.report_task=asyncio.create_task(worker(),name='dairyai-report-worker')

    @app.on_event('shutdown')
    async def stop():
        task=getattr(app.state,'report_task',None)
        if task:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
