"""Collector authentication and platform provisioning. Password login is the default; OTP is optional legacy."""
import hmac
import re
import os
import time
from collections import defaultdict
from threading import Lock
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func
from ..database import get_db
from ..models import User, Dairy, DairyMembership, DairyCenter, CenterCollector, CollectorOtpChallenge, StaffPinState
from ..security import create_access_token, verify_password, validate_regular_password, get_ecosystem_context
from .onboarding import (safe_phone, now, otp_digest, is_dev_echo, send_otp)
from .platform_v39 import PlatformDep
from ..security import hash_password
from ..services.staff_pin_auth import verify_staff_credential
from ..services import device_sessions
from ..services.staff_device_hint import set_device_hint
from .staff_activation import valid_pin
from ..services.audit import record_audit

router=APIRouter(prefix='/api/auth/collector-otp',tags=['collector login'])
setup_router=APIRouter(prefix='/api/platform',tags=['platform center and collector setup'])


def _utc(value: datetime) -> datetime:
    # SQLite can return naive datetimes, PostgreSQL returns timezone-aware ones.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class CollectorStart(BaseModel):
    phone:str
    dairy_code:str=Field(min_length=1,max_length=40)


class CollectorVerify(BaseModel):
    challenge_id:str=Field(min_length=20,max_length=64)
    code:str=Field(pattern=r'^\d{6}$')


@router.post('/start')
def collector_start(body:CollectorStart,db:Session=Depends(get_db)):
    if os.getenv('COLLECTOR_OTP_ENABLED','0')!='1':raise HTTPException(404,'Collector password login is enabled')
    phone=safe_phone(body.phone)
    dairy=db.query(Dairy).filter(func.lower(Dairy.dairy_code)==body.dairy_code.strip().lower(),Dairy.active.is_(True)).first()
    if not dairy:raise HTTPException(401,'Collector not registered for this dairy')
    user=db.query(User).join(DairyMembership,DairyMembership.user_id==User.id).filter(
        User.phone==phone,User.active.is_(True),DairyMembership.dairy_id==dairy.id,
        DairyMembership.active.is_(True),DairyMembership.role=='COLLECTOR').first()
    if not user or not db.query(CenterCollector.id).join(DairyCenter,DairyCenter.id==CenterCollector.center_id).filter(
            CenterCollector.dairy_id==dairy.id,CenterCollector.user_id==user.id,
            DairyCenter.dairy_id==dairy.id,DairyCenter.active.is_(True)).first():
        raise HTTPException(401,'Collector not assigned to an active center')
    instant=now()
    prior=db.query(CollectorOtpChallenge).filter(
        CollectorOtpChallenge.user_id==user.id,CollectorOtpChallenge.dairy_id==dairy.id,
        CollectorOtpChallenge.created_at>=instant-timedelta(minutes=15)).order_by(
        CollectorOtpChallenge.created_at.desc()).all()
    if len(prior)>=5 or prior and (instant-prior[0].created_at.replace(tzinfo=None)).total_seconds()<60:
        raise HTTPException(429,'Please wait before requesting another OTP')
    code=f'{secrets.randbelow(1000000):06d}';challenge_id=str(uuid4())
    challenge=CollectorOtpChallenge(id=challenge_id,dairy_id=dairy.id,user_id=user.id,
       code_hash=otp_digest(challenge_id,code),expires_at=instant+timedelta(minutes=5),attempts=0)
    db.add(challenge);db.commit()
    try:send_otp(phone,code)
    except HTTPException:
        challenge.used_at=now();db.commit();raise
    result={'challenge_id':challenge_id,'expires_in_seconds':300}
    if is_dev_echo():result['dev_otp']=code
    return result


@router.post('/verify')
def collector_verify(body:CollectorVerify,response:Response,db:Session=Depends(get_db)):
    if os.getenv('COLLECTOR_OTP_ENABLED','0')!='1':raise HTTPException(404,'Collector password login is enabled')
    challenge=db.query(CollectorOtpChallenge).filter_by(id=body.challenge_id).with_for_update().first()
    if not challenge or challenge.used_at or _utc(challenge.expires_at)<datetime.now(timezone.utc) or challenge.attempts>=5:
        raise HTTPException(401,'OTP invalid or expired')
    challenge.attempts+=1
    if not hmac.compare_digest(challenge.code_hash,otp_digest(challenge.id,body.code)):
        if challenge.attempts>=5:challenge.used_at=now()
        db.commit()
        raise HTTPException(401,'OTP invalid or expired')
    user=db.query(User).filter_by(id=challenge.user_id,active=True).first()
    dairy=db.query(Dairy).filter_by(id=challenge.dairy_id,active=True).first()
    member=db.query(DairyMembership).filter_by(dairy_id=challenge.dairy_id,user_id=challenge.user_id,
                                                    role='COLLECTOR',active=True).first()
    assignment=db.query(CenterCollector).filter_by(dairy_id=challenge.dairy_id,user_id=challenge.user_id).first()
    if not user or not dairy or not member or not assignment or not db.query(DairyCenter.id).filter_by(
            id=assignment.center_id,dairy_id=dairy.id,active=True).first():
        challenge.used_at=now();db.commit();raise HTTPException(403,'Collector not active')
    challenge.used_at=now();db.commit()
    return device_sessions.issue(db,response,user,dairy,member)


# Single-instance pilot login throttle; upgrade to distributed rate limiting when
# more than one backend replica is used. Avoid revealing whether a phone exists.
_LOGIN_ATTEMPTS = defaultdict(list)
_LOGIN_LOCK = Lock()


class CollectorPasswordLogin(BaseModel):
    phone:str
    dairy_code:str=Field(min_length=1,max_length=40)
    password:str=Field(min_length=1,max_length=256)


@router.post('/password-login')
def collector_password_login(body:CollectorPasswordLogin,response:Response,db:Session=Depends(get_db)):
    phone=safe_phone(body.phone)
    key=(phone,body.dairy_code.strip().casefold())
    with _LOGIN_LOCK:
        # Keep a bounded map on a single-worker pilot server.
        if len(_LOGIN_ATTEMPTS)>5000:
            current=time.monotonic()
            for k in list(_LOGIN_ATTEMPTS):
                _LOGIN_ATTEMPTS[k]=[v for v in _LOGIN_ATTEMPTS[k] if current-v<900]
                if not _LOGIN_ATTEMPTS[k]:del _LOGIN_ATTEMPTS[k]
        recent=[t for t in _LOGIN_ATTEMPTS[key] if time.monotonic()-t<900]
        _LOGIN_ATTEMPTS[key]=recent
        if len(recent)>=8:raise HTTPException(429,'Too many attempts. Try after 15 minutes')
        _LOGIN_ATTEMPTS[key].append(time.monotonic())
    dairy=db.query(Dairy).filter(func.lower(Dairy.dairy_code)==key[1],Dairy.active.is_(True)).first()
    user=(db.query(User).join(DairyMembership,DairyMembership.user_id==User.id).filter(
         User.phone==phone,User.active.is_(True),DairyMembership.dairy_id==dairy.id,
         DairyMembership.role=='COLLECTOR',DairyMembership.active.is_(True)).first() if dairy else None)
    if not user or not verify_staff_credential(db,user,body.password):
        raise HTTPException(401,'Invalid collector credentials')
    active_center=db.query(CenterCollector.id).join(DairyCenter,DairyCenter.id==CenterCollector.center_id).filter(
        CenterCollector.dairy_id==dairy.id,CenterCollector.user_id==user.id,
        DairyCenter.dairy_id==dairy.id,DairyCenter.active.is_(True)).first()
    if not active_center:raise HTTPException(403,'Collector not assigned to an active center')
    with _LOGIN_LOCK:_LOGIN_ATTEMPTS.pop(key,None)
    set_device_hint(response, 'collector', user, dairy)
    return device_sessions.issue(db,response,user,dairy,device_sessions.active_identity(db,user.id,dairy.id,'COLLECTOR')[2])


class CollectorChangeOwnPassword(BaseModel):
    current_password:str=Field(min_length=1,max_length=256)
    new_password:str=Field(min_length=4,max_length=128)


@router.post('/change-password')
def collector_change_own_password(body:CollectorChangeOwnPassword, response:Response,
                                  credentials=Depends(get_ecosystem_context),
                                  db:Session=Depends(get_db)):
    if credentials.membership.role!='COLLECTOR':raise HTTPException(403,'Collector account required')
    user=db.query(User).filter_by(id=credentials.user.id,active=True).with_for_update().first()
    if not user or not verify_staff_credential(db,user,body.current_password):
        raise HTTPException(401,'Current PIN is incorrect')
    enrolled=db.query(StaffPinState).filter_by(user_id=user.id).first()
    if enrolled and enrolled.pin_enabled_at:
        if not re.fullmatch(r'(?:\d{4}|\d{6})',body.new_password) or not valid_pin(body.new_password,user.phone or ''):
            raise HTTPException(422,'Choose a less predictable 4- or 6-digit PIN')
    else:
        try:validate_regular_password(body.new_password)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    if verify_password(body.new_password,user.password_hash):
        raise HTTPException(422,'Choose a different password')
    user.password_hash=hash_password(body.new_password)
    record_audit(db,credentials.dairy.id,user.id,'collector_password_self_changed','user',user.id,{})
    db.commit()
    set_device_hint(response, 'collector', user, credentials.dairy)
    return device_sessions.issue(db,response,user,credentials.dairy,credentials.membership)


class CenterCreate(BaseModel):
    name:str=Field(min_length=2,max_length=120)
    code:str=Field(min_length=1,max_length=32)


class CollectorCreate(BaseModel):
    name:str=Field(min_length=2,max_length=120)
    phone:str
    center_id:int=Field(gt=0)
    password:str=Field(min_length=8,max_length=128)


@setup_router.post('/dairies/{dairy_id}/setup/centers',status_code=201)
def platform_create_center(dairy_id:int,body:CenterCreate,admin:PlatformDep,db:Session=Depends(get_db)):
    if not db.query(Dairy.id).filter_by(id=dairy_id,active=True).first():raise HTTPException(404,'Dairy not found')
    if db.query(DairyCenter.id).filter_by(dairy_id=dairy_id,code=body.code.strip()).first():raise HTTPException(409,'Center code already exists')
    center=DairyCenter(dairy_id=dairy_id,code=body.code.strip(),name=body.name.strip())
    db.add(center);db.flush()
    record_audit(db,dairy_id,admin.id,'center_created','dairy_center',center.id,{})
    db.commit()
    return {'id':center.id,'code':center.code,'name':center.name}


@setup_router.get('/dairies/{dairy_id}/setup/collectors')
def platform_collectors(dairy_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    if not db.query(Dairy.id).filter_by(id=dairy_id,active=True).first():raise HTTPException(404,'Dairy not found')
    records=db.query(User,CenterCollector,DairyCenter).join(CenterCollector,CenterCollector.user_id==User.id).join(
        DairyCenter,DairyCenter.id==CenterCollector.center_id).join(
        DairyMembership,(DairyMembership.user_id==User.id)&(DairyMembership.dairy_id==dairy_id)).filter(
        CenterCollector.dairy_id==dairy_id,DairyCenter.dairy_id==dairy_id,
        DairyMembership.role=='COLLECTOR',DairyMembership.active.is_(True),User.active.is_(True)).all()
    return {'collectors':[{'id':u.id,'name':u.name,'phone':u.phone,'center_id':a.center_id,
                           'center_name':c.name} for u,a,c in records]}


@setup_router.post('/dairies/{dairy_id}/setup/collectors',status_code=201)
def platform_create_collector(dairy_id:int,body:CollectorCreate,admin:PlatformDep,db:Session=Depends(get_db)):
    phone=safe_phone(body.phone)
    try:validate_regular_password(body.password)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    center=db.query(DairyCenter).filter_by(dairy_id=dairy_id,id=body.center_id,active=True).first()
    if not center:raise HTTPException(404,'Center not found in this dairy')
    if db.query(User.id).filter_by(phone=phone, account_kind="COLLECTOR").first():raise HTTPException(409,'Mobile already belongs to an account; review before linking')
    user=User(name=body.name.strip(),phone=phone,account_kind="COLLECTOR",password_hash=hash_password(body.password))
    db.add(user);db.flush()
    db.add(DairyMembership(dairy_id=dairy_id,user_id=user.id,role='COLLECTOR'))
    db.add(CenterCollector(dairy_id=dairy_id,center_id=center.id,user_id=user.id))
    record_audit(db,dairy_id,admin.id,'collector_created','user',user.id,{'center_id':center.id})
    db.commit()
    return {'user_id':user.id,'name':user.name,'center_name':center.name,
            'login_url':'/ecosystem/collector.html','login_method':'PASSWORD'}


class AdminCollectorPassword(BaseModel):
    password:str=Field(min_length=8,max_length=128)


@setup_router.put('/dairies/{dairy_id}/setup/collectors/{user_id}/password')
def platform_reset_collector_password(dairy_id:int,user_id:int,body:AdminCollectorPassword,
                                      admin:PlatformDep,db:Session=Depends(get_db)):
    try:validate_regular_password(body.password)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    member=db.query(DairyMembership).filter_by(dairy_id=dairy_id,user_id=user_id,
        role='COLLECTOR',active=True).first()
    assignment=db.query(CenterCollector).filter_by(dairy_id=dairy_id,user_id=user_id).first()
    user=db.query(User).filter_by(id=user_id,active=True).with_for_update().first()
    if not member or not assignment or not user:raise HTTPException(404,'Collector not found in dairy')
    user.password_hash=hash_password(body.password)
    record_audit(db,dairy_id,admin.id,'collector_password_reset','user',user.id,{})
    db.commit()
    return {'ok':True}
