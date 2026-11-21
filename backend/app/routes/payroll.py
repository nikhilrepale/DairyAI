"""Owner-managed monthly staff payroll, separate from milk settlement and farmer payouts.

Creating an XLSX is an export only: it never initiates a bank transfer or marks
anyone as paid. Workers who are also farmers have two independent entitlements.
"""
from __future__ import annotations

import html
from zoneinfo import ZoneInfo
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (Customer, DairyBankBranch, DairyWorker, SalaryLine, SalaryRun,
                      BillingPeriod, DairyMembership, User)
from ..security import OwnerDep, OwnerManagerDep
from ..services.audit import record_audit
from ..services.banking import (BankConfigurationError, build_payment_xlsx,
                                encrypt_details, decrypt_details, masked_details,
                                validate_details)
from .banking import AccountIn

router = APIRouter(prefix='/api/v2/payroll', tags=['monthly staff payroll'])
CENT = Decimal('0.01')


def money(amount):
    return Decimal(str(amount)).quantize(CENT,rounding=ROUND_HALF_UP)


def salary_month_status(run, today_india:date|None=None)->dict:
    """Describe the salary *run month*, never the independently selected payment date.

    Always compare with India's business date on the server. The caller's local
    date and a manually edited payment date cannot override the close rule.
    """
    today_india=today_india or datetime.now(ZoneInfo('Asia/Kolkata')).date()
    period_start=date(run.year,run.month,1)
    period_end=date(run.year,run.month,monthrange(run.year,run.month)[1])
    earliest_payment=period_end+timedelta(days=1)
    return {'period_start':period_start.isoformat(),'period_end':period_end.isoformat(),
            'server_today':today_india.isoformat(),
            'can_finalize':run.status=='DRAFT' and today_india>period_end,
            'earliest_payment_date':earliest_payment.isoformat()}


def _worker(db, ctx, wid, lock=False):
    query=db.query(DairyWorker).filter_by(dairy_id=ctx.dairy.id,id=wid)
    worker=(query.with_for_update() if lock else query).first()
    if not worker:raise HTTPException(404,'Worker not found')
    return worker


def _run(db, ctx, run_id, lock=False):
    query=db.query(SalaryRun).filter_by(dairy_id=ctx.dairy.id,id=run_id)
    row=(query.with_for_update() if lock else query).first()
    if not row:raise HTTPException(404,'Salary run not found')
    return row


def _bank(db,ctx,worker):
    encrypted=worker.bank_details_encrypted
    if not encrypted and worker.farmer_id:
        farmer=db.query(Customer).filter_by(id=worker.farmer_id,dairy_id=ctx.dairy.id,active=True).first()
        if farmer:encrypted=farmer.bank_details_encrypted
    if not encrypted:return None
    try:return decrypt_details(encrypted)
    except BankConfigurationError as exc:raise HTTPException(503,str(exc)) from exc


def _bank_mask(details):
    return masked_details(details or None)


def _line(line, pending_bank=None):
    return {'id':line.id,'worker_id':line.worker_id,'employee_code':line.worker_code_snapshot,
            'name':line.worker_name_snapshot,'role':line.role_snapshot,
            'base':str(line.base_salary),'allowance':str(line.allowance),
            'deduction':str(line.deduction),'net':str(line.net_salary),
            'version':line.version,'bank':_bank_mask(decrypt_details(line.bank_snapshot_encrypted)
                if line.bank_snapshot_encrypted else pending_bank)}


class WorkerIn(BaseModel):
    employee_code:str=Field(min_length=1,max_length=30)
    full_name:str=Field(min_length=2,max_length=120)
    role:str=Field(default='WORKER',min_length=2,max_length=80)
    phone:str|None=Field(default=None,max_length=20)
    farmer_id:int|None=Field(default=None,gt=0)
    collector_user_id:int|None=Field(default=None,gt=0)
    monthly_salary:Decimal=Field(ge=0,le=10000000,max_digits=12,decimal_places=2)
    active:bool=True


@router.get('/workers')
def list_workers(ctx:OwnerManagerDep,db:Session=Depends(get_db)):
    workers=db.query(DairyWorker).filter_by(dairy_id=ctx.dairy.id).order_by(DairyWorker.employee_code).limit(2000).all()
    return {'workers':[{'id':w.id,'code':w.employee_code,'name':w.full_name,
        'role':w.role,'phone':w.phone or '', 'farmer_id':w.farmer_id,
        'collector_user_id':w.collector_user_id,'monthly_salary':str(w.monthly_salary),
        'active':w.active,'bank':_bank_mask(_bank(db,ctx,w)),
        'bank_source':'WORKER' if w.bank_details_encrypted else ('FARMER' if w.farmer_id else 'NONE')}
        for w in workers]}


def _validate_link(db,ctx,body):
    if body.farmer_id and not db.query(Customer.id).filter_by(
            id=body.farmer_id,dairy_id=ctx.dairy.id,active=True).first():
        raise HTTPException(404,'Linked farmer not found in this dairy')
    if body.collector_user_id and not db.query(DairyMembership.id).filter_by(
            user_id=body.collector_user_id,dairy_id=ctx.dairy.id,
            active=True,role='COLLECTOR').first():
        raise HTTPException(404,'Linked milk collector not found in this dairy')


@router.post('/workers',status_code=201)
def create_worker(body:WorkerIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    _validate_link(db,ctx,body)
    worker=DairyWorker(dairy_id=ctx.dairy.id,**body.model_dump())
    try:
        db.add(worker);db.flush()
        record_audit(db,ctx.dairy.id,ctx.user.id,'payroll_worker_created','dairy_worker',worker.id,
            {'code':worker.employee_code,'farmer_id':worker.farmer_id,'salary':str(worker.monthly_salary)})
        db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Worker code already exists') from exc
    return {'id':worker.id,'code':worker.employee_code}


@router.put('/workers/{worker_id}')
def update_worker(worker_id:int,body:WorkerIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    _validate_link(db,ctx,body)
    worker=_worker(db,ctx,worker_id,True)
    before={'farmer_id':worker.farmer_id,'salary':str(worker.monthly_salary)}
    for key,value in body.model_dump().items():setattr(worker,key,value)
    record_audit(db,ctx.dairy.id,ctx.user.id,'payroll_worker_updated','dairy_worker',worker.id,
        {'before':before,'after':{'farmer_id':worker.farmer_id,'salary':str(worker.monthly_salary)}})
    try:db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Worker code already exists') from exc
    return {'id':worker.id,'updated':True,'note':'Historical salary runs remain unchanged'}


@router.put('/workers/{worker_id}/bank')
def set_worker_bank(worker_id:int,body:AccountIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    worker=_worker(db,ctx,worker_id,True)
    try:details=validate_details(body.model_dump());worker.bank_details_encrypted=encrypt_details(details)
    except BankConfigurationError as exc:raise HTTPException(422,str(exc)) from exc
    record_audit(db,ctx.dairy.id,ctx.user.id,'payroll_bank_updated','dairy_worker',worker.id,
        {'configured':True})
    db.commit();return _bank_mask(details)


@router.get('/runs')
def list_runs(ctx:OwnerManagerDep,db:Session=Depends(get_db)):
    rows=db.query(SalaryRun).filter_by(dairy_id=ctx.dairy.id).order_by(
        SalaryRun.year.desc(),SalaryRun.month.desc()).limit(36).all()
    return {'runs':[{'id':r.id,'year':r.year,'month':r.month,'status':r.status,
          'payment_date':str(r.payment_date) if r.payment_date else None} for r in rows]}


class MonthIn(BaseModel):
    year:int=Field(ge=2020,le=2100)
    month:int=Field(ge=1,le=12)


@router.post('/runs',status_code=201)
def create_run(body:MonthIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    if db.query(SalaryRun.id).filter_by(dairy_id=ctx.dairy.id,year=body.year,month=body.month).first():
        raise HTTPException(409,'Monthly payroll already exists; open its draft')
    workers=db.query(DairyWorker).filter_by(dairy_id=ctx.dairy.id,active=True).order_by(DairyWorker.id).limit(2001).all()
    if not workers:raise HTTPException(422,'Add an active worker first')
    if len(workers)>2000:raise HTTPException(422,'Too many workers for one payroll batch')
    run=SalaryRun(dairy_id=ctx.dairy.id,year=body.year,month=body.month,
                  status='DRAFT',created_by=ctx.user.id)
    db.add(run);db.flush()
    for worker in workers:
        db.add(SalaryLine(dairy_id=ctx.dairy.id,run_id=run.id,worker_id=worker.id,
            worker_name_snapshot=worker.full_name,worker_code_snapshot=worker.employee_code,
            role_snapshot=worker.role,base_salary=worker.monthly_salary,
            allowance=Decimal('0'),deduction=Decimal('0'),net_salary=money(worker.monthly_salary)))
    record_audit(db,ctx.dairy.id,ctx.user.id,'salary_run_created','salary_run',run.id,
        {'year':body.year,'month':body.month,'worker_count':len(workers)})
    try:db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Monthly payroll already created') from exc
    return {'id':run.id,'status':'DRAFT','workers':len(workers)}


@router.get('/runs/{run_id}')
def get_run(run_id:int,ctx:OwnerManagerDep,db:Session=Depends(get_db)):
    run=_run(db,ctx,run_id)
    lines=db.query(SalaryLine).filter_by(run_id=run.id,dairy_id=ctx.dairy.id).order_by(SalaryLine.worker_code_snapshot).all()
    return {'id':run.id,'year':run.year,'month':run.month,'status':run.status,
       **salary_month_status(run),
       'payment_date':str(run.payment_date) if run.payment_date else None,
       'total':str(money(sum((line.net_salary for line in lines),Decimal('0')))),
       'lines':[_line(x, _bank(db,ctx,_worker(db,ctx,x.worker_id))
            if run.status=='DRAFT' else None) for x in lines]}


class SalaryEdit(BaseModel):
    expected_version:int=Field(ge=1)
    allowance:Decimal=Field(default=Decimal('0'),ge=0,le=10000000,max_digits=12,decimal_places=2)
    deduction:Decimal=Field(default=Decimal('0'),ge=0,le=10000000,max_digits=12,decimal_places=2)
    reason:str=Field(min_length=3,max_length=200)


@router.put('/runs/{run_id}/lines/{line_id}')
def edit_line(run_id:int,line_id:int,body:SalaryEdit,ctx:OwnerDep,db:Session=Depends(get_db)):
    run=_run(db,ctx,run_id,True)
    if run.status!='DRAFT':raise HTTPException(409,'Finalized payroll cannot be edited')
    line=db.query(SalaryLine).filter_by(run_id=run.id,dairy_id=ctx.dairy.id,id=line_id).with_for_update().first()
    if not line:raise HTTPException(404,'Salary line not found')
    if line.version!=body.expected_version:raise HTTPException(409,'Salary was updated elsewhere; refresh')
    net=money(line.base_salary+body.allowance-body.deduction)
    if net<0:raise HTTPException(422,'Deductions exceed earnings')
    before=str(line.net_salary)
    line.allowance=body.allowance;line.deduction=body.deduction;line.net_salary=net;line.version+=1
    record_audit(db,ctx.dairy.id,ctx.user.id,'salary_line_updated','salary_line',line.id,
        {'before':before,'after':str(net),'reason':body.reason})
    db.commit();return _line(line,_bank(db,ctx,_worker(db,ctx,line.worker_id)))


class FinalizeIn(BaseModel):
    payment_date:date


@router.post('/runs/{run_id}/finalize')
def finalize_run(run_id:int,body:FinalizeIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    run=_run(db,ctx,run_id,True)
    if run.status!='DRAFT':raise HTTPException(409,'Payroll already finalized')
    month=salary_month_status(run)
    if not month['can_finalize']:
        raise HTTPException(409,
            f"Salary run {run.year}-{run.month:02d} ends on {month['period_end']}; "
            f"today in India is {month['server_today']}. Choose a completed salary "
            'month in Monthly Payroll; editing the payment date does not change the run month.')
    if body.payment_date<date.fromisoformat(month['earliest_payment_date']):
        raise HTTPException(422,
            f"Payment date must be on/after {month['earliest_payment_date']} "
            f"for salary month {run.year}-{run.month:02d}")
    debit=None
    try:debit=decrypt_details(ctx.dairy.bank_details_encrypted)
    except BankConfigurationError as exc:raise HTTPException(503,str(exc)) from exc
    if not debit:raise HTTPException(409,'Configure the dairy debit bank account first')
    lines=db.query(SalaryLine).filter_by(run_id=run.id,dairy_id=ctx.dairy.id).all()
    if not lines:raise HTTPException(409,'No salary lines')
    # Resolve and pin bank account values at finalization: later bank edits cannot
    # silently redirect a previously authorized salary batch.
    for line in lines:
        if line.net_salary==0:continue
        worker=_worker(db,ctx,line.worker_id)
        details=_bank(db,ctx,worker)
        if not details:raise HTTPException(409,f'Bank details missing for {line.worker_code_snapshot}')
        line.bank_snapshot_encrypted=encrypt_details(details)
    run.debit_snapshot_encrypted=ctx.dairy.bank_details_encrypted
    run.payment_date=body.payment_date;run.status='FINALIZED';run.finalized_at=datetime.now(timezone.utc)
    record_audit(db,ctx.dairy.id,ctx.user.id,'salary_run_finalized','salary_run',run.id,
        {'month':f'{run.year}-{run.month:02d}','total':str(sum((l.net_salary for l in lines),Decimal('0'))),
         'note':'Excel export does not transfer money or mark employees paid'})
    db.commit();return {'id':run.id,'status':run.status,'payment_date':str(run.payment_date)}


@router.get('/runs/{run_id}/bank.xlsx')
def bank_xlsx(run_id:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    run=_run(db,ctx,run_id)
    if run.status!='FINALIZED':raise HTTPException(409,'Finalize payroll before bank export')
    try:debit=decrypt_details(run.debit_snapshot_encrypted)
    except BankConfigurationError as exc:raise HTTPException(503,str(exc)) from exc
    if not debit:raise HTTPException(409,'Finalized dairy debit bank snapshot not configured')
    lines=db.query(SalaryLine).filter_by(run_id=run.id,dairy_id=ctx.dairy.id).order_by(SalaryLine.worker_code_snapshot).all()
    rows=[]
    for line in lines:
        if line.net_salary<=0:continue
        if not line.bank_snapshot_encrypted:raise HTTPException(409,'Payroll bank snapshot missing')
        beneficiary=decrypt_details(line.bank_snapshot_encrypted)
        rows.append({'debit_account':debit['account_number'],'name':beneficiary['beneficiary_name'],
            'account':beneficiary['account_number'],'ifsc':beneficiary['ifsc'],
            'payment_mode':beneficiary.get('payment_mode','NEFT'),'amount':line.net_salary})
    if not rows:raise HTTPException(409,'No positive salary payouts')
    payload=build_payment_xlsx(rows,run.payment_date)
    return Response(content=payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':f'attachment; filename="DairyAI_Salaries_{run.year}_{run.month:02d}.xlsx"',
                 'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@router.get('/runs/{run_id}/slips/{line_id}',response_class=HTMLResponse)
def salary_slip(run_id:int,line_id:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    run=_run(db,ctx,run_id)
    if run.status!='FINALIZED':raise HTTPException(409,'Finalize payroll before generating salary slips')
    line=db.query(SalaryLine).filter_by(run_id=run.id,id=line_id,dairy_id=ctx.dairy.id).first()
    if not line:raise HTTPException(404,'Payslip not found')
    x=html.escape
    return HTMLResponse(f'''<!doctype html><html lang="mr"><head><meta charset="utf-8"><title>Salary Slip</title>
    <style>body{{font:15px system-ui;padding:32px;color:#183728;max-width:740px;margin:auto}}h1{{color:#12683e}}
    table{{width:100%;border-collapse:collapse}}td,th{{padding:12px;border-bottom:1px solid #ddd;text-align:left}}
    b{{font-size:20px}}@media print{{button{{display:none}}}}</style></head><body>
    <h1>{x(ctx.dairy.name)} · Salary Slip</h1><p>Month: {run.year}-{run.month:02d} | Payment date: {run.payment_date}</p>
    <p>Employee: {x(line.worker_name_snapshot)} ({x(line.worker_code_snapshot)}) · {x(line.role_snapshot)}</p>
    <table><tr><th>Component</th><th>Amount (INR)</th></tr>
    <tr><td>Monthly salary</td><td>{line.base_salary:.2f}</td></tr>
    <tr><td>Allowances</td><td>{line.allowance:.2f}</td></tr>
    <tr><td>Deductions</td><td>{line.deduction:.2f}</td></tr>
    <tr><td><b>Net payable</b></td><td><b>{line.net_salary:.2f}</b></td></tr></table>
    <p>Prepared by DairyAI. This slip records the finalized payroll amount; it does not confirm bank payment.</p>
    <button onclick="window.print()">Print / Save as PDF</button></body></html>''',
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"})
