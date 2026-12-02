"""The worker maps the same Postgres tables with its own small models
(worker/worker/db.py). A column it uses that the backend model (and so the
Alembic schema) lacks only fails at runtime, inside a job. Run inside the
backend image with worker/worker/db.py mounted -- see tests/run_backend_unit_tests.sh."""
import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # backend/ -> `import app.*`

from app.models import Job, User  # noqa: E402

WORKER_DB = os.environ.get("WORKER_DB_PY", "/app/worker_db.py")


def _worker_columns(class_name: str) -> set[str]:
    tree = ast.parse(open(WORKER_DB).read())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    return {n.target.id for n in cls.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}


def test_worker_job_columns_exist_in_backend_model():
    assert _worker_columns("Job") <= set(Job.__table__.columns.keys())


def test_worker_user_columns_exist_in_backend_model():
    assert _worker_columns("User") <= set(User.__table__.columns.keys())
