"""Run the outbox suite on an isolated schema in a disposable loopback PG DB.

Only OUTBOX_TEST_POSTGRES_URL pointing to localhost/outbox_ci is accepted.
TLS is disabled solely in this fixture for the CI service container; production
Store.connect continues to require TLS. No IUH or notification calls are real.
"""

from contextlib import contextmanager
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlparse
import uuid

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.check_delivery_outbox import OutboxChecks  # noqa: E402
from store import Store  # noqa: E402


class PostgresOutboxChecks(OutboxChecks):
    def database_url(self):
        return self.test_url

    def setUp(self):
        self.test_url = os.environ.get("OUTBOX_TEST_POSTGRES_URL", "")
        parsed = urlparse(self.test_url)
        if (parsed.scheme not in {"postgres", "postgresql"} or parsed.hostname not in {"127.0.0.1", "localhost"}
                or parsed.path != "/outbox_ci" or parsed.query or parsed.fragment):
            raise RuntimeError("Requires a disposable loopback database named outbox_ci")
        schema = "outbox_test_" + uuid.uuid4().hex
        connect = psycopg.connect
        with connect(self.test_url, sslmode="disable", autocommit=True) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def cleanup():
            with connect(self.test_url, sslmode="disable", autocommit=True) as db:
                db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(cleanup)
        url = self.test_url

        @contextmanager
        def fixture_connect(_store):
            with connect(url, sslmode="disable", options="-c search_path=" + schema) as db:
                yield db

        fixture = patch.object(Store, "connect", fixture_connect)
        fixture.start()
        self.addCleanup(fixture.stop)
        super().setUp()


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PostgresOutboxChecks)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
