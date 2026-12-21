"""Regression coverage for compact entry history and destination conflict repair."""
import hashlib
import json
from datetime import date, timedelta
from uuid import uuid4

from test_v429_production import env
from test_v441_workbook_import import authority


def test_latest_previous_reading_is_scoped(env):
    from app.models import V3MilkCollection, User, Dairy, V3MilkQualityTest
    client, tokens, farmers, foreign, _, center, session, _ = env
    day = date.today()
    with session() as db:
        did = db.query(Dairy.id).filter_by(dairy_code="T429").scalar()
        user = db.query(User.id).filter_by(email="OWNER@example.invalid").scalar()
        def add(fid, age, litres, shift="morning", milk_type="cow", state="RECEIVED"):
            row = V3MilkCollection(dairy_id=did, farmer_id=fid, center_id=center,
                      collector_id=user, collection_date=day-timedelta(days=age),
                      shift=shift, milk_type=milk_type, quantity_litres=litres,
                      collector_fat=3.5, collector_snf=8.5, state=state,
                      client_request_id=str(uuid4()))
            db.add(row)
            db.flush()
            return row
        add(farmers[0], 15, 7)
        recent = add(farmers[0], 1, 23.5, state="PRICED")
        db.add(V3MilkQualityTest(dairy_id=did, collection_id=recent.id, fat=4.1, snf=8.8, tested_by=user))
        add(farmers[0], 0, 99)
        add(farmers[0], 1, 99, shift="evening")
        add(farmers[0], 1, 99, milk_type="buffalo")
        add(farmers[1], 24, 6)
        db.commit()
    def get(fid, token="OWNER"):
        r = client.get(f"/api/v3/owner/workflow/farmers/{fid}/previous",
                       headers=tokens[token], params={"before":day.isoformat(),"shift":"morning","milk_type":"cow"})
        assert r.status_code == 200, r.text
        return r.json()["entry"]
    row = get(farmers[0])
    assert float(row["litres"]) == 23.5 and float(row["fat"]) == 4.1 and float(row["snf"]) == 8.8
    assert row["date"] == (day-timedelta(days=1)).isoformat()
    assert float(get(farmers[1])["litres"]) == 6
    assert get(farmers[2]) is None
    assert get(foreign) is None
    assert get(farmers[0], "OWNER2") is None


def test_import_validate_repair_conflict_commit_and_replay(env):
    from app.models import Customer, DairyCenter
    client, tokens, _, _, _, center, session, _ = env
    did, admin = authority(client, session)
    path = f"/api/platform/dairies/{did}/setup/farmers/workbook"
    payload = b"center,code,name\n1,025,Alpha Farmer\n2,25,Beta Farmer\n3,26,Gamma Farmer\n4,27,Delta Farmer\n"
    mapping = {"1":{"id":center},"2":{"id":center},"3":{"name":"West centre"},"4":{"name":"WEST CENTRE"}}
    def request(commit=False, override=None, headers=admin):
        return client.post(path, headers=headers, files={"file":("test.csv",payload,"text/csv")},
                           data={"mapping":json.dumps(mapping),"row_centers":json.dumps(override or {}),
                                 "commit":str(commit).lower(),"expected_digest":hashlib.sha256(payload).hexdigest()})
    result = request().json()
    assert result["counts"] == {"blocked":2,"ready":2}
    assert result["conflicts"]["groups"] == 1 and result["conflicts"]["rows"] == 2
    assert all("roll_conflict" in r["issues"] for r in result["rows"][:2])
    assert request(True).status_code == 409
    with session() as db:
        assert db.query(Customer).filter_by(dairy_id=did).count() == 20
        assert db.query(DairyCenter).filter_by(dairy_id=did).count() == 1
    assert request(override={"3":{"id":999999999}}).status_code == 422
    fix = {"3":{"name":"East centre"}}
    r = request(override=fix)
    assert r.status_code == 200, r.text
    assert r.json()["counts"] == {"ready":4}
    result = request(True, fix)
    assert result.status_code == 200, result.text
    assert result.json()["imported"] == 4
    assert request(True, fix).json()["imported"] == 0
    with session() as db:
        assert db.query(Customer).filter_by(dairy_id=did).count() == 24
        assert db.query(DairyCenter).filter_by(dairy_id=did).count() == 3
        added = db.query(Customer).filter_by(dairy_id=did, name="Alpha Farmer").one()
        assert added.code == "025"
        assert db.query(Customer).filter_by(dairy_id=did, name="Beta Farmer").one().code == "25"
