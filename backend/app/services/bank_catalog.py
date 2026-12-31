"""One shared, operator-imported IFSC catalogue; no beneficiary/account data.

An import replaces the active snapshot atomically. Use the official RBI/bank
directory, not an inferred IFSC or a third-party live lookup during payments.
"""
import csv
import re
from pathlib import Path

from sqlalchemy import or_
from ..models import BankDirectoryBranch

IFSC = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
ALIASES = {
    'icici bank': 'ICICI', 'icici': 'ICICI',
    'state bank of india': 'SBI', 'sbi': 'SBI',
    'axis bank': 'AXIS', 'axis': 'AXIS',
    'hdfc bank': 'HDFC', 'hdfc': 'HDFC',
}
PREFIX = {'ICICI': 'ICIC', 'AXIS': 'UTIB', 'SBI': 'SBIN', 'HDFC': 'HDFC'}


def bank_key(name):
    key = re.sub(r'[^a-z0-9]+', ' ', str(name or '').lower()).strip()
    key = re.sub(r' (limited|ltd)$', '', key)
    return ALIASES.get(key, key.upper())


def import_catalog(db, records, source):
    """Validate a complete snapshot before replacing it, within caller transaction."""
    source = str(source).strip()
    if not source or len(source) > 255:
        raise ValueError('A source/version reference is required')
    entries = {}
    for raw in records:
        code = str(raw.get('ifsc') or '').strip().upper()
        name = str(raw.get('bank_name') or '').strip()
        branch = str(raw.get('branch_name') or '').strip()
        if not IFSC.fullmatch(code) or not name or not branch or max(len(name),len(branch)) > 120:
            raise ValueError('Invalid IFSC, bank or branch in catalogue')
        data = dict(ifsc=code, bank_name=name, branch_name=branch, bank_key=bank_key(name), source=source)
        if code in entries and entries[code] != data:
            raise ValueError('Conflicting duplicate IFSC: '+code)
        entries[code] = data
    if not entries:
        raise ValueError('Empty catalogue')
    db.query(BankDirectoryBranch).delete(synchronize_session=False)
    values = list(entries.values())
    for i in range(0, len(values), 500):
        db.bulk_insert_mappings(BankDirectoryBranch, values[i:i+500])
    db.flush()
    return len(entries)


def search_catalog(db, term, offset=0, limit=50):
    query = db.query(BankDirectoryBranch)
    for token in term.split():
        safe = '%' + token.replace('\\','\\\\').replace('%','\\%').replace('_','\\_') + '%'
        query = query.filter(or_(BankDirectoryBranch.bank_name.ilike(safe,escape='\\'),
                                 BankDirectoryBranch.bank_key.ilike(safe,escape='\\'),
                                 BankDirectoryBranch.branch_name.ilike(safe,escape='\\'),
                                 BankDirectoryBranch.ifsc.ilike(safe,escape='\\')))
    rows = query.order_by(BankDirectoryBranch.bank_name, BankDirectoryBranch.branch_name,
                          BankDirectoryBranch.ifsc).offset(offset).limit(limit+1).all()
    return {'branches': [{'bank_name':r.bank_name,'branch_name':r.branch_name,'ifsc':r.ifsc}
                         for r in rows[:limit]], 'more':len(rows)>limit}


def automatic_template(bank, template):
    """For new files only. Do not reinterpret old batch snapshots.

    ICICI PAB supports intra-bank transfer and NEFT in the approved sample.
    RTGS remains opt-in for an approved debit account/template; the other
    bank formats are examples and do not presume FT/RTGS code compatibility.
    """
    if template.get('mode') == 'AUTO' and 'routing' in template:
        return template
    return {**template,'mode':'AUTO','routing':{
        'same_bank':bank=='ICICI' and template['format']=='ICICI',
        'rtgs':False,'rtgs_min':200000}}


def routing_modes(db, bank, source, rows, template, *, legacy_same_branch=False):
    """Resolve new file modes, never amounts or historical snapshots.

    Known same-bank identities require corroborating bank name + correct prefix
    or the authoritative directory. A shared/sponsor IFSC alone isn't identity.
    """
    from decimal import Decimal
    if template.get('mode') != 'AUTO':
        return
    codes = {r['ifsc'] for r in rows} | {source['ifsc']}
    found = {}
    codes = list(codes)
    for i in range(0,len(codes),500):
        found.update({r.ifsc:r.bank_key for r in db.query(BankDirectoryBranch).filter(
            BankDirectoryBranch.ifsc.in_(codes[i:i+500])).all()})
    def identity(code, name):
        if code in found:
            return found[code]
        key = bank_key(name)
        return key if key in PREFIX and code.startswith(PREFIX[key]) else None
    src = identity(source['ifsc'],source.get('bank_name'))
    policy = template.get('routing') or {}
    for row in rows:
        dst = identity(row['ifsc'],row.get('bank_name'))
        # Compatibility for older explicit ICICI FT accounts that lack bank
        # names: both use exactly the same IFSC and neither conflicts with
        # catalogue data. Never infer this from a shared four-letter prefix.
        same_legacy = (legacy_same_branch and bank=='ICICI' and row.get('payment_mode')=='FT'
                       and source['ifsc']==row['ifsc'] and source['ifsc'] not in found
                       and not source.get('bank_name') and not row.get('bank_name'))
        if policy.get('same_bank') and (src == bank == dst or same_legacy):
            mode = 'FT'
        elif policy.get('rtgs') and Decimal(str(row['amount'])) >= Decimal(str(policy.get('rtgs_min',200000))):
            mode = 'RTGS'
        else:
            mode = 'NEFT'
        row['payment_mode'] = mode


def file_records(path, default_bank=None):
    """Normalized CSV or XLSX with Bank, Branch and IFSC headers."""
    def key(value):
        return re.sub(r'[^a-z0-9]', '', str(value or '').lower())
    def normalized(rows):
        # RBI workbooks may have introductory title rows and bank name
        # only on the index. Locate explicit IFSC/branch headers, never guess.
        fields = {}
        definitions = {
            'bank_name':('bank','bankname','nameofbank'),
            'branch_name':('branch','branchname','nameofbranch'),
            'ifsc':('ifsc','ifsccode','indianfinancialsystemcode'),
        }
        for _ in range(30):
            header = [key(v) for v in next(rows, [])]
            fields = {name:next((header.index(x) for x in choices if x in header),None)
                      for name,choices in definitions.items()}
            if fields['ifsc'] is not None and fields['branch_name'] is not None and (fields['bank_name'] is not None or default_bank):
                break
        else:
            raise ValueError('Expected Bank, Branch, IFSC columns')
        for row in rows:
            if not any(v is not None and str(v).strip() for v in row):
                continue
            yield {name:(row[index] if index<len(row) else None) if index is not None else default_bank for name,index in fields.items()}
    path = Path(path)
    if path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        wb = load_workbook(path,read_only=True,data_only=True)
        try:
            yield from normalized(iter(wb.active.values))
        finally:
            wb.close()
    elif path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            yield from normalized(csv.reader(f))
    else:
        raise ValueError('Use CSV or XLSX')


RBI_INDEX = 'https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=2009'


def rbi_index_links(html):
    from html.parser import HTMLParser
    from urllib.parse import urlsplit
    class Parser(HTMLParser):
        def __init__(self):
            super().__init__();self.href=None;self.name=[];self.links={}
        def handle_starttag(self, tag, attrs):
            if tag != 'a':return
            url=dict(attrs).get('href','');parsed=urlsplit(url)
            if parsed.scheme=='https' and parsed.netloc=='rbidocs.rbi.org.in' and re.fullmatch(
                    r'/rdocs/content/docs/ifcb2009_[0-9]+[.]xlsx',parsed.path,re.I) and not parsed.query:
                self.href=url;self.name=[]
        def handle_data(self, data):
            if self.href:self.name.append(data)
        def handle_endtag(self, tag):
            if tag=='a' and self.href:
                self.links[self.href]=''.join(self.name).strip();self.href=None
    p=Parser();p.feed(html)
    if not p.links or not all(p.links.values()):
        raise ValueError('Official RBI catalogue links not found')
    return p.links


def rbi_records():
    """Operator-only one-shot download; incomplete fetch never replaces data."""
    import tempfile
    import requests
    with requests.Session() as session:
        result=session.get(RBI_INDEX,timeout=45);result.raise_for_status()
        links=rbi_index_links(result.text)
        if len(links)<100:
            raise ValueError('RBI index appears incomplete; existing catalogue retained')
        with tempfile.TemporaryDirectory() as tmp:
            for url, bank in links.items():
                with session.get(url,stream=True,timeout=90,allow_redirects=False) as response:
                    if response.status_code != 200:
                        raise ValueError('RBI workbook unavailable: '+bank)
                    path=Path(tmp)/'bank.xlsx'
                    size=0
                    with path.open('wb') as f:
                        for chunk in response.iter_content(65536):
                            size+=len(chunk)
                            if size>80*1024*1024:raise ValueError('RBI workbook exceeds size limit')
                            f.write(chunk)
                    count=0
                    for row in file_records(path,default_bank=bank):
                        count+=1
                        yield row
                    if not count:raise ValueError('Empty RBI workbook: '+bank)


if __name__ == '__main__':
    import argparse
    from ..database import SessionLocal
    parser = argparse.ArgumentParser(description='Load a complete verified national IFSC directory (dry run by default)')
    parser.add_argument('file',nargs='*')
    parser.add_argument('--rbi',action='store_true',help='Fetch all bank workbooks from the official RBI index')
    parser.add_argument('--source',required=True,help='Authoritative source and snapshot date')
    parser.add_argument('--apply',action='store_true')
    args = parser.parse_args()
    if args.rbi == bool(args.file):
        parser.error('Choose --rbi or one or more normalized input files')
    records = rbi_records() if args.rbi else (r for file in args.file for r in file_records(file))
    with SessionLocal() as db:
        count = import_catalog(db,records,args.source)
        if args.apply:
            db.commit()
        else:
            db.rollback()
        print(f'{count} unique branches; '+('committed' if args.apply else 'dry run (not saved)'))
