"""Admin migration, preservation of legacy roll numbers and idempotency."""
import hashlib
import io
import json

from test_v429_production import env


def authority(client, session):
    from app.models import Dairy, User, PlatformAdministrator
    from app.security import hash_password
    with session() as db:
        user = User(name="Synthetic administrator", email="admin441@example.invalid",
                    password_hash=hash_password("fixture-secret-441"), account_kind="OWNER")
        db.add(user)
        db.flush()
        db.add(PlatformAdministrator(user_id=user.id, active=True))
        did = db.query(Dairy.id).filter_by(dairy_code="T429").scalar()
        db.commit()
    reply = client.post("/api/platform/login", json={"identifier": "admin441@example.invalid",
                                                      "password": "fixture-secret-441"})
    assert reply.status_code == 200, reply.text
    return did, {"Authorization": "Bearer " + reply.json()["access_token"]}


def test_admin_workbook_preview_commit_replay_and_conflicts(env):
    from app.models import Customer, DairyCenter, CenterFarmer, FarmerMasterProfile
    client, tokens, _, _, _, center, session, _ = env
    did, admin = authority(client, session)
    path = f"/api/platform/dairies/{did}/setup/farmers/workbook"
    body = b"center,code,name,phone\n1,025,New Farmer,9876500001\n2,025,Other Farmer,9876500002\n1,26,,\n"
    mapping = {"1": {"id": center}, "2": {"name": "New centre"}}

    def send(payload=body, headers=admin, commit=False, **opts):
        return client.post(path, headers=headers, files={"file": ("fixture.csv", payload, "text/csv")},
                           data={"mapping": json.dumps(mapping), "skip_blank": "true",
                                 "commit": str(commit).lower(),
                                 "expected_digest": hashlib.sha256(payload).hexdigest(), **opts})

    assert send(headers=tokens["OWNER"]).status_code in (401, 403)
    preview = send()
    assert preview.status_code == 200, preview.text
    assert preview.json()["counts"] == {"ready": 2, "skip_blank": 1}
    with session() as db:
        assert db.query(Customer).filter_by(dairy_id=did).count() == 20
        assert db.query(DairyCenter).filter_by(dairy_id=did).count() == 1
    stale = send(commit=True, expected_digest="wrong")
    assert stale.status_code == 409
    result = send(commit=True)
    assert result.status_code == 200, result.text
    assert result.json()["imported"] == 2
    with session() as db:
        new = db.query(Customer).filter_by(dairy_id=did, code="025").all()
        assert len(new) == 2 and len({r.center_id for r in new}) == 2
        assert db.query(CenterFarmer).filter(CenterFarmer.farmer_id.in_([r.id for r in new])).count() == 2
        assert db.query(FarmerMasterProfile).filter(FarmerMasterProfile.farmer_id.in_([r.id for r in new])).count() == 2
        assert db.query(DairyCenter).filter_by(dairy_id=did, name="New centre").one().code.startswith("CC")
    assert send().json()["already_imported"] is True
    assert send(commit=True).json()["imported"] == 0
    # Re-exported file with a different digest must still be safe.
    altered = body.replace(b"025", b"25")
    assert send(altered).json()["counts"]["existing"] == 2
    assert send(altered, commit=True).json()["imported"] == 0
    conflict = b"center,code,name\n1,25,Someone Else\n1,29,Third Farmer\n"
    assert send(conflict).json()["counts"]["blocked"] == 1
    assert send(conflict, commit=True).status_code == 409
    duplicated = b"center,code,name\n1,30,Repeated Farmer\n1,030,Repeated Farmer\n"
    assert send(duplicated).json()["counts"]["blocked"] == 2
    assert send(duplicated, commit=True).status_code == 409
    with session() as db:
        assert db.query(Customer).filter_by(dairy_id=did).count() == 22
        assert db.query(Customer).filter(Customer.dairy_id != did).count() == 1


def test_xlsx_parser_preserves_text_rolls_and_legacy_names(env):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from app.services.farmer_import import read_workbook
    from app.services.legacy_marathi import decode_shivaji
    wb = Workbook()
    ws = wb.active
    ws.append(["CenterCode", "Code", "naava", "PhoneNo"])
    ws.append(["A", "001", "sau", "9876500001"])
    ws["C2"].font = Font(name="Shivaji01")
    out = io.BytesIO()
    wb.save(out)
    rows = read_workbook(out.getvalue(), "fixture.xlsx")
    assert rows[0]["roll"] == "001"
    assert rows[0]["name"] == "सु"
    assert rows[0]["name_ok"]
    assert not decode_shivaji("sau{")[1]
