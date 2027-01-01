import os
import asyncio
import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from .observability import RELEASE, install_api_monitoring
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm import Session

from .database import get_db, engine
from .telemetry import install_database_metrics
from .models import (
    Customer, FarmerMasterProfile, DairyCenter, CenterFarmer, DairyMembership, InventoryItem, LedgerEntry, MilkRateChart, RateRule,
    ScanBatch, ScanRow, ScanRowCorrection,
)
from .routes.auth import router as auth_router
from .routes.feed_inventory import router as feed_inventory_router
from .routes.rate_charts import router as rate_charts_router
from .routes.experience import router as experience_router
from .schemas import (
    ApproveBatch, AssistantIn, CustomerIn, InventoryItemIn, RateIn,
    ScanRowCreate, ScanRowEdit, TransactionIn,
)
from .security import OwnerManagerDep, TenantDep, require_roles
from .services.assistant import AssistantService
from .services.audit import record_audit
from .services.extraction import ExtractionService
from .services.document_classifier import detect_kind, DocumentClassificationError
from .services.image_storage import get_store
from .services.image_preprocessing import ImagePreprocessingError
from .services.ledger import LedgerService
from .services.messaging import MessagingFactory
from .services.ocr import OCRProviderError, OCRProviderFactory, OCRService
from .services.rate_charts import MilkRateCalculationService, RateChartError
from .services.platform_admin_bootstrap import bootstrap_platform_admin
from .services.roll_numbers import allocate_roll, next_free_roll

app = FastAPI(
    title="DairyAI API",
    version="0.2.0",
    description="Tenant-isolated dairy management API",
)
origins = os.getenv("CORS_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials="*" not in origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After","X-Request-ID","Content-Disposition"],
)
from .services.admission import install_admission
install_admission(app)
install_api_monitoring(app)
install_database_metrics(engine)
# Fail the production startup before bootstrapping user data if a release
# was only partially stamped. The prior service worker also independently
# refuses incomplete/mismatched deployments, keeping its offline shell.
@app.on_event('startup')
async def check_production_release():
    if (os.getenv('RENDER', '').lower() not in ('true', '1') and
            os.getenv('DAIRYAI_ENV', '').lower() != 'production'):
        return
    from .services.release_contract import assert_release_contract
    from .services.deployment import build_assets, missing_required_shell_routes
    root = Path(__file__).resolve().parents[2]
    assert_release_contract(root, RELEASE)
    missing = missing_required_shell_routes(app, root / 'frontend')
    if missing or not build_assets(root / 'frontend', RELEASE)[1]:
        raise RuntimeError(f'DairyAI release {RELEASE}: required frontend shell is incomplete; missing HTTP routes: {missing}')


# The optional initial-admin bootstrap runs after Render's Alembic migration.
# It is inert once DAIRYAI_BOOTSTRAP_ADMIN_PASSWORD has been removed.
app.add_event_handler("startup", bootstrap_platform_admin)

@app.on_event('startup')
async def bound_sync_threads():
    # FastAPI sync dependencies/handlers and the one report worker share this
    # limiter. Keep it small on 0.1 CPU; healthz remains async and DB-free.
    from anyio.to_thread import current_default_thread_limiter
    current_default_thread_limiter().total_tokens = max(4,min(32,int(os.getenv('DAIRYAI_THREAD_LIMIT','8'))))


# The free-tier demo may dispatch queued FCM messages without a second service.
# This is deliberately opt-in and limited to a single Uvicorn worker.
_fcm_logger = logging.getLogger('dairyai.fcm')


@app.on_event('startup')
async def start_optional_inline_fcm():
    if os.getenv('DAIRYAI_FCM_INLINE_DISPATCH', '0') != '1':
        return
    from .services.fcm_push import push_config, service_credentials_available, send_outbox_batch
    if not push_config()['enabled'] or not service_credentials_available():
        _fcm_logger.warning('Inline FCM disabled: Firebase web config, VAPID or service-account secret missing')
        return
    origin = os.getenv('DAIRYAI_PUBLIC_URL') or os.getenv('PUBLIC_APP_BASE_URL') or ''
    if not origin.startswith('https://'):
        _fcm_logger.warning('Inline FCM disabled: configure public HTTPS app URL')
        return
    if (os.getenv('WEB_CONCURRENCY', '1') not in ('', '1') or
            os.getenv('UVICORN_WORKERS', '1') not in ('', '1')):
        _fcm_logger.warning('Inline FCM disabled: separate delivery worker required with multiple API workers')
        return

    async def dispatch_loop():
        while True:
            try:
                await run_in_threadpool(send_outbox_batch, 50)
            except Exception:
                _fcm_logger.exception('FCM send failed; queued notifications remain for retry')
            await asyncio.sleep(15)

    app.state.inline_fcm_task = asyncio.create_task(dispatch_loop(), name='dairyai-inline-fcm')
    _fcm_logger.info('Inline FCM dispatcher started')


@app.on_event('shutdown')
async def stop_optional_inline_fcm():
    task = getattr(app.state, 'inline_fcm_task', None)
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
app.include_router(auth_router)
app.include_router(feed_inventory_router)
app.include_router(rate_charts_router)
app.include_router(experience_router)
from .routes.banking import router as banking_router
app.include_router(banking_router)
from .routes.ecosystem import router as ecosystem_router
app.include_router(ecosystem_router)
from .routes.collector_sync import router as collector_sync_router
app.include_router(collector_sync_router)
from .routes.report_jobs import router as report_jobs_router, install_worker
app.include_router(report_jobs_router)
install_worker(app)
from .routes.centers import router as centers_router
app.include_router(centers_router)
from .routes.finance_v39 import router as finance_v39_router
from .routes.platform_v39 import router as platform_v39_router
app.include_router(finance_v39_router)
app.include_router(platform_v39_router)
from .routes.payouts import router as payout_router, admin_router as payout_admin_router
app.include_router(payout_router)
app.include_router(payout_admin_router)
from .routes.business_rules import router as business_rules_router, platform_router as platform_rules_router
app.include_router(business_rules_router)
app.include_router(platform_rules_router)
from .routes.referrals import router as referrals_router
app.include_router(referrals_router)
from .routes.staff_activation import (admin_router as staff_activation_admin,
                                      owner_router as staff_activation_owner,
                                      join_router as staff_activation_join)
from .routes import install as install_routes
app.include_router(install_routes.router)
app.include_router(staff_activation_admin)
app.include_router(staff_activation_owner)
app.include_router(staff_activation_join)
from .routes.onboarding import router as onboarding_router
app.include_router(onboarding_router)
from .routes.onboarding import platform_setup_router
app.include_router(platform_setup_router)
from .services.finance_v39 import InvalidFinancialRule
from fastapi.responses import JSONResponse
@app.exception_handler(InvalidFinancialRule)
def financial_rule_error(_request, exc):
    return JSONResponse(status_code=409,content={'detail':str(exc)})
from .routes.owner_workflow import router as owner_workflow_router
app.include_router(owner_workflow_router)
from .routes.term_ledger import router as term_ledger_router
app.include_router(term_ledger_router)
from .routes.register_tools import router as register_tools_router
app.include_router(register_tools_router)
from .routes.bonus_messages import router as bonus_router, message_router
app.include_router(bonus_router)
app.include_router(message_router)
from .routes.staff_access import router as staff_router, setup_router
app.include_router(staff_router)
app.include_router(setup_router)
from .routes.payroll import router as payroll_router
app.include_router(payroll_router)
from .routes.transliteration import router as transliteration_router
app.include_router(transliteration_router)


@app.get('/platform-admin/',include_in_schema=False)
def platform_admin_page():
    return FileResponse(Path(__file__).resolve().parents[2] / 'frontend' / 'platform-admin' / 'index.html',
        headers={'Cache-Control':'no-store'})

@app.get('/platform-admin/staff-invites.js', include_in_schema=False)
def platform_staff_invites_script():
    return FileResponse(Path(__file__).resolve().parents[2] / 'frontend' / 'platform-admin' / 'staff-invites.js',
        media_type='application/javascript', headers={'Cache-Control': 'no-store'})

@app.get('/platform-admin/dairy-onboarding.js', include_in_schema=False)
def platform_dairy_onboarding_script():
    return FileResponse(Path(__file__).resolve().parents[2] / 'frontend' / 'platform-admin' / 'dairy-onboarding.js',
        media_type='application/javascript', headers={'Cache-Control': 'no-store'})

@app.get('/platform-admin/setup.js',include_in_schema=False)
def platform_admin_setup_js():
    return FileResponse(Path(__file__).resolve().parents[2] / 'frontend' / 'platform-admin' / 'setup.js',
        media_type='application/javascript',headers={'Cache-Control':'no-store'})


@app.get('/platform-admin/app.js',include_in_schema=False)
def platform_admin_js():
    return FileResponse(Path(__file__).resolve().parents[2] / 'frontend' / 'platform-admin' / 'app.js',
        media_type='application/javascript',headers={'Cache-Control':'no-store'})

@app.get("/api/business-clock", include_in_schema=False)
def business_clock(response: Response):
    from datetime import datetime, timezone
    response.headers["Cache-Control"] = "no-store"
    return {"server_now": datetime.now(timezone.utc).isoformat()}


@app.get("/api/version", include_in_schema=False)
def deployment_version(response: Response):
    """Verify the exact backend and frontend files served by this process."""
    response.headers["Cache-Control"] = "no-store"
    from .services.deployment import schema_state, build_assets, missing_required_shell_routes
    root = Path(__file__).resolve().parents[2] / 'frontend'
    assets = {
        'collector_login': 'ecosystem/collector-fast.js',
        'farmer_join': 'onboarding/join.js',
        'farmer_dashboard': 'ecosystem/app.js',
        'owner_dashboard': 'app.js',
        'owner_offline': 'owner-offline.js',
        'finalized_bills': 'finalized-bills.js',
        'owner_adaptive_css': 'owner-adaptive.css',
        'platform_setup': 'platform-admin/setup.js',
        'service_worker': 'service-worker.js',
        'update_manager': 'pwa-update.js',
        'farmer_html': 'ecosystem/farmer.html',
        'owner_html': 'index.html', 'collector_html': 'ecosystem/collector.html',
        'collector_offline': 'ecosystem/collector-offline.js', 'sync_policy': 'ecosystem/sync-policy.js',
    }
    hashes, shell_ready = build_assets(root, RELEASE)
    missing_routes = missing_required_shell_routes(app, root)
    shell_ready = shell_ready and not missing_routes
    expected, actual, ready = schema_state(engine, Path(__file__).resolve().parents[1] / 'migrations')
    return {'release': RELEASE, 'pwa_release': RELEASE, 'schema_ready': ready,
            'required_schema_revision': ','.join(expected) or None,
            'required_schema_revisions': list(expected), 'database_schema_revisions': list(actual),
            'shell_ready': shell_ready, 'shell_missing_routes': list(missing_routes), 'offline_payload_versions': [1, 2],
            'commit': os.getenv('RENDER_GIT_COMMIT', ''),
            'assets': {name: hashes.get('/'+path, 'MISSING') for name, path in assets.items()},
            'shell_assets': hashes}


@app.get("/healthz", include_in_schema=False)
@app.get("/api/health")
async def health():
    return {"status": "ok", "app": "DairyAI"}


@app.get("/api/ocr/health")
def ocr_health():
    try:
        return OCRProviderFactory.diagnostics()
    except OCRProviderError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/api/ai/health")
def ai_health():
    # The selected provider must match /api/scans, not an old AI_PROVIDER value.
    try:
        selected, _fallback, warnings = OCRProviderFactory.selected_names()
    except OCRProviderError as exc:
        raise HTTPException(503, str(exc)) from exc
    if selected == "gemini":
        from .services.ocr import GeminiVisionOCRProvider
        result = GeminiVisionOCRProvider().connection_health()
    elif selected == "ollama":
        from .services.ocr import OllamaVisionOCRProvider
        health = OllamaVisionOCRProvider().health()
        result = {"provider": "ollama", "configured": health.get("configured", False),
                  "connected": health.get("available", False), "model": health.get("model"),
                  "message": health.get("message")}
    else:
        health = OCRProviderFactory.create(selected).health()
        result = {"provider": selected, "configured": health.get("configured", False),
                  "connected": health.get("available", False), "model": health.get("model"),
                  "message": health.get("message")}
    if warnings:
        result["configuration_warnings"] = warnings
    return result


def get_ocr_service() -> OCRService:
    try:
        return OCRService()
    except OCRProviderError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/api/dashboard")
def dashboard(context: TenantDep, db: Session = Depends(get_db)):
    customers = db.query(Customer).filter_by(
        dairy_id=context.dairy.id, active=True
    ).all()
    from sqlalchemy import func
    from .services.ledger import NON_SETTLEMENT_ENTRY_TYPES
    amounts = dict(db.query(LedgerEntry.customer_id, func.sum(LedgerEntry.amount)).filter(
        LedgerEntry.dairy_id == context.dairy.id,
        LedgerEntry.customer_id.in_([c.id for c in customers]),
        LedgerEntry.entry_type.notin_(NON_SETTLEMENT_ENTRY_TYPES)
    ).group_by(LedgerEntry.customer_id).all()) if customers else {}
    balances = {c.id: float(Decimal(amounts.get(c.id) or 0).quantize(Decimal("0.01"))) for c in customers}
    return {
        "customer_count": len(customers),
        "total_outstanding": round(sum(balances.values()), 2),
        "pending_batches": db.query(ScanBatch).filter_by(
            dairy_id=context.dairy.id, status="pending"
        ).count(),
        "customers_with_balance": sum(1 for value in balances.values() if value > 0),
    }


@app.get("/api/customers")
def customers(context: TenantDep, db: Session = Depends(get_db)):
    # One grouped balance query, rather than one balance SELECT for every farmer.
    from sqlalchemy import func
    rows = (db.query(Customer).filter_by(dairy_id=context.dairy.id, active=True)
            .order_by(Customer.name).all())
    ids = [r.id for r in rows]
    balances = {}
    if ids:
        balances = dict(db.query(LedgerEntry.customer_id, func.sum(LedgerEntry.amount))
            .filter(LedgerEntry.dairy_id == context.dairy.id, LedgerEntry.customer_id.in_(ids),
                    LedgerEntry.entry_type.notin_(['advance_disbursed',
                                                   'advance_repayment', 'anamat_payout']))
            .group_by(LedgerEntry.customer_id).all())
    categories = dict(db.query(FarmerMasterProfile.farmer_id, FarmerMasterProfile.milk_category).filter_by(dairy_id=context.dairy.id).all())
    return [{"id": r.id, "code": r.code, "name": r.name, "center_id": r.center_id,
             "milk_category": categories.get(r.id, "COW1"),
             "phone": r.phone, "village": r.village,
             "payout_method": r.payout_method,
             "balance": float(balances.get(r.id) or 0)} for r in rows]


@app.post("/api/customers")
def add_customer(
    body: CustomerIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    from .services.farmer_contacts import require_unique_farmer_phone
    fields = body.model_dump(exclude={'bank_details', 'center_id', 'code'})
    fields['phone']=require_unique_farmer_phone(db,context.dairy.id,fields.get('phone'))
    if body.center_id is not None:
        roll = allocate_roll(db,context.dairy.id,body.center_id,body.code)
    else:
        # Backward-compatible generic API: older clients may create farmers
        # before a dairy has any collection centre.
        used={str(row[0]).upper() for row in db.query(Customer.code).filter_by(
            dairy_id=context.dairy.id,center_id=None,active=True).all()}
        roll=(body.code or '').strip().upper() or next_free_roll(used)
        if roll in used: raise HTTPException(409,'Customer code already exists without a centre')
    fields.update({'center_id':body.center_id,'code':roll})
    customer = Customer(dairy_id=context.dairy.id, **fields)
    if body.bank_details:
        from .services.banking import BankConfigurationError, encrypt_details, validate_details
        try:
            customer.bank_details_encrypted = encrypt_details(validate_details(body.bank_details))
        except BankConfigurationError as exc:
            raise HTTPException(422, str(exc)) from exc
    try:
        db.add(customer);db.flush()
        if body.center_id is not None:
            db.add(CenterFarmer(dairy_id=context.dairy.id,center_id=body.center_id,farmer_id=customer.id))
        db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Farmer roll already allocated in this centre') from exc
    db.refresh(customer)
    return {"id": customer.id, "code": customer.code, "name": customer.name}


@app.get("/api/customers/{customer_id}")
def customer_detail(customer_id: int, context: TenantDep, db: Session = Depends(get_db)):
    try:
        statement = LedgerService(db, context.dairy.id).statement(customer_id)
        customer = statement["customer"]
        return {
            "customer": {
                "id": customer.id, "code": customer.code, "name": customer.name,
                "phone": customer.phone, "village": customer.village,
            },
            "balance": float(statement["balance"]),
            "entries": [
                {"id": entry.id, "date": str(entry.entry_date), "type": entry.entry_type,
                 "amount": float(entry.amount), "description": entry.description}
                for entry in statement["entries"]
            ],
        }
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/rates")
def get_rates(context: TenantDep, db: Session = Depends(get_db)):
    return [
        {
            "id": rule.id, "milk_type": rule.milk_type, "fat_min": rule.fat_min,
            "fat_max": rule.fat_max, "base_rate": float(rule.base_rate),
            "per_fat_rate": float(rule.per_fat_rate), "snf_bonus": float(rule.snf_bonus),
        }
        for rule in db.query(RateRule).filter_by(dairy_id=context.dairy.id)
        .order_by(RateRule.fat_min).all()
    ]


@app.post("/api/rates")
def add_rate(body: RateIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    rule = RateRule(dairy_id=context.dairy.id, **body.model_dump())
    db.add(rule)
    db.flush()
    record_audit(
        db, context.dairy.id, context.user.id, "rate_created", "rate_rule",
        rule.id, body.model_dump(mode="json"),
    )
    db.commit()
    db.refresh(rule)
    return {"id": rule.id, "message": "Rate slab saved"}


@app.delete("/api/rates/{rate_id}")
def delete_rate(rate_id: int, context: OwnerManagerDep, db: Session = Depends(get_db)):
    rule = db.query(RateRule).filter_by(
        id=rate_id, dairy_id=context.dairy.id
    ).first()
    if not rule:
        raise HTTPException(404, "Rate slab not found")
    record_audit(
        db, context.dairy.id, context.user.id, "rate_deleted", "rate_rule",
        rule.id, {"milk_type": rule.milk_type, "fat_min": rule.fat_min, "fat_max": rule.fat_max},
    )
    db.delete(rule)
    db.commit()
    return {"message": "Deleted"}


def _safe_ai_check_row(row, dairy_id: int, day: date, shift: str) -> bool:
    """No automatic posting, only queue verified milk quantities for human checking."""
    if row.dairy_id != dairy_id or not row.customer_id or not row.extracted_code:
        return False
    if row.approved or row.approval_status != "pending" or row.duplicate_warning:
        return False
    if (row.confidence or 0) < 0.90 or row.extraction_warnings:
        return False
    if row.collection_date != day or (row.session and row.session != shift):
        return False
    if row.quantity is None or not Decimal(str(row.quantity)).is_finite() or not 0 < Decimal(str(row.quantity)):
        return False
    return 0 < Decimal(str(row.fat or 0)) <= 15 and 0 < Decimal(str(row.snf or 0)) <= 20


@app.post("/api/scans")
async def scan_register(
    context: TenantDep,
    kind: str = "milk",
    file: UploadFile = File(...),
    auto_queue_to_check: bool = False,
    collection_date: date | None = None,
    shift: str | None = None,
    db: Session = Depends(get_db),
    ocr_service: OCRService = Depends(get_ocr_service),
):
    if context.membership.role in ('COLLECTOR', 'FARMER'):
        raise HTTPException(403, 'Use role-scoped scan workflow')
    if auto_queue_to_check and context.membership.role not in ('OWNER', 'MANAGER'):
        raise HTTPException(403, "Only dairy owner/manager can send AI rows to Check")
    if auto_queue_to_check and (kind not in ("milk", "MILK_REGISTER") or
                                collection_date is None or shift not in ("morning", "evening")):
        raise HTTPException(422, "Auto-queue needs milk register, collection date and morning/evening shift")
    supported_kinds = {
        "auto", "milk", "feed", "advance", "MILK_REGISTER", "CATTLE_FEED_PURCHASE",
        "RATE_CHART", "ADVANCE_REGISTER", "rate_chart",
    }
    if kind not in supported_kinds:
        raise HTTPException(
            400, "kind must be milk, feed, advance, RATE_CHART, or a supported register type"
        )
    if Path(file.filename or "").suffix.lower() not in (".jpg", ".jpeg", ".png"):
        raise HTTPException(400, "Upload a JPG, JPEG, or PNG image")
    data = await file.read()
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, "Maximum image size is 12 MB")
    if file.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, "Upload a JPG, JPEG, or PNG image")
    try:
        if kind == "auto":
            kind = (await run_in_threadpool(detect_kind, data))["kind"]
        batch, provider, image_layout = await run_in_threadpool(
            ExtractionService(db, context.dairy.id, ocr_service=ocr_service).scan,
            data, file.filename or "register.jpg", kind, file.content_type,
            collection_date if auto_queue_to_check else None,
        )
        db.commit()
        auto_queue = {"queued": 0, "eligible": 0, "skipped": 0, "errors": []}
        if auto_queue_to_check:
            from .routes.owner_workflow import ScanToCheckIn, scan_to_check
            # Only high-confidence, uniquely roll-matched rows enter Check automatically.
            # The existing route enforces dairy scope, finalized terms, duplicates and
            # collection conflicts. Review rows remain in Scan for manual correction.
            candidates = [r for r in batch.rows if _safe_ai_check_row(
                r, context.dairy.id, collection_date, shift)]
            auto_queue["eligible"] = len(candidates)
            for start in range(0, len(candidates), 50):
                group = candidates[start:start + 50]
                try:
                    scan_to_check(batch.id, ScanToCheckIn(
                        row_ids=[r.id for r in group],
                        collection_date=collection_date, shift=shift), context, db)
                    auto_queue["queued"] += len(group)
                except HTTPException:
                    # Entire chunk was rolled back: isolate failing rows so one
                    # conflict does not prevent the other farmers from reaching Check.
                    db.rollback()
                    for row in group:
                        try:
                            scan_to_check(batch.id, ScanToCheckIn(
                                row_ids=[row.id], collection_date=collection_date,
                                shift=shift), context, db)
                            auto_queue["queued"] += 1
                        except HTTPException as error:
                            db.rollback()
                            auto_queue["errors"].append({
                                "row_id": row.id, "reason": str(error.detail)[:160]
                            })
            auto_queue["skipped"] = len(batch.rows) - auto_queue["queued"]
        structured = (batch.image_layout or {}).get("structured_extraction") or {}
        chart_versions = {
            chart.id: chart.version
            for chart in db.query(MilkRateChart).filter(
                MilkRateChart.dairy_id == context.dairy.id,
                MilkRateChart.id.in_([
                    row.rate_chart_id for row in batch.rows if row.rate_chart_id
                ] or [-1]),
            ).all()
        }
        return {
            "batch_id": batch.id, "provider": provider, "raw_text": batch.raw_text,
            "auto_queue": auto_queue,
            "model": structured.get("model"),
            "register_type": ExtractionService.register_type(kind),
            "structured_extraction": structured or None,
            "extraction_errors": structured.get("extraction_errors", []),
            "warnings": structured.get("warnings", []),
            "confidence_thresholds": ExtractionService.confidence_thresholds(),
            "image_layout": batch.image_layout,
            "summary": _scan_summary(batch),
            "rows": [
                {
                    "id": row.id, "customer_id": row.customer_id,
                    "original_customer_id": row.original_customer_id,
                    "extracted_name": row.extracted_name, "extracted_code": row.extracted_code,
                    "quantity": row.quantity, "fat": row.fat, "snf": row.snf,
                    "description": row.description, "confidence": row.confidence,
                    "collection_date": (
                        row.collection_date.isoformat() if row.collection_date else None
                    ),
                    "session": row.session, "milk_type": row.milk_type,
                    "approval_status": row.approval_status,
                    "original_quantity": (
                        str(row.original_quantity) if row.original_quantity is not None else None
                    ),
                    "original_fat": str(row.original_fat) if row.original_fat is not None else None,
                    "original_snf": str(row.original_snf) if row.original_snf is not None else None,
                    "rate_chart_id": row.rate_chart_id,
                    "rate_chart_version": chart_versions.get(row.rate_chart_id),
                    "rate_per_litre": (
                        str(row.rate_per_litre) if row.rate_per_litre is not None else None
                    ),
                    "calculated_amount": (
                        str(row.calculated_amount)
                        if row.calculated_amount is not None else None
                    ),
                    "calculation_status": row.calculation_status,
                    "calculation_method": row.calculation_method,
                    "calculation_policy": row.calculation_policy,
                    "calculation_warnings": row.calculation_warnings,
                    "field_values": row.extracted_fields,
                    "field_confidence": row.field_confidence,
                    "model_confidence": row.model_row_confidence,
                    "backend_confidence": row.confidence,
                    "warnings": row.extraction_warnings,
                    "duplicate_warning": row.duplicate_warning,
                    "version": row.version,
                }
                for row in batch.rows
            ],
        }
    except DocumentClassificationError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except ImagePreprocessingError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    except OCRProviderError as exc:
        db.rollback()
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(500, "Extraction failed. Please retry or check server logs.") from exc


def _scan_summary(batch: ScanBatch) -> dict:
    active_rows = [row for row in batch.rows if row.approval_status != "deleted"]
    approved_rows = [row for row in active_rows if row.approved]
    milk_rows = [
        row for row in active_rows
        if batch.kind in {"milk", "MILK_REGISTER"}
    ]

    def totals(rows):
        litres = sum(
            (Decimal(str(row.quantity)) for row in rows if row.quantity is not None),
            Decimal("0"),
        )
        amount = sum(
            (Decimal(str(row.calculated_amount)) for row in rows
             if row.calculated_amount is not None),
            Decimal("0"),
        )
        return {"litres": str(litres), "amount": str(amount)}

    threshold = ExtractionService.confidence_thresholds()
    return {
        "total_entries": len(milk_rows),
        "extracted_rows": len(active_rows),
        "matched_rows": sum(1 for row in active_rows if row.customer_id is not None),
        "unmatched_rows": sum(1 for row in active_rows if row.customer_id is None),
        "queued_to_check": sum(1 for row in active_rows if row.approval_status == "queued_to_check"),
        "high_confidence_entries": sum(
            1 for row in milk_rows
            if row.confidence >= threshold["green"]
            and row.calculation_status == "CALCULATED"
        ),
        "entries_needing_review": sum(
            1 for row in milk_rows
            if row.confidence < threshold["green"]
            or row.calculation_status != "CALCULATED"
            or bool(row.extraction_warnings)
        ),
        "total": totals(milk_rows),
        "approved": totals([row for row in approved_rows if row in milk_rows]),
        "pending_corrections": sum(
            1 for row in milk_rows if row.corrected_at and not row.approved
        ),
    }


@app.get("/api/scans/{batch_id}")
def get_batch(batch_id: int, context: TenantDep, db: Session = Depends(get_db)):
    if context.membership.role in ('COLLECTOR', 'FARMER'):
        raise HTTPException(403, 'Legacy scan archive restricted to management')
    batch = db.query(ScanBatch).filter_by(
        id=batch_id, dairy_id=context.dairy.id
    ).first()
    if not batch:
        raise HTTPException(404, "Batch not found")
    chart_versions = {
        chart.id: chart.version
        for chart in db.query(MilkRateChart).filter(
            MilkRateChart.dairy_id == context.dairy.id,
            MilkRateChart.id.in_([
                row.rate_chart_id for row in batch.rows if row.rate_chart_id
            ] or [-1]),
        ).all()
    }
    row_ids = [row.id for row in batch.rows]
    corrections_by_row = {row_id: [] for row_id in row_ids}
    if row_ids:
        corrections = db.query(ScanRowCorrection).filter(
            ScanRowCorrection.dairy_id == context.dairy.id,
            ScanRowCorrection.row_id.in_(row_ids),
        ).order_by(ScanRowCorrection.created_at).all()
        for correction in corrections:
            corrections_by_row[correction.row_id].append({
                "field": correction.field_name,
                "original_value": correction.original_value,
                "corrected_value": correction.corrected_value,
                "user_id": correction.user_id,
                "corrected_at": (
                    correction.created_at.isoformat() if correction.created_at else None
                ),
            })
    return {
        "batch_id": batch.id, "kind": batch.kind, "status": batch.status,
        "provider": (batch.image_layout or {}).get("ocr", {}).get("provider"),
        "model": (
            (batch.image_layout or {}).get("structured_extraction") or {}
        ).get("model"),
        "register_type": ExtractionService.register_type(batch.kind),
        "confidence_thresholds": ExtractionService.confidence_thresholds(),
        "structured_extraction": (batch.image_layout or {}).get("structured_extraction"),
        "extraction_errors": (
            (batch.image_layout or {}).get("structured_extraction") or {}
        ).get("extraction_errors", []),
        "warnings": (
            (batch.image_layout or {}).get("structured_extraction") or {}
        ).get("warnings", []),
        "raw_text": batch.raw_text, "image_layout": batch.image_layout,
        "summary": _scan_summary(batch),
        "rows": [
            {
                "id": row.id, "customer_id": row.customer_id,
                "original_customer_id": row.original_customer_id,
                "extracted_name": row.extracted_name, "extracted_code": row.extracted_code,
                "quantity": row.quantity, "fat": row.fat, "snf": row.snf,
                "description": row.description, "confidence": row.confidence,
                "approved": row.approved, "approval_status": row.approval_status,
                "approved_by": row.approved_by,
                "approved_at": row.approved_at.isoformat() if row.approved_at else None,
                "corrected_by": row.corrected_by,
                "corrected_at": row.corrected_at.isoformat() if row.corrected_at else None,
                "collection_date": (
                    row.collection_date.isoformat() if row.collection_date else None
                ),
                "session": row.session, "milk_type": row.milk_type,
                "original_quantity": (
                    str(row.original_quantity) if row.original_quantity is not None else None
                ),
                "original_fat": str(row.original_fat) if row.original_fat is not None else None,
                "original_snf": str(row.original_snf) if row.original_snf is not None else None,
                "rate_chart_id": row.rate_chart_id,
                "rate_chart_version": chart_versions.get(row.rate_chart_id),
                "calculation_status": row.calculation_status,
                "calculation_method": row.calculation_method,
                "calculation_policy": row.calculation_policy,
                "calculation_warnings": row.calculation_warnings,
                "calculated_at": row.calculated_at.isoformat() if row.calculated_at else None,
                "rate_per_litre": (
                    str(row.rate_per_litre) if row.rate_per_litre is not None else None
                ),
                "calculated_amount": (
                    str(row.calculated_amount) if row.calculated_amount is not None else None
                ),
                "field_values": row.extracted_fields,
                "field_confidence": row.field_confidence,
                "model_confidence": row.model_row_confidence,
                "backend_confidence": row.confidence,
                "warnings": row.extraction_warnings,
                "duplicate_warning": row.duplicate_warning,
                "corrections": corrections_by_row[row.id],
                "version": row.version,
            }
            for row in batch.rows
        ],
    }


@app.get("/api/scans/{batch_id}/image")
def get_original_scan_image(
    batch_id: int, context: TenantDep, db: Session = Depends(get_db)
):
    if context.membership.role in ('COLLECTOR', 'FARMER'):
        raise HTTPException(403, 'Legacy scan archive restricted to management')
    batch = db.query(ScanBatch).filter_by(
        id=batch_id, dairy_id=context.dairy.id
    ).first()
    if not batch:
        raise HTTPException(404, "Scan image not found")
    content, media_type = batch.original_image, batch.image_media_type or "application/octet-stream"
    if content is None:
        key=(batch.image_layout or {}).get('image_storage_key')
        if not key:
            raise HTTPException(404, "Scan image not found")
        store=get_store()
        if store is None:
            raise HTTPException(503, "Object storage must be configured to view this image")
        try:
            content,media_type=store.read(key)
        except Exception as exc:
            raise HTTPException(503,"Private image storage is temporarily unavailable") from exc
    return Response(content=content,media_type=media_type,
                    headers={"Cache-Control":"private, no-store"})


@app.put("/api/scans/rows/{row_id}")
def edit_scan_row(
    row_id: int, body: ScanRowEdit, context: TenantDep, db: Session = Depends(get_db)
):
    if context.membership.role in ('COLLECTOR', 'FARMER'):
        raise HTTPException(403, 'Legacy scan editing restricted to management')
    row = db.query(ScanRow).filter_by(id=row_id, dairy_id=context.dairy.id).first()
    if not row:
        raise HTTPException(404, "Scan row not found")
    if row.approved:
        raise HTTPException(409, "An approved scan row cannot be edited; use a financial adjustment")
    if body.customer_id is not None and not db.query(Customer).filter_by(
        id=body.customer_id, dairy_id=context.dairy.id, active=True
    ).first():
        raise HTTPException(404, "Customer not found")
    if body.expected_version is not None and body.expected_version != row.version:
        raise HTTPException(409, "Scan row changed since it was loaded. Refresh and retry.")
    edits = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    editable = {"customer_id", "quantity", "fat", "snf", "collection_date",
                "session", "milk_type", "description"}
    structured_field_names = {
        "quantity": "quantity_litres",
        "fat": "fat_percent",
        "snf": "snf_percent",
        "extracted_code": "customer_code",
        "extracted_name": "customer_name",
        "collection_date": "date",
    }

    def correction_value(value):
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        return value

    field_values = dict(row.extracted_fields or {})
    changed = False
    for key, value in edits.items():
        if key in editable and getattr(row, key) != value:
            changed = True
            old_value = getattr(row, key)
            db.add(ScanRowCorrection(
                dairy_id=context.dairy.id, row_id=row.id, user_id=context.user.id,
                field_name=key,
                original_value=correction_value(old_value),
                corrected_value=correction_value(value),
            ))
            setattr(row, key, value)
            field_name = structured_field_names.get(key, key)
            if field_name in field_values:
                field_values[field_name]["corrected_value"] = correction_value(value)
        elif key in {"product_code", "product_name", "unit", "written_amount"}:
            source_field = field_values.get(key, {})
            old_value = source_field.get("corrected_value", source_field.get("value"))
            stored_value = str(value) if value is not None else None
            if old_value != stored_value:
                changed = True
                db.add(ScanRowCorrection(
                    dairy_id=context.dairy.id, row_id=row.id, user_id=context.user.id,
                    field_name=key, original_value=old_value, corrected_value=stored_value,
                ))
                field_values[key] = {
                    **field_values.get(key, {}),
                    "corrected_value": stored_value,
                    "raw_text": field_values.get(key, {}).get("raw_text"),
                }
    row.extracted_fields = field_values
    calculation = None
    if changed:
        row.corrected_by = context.user.id
        row.corrected_at = datetime.now(timezone.utc)
        if row.approval_status != "pending":
            row.approval_status = "pending"
        if row.batch.kind in {"milk", "MILK_REGISTER"}:
            calculation = MilkRateCalculationService(
                db, context.dairy.id
            ).calculate_row(row)
    try:
        if changed:
            record_audit(
                db, context.dairy.id, context.user.id, "scan_row_corrected",
                "scan_row", row.id, {"fields": sorted(edits)},
            )
        db.commit()
    except StaleDataError as exc:
        db.rollback()
        raise HTTPException(409, "Scan row changed concurrently. Refresh and retry.") from exc
    return {
        "message": "Row updated",
        "version": row.version,
        "calculation": calculation,
    }


@app.post("/api/scans/{batch_id}/rows", status_code=201)
def add_scan_row(
    batch_id: int,
    body: ScanRowCreate,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    batch = db.query(ScanBatch).filter_by(
        id=batch_id, dairy_id=context.dairy.id
    ).first()
    if not batch or batch.status != "pending":
        raise HTTPException(404, "Pending scan batch not found")
    customer = None
    if body.customer_id:
        customer = db.query(Customer).filter_by(
            id=body.customer_id, dairy_id=context.dairy.id, active=True
        ).first()
        if not customer:
            raise HTTPException(404, "Customer not found")
    values = body.model_dump()
    product_details = {
        key: values[key] for key in ("product_code", "product_name", "unit", "written_amount")
        if values.get(key) is not None
    }
    row = ScanRow(
        dairy_id=context.dairy.id, batch_id=batch.id,
        customer_id=customer.id if customer else None,
        original_customer_id=None,
        extracted_name=customer.name if customer else "",
        extracted_code=customer.code if customer else "",
        quantity=body.quantity, fat=body.fat, snf=body.snf,
        original_quantity=None, original_fat=None, original_snf=None,
        collection_date=body.collection_date, session=body.session, milk_type=body.milk_type,
        description=body.notes or "",
        confidence=0.0, model_row_confidence=None,
        extracted_fields={
            key: {"value": value, "raw_text": None, "corrected_value": value}
            for key, value in product_details.items()
        },
        field_confidence={}, extraction_warnings=["Manually added during review"],
        approval_status="pending",
    )
    db.add(row)
    db.flush()
    calculation = None
    if batch.kind in {"milk", "MILK_REGISTER"}:
        calculation = MilkRateCalculationService(
            db, context.dairy.id
        ).calculate_row(row)
    record_audit(
        db, context.dairy.id, context.user.id, "scan_row_added",
        "scan_row", row.id, {"batch_id": batch.id},
    )
    db.commit()
    return {
        "id": row.id, "version": row.version,
        "approval_status": row.approval_status, "calculation": calculation,
    }


@app.delete("/api/scans/rows/{row_id}")
def delete_scan_row(
    row_id: int, context: OwnerManagerDep, db: Session = Depends(get_db)
):
    row = db.query(ScanRow).filter_by(
        id=row_id, dairy_id=context.dairy.id
    ).first()
    if not row:
        raise HTTPException(404, "Scan row not found")
    if row.approved:
        raise HTTPException(409, "Approved rows cannot be deleted; use a financial reversal")
    row.approval_status = "deleted"
    record_audit(
        db, context.dairy.id, context.user.id, "scan_row_removed",
        "scan_row", row.id, {"batch_id": row.batch_id},
    )
    db.commit()
    return {"message": "Row removed from pending review"}


@app.post("/api/scans/{batch_id}/approve")
def approve_batch(
    batch_id: int,
    body: ApproveBatch,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    batch = db.query(ScanBatch).filter_by(
        id=batch_id, dairy_id=context.dairy.id
    ).first()
    if not batch:
        raise HTTPException(404, "Batch not found")
    register_type = ExtractionService.register_type(batch.kind)
    if register_type in {"CATTLE_FEED_PURCHASE", "RATE_CHART"}:
        raise HTTPException(
            409,
            "This register type requires its dedicated review and approval workflow.",
        )
    approved, errors = [], []
    approved_row_keys = set()
    ledger = LedgerService(db, context.dairy.id)
    for row_id in body.row_ids:
        row = db.query(ScanRow).filter_by(
            id=row_id, batch_id=batch_id, dairy_id=context.dairy.id
        ).first()
        if not row or row.approved:
            continue
        if row.approval_status == "deleted":
            continue
        if not row.customer_id:
            errors.append(f"Row {row_id}: select a registered customer")
            continue
        try:
            duplicate_key = (
                row.customer_id, row.collection_date, row.session, row.milk_type,
                row.quantity, row.fat, row.snf,
            )
            if duplicate_key in approved_row_keys:
                raise ValueError(
                    "Possible duplicate row in this approval request; only one copy was posted."
                )
            if row.collection_date and row.quantity is not None:
                duplicate = db.query(ScanRow.id).filter(
                    ScanRow.dairy_id == context.dairy.id,
                    ScanRow.customer_id == row.customer_id,
                    ScanRow.collection_date == row.collection_date,
                    ScanRow.session == row.session,
                    ScanRow.milk_type == row.milk_type,
                    ScanRow.quantity == row.quantity,
                    ScanRow.fat == row.fat,
                    ScanRow.snf == row.snf,
                    ScanRow.approved.is_(True),
                    ScanRow.id != row.id,
                ).first()
                if duplicate:
                    raise ValueError(
                        f"Possible duplicate of already approved row {duplicate.id}; "
                        "review the entry before posting."
                    )
            if register_type == "MILK_REGISTER":
                if row.collection_date is None:
                    raise ValueError("Enter the collection date; it cannot be inferred")
                if row.milk_type not in {"cow", "buffalo"}:
                    raise ValueError("Select cow or buffalo milk")
                if row.quantity is None or row.quantity <= 0:
                    raise ValueError("Enter a positive milk quantity")
                calculation = MilkRateCalculationService(
                    db, context.dairy.id
                ).calculate_row(row, require_confidence=False)
                if calculation["calculation_status"] != "CALCULATED":
                    raise ValueError("; ".join(calculation["warnings"]))
                amount = Decimal(calculation["total_amount"])
                row.amount = amount
                _, created = ledger.post(
                    row.customer_id,
                    "milk_credit",
                    amount,
                    f"Milk {row.quantity} L | FAT {row.fat if row.fat is not None else 'unread'} | "
                    f"SNF {row.snf if row.snf is not None else 'unread'} | "
                    f"Rate chart v{calculation['chart_version']}",
                    f"milk-batch-{batch_id}-row-{row.id}",
                    row.collection_date,
                )
                row.approved = True
                row.approval_status = "approved"
                row.approved_by = context.user.id
                row.approved_at = datetime.now(timezone.utc)
            else:
                if register_type != "ADVANCE_REGISTER":
                    raise ValueError(f"Unsupported register type: {register_type}")
                amount = Decimal(str(row.quantity))
                if amount <= 0:
                    raise ValueError("Enter a positive amount")
                entry_type = "advance_disbursed"
                _, created = ledger.post(
                    row.customer_id, entry_type, -amount, row.description or batch.kind,
                    f"{batch.kind}-batch-{batch_id}-row-{row_id}", date.today(),
                )
                row.approved = True
                row.approval_status = "approved"
                row.approved_by = context.user.id
                row.approved_at = datetime.now(timezone.utc)
            approved_row_keys.add(duplicate_key)
            approved.append({"row_id": row_id, "amount": float(amount), "posted": created})
        except (ValueError, RateChartError) as exc:
            errors.append(f"Row {row_id}: {exc}")
    active_rows = [row for row in batch.rows if row.approval_status != "deleted"]
    if active_rows and all(row.approved for row in active_rows):
        batch.status = "approved"
    elif approved:
        batch.status = "partially_approved"
    if approved:
        record_audit(
            db, context.dairy.id, context.user.id, "scan_rows_approved", "scan_batch",
            batch.id, {
                "row_ids": [item["row_id"] for item in approved],
                "rate_chart_ids": sorted({
                    row.rate_chart_id for row in batch.rows
                    if row.id in {item["row_id"] for item in approved}
                    and row.rate_chart_id is not None
                }),
            },
        )
    try:
        db.commit()
    except StaleDataError as exc:
        db.rollback()
        raise HTTPException(
            409, "Scan batch changed during approval. Refresh and review the current status."
        ) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409, "A ledger entry already exists for one of these rows; refresh before retrying."
        ) from exc
    return {"approved": approved, "errors": errors, "batch_status": batch.status}


@app.post("/api/transactions")
def add_transaction(
    body: TransactionIn, context: OwnerManagerDep, db: Session = Depends(get_db)
):
    customer = db.query(Customer).filter_by(
        id=body.customer_id, dairy_id=context.dairy.id
    ).first()
    if not customer:
        raise HTTPException(404, "Customer not found")
    types = {
        "feed_purchase": "feed_debit", "advance": "advance_disbursed",
        "advance_repayment": "advance_repayment", "manual_credit": "manual_credit",
        "manual_debit": "manual_debit",
    }
    if body.entry_type not in types:
        raise HTTPException(400, "Unsupported transaction type")
    amount = body.amount if body.entry_type in ("manual_credit", "advance_repayment") else -body.amount
    reference = f"manual-{uuid.uuid4().hex}"
    ledger = LedgerService(db, context.dairy.id)
    entry, created = ledger.post(
        body.customer_id, types[body.entry_type], amount, body.description,
        reference, body.entry_date,
    )
    if body.entry_type == "advance" and body.interest_rate:
        interest = body.amount * Decimal(str(body.interest_rate)) / Decimal("100") / Decimal("12")
        ledger.post(
            body.customer_id, "advance_interest", -interest,
            f"Illustrative one-month interest at {body.interest_rate}%",
            reference + "-interest", body.entry_date,
        )
    record_audit(
        db, context.dairy.id, context.user.id, "transaction_created", "ledger_entry",
        entry.id,
        {"entry_type": body.entry_type, "amount": str(body.amount), "customer_id": body.customer_id},
    )
    db.commit()
    return {"created": created, "balance": float(ledger.balance(body.customer_id))}


@app.post("/api/assistant")
def assistant(body: AssistantIn, context: TenantDep, db: Session = Depends(get_db)):
    return AssistantService(db, context.dairy.id).answer(body.query)


@app.post("/api/customers/{customer_id}/whatsapp")
def whatsapp(customer_id: int, context: TenantDep, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter_by(
        id=customer_id, dairy_id=context.dairy.id, active=True
    ).first()
    if not customer:
        raise HTTPException(404, "Customer not found")
    statement = LedgerService(db, context.dairy.id).statement(customer_id)
    lines = [
        f"नमस्कार {customer.name}, तुमचा डेअरी हिशोब:",
        f"सध्याची बाकी: ₹{statement['balance']:,.2f}", "",
    ]
    for entry in statement["entries"][:8]:
        lines.append(f"{entry.entry_date}: {entry.description} — ₹{entry.amount:,.2f}")
    lines.append("धन्यवाद!")
    try:
        return MessagingFactory.create().send(customer.whatsapp_phone or customer.phone, "\n".join(lines))
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/inventory")
def list_inventory(context: TenantDep, db: Session = Depends(get_db)):
    items = db.query(InventoryItem).filter_by(
        dairy_id=context.dairy.id
    ).order_by(InventoryItem.name).all()
    return [
        {
            "id": item.id, "item_code": item.item_code, "name": item.name,
            "unit": item.unit, "quantity": str(item.quantity),
        }
        for item in items
    ]


@app.post("/api/inventory")
def create_inventory_item(
    body: InventoryItemIn, context: OwnerManagerDep, db: Session = Depends(get_db)
):
    item = InventoryItem(dairy_id=context.dairy.id, **body.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Inventory item code already exists") from exc
    db.refresh(item)
    return {"id": item.id, "message": "Inventory item saved"}


@app.put("/api/inventory/{item_id}")
def update_inventory_item(
    item_id: int,
    body: InventoryItemIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    item = db.query(InventoryItem).filter_by(
        id=item_id, dairy_id=context.dairy.id
    ).first()
    if not item:
        raise HTTPException(404, "Inventory item not found")
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    db.commit()
    return {"message": "Inventory item updated"}


FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@app.get("/")
def home():
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control":"no-store"})


# Dedicated paths give each installable role its own non-overlapping PWA scope.
# Legacy /, /ecosystem/collector.html and /ecosystem/farmer.html remain accessible.
@app.get('/owner/', include_in_schema=False)
def owner_app():
    return FileResponse(FRONTEND / 'index.html', headers={'Cache-Control': 'no-store'})


@app.get('/collector/', include_in_schema=False)
def collector_app():
    return FileResponse(FRONTEND / 'ecosystem' / 'collector.html', headers={'Cache-Control': 'no-store'})


@app.get('/farmer/', include_in_schema=False)
def farmer_app():
    return FileResponse(FRONTEND / 'ecosystem' / 'farmer.html', headers={'Cache-Control': 'no-store'})


@app.get("/prototype")
def ui_prototype():
    return FileResponse(FRONTEND / "prototype.html")


@app.get("/offline-status.js", include_in_schema=False)
def offline_status_script():
    return FileResponse(FRONTEND / "offline-status.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/offline-status.js", include_in_schema=False)
def offline_status_script():
    return FileResponse(FRONTEND / "offline-status.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/finalized-bills.js", include_in_schema=False)
def finalized_bills_script():
    # This is a required PWA shell asset, not an authenticated bill endpoint.
    return FileResponse(FRONTEND / "finalized-bills.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


@app.get("/owner-offline.js", include_in_schema=False)
def owner_offline_script():
    return FileResponse(FRONTEND / "owner-offline.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/app.js")
def js():
    return FileResponse(FRONTEND / "app.js", media_type="application/javascript")


@app.get("/print-bills.js", include_in_schema=False)
def print_bills_script():
    return FileResponse(FRONTEND / "print-bills.js", media_type="application/javascript")


@app.get("/pwa-update.js", include_in_schema=False)
def pwa_update_script():
    return FileResponse(
        FRONTEND / "pwa-update.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/styles.css")
def css():
    return FileResponse(FRONTEND / "styles.css", media_type="text/css")


@app.get("/owner-mobile-v364.css", include_in_schema=False)
def owner_mobile_styles():
    return FileResponse(FRONTEND / "owner-mobile-v364.css", media_type="text/css")


@app.get("/owner-keyboard-navigation.js", include_in_schema=False)
def owner_keyboard_script():
    return FileResponse(FRONTEND / "owner-keyboard-navigation.js", media_type="application/javascript")


@app.get("/remembered-login.js", include_in_schema=False)
def remembered_login_script():
    return FileResponse(FRONTEND / "remembered-login.js", media_type="application/javascript")


@app.get("/remembered-login.css", include_in_schema=False)
def remembered_login_styles():
    return FileResponse(FRONTEND / "remembered-login.css", media_type="text/css")


@app.get("/owner-adaptive.css", include_in_schema=False)
def owner_adaptive_styles():
    return FileResponse(FRONTEND / "owner-adaptive.css", media_type="text/css", headers={"Cache-Control": "no-cache"})


@app.get("/scan-review-v328.css", include_in_schema=False)
def scan_review_styles():
    """Serve the Gemini two-pane review styles on the same origin as the owner app."""
    return FileResponse(FRONTEND / "scan-review-v328.css", media_type="text/css", headers={"Cache-Control": "no-cache"})


@app.get("/i18n.js")
def i18n_script():
    return FileResponse(FRONTEND / "i18n.js", media_type="application/javascript")


@app.get("/manifest.json")
def pwa_manifest():
    return FileResponse(FRONTEND / "manifest.json", media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})


@app.get('/owner/manifest.webmanifest', include_in_schema=False)
def owner_install_manifest():
    return pwa_manifest()


@app.get('/collector/manifest.webmanifest', include_in_schema=False)
def collector_install_manifest():
    return FileResponse(FRONTEND / 'ecosystem' / 'collector-manifest.json',
                        media_type='application/manifest+json', headers={'Cache-Control': 'no-cache'})


@app.get('/farmer/manifest.webmanifest', include_in_schema=False)
def farmer_install_manifest():
    return FileResponse(FRONTEND / 'ecosystem' / 'farmer-manifest.json',
                        media_type='application/manifest+json', headers={'Cache-Control': 'no-cache'})


@app.get('/pwa-install.js', include_in_schema=False)
def role_install_script():
    return FileResponse(FRONTEND / 'pwa-install.js', media_type='application/javascript',
                        headers={'Cache-Control': 'no-cache'})


@app.get("/service-worker.js")
def service_worker():
    return FileResponse(
        FRONTEND / "service-worker.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-store", "Service-Worker-Allowed": "/"},
    )


@app.get("/icons/{icon_name}")
def pwa_icon(icon_name: str):
    png_icons = {"icon-192.png", "icon-512.png"} | {
        f"{role}-{size}.png" for role in ("owner", "collector", "farmer") for size in (192, 512)
    }
    svg_icons = {"brand.svg", "ui.svg"}
    if icon_name not in png_icons | svg_icons:
        raise HTTPException(status_code=404, detail="Icon not found")
    media_type = "image/svg+xml" if icon_name in svg_icons else "image/png"
    return FileResponse(FRONTEND / "icons" / icon_name, media_type=media_type,
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})

# Serve the three authenticated role interfaces on the API origin.
# Static assets contain no private customer data; every API request checks JWT and role.
# `?demo=1` uses fictional client-side previews only.
from fastapi.staticfiles import StaticFiles
_eco_ui = Path(__file__).resolve().parents[2] / 'frontend' / 'ecosystem'
if _eco_ui.exists():
    app.mount('/ecosystem', StaticFiles(directory=str(_eco_ui), html=True), name='ecosystem')
@app.get('/owner/activate', include_in_schema=False)
@app.get('/collector/activate', include_in_schema=False)
@app.get('/onboarding/staff.html', include_in_schema=False)
def staff_onboarding_page(request: Request):
    page = FRONTEND / 'onboarding' / 'staff.html'
    headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
               'X-Content-Type-Options': 'nosniff'}
    role = {'/owner/activate': 'owner', '/collector/activate': 'collector'}.get(request.url.path)
    if role:
        # Browser install eligibility can be evaluated before deferred JS runs.
        html = page.read_text(encoding='utf-8').replace('</head>',
            f'<link rel="manifest" href="/{role}/manifest.webmanifest">'
            f'<link rel="apple-touch-icon" href="/icons/{role}-192.png"></head>', 1)
        return HTMLResponse(html, headers=headers)
    return FileResponse(page, headers=headers)

@app.get('/farmer/activate', include_in_schema=False)
@app.get('/onboarding/join.html', include_in_schema=False)
def onboarding_join_page():
    return FileResponse(Path(__file__).resolve().parents[2] / 'frontend' / 'onboarding' / 'join.html',
        headers={'Cache-Control':'no-store', 'Referrer-Policy':'no-referrer',
                 'X-Content-Type-Options':'nosniff'})

@app.get('/device-session.js', include_in_schema=False)
def device_session_script():
    return FileResponse(FRONTEND / 'device-session.js', media_type='application/javascript',
                        headers={'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'})


@app.get('/onboarding/install-flow.js', include_in_schema=False)
@app.get('/install-flow.js', include_in_schema=False)
def install_flow_script():
    return FileResponse(FRONTEND / 'install-flow.js', media_type='application/javascript',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@app.get('/farmer/activation.js', include_in_schema=False)
def farmer_activation_script():
    # Separate URL avoids an old installed worker serving a cached onboarding script.
    return FileResponse(FRONTEND / 'onboarding' / 'join.js', media_type='application/javascript',
        headers={'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})


@app.get('/onboarding/staff-activation.js', include_in_schema=False)
def staff_activation_script():
    # Private onboarding must not use cached scripts from an older role shell.
    return FileResponse(FRONTEND / 'onboarding' / 'staff.js', media_type='application/javascript',
                        headers={'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})


@app.get('/onboarding/pwa-install.js', include_in_schema=False)
def activation_install_script():
    # Bypass an older shell worker's cached installation script on private invitation pages.
    return FileResponse(FRONTEND / 'pwa-install.js', media_type='application/javascript',
                        headers={'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})


@app.get('/onboarding/pwa-dialog.js', include_in_schema=False)
def activation_dialog_script():
    return FileResponse(FRONTEND / 'ecosystem' / 'pwa-dialog.js', media_type='application/javascript',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@app.get('/onboarding/pwa-dialog.css', include_in_schema=False)
def activation_dialog_styles():
    return FileResponse(FRONTEND / 'ecosystem' / 'pwa-dialog.css', media_type='text/css',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


_onboarding_ui = Path(__file__).resolve().parents[2] / 'frontend' / 'onboarding'
if _onboarding_ui.exists():
    app.mount('/onboarding', StaticFiles(directory=str(_onboarding_ui), html=True), name='onboarding')

@app.get('/farmer-manifest.json', include_in_schema=False)
def farmer_manifest():
    return farmer_install_manifest()


@app.get("/farmer-migration.js", include_in_schema=False)
def farmer_migration_script():
    return FileResponse(FRONTEND / "farmer-migration.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/farmer-migration.css", include_in_schema=False)
def farmer_migration_style():
    return FileResponse(FRONTEND / "farmer-migration.css", media_type="text/css",
                        headers={"Cache-Control": "no-cache"})


@app.get("/payout-workspace.js", include_in_schema=False)
def payout_workspace_script():
    return FileResponse(FRONTEND / "payout-workspace.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})

@app.get("/payout-workspace.css", include_in_schema=False)
def payout_workspace_css():
    return FileResponse(FRONTEND / "payout-workspace.css", media_type="text/css", headers={"Cache-Control": "no-cache"})
