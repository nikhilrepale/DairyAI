"""V3.23 regression: an OCR outlier stays visible, but does not block other rows."""
from datetime import date
from test_ecosystem_flow import env, setup


def _batch(farmer_ids, *, confidences=None, quantities=None, duplicate=None):
    from app.database import SessionLocal
    from app.models import ScanBatch, ScanRow
    confidences = confidences or [0.25] * len(farmer_ids)
    quantities = quantities or [8.25] * len(farmer_ids)
    with SessionLocal() as db:
        # Fixture's registered dairy is the only dairy present in these tests.
        from app.models import Dairy
        dairy_id = db.query(Dairy.id).one()[0]
        batch = ScanBatch(dairy_id=dairy_id, kind='MILK_REGISTER', filename='sample.png', status='pending')
        db.add(batch)
        db.flush()
        rows = []
        for i, fid in enumerate(farmer_ids):
            scan = ScanRow(dairy_id=dairy_id, batch_id=batch.id, customer_id=fid,
                           extracted_code=str(101+i), quantity=quantities[i], fat=4.2,
                           snf=8.5, confidence=confidences[i], duplicate_warning=duplicate if i == 0 else None,
                           collection_date=date(2026, 11, 14), session='morning', approval_status='pending')
            db.add(scan)
            db.flush()
            rows.append(scan.id)
        db.commit()
        return batch.id, rows


def test_explicit_manual_review_queues_low_confidence_without_posting_earnings(env):
    owner, actors, farmer, second = setup(env)
    batch, (first, second_id) = _batch([farmer, second], confidences=[0.2, 0.96])
    url = f'/api/v3/owner/workflow/scans/{batch}/to-check'
    body = {'row_ids': [first, second_id], 'collection_date': '2026-11-14', 'shift': 'morning'}
    denied = env.post(url, headers=owner, json=body)
    assert denied.status_code == 422 and 'Low-confidence' in denied.text
    assert env.post(url, headers=actors['FARMER'], json={**body, 'reviewed_row_ids':[first]}).status_code == 403
    from app.database import SessionLocal
    from app.models import ScanRow
    with SessionLocal() as db:
        db.get(ScanRow,first).fat=99
        db.commit()
    # A review checkbox cannot waive owner quality validation.
    incomplete=env.post(url, headers=owner, json={**body, 'reviewed_row_ids': [first]})
    assert incomplete.status_code==422 and 'FAT and SNF' in incomplete.text
    with SessionLocal() as db:
        assert db.get(ScanRow,first).fat==99
        db.get(ScanRow,first).fat=4.2
        db.commit()
    valid = env.post(url, headers=owner, json={**body, 'reviewed_row_ids': [first]})
    assert valid.status_code == 200, valid.text
    assert valid.json()['queued'] == 2
    from app.database import SessionLocal
    from app.models import ScanRow, V3MilkCollection, V3MilkQualityTest, V3MilkValuation, AuditLog
    with SessionLocal() as db:
        assert db.get(ScanRow, first).approval_status == 'queued_to_check'
        assert db.query(V3MilkCollection).filter_by(dairy_id=1, state='RECEIVED').count() == 2
        assert db.query(V3MilkQualityTest).count() == 0
        assert db.query(V3MilkValuation).count() == 0
        log = db.query(AuditLog).filter_by(action='milk_scan_to_check').one()
        assert first in log.details['manually_reviewed_row_ids']
    fetched = env.get(f'/api/scans/{batch}', headers=owner)
    assert fetched.status_code == 200
    assert fetched.json()['rows'][0]['fat'] == 4.2  # explicitly corrected quality, no silent clamping


def test_unmatched_and_outlier_litres_remain_blocked_even_after_manual_review(env):
    owner, _, farmer, second = setup(env)
    batch, (first, second_id) = _batch([farmer, second], quantities=[201.0, 7.5])
    url=f'/api/v3/owner/workflow/scans/{batch}/to-check'
    payload={'row_ids':[first], 'reviewed_row_ids':[first],
             'collection_date':'2026-11-14', 'shift':'morning'}
    refused=env.post(url,headers=owner,json=payload)
    assert refused.status_code==422 and '200' in refused.text
    bad_reviewed=env.post(url,headers=owner,json={**payload,'reviewed_row_ids':[second_id]})
    assert bad_reviewed.status_code==422
    accepted=env.post(url,headers=owner,json={**payload,'row_ids':[second_id], 'reviewed_row_ids':[second_id]})
    assert accepted.status_code==200,accepted.text
    assert accepted.json()['queued']==1


def test_duplicate_warning_cannot_be_bypassed_by_review_confirmation(env):
    owner, _, farmer, _ = setup(env)
    batch, (row,) = _batch([farmer], duplicate='Duplicate register row')
    response=env.post(f'/api/v3/owner/workflow/scans/{batch}/to-check',headers=owner,json={
        'row_ids':[row], 'reviewed_row_ids':[row], 'collection_date':'2026-11-14', 'shift':'morning'})
    assert response.status_code==422 and 'Duplicate' in response.text
