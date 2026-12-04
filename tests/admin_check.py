#!/usr/bin/env python3
"""Checks the admin API (backend/app/routers/admin.py) on a running stack that
already has at least one completed job (run_all.sh runs it after the positive
control).

Usage: admin_check.py --base-url URL --mailhog-url URL --password ADMIN_PASSWORD
"""
from __future__ import annotations

import argparse
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import signup_verify_login, unique_email  # noqa: E402

failures: list[str] = []


def check(ok: bool, message: str) -> None:
    print(f"  [{'ok' if ok else 'FAIL'}] {message}")
    if not ok:
        failures.append(message)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True)
    p.add_argument("--mailhog-url", required=True)
    p.add_argument("--password", required=True)
    args = p.parse_args()
    base = args.base_url

    anon = requests.Session()
    check(anon.get(f"{base}/admin/me", timeout=10).status_code == 401, "admin API refuses a request with no session (401)")
    r = anon.post(f"{base}/admin/login", json={"username": "admin", "password": "wrong"}, timeout=10)
    check(r.status_code == 401, f"wrong password refused ({r.status_code})")

    researcher = signup_verify_login(base, args.mailhog_url, unique_email("admin-check"))
    check(researcher.get(f"{base}/admin/stats", timeout=10).status_code == 401, "a researcher session cannot open the admin API")

    s = requests.Session()
    r = s.post(f"{base}/admin/login", json={"username": "admin", "password": args.password}, timeout=10)
    check(r.status_code == 200 and "admin_token" in s.cookies, f"admin login works ({r.status_code})")
    check(s.get(f"{base}/jobs", timeout=10).status_code == 401, "the admin session is not a researcher session")

    stats = s.get(f"{base}/admin/stats", params={"days": 30}, timeout=10).json()
    done = stats["jobs"]["done"]
    check(done >= 1 and len(stats["per_day"]) == 30, f"stats: {done} completed job(s), 30 days of history")
    check(sum(d["done"] for d in stats["per_day"]) == done, "jobs finished per day add up to the completed count")
    check(stats["samples_inferred"] >= 2504, f"stats: {stats['samples_inferred']} samples inferred")

    tables = {t["name"]: t["columns"] for t in s.get(f"{base}/admin/tables", timeout=10).json()}
    check({"jobs", "users", "audit_log", "email_verification_tokens"} <= set(tables), f"tables listed: {sorted(tables)}")
    leaked = [c for cols in tables.values() for c in cols if c in ("password_hash", "token_hash", "predictions")]
    check(not leaked, f"no secret or genetic-result columns exposed ({leaked})")

    page = s.get(f"{base}/admin/tables/jobs", params={"f_status": "done", "limit": 200}, timeout=10).json()
    check(page["total"] == done and all(r["status"] == "done" for r in page["rows"]), f"filtering jobs by status: {page['total']} done rows")
    page = s.get(f"{base}/admin/tables/users", params={"search": "admin-check", "sort": "email", "desc": "false"}, timeout=10).json()
    check(page["total"] >= 1 and all("admin-check" in r["email"] for r in page["rows"]), "searching users works")

    for params, path, want in [
        ({}, "/admin/tables/nope", 404),
        ({"sort": "password_hash"}, "/admin/tables/users", 400),
        ({"f_password_hash": "a"}, "/admin/tables/users", 400),
        ({"sort": "id; drop table users"}, "/admin/tables/users", 400),
    ]:
        code = s.get(f"{base}{path}", params=params, timeout=10).status_code
        check(code == want, f"{path} {params} refused with {want} (got {code})")

    audit = s.get(f"{base}/admin/tables/audit_log", params={"f_event": "admin_login"}, timeout=10).json()
    events = {r["event"] for r in audit["rows"]}
    check({"admin_login_success", "admin_login_failed"} <= events, f"admin logins are in the audit log ({sorted(events)})")

    s.post(f"{base}/admin/logout", timeout=10)
    check(s.get(f"{base}/admin/me", timeout=10).status_code == 401, "logout ends the admin session")

    if failures:
        print(f"[FAIL] admin: {len(failures)} check(s) failed")
        sys.exit(1)
    print("[PASS] admin")


if __name__ == "__main__":
    main()
