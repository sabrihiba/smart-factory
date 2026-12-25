"""Isolation globale des tests : empêche l'accès à smart_factory.db ou PostgreSQL."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Configuré avant l'import de backend.app par les modules de test.
_TEST_DB_DIR = tempfile.TemporaryDirectory(
    prefix="smart-factory-pytest-",
    ignore_cleanup_errors=True,
)
_TEST_DB_PATH = Path(_TEST_DB_DIR.name) / "test_smart_factory.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ.pop("DATABASE_SCHEMA", None)


def pytest_sessionfinish(session, exitstatus) -> None:
    """Libère proprement le moteur SQLAlchemy de test avant le nettoyage temp."""
    del session, exitstatus
    backend_app = sys.modules.get("backend.app")
    if backend_app is not None and hasattr(backend_app, "store"):
        backend_app.store.close()
    _TEST_DB_DIR.cleanup()
