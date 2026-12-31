"""Remember only reusable bank routing metadata, never account details."""
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..models import DairyBankBranch


def remember_branch(db, dairy_id, details):
    name = (details.get('bank_name') or '').strip()
    branch = (details.get('branch_name') or '').strip()
    if not name or not branch or not details.get('ifsc'):
        return
    values = dict(dairy_id=dairy_id, ifsc=details['ifsc'], bank_name=name, branch_name=branch)
    dialect = db.get_bind().dialect.name
    insert = {'postgresql': pg_insert, 'sqlite': sqlite_insert}.get(dialect)
    if insert is not None:
        # Atomic upsert avoids a race between two people entering the same bank.
        statement = insert(DairyBankBranch).values(**values)
        db.execute(statement.on_conflict_do_update(
            index_elements=['dairy_id', 'ifsc'],
            set_={'bank_name': name, 'branch_name': branch}))
    else:
        row = db.query(DairyBankBranch).filter_by(dairy_id=dairy_id, ifsc=details['ifsc']).first()
        if row is None:
            db.add(DairyBankBranch(**values))
        else:
            row.bank_name, row.branch_name = name, branch


def backfill_saved_branches(db, dairy_id, *, apply=False):
    """Recover only complete, unambiguous routing data from pre-directory accounts.

    Existing branch metadata is authoritative. Never update encrypted account
    data, invent branch names, print account numbers or overwrite existing rows.
    """
    import re
    from ..models import Customer, Dairy, DairyWorker
    from .banking import decrypt_details
    dairy=db.query(Dairy.id).filter_by(id=dairy_id).first()
    if dairy is None:
        raise ValueError('Dairy not found')
    known={r.ifsc for r in db.query(DairyBankBranch.ifsc).filter_by(dairy_id=dairy_id).all()}
    candidates={}; ambiguous=set(); incomplete=0
    from itertools import chain
    people = (db.query(model.bank_details_encrypted).filter(
        model.dairy_id==dairy_id,model.bank_details_encrypted.isnot(None)).yield_per(100)
        for model in (Customer,DairyWorker))
    debit = db.query(Dairy.bank_details_encrypted).filter_by(id=dairy_id).all()
    for (encrypted,) in chain(debit,*people):
        if not encrypted:continue
        details=decrypt_details(encrypted) or {}
        name=str(details.get('bank_name') or '').strip()[:120]
        branch=str(details.get('branch_name') or '').strip()[:120]
        ifsc=str(details.get('ifsc') or '').strip().upper()
        if not name or not branch or not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}',ifsc):
            incomplete+=1;continue
        if ifsc in known:continue
        if ifsc in candidates and candidates[ifsc]!=(name,branch):ambiguous.add(ifsc)
        candidates[ifsc]=(name,branch)
    eligible={k:v for k,v in candidates.items() if k not in ambiguous}
    inserted=0
    if apply:
        dialect=db.get_bind().dialect.name
        insert={'postgresql':pg_insert,'sqlite':sqlite_insert}.get(dialect)
        if insert is None:raise ValueError('Backfill supports PostgreSQL and SQLite only')
        for ifsc,(name,branch) in eligible.items():
            result=db.execute(insert(DairyBankBranch).values(dairy_id=dairy_id,ifsc=ifsc,bank_name=name,branch_name=branch)
                .on_conflict_do_nothing(index_elements=['dairy_id','ifsc']))
            inserted+=max(0,result.rowcount or 0)
    return {'eligible':len(eligible),'inserted':inserted,'ambiguous':len(ambiguous),'incomplete':incomplete}


if __name__=='__main__':
    import argparse
    import json
    from ..database import SessionLocal
    parser=argparse.ArgumentParser(description='Backfill missing saved branches for one dairy (dry run by default).')
    parser.add_argument('--dairy-id',type=int,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with SessionLocal() as db:
        result=backfill_saved_branches(db,args.dairy_id,apply=args.apply)
        if args.apply:db.commit()
        print(json.dumps(result))
