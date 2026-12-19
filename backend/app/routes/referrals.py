import os
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from pathlib import Path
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
from decimal import Decimal, InvalidOperation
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

def public_term_fee(env: str, default: str) -> str:
    try:
        value = Decimal(os.getenv(env, default))
        if not value.is_finite() or value < 0 or value > 100000:
            raise InvalidOperation()
        return format(value.quantize(Decimal('.01')), 'f')
    except (InvalidOperation, ValueError):
        return default


# Public links are network-only. A v432 worker must not replace these assets
# with its cached calculator (which cannot switch the new role panels).
@router.get('/ref-assets/benefits-v433.js', include_in_schema=False)
def referral_script():
    return FileResponse(Path(__file__).resolve().parents[3] / 'frontend' / 'ecosystem' / 'benefits.js',
                        media_type='application/javascript', headers={'Cache-Control':'no-cache'})


@router.get('/ref-assets/benefits-v433.css', include_in_schema=False)
def referral_style():
    return FileResponse(Path(__file__).resolve().parents[3] / 'frontend' / 'ecosystem' / 'benefits.css',
                        media_type='text/css', headers={'Cache-Control':'no-cache'})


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
    owner_fee = public_term_fee('DAIRYAI_PUBLIC_OWNER_TERM_FEE', '100.00')
    farmer_fee = public_term_fee('DAIRYAI_PUBLIC_FARMER_TERM_FEE', '0.67')
    farmer_message = quote('नमस्कार, माझ्या डेअरीसाठी DairyAI ची माहिती हवी आहे: '+dairy.name)
    farmer_contact = f'<a class="ref-primary" href="https://wa.me/{phone}?text={farmer_message}">डेअरीसाठी माहिती मागवा</a>' if re.fullmatch(r'[1-9][0-9]{9,14}',phone) else '<p>आपल्या डेअरी मालकाला DairyAI सुचवा.</p>'
    return HTMLResponse(f'''<!doctype html><html lang="mr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>DairyAI · स्मार्ट डेअरी</title><link rel="stylesheet" href="/ref-assets/benefits-v433.css"><script defer src="/ref-assets/benefits-v433.js"></script></head>
    <body class="ref-public"><main class="ref-main"><header>DairyAI</header><h1>कमी खर्च, सोपा दूध हिशोब</h1>
    <nav class="ref-tabs" aria-label="फायदे"><button type="button" id="ref-owner-tab" data-ref-tab="owner" aria-pressed="true">डेअरी मालक</button><button type="button" id="ref-farmer-tab" data-ref-tab="farmer" aria-pressed="false">शेतकरी</button></nav>
    <section data-ref-panel="owner" aria-labelledby="ref-owner-tab"><p class="ref-price">डेअरी शुल्क ₹{owner_fee} / बिलाचा टर्म <small>अंदाजे ₹{Decimal(owner_fee)*3:,.2f} / महिना · उदाहरण शुल्क</small></p>
    <div class="benefit-calculator" data-owner-benefits data-owner-fee="{Decimal(owner_fee)*3}"></div>
    <ul class="ref-benefits"><li>एकदाच दूध नोंद, १० दिवसांचा हिशोब आपोआप</li><li>मोबाईलवर बिले, पशुखाद्य व अॅडव्हान्स</li><li>सिंक झालेला हिशोब दुसऱ्या उपकरणावरही उपलब्ध</li></ul>
    <div class="ref-contact">{contact}</div></section>
    <section data-ref-panel="farmer" aria-labelledby="ref-farmer-tab" hidden><p class="ref-price">डिजिटल सेवा शुल्क ₹{farmer_fee} / बिलाचा टर्म <small>उदाहरण शुल्क</small></p>
    <ul class="ref-benefits"><li>दूध, फॅट, SNF व दर मोबाईलवर</li><li>नोंद बदलल्यास तपासा</li><li>कपात व जुनी बिले स्पष्ट पहा</li></ul>
    <div class="benefit-calculator" data-public-farmer-benefits></div>{farmer_contact}</section>
    <footer>प्रत्यक्ष शुल्क डेअरीच्या मान्य दरानुसार. {name} यांच्या शिफारसीने</footer></main></body></html>''',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
