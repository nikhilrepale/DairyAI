"""Farmer-facing benchmark and atomic chart-publication notifications."""
from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace
from datetime import timedelta
from ..models import (Customer, FarmerMasterProfile, FarmerBakshisRule, FarmerAnamatRule,
                      V3Notification, V3OutboxEvent)
from .bakshis import quote, dairy_rule
from .bill_presentation import farmer_milk_line, dec
from .rate_charts import RateChartService, RateChartError
from .kapat import KapatBook, managed_anamat
from .platform_remittance import india_today

FAT, SNF, ONE = Decimal('3.5'), Decimal('8.5'), Decimal('1')


def active_or_none(service, kind, day):
    try:
        return service.get_active_chart(kind, day, 'PURCHASE')
    except RateChartError:
        return None


def _base(service, chart):
    if chart is not None:
        try:
            return service.calculate(chart, ONE, FAT, SNF)[0]
        except RateChartError:
            pass
    return None


def _shown(db, did, fid, day, kind, base, **kwargs):
    if base is None:
        return None
    try:
        row = SimpleNamespace(dairy_id=did, farmer_id=fid, collection_date=day, milk_type=kind)
        rate, amount, meta = quote(db, row, base, ONE, **kwargs)
        return dec(farmer_milk_line(dict(litres='1', rate=rate, amount=amount, **meta))['rate'])
    except RateChartError:
        return None


def current_benchmark(db, did, fid, category, day):
    kind = 'buffalo' if category == 'BUFFALO' else 'cow'
    service = RateChartService(db, did, 0)
    chart = active_or_none(service, kind, day)
    rate = _shown(db, did, fid, day, kind, _base(service, chart))
    return {'milk_type':kind, 'fat':str(FAT), 'snf':str(SNF),
            'rate':str(rate) if rate is not None else None,
            'effective_from':str(chart.effective_from) if chart else None, 'as_of':str(day),
            'chart_id':chart.id if chart else None, 'chart_version':chart.version if chart else None}


def publish_purchase_change(service, chart, previous, *, repriced=False):
    """Called once in the same transaction as a successful activation.
    Repeated activation fails the chart-state/expected-version checks, so no
    duplicate notice/outbox. No sale or draft notifications.
    """
    if chart.purpose != 'PURCHASE' or previous is None:
        return
    db, did, day, kind = service.db, service.dairy_id, chart.effective_from, chart.milk_type
    today = india_today()
    prior_base, new_base = _base(service, previous), _base(service, chart)
    profile_map = {p.farmer_id:p for p in db.query(FarmerMasterProfile).filter_by(dairy_id=did)}
    farmers = db.query(Customer.id).filter_by(dairy_id=did, active=True).all()
    policy = dairy_rule(db, did, day) if kind == 'cow' else None
    rules = {}
    for r in db.query(FarmerBakshisRule).filter(FarmerBakshisRule.dairy_id==did,
            FarmerBakshisRule.effective_from<=day).order_by(FarmerBakshisRule.effective_from):
        rules[r.farmer_id] = r
    book = KapatBook(db, did)
    spec = book.at(day)
    agreements = defaultdict(list)
    if spec and kind == 'cow' and spec.bonus_mode == 'AUTO_ANAMAT' and 'bonus' not in spec.legacy_passthrough:
        for a in db.query(FarmerAnamatRule).filter(FarmerAnamatRule.dairy_id==did,
                FarmerAnamatRule.effective_from<=day).order_by(FarmerAnamatRule.effective_from):
            agreements[a.farmer_id].append(a)
    def fmt(rate):
        return 'उपलब्ध नाही' if rate is None else f'₹{rate:.2f}/लि.'
    notices = []
    for (fid,) in farmers:
        profile = profile_map.get(fid)
        if ('buffalo' if profile and profile.milk_category == 'BUFFALO' else 'cow') != kind:
            continue
        anamat = (managed_anamat(spec,day,agreements[fid],profile,carry=book.carries(fid,day),milk_type=kind)
                  if spec and kind=='cow' and spec.bonus_mode=='AUTO_ANAMAT' and 'bonus' not in spec.legacy_passthrough
                  else Decimal(0))
        kwargs = {'rules':(policy,rules.get(fid)), 'managed_rules':(spec,anamat)}
        old = _shown(db,did,fid,day,kind,prior_base,**kwargs)
        new = _shown(db,did,fid,day,kind,new_base,**kwargs)
        timing = ('मागील तारखेपासून लागू. चालू बिलातील पात्र नोंदी सुधारल्या.' if repriced else
                  'मागील तारखेपासून लागू. आधीच्या नोंदी आपोआप बदलत नाहीत.') if day < today else (
                  'या तारखेपासून नवीन नोंदींना लागू.' if day > today else
                  'आजपासून लागू.' if not repriced else 'चालू टर्मच्या पात्र नोंदी सुधारल्या.')
        message = (f'{"गाय" if kind=="cow" else "म्हैस"} दूध · FAT 3.5 / SNF 8.5\n'
                   f'जुना दर: {fmt(old)} · नवीन दर: {fmt(new)}\n'
                   + (f'दरातील फरक: ₹{new-old:+.2f}/लि.\n' if old is not None and new is not None else '') +
                   f'लागू: {day:%d/%m/%Y} · बदल: {today:%d/%m/%Y}\n'
                   f'{timing} अंतिम बिले बदलणार नाहीत.')
        notices.append(V3Notification(dairy_id=did,farmer_id=fid,kind='RATE_CHANGED',
                      title='दूध दर बदलला',message=message))
    db.add_all(notices)
    db.flush()
    db.add_all([V3OutboxEvent(dairy_id=did,notification_id=n.id,event_type=n.kind) for n in notices])
