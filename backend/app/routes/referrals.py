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
from .onboarding import invitation_origin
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
    origin, _ = invitation_origin()
    return {'code':code_for(dairy.id), 'url':origin+'/ref/'+code_for(dairy.id), 'completed':sum(r.referral_completed_on is not None for r in rows), 'discount_from':dairy.referral_discount_from,
            'referrals':[{'name':r.name,'completed_on':r.referral_completed_on} for r in rows]}

@router.get('/api/platform/referrals')
def admin_referrals(admin: PlatformDep, db: Session = Depends(get_db)):
    rows = db.query(Dairy).order_by(Dairy.id).all()
    return {'dairies':[{'id':r.id,'name':r.name,'active':r.active,'referrer_id':r.referred_by_dairy_id,
                        'completed_on':r.referral_completed_on,'discount_from':r.referral_discount_from} for r in rows]}

class Completion(BaseModel):
    code: str | None = Field(default=None,max_length=80)
    referrer_id: int | None = Field(default=None,gt=0)
    dairy_id: int = Field(gt=0)

@router.post('/api/platform/referrals/complete')
def complete(body: Completion, admin: PlatformDep, db: Session = Depends(get_db)):
    source = decode_code(body.code.strip()) if body.code else body.referrer_id
    if source is None and not body.code:
        source = db.query(Dairy.referred_by_dairy_id).filter_by(id=body.dairy_id).scalar()
    if not source or source == body.dairy_id:
        raise HTTPException(422,'Invalid referral code or self referral')
    rows = {r.id:r for r in db.query(Dairy).filter(Dairy.id.in_([source,body.dairy_id])).order_by(Dairy.id).with_for_update().all()}
    referrer, target = rows.get(source), rows.get(body.dairy_id)
    if not referrer or not target or not referrer.active or not target.active:
        raise HTTPException(422,'Both dairies must be active')
    if target.referred_by_dairy_id == source and target.referral_completed_on:
        return {'completed':True,'discount_from':referrer.referral_discount_from}
    if target.referred_by_dairy_id not in (None, source):
        raise HTTPException(409,'Dairy already attributed to another referral')
    target.referred_by_dairy_id = source
    target.referral_completed_on = india_today()
    db.flush()
    count = db.query(Dairy.id).filter_by(referred_by_dairy_id=source).filter(Dairy.referral_completed_on.is_not(None)).count()
    if count >= 2 and not referrer.referral_discount_from:
        referrer.referral_discount_from = next_month(india_today())
    record_audit(db,source,admin.id,'referral_completed','dairy',target.id,{'discount_from':str(referrer.referral_discount_from)})
    db.commit()
    return {'completed':True,'discount_from':referrer.referral_discount_from}

@router.get('/ref/{code}', response_class=HTMLResponse)
def landing(code: str, db: Session = Depends(get_db)):
    source = decode_code(code)
    dairy = db.query(Dairy).filter_by(id=source, active=True).first() if source else None
    if not dairy:
        raise HTTPException(404,'Invalid referral link')
    phone = os.getenv('DAIRYAI_REFERRAL_CONTACT','').strip()
    name = escape(dairy.name)
    message = quote('नमस्कार, मला DairyAI चा डेमो पाहायचा आहे. '+dairy.name+' यांच्या शिफारसीने संपर्क करत आहे.')
    contact = f'<a class="primary" href="https://wa.me/{phone}?text={message}">WhatsApp वर डेमो मागवा</a><a class="secondary" href="tel:+{phone}">फोन करा</a>' if re.fullmatch(r'[1-9][0-9]{9,14}',phone) else '<p>डेमोसाठी शिफारस करणाऱ्या डेअरी मालकाशी संपर्क साधा.</p>'
    return HTMLResponse(f'''<!doctype html><html lang="mr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DairyAI · स्मार्ट डेअरी</title><link rel="stylesheet" href="/ecosystem/benefits.css?v=429"><script defer src="/ecosystem/benefits.js?v=429"></script><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#f4f7f3;color:#153e2d;font:16px system-ui,sans-serif}}main{{max-width:760px;margin:auto;padding:24px}}header{{font-size:24px;font-weight:800}}section{{background:white;border:1px solid #dce8df;border-radius:18px;padding:24px;margin-top:24px}}h1{{font-size:28px;line-height:1.4}}li{{padding:8px 0}}a{{display:block;text-align:center;padding:14px;border-radius:10px;text-decoration:none;font-weight:700;margin-top:12px}}.primary{{background:#175b3a;color:white}}.secondary{{border:1px solid #175b3a;color:#175b3a}}footer{{text-align:center;margin-top:20px;color:#526b5b}}</style></head><body><main><header>◆ DairyAI</header><section><h1>आपली डेअरी, आता मोबाईलवर!</h1><p>दूध व्यवसायाचा संपूर्ण हिशोब एकाच ठिकाणी.</p><ul><li>दूध नोंदी व दरपत्रक</li><li>१० दिवसांचा स्वयंचलित हिशोब</li><li>शेतकऱ्यांना मोबाईलवर बिले</li><li>पशुखाद्य व अॅडव्हान्स व्यवस्थापन</li></ul>{contact}</section><section class="benefit-calculator" data-owner-benefits></section><section><h2>एकदाच नोंद. संपूर्ण हिशोब.</h2><p>दुबार टायपिंग, कागदी बिले आणि सशुल्क संदेशांवरील अवलंबित्व कमी करा. संगणक खराब झाल्यास सिंक झालेला हिशोब दुसऱ्या उपकरणावर पाहता येतो.</p></section><section class="benefit-calculator" data-public-farmer-benefits></section><section><h2>पारदर्शक हिशोब. विश्वासाचे नाते.</h2>{contact}</section><footer>{name} यांच्या शिफारसीने</footer></main></body></html>''',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
