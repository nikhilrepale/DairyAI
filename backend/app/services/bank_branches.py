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
