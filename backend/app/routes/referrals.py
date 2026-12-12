import os
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import Dairy
from ..security import OwnerDep
from .platform_v39 import PlatformDep
from ..services.referrals import code_for, decode_code, next_month
from ..services.platform_remittance import india_today
from ..services.audit import record_audit
from html import escape
from urllib.parse import quote

router = APIRouter()

@router.get('/api/owner/referrals')
def owner_referrals(context: OwnerDep, db: Session = Depends(get_db)):
    dairy = context.dairy
    rows = db.query(Dairy).filter_by(referred_by_dairy_id=dairy.id).order_by(Dairy.id).all()
    return {'code':code_for(dairy.id), 'completed':len(rows), 'discount_from':dairy.referral_discount_from,
            'referrals':[{'name':r.name,'completed_on':r.referral_completed_on} for r in rows]}

@router.get('/api/platform/referrals')
def admin_referrals(admin: PlatformDep, db: Session = Depends(get_db)):
    rows = db.query(Dairy).order_by(Dairy.id).all()
    return {'dairies':[{'id':r.id,'name':r.name,'active':r.active,'referrer_id':r.referred_by_dairy_id,
                        'completed_on':r.referral_completed_on,'discount_from':r.referral_discount_from} for r in rows]}

class Completion(BaseModel):
    code: str = Field(max_length=80)
    dairy_id: int = Field(gt=0)

@router.post('/api/platform/referrals/complete')
def complete(body: Completion, admin: PlatformDep, db: Session = Depends(get_db)):
    source = decode_code(body.code.strip())
    if not source or source == body.dairy_id:
        raise HTTPException(422,'Invalid referral code or self referral')
    rows = {r.id:r for r in db.query(Dairy).filter(Dairy.id.in_([source,body.dairy_id])).order_by(Dairy.id).with_for_update().all()}
    referrer, target = rows.get(source), rows.get(body.dairy_id)
    if not referrer or not target or not referrer.active or not target.active:
        raise HTTPException(422,'Both dairies must be active')
    if target.referred_by_dairy_id == source:
        return {'completed':True,'discount_from':referrer.referral_discount_from}
    if target.referred_by_dairy_id is not None:
        raise HTTPException(409,'Dairy already attributed to another referral')
    target.referred_by_dairy_id = source
    target.referral_completed_on = india_today()
    db.flush()
    count = db.query(Dairy.id).filter_by(referred_by_dairy_id=source).count()
    if count >= 2 and not referrer.referral_discount_from:
        referrer.referral_discount_from = next_month(india_today())
    record_audit(db,source,admin.id,'referral_completed','dairy',target.id,{'discount_from':str(referrer.referral_discount_from)})
    db.commit()
    return {'completed':True,'discount_from':referrer.referral_discount_from}

@router.get('/ref/{code}', response_class=HTMLResponse)
def landing(code: str):
    if not decode_code(code):
        raise HTTPException(404,'Invalid referral link')
    phone = os.getenv('DAIRYAI_REFERRAL_CONTACT','').strip()
    message = quote('नमस्कार, मला DairyAI सुरू करायचे आहे. Referral: '+code)
    contact = f'<a href="https://wa.me/{phone}?text={message}">WhatsApp</a> · <a href="tel:+{phone}">फोन करा</a>' if re.fullmatch(r'[1-9][0-9]{9,14}',phone) else '<p>आपल्या शिफारस करणाऱ्या डेअरी मालकाशी संपर्क साधा.</p>'
    return HTMLResponse(f'<!doctype html><html lang="mr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DairyAI</title><body style="font:18px system-ui;color:#153e2d;max-width:480px;margin:40px auto;padding:20px"><h1>DairyAI</h1><p>दूध नोंदी, बिले आणि डेअरी व्यवस्थापन.</p><p>शिफारस कोड: <strong>{escape(code)}</strong></p>{contact}</body></html>',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
