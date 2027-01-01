"""Migrate an empty, disposable PostgreSQL and run the DA seed on it, twice.

The seed job runs psql with ON_ERROR_STOP off, so a broken statement deploys without failing. Here
it fails. Takes the files the db-seed image ships, after the staff API image's own migration. Does
not touch any existing database. awe_meta_data/ belongs to the AWE database and is not run.

The same server then serves the Celery worker's database connection test, which runs in the celery image.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

API_IMAGE = os.environ.get("SEED_REPLAY_API_IMAGE", "registry/staff-api:ci")
SEED_IMAGE = os.environ.get("SEED_REPLAY_SEED_IMAGE", "registry/db-seed:ci")
WORKER_IMAGE = "registry/celery:ci"
ROOT = Path(__file__).resolve().parents[2]
DATABASE = "seed_replay"
SECTION_FIXTURES = (
    "da_identity_section_01",
    "da_service_section_02",
    "da_dependent_section_06",
    "da_contact_section_04",
    "staff_identity_section_01",
)


def command(*args: str, data: bytes | None = None) -> str:
    result = subprocess.run(args, input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).decode(errors="replace")[-4000:])
    return result.stdout.decode(errors="replace")


def check_worker_connections(network: str, database: str) -> None:
    """The worker's tasks one after another in one process, on a database of their own in the same server."""
    command("docker", "build", "--quiet", "--load", "-f", str(ROOT / "docker/celery/Dockerfile"), "-t", WORKER_IMAGE,
            str(ROOT))
    run = subprocess.run(
        ["docker", "run", "--rm", "--network", network, "-v", f"{ROOT}:/repo:ro", "--entrypoint", "python",
         "-e", f"DA_TEST_DATABASE_URL=postgresql+asyncpg://postgres:unused@{database}/postgres", WORKER_IMAGE,
         "/repo/da-extension/tests/test_worker_database_connections.py"], capture_output=True, text=True)
    output = run.stdout + run.stderr
    if run.returncode or "Ran 1 test" not in output or "skipped" in output:
        raise RuntimeError(output[-8000:])
    print(output)


def main() -> None:
    name = f"da-seed-replay-{uuid.uuid4().hex[:10]}"
    database, container = f"{name}-db", f"{name}-seed"

    def psql(sql: str | bytes) -> str:
        return command("docker", "exec", "-i", database, "psql", "-X", "-U", "postgres", "-d", DATABASE,
                       "-v", "ON_ERROR_STOP=1", "-At", data=sql.encode() if isinstance(sql, str) else sql)

    def snapshot() -> dict[str, str]:
        """A hash of each table's rows, without the columns a second run is allowed to move."""
        tables = psql("SELECT table_name FROM information_schema.tables "
                      "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'").split()
        return {table: psql(
            f"SELECT md5(coalesce(string_agg(row, chr(10) ORDER BY row), '')) FROM "
            f"(SELECT (to_jsonb(t) - ARRAY['created_at', 'updated_at'])::text AS row FROM \"{table}\" t) rows"
        ).strip() for table in tables}

    def verify_section_fixtures() -> None:
        fixtures = Path(__file__).resolve().parents[2] / "ui" / "staff-ui" / "tests" / "fixtures"
        for section_id in SECTION_FIXTURES:
            actual = psql(
                "SELECT json_build_object('section', section_ui_schema, 'sectionId', section_id, "
                "'sectionRegisterId', section_register_id)::text "
                f"FROM g2p_register_sections WHERE section_id = '{section_id}'"
            ).strip()
            if not actual:
                raise RuntimeError(f"Seed did not create section {section_id}")
            fixture = fixtures / f"{section_id}.json"
            expected = fixture.read_text(encoding="utf-8")
            if json.loads(actual) != json.loads(expected):
                raise RuntimeError(f"Seed output for {section_id} differs from {fixture}")

    try:
        command("docker", "network", "create", name)
        command("docker", "run", "--detach", "--name", database, "--network", name,
                "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DATABASE}", "postgres:15-alpine@sha256:9b8a3e9df409af98166c2faa940273f65a7a09fe4d5639c12027106aaaf3f8c1")
        for _ in range(120):
            # A query over TCP: the first-boot server restarts before it accepts connections.
            ready = subprocess.run(["docker", "exec", database, "psql", "-X", "-h", "127.0.0.1", "-U", "postgres",
                                    "-d", DATABASE, "-Atc", "SELECT 1"], capture_output=True)
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Disposable PostgreSQL did not start")
        psql("CREATE EXTENSION IF NOT EXISTS pg_trgm;")

        settings = {"HOSTNAME": database, "DBNAME": DATABASE, "USERNAME": "postgres", "PASSWORD": "unused"}
        env = [arg for key, value in settings.items()
               for arg in ("-e", f"REGISTRY_STAFF_PORTAL_API_DB_{key}={value}")]
        command("docker", "run", "--rm", "--network", name, *env,
                "-e", "REGISTRY_EXTENSION_MODULE=openg2p_registry_da_extension",
                "--entrypoint", "python", API_IMAGE, "-m", "openg2p_registry_staff_api.main", "migrate")

        with tempfile.TemporaryDirectory() as directory:
            command("docker", "create", "--name", container, SEED_IMAGE)
            command("docker", "cp", f"{container}:/seed/meta_data", directory)
            root = Path(directory) / "meta_data"
            files = sorted(root.rglob("*.sql"), key=lambda path: path.relative_to(root).as_posix())
            if not files:
                raise RuntimeError("The db-seed image holds no seed SQL")
            snapshots = []
            for attempt in (1, 2):
                for path in files:
                    try:
                        psql(path.read_bytes())
                    except RuntimeError as error:
                        raise RuntimeError(f"pass {attempt}, {path.relative_to(root).as_posix()}: {error}") from error
                verify_section_fixtures()
                snapshots.append(snapshot())
        first, second = snapshots
        changed = sorted(table for table in first if first[table] != second.get(table))
        if changed:
            raise RuntimeError(f"A second seed run changed: {', '.join(changed)}")
        print(f"seed replay PASS: {len(files)} files, run twice; {len(second)} tables stable; "
              f"{len(SECTION_FIXTURES)} section fixtures matched on each run")
        check_worker_connections(name, database)
    finally:
        subprocess.run(["docker", "rm", "--force", container, database], capture_output=True)
        subprocess.run(["docker", "network", "rm", name], capture_output=True)


if __name__ == "__main__":
    main()
