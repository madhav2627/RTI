"""Run route tests in isolated SQLite files or disposable PostgreSQL schemas."""
import os
from uuid import uuid4

import pytest


@pytest.fixture
def route_db(tmp_path):
    url = os.getenv("RTI_TEST_POSTGRES_URL")
    if not url:
        yield str(tmp_path / "routes.db")
        return
    import psycopg
    from psycopg import sql
    schema = "rti_test_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield url + ("&" if "?" in url else "?") + "options=-csearch_path%3D" + schema
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
