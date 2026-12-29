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
