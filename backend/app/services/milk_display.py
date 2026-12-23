"""One decimal for ordinary quality readings, no destructive rounding."""
from decimal import Decimal

def quality(value):
    if value is None or value=='':return '—'
    whole,_,fraction=format(Decimal(str(value)),'f').partition('.')
    return whole+'.'+(fraction.rstrip('0') or '0')

def milk_message(day,shift,litres,fat,snf,rate,amount):
    return (f'{day} · {shift} · {quality(litres)} L | FAT {quality(fat)} | SNF {quality(snf)}'
            f' | ₹{Decimal(str(amount)):.2f} | दर ₹{Decimal(str(rate)):.2f}/लि.')
