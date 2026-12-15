"""Migrate an empty, disposable PostgreSQL and run the DA seed on it, twice.

The seed job runs psql with ON_ERROR_STOP off, so a broken statement deploys without failing. Here
it fails. Takes the files the db-seed image ships, after the staff API image's own migration. Does
not touch any existing database. awe_meta_data/ belongs to the AWE database and is not run.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

API_IMAGE = os.environ.get("SEED_REPLAY_API_IMAGE", "registry/staff-api:ci")
SEED_IMAGE = os.environ.get("SEED_REPLAY_SEED_IMAGE", "registry/db-seed:ci")
DATABASE = "seed_replay"


def command(*args: str, data: bytes | None = None) -> str:
    result = subprocess.run(args, input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).decode(errors="replace")[-4000:])
    return result.stdout.decode(errors="replace")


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

    try:
        command("docker", "network", "create", name)
        command("docker", "run", "--detach", "--name", database, "--network", name,
                "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DATABASE}", "postgres:15-alpine")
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
                snapshots.append(snapshot())
        first, second = snapshots
        changed = sorted(table for table in first if first[table] != second.get(table))
        if changed:
            raise RuntimeError(f"A second seed run changed: {', '.join(changed)}")
        print(f"seed replay PASS: {len(files)} files, run twice; {len(second)} tables, none changed by the second run")
    finally:
        subprocess.run(["docker", "rm", "--force", container, database], capture_output=True)
        subprocess.run(["docker", "network", "rm", name], capture_output=True)


if __name__ == "__main__":
    main()
