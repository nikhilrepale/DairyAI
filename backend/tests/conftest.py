"""Keep isolated application reloads from leaking into other test modules."""

import sys

import pytest


def _application_modules():
    return {
        name: module
        for name, module in sys.modules.copy().items()
        if name == "app" or name.startswith("app.")
    }


@pytest.fixture(autouse=True)
def preserve_application_module_identity():
    """Restore the collected application's modules after legacy app reloads.

    Some integration fixtures import a fresh application against a temporary
    database by removing app.* from sys.modules. Other collected tests still
    hold the original ORM models, exception classes and service functions.
    Restore that original module graph after the isolated fixture has torn down.
    Ordinary imports made without replacing modules are left alone.
    """
    original = _application_modules()
    yield
    current = _application_modules()
    if not any(current.get(name) is not module for name, module in original.items()):
        return

    for name in current.keys() - original.keys():
        sys.modules.pop(name, None)
    sys.modules.update(original)


@pytest.fixture(autouse=True)
def isolated_legacy_demo_csv(request, tmp_path, monkeypatch):
    """Legacy demo scripts must never read/write the owner's editable seed CSV.

    Exercise 55 unique sample rolls plus the same two demo identities defined
    by the existing development-only scripts. No real register export needed.
    """
    if request.module.__name__ not in {
        "test_dc1_cc1_demo_v320", "test_dc1_demo_phone_repair",
        "test_dc1_v322_demo_extra", "test_dc1_v322_demo_phone_and_seed",
        "test_seed_farmers_marathi_v319",
    }:
        return
    import csv
    from scripts import seed_register_farmers, setup_dc1_cc1_demo, repair_dc1_demo_phones
    from scripts.fix_dc1_demo_nikhil_v322 import NAME, PHONES

    path = tmp_path / "seed-fixture.csv"
    rolls = list(range(1, 50)) + [94, 131, 149, 165, 166, 181]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["code", "name", "phone", "village", "milk_category",
                         "bachat_per_litre", "center_code"])
        for roll in rolls:
            writer.writerow([roll, f"शेतकरी क्र. {roll}", "", "", "COW1", "0", ""])
        for code, phone in PHONES.items():
            writer.writerow([code, NAME if code == "DEMO-NIKHIL" else "Demo Farmer 2",
                             phone, "", "COW1", "0", ""])
    for module in (seed_register_farmers, setup_dc1_cc1_demo, repair_dc1_demo_phones, request.module):
        if hasattr(module, "DEFAULT_CSV"):
            monkeypatch.setattr(module, "DEFAULT_CSV", path)
