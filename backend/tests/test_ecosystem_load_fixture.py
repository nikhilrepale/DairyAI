"""Fixture smoke test on isolated SQLite; PostgreSQL load numbers require Docker."""
import json
import sys
import importlib
from pathlib import Path
from uuid import uuid4


def test_synthetic_fixture_small(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "load.db"}')
    monkeypatch.setenv('DAIRYAI_LOAD_MODE', 'yes')
    monkeypatch.setenv('DEMO_LOGIN_PASSWORD', 'this-is-a-test-password-1234')
    monkeypatch.setenv('JWT_SECRET_KEY', 'local-fixture-test-' + 'z'*42)
    for name in list(sys.modules):
        if name == 'app' or name.startswith('app.'):
            del sys.modules[name]
    from app.database import Base, engine
    from app import models  # noqa: F401
    Base.metadata.create_all(engine)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
    if 'seed_ecosystem_load' in sys.modules:
        del sys.modules['seed_ecosystem_load']
    import seed_ecosystem_load as seed
    monkeypatch.setattr(seed,'url','postgresql+psycopg://localhost/test-only')
    monkeypatch.setattr(sys,'argv',['seed_ecosystem_load','--farmers','3','--days','2','--spare-farmers','201'])
    seed.main()
    from app.database import SessionLocal
    with SessionLocal() as db:
        from app.models import V3MilkCollection, V3MilkValuation, V3FarmerLogin, Dairy
        assert db.query(V3MilkCollection).count()==12
        assert db.query(V3MilkValuation).count()==2
        assert db.query(V3FarmerLogin).count()==1
        from app.models import V3FarmerLogin
        demo=db.query(V3FarmerLogin).first()
        assert db.query(V3MilkCollection).filter_by(farmer_id=demo.farmer_id).count()==0
        assert db.query(Dairy).filter_by(dairy_code='V3LOAD').count()==1
    engine.dispose()
    output=Path(__file__).resolve().parents[2]/'dev'/'load'/'fixture.json'
    if output.exists():output.unlink()
