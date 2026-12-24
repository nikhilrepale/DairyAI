"""One decimal for ordinary quality readings, no destructive rounding."""
from decimal import Decimal

def quality(value):
    if value is None or value=='':return '—'
    whole,_,fraction=format(Decimal(str(value)),'f').partition('.')
    return whole+'.'+(fraction.rstrip('0') or '0')

def milk_message(day,shift,litres,fat,snf,rate,amount):
    return (f'{day} · {shift} · {quality(litres)} L | FAT {quality(fat)} | SNF {quality(snf)}'
            f' | ₹{Decimal(str(amount)):.2f} | दर ₹{Decimal(str(rate)):.2f}/लि.')

def farmer_milk_message(db, did, fid, day, shift, kind, litres, fat, snf, rate, amount, withheld=0, premium=None):
    """Daily milk-only estimate; term recovery and other deductions occur in the bill."""
    from .settlements import SettlementService, cash, dec
    from ..models import FarmerMasterProfile
    profile = db.query(FarmerMasterProfile).filter_by(dairy_id=did, farmer_id=fid).first()
    service = SettlementService(db, did)
    anamat, _ = service._anamat_for_lines(profile, [
        {'date':str(day), 'litres':str(litres), 'milk_type':kind}], fid)
    from .bill_presentation import farmer_milk_line
    shown=farmer_milk_line({'litres':litres,'rate':rate,'amount':amount,
                           'bakshis_withheld':withheld,'bakshis_rate':premium})
    rate=dec(shown['rate']);total=cash(shown['amount'])
    session = 'सकाळ' if shift in ('morning','AM') else 'संध्याकाळ'
    day_label = day.strftime('%d/%m/%Y')
    lines = [f'दिनांक: {day_label}', f'वेळ: {session}', f'दूध: {quality(litres)} लि.',
             f'FAT: {dec(fat):.1f}', f'SNF: {dec(snf):.1f}', f'दर: ₹{cash(rate):.2f}',
             f'{"दूध रक्कम" if anamat else "रक्कम"}: ₹{total:.2f}']
    if anamat: lines.append(f'अनामत कपात: ₹{anamat:.2f}')
    if anamat: lines.append(f'निव्वळ दूध रक्कम: ₹{cash(total-anamat):.2f}')
    return '\n'.join(lines)
