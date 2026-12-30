"""The Celery worker's task modules each run their own event loop in one process, and an asyncpg connection
belongs to the loop that opened it: a task must succeed on its first attempt whatever ran before it.

Runs the worker's own start-up and task functions, in a process of its own, with the connection setting the chart
gives the worker, on a throwaway database of the PostgreSQL server in DA_TEST_DATABASE_URL. Needs the platform's
Celery worker package, so ci/validation runs this file in the celery image; it is skipped elsewhere.
"""
import asyncio
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4

SERVER = os.environ.get("DA_TEST_DATABASE_URL", "")
REGISTER = "fa120001-0000-4000-8000-000000000001"
SECTION = "test_identity_section"
CHANGES = 12
CHART_VALUES = Path(__file__).resolve().parents[2] / "helm/openg2p-da-registry/values.yaml"
SETTING = "REGISTRY_CELERY_WORKERS_DB_POOL_RECYCLE"


@unittest.skipUnless(SERVER and importlib.util.find_spec("openg2p_registry_celery_worker"),
                     "Requires isolated PostgreSQL and the platform's Celery worker")
class WorkerDatabaseConnections(unittest.TestCase):
    def test_changes_succeed_first_time_beside_other_tasks_of_the_worker(self):
        from sqlalchemy import make_url, text
        from sqlalchemy.ext.asyncio import create_async_engine

        url, name = make_url(SERVER), "oan_worker_test_" + uuid4().hex

        async def admin(statement):
            engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
            async with engine.connect() as connection:
                await connection.execute(text(statement))
            await engine.dispose()

        setting, = re.findall(SETTING + r": '(\d+)'", CHART_VALUES.read_text(encoding="utf-8"))
        asyncio.run(admin(f'CREATE DATABASE "{name}"'))
        try:
            worker = {"DB_USERNAME": url.username, "DB_PASSWORD": url.password or "", "DB_HOSTNAME": url.host,
                      "DB_PORT": str(url.port or 5432), "DB_DBNAME": name}
            environment = {**os.environ, "REGISTRY_EXTENSION_MODULE": "openg2p_registry_da_extension",
                           **{"REGISTRY_CELERY_WORKERS_" + key: value for key, value in worker.items()},
                           SETTING: setting}
            run = subprocess.run([sys.executable, __file__, "worker"], env=environment, capture_output=True, text=True,
                                 timeout=300)
            self.assertEqual(run.returncode, 0, run.stderr[-6000:])
            outcome = json.loads(run.stdout.splitlines()[-1])
            print(json.dumps(outcome))
            detail = json.dumps(outcome) + run.stderr[-6000:]
            self.assertEqual(outcome["changes"], [["PROCESSED", 1, None]] * CHANGES, detail)
            self.assertEqual(outcome["change_requests"], CHANGES, detail)
            self.assertEqual(outcome["own_session"], ["ok", "ok", "ok"], detail)
            # Replacing a connection must not leave the old one open.
            self.assertLessEqual(outcome["most_connections"], 5, detail)
        finally:
            asyncio.run(admin(f'DROP DATABASE "{name}" WITH (FORCE)'))


def worker_process():
    """What one worker process does: start as the platform and CELERY_IMPORTS start it, then run tasks."""
    importlib.import_module("openg2p_registry_celery_worker.main")
    change = importlib.import_module("openg2p_registry_celery_worker.tasks.change_request_ingest_worker")
    ingest = importlib.import_module("openg2p_registry_celery_worker.tasks.ingest_data_worker")

    from openg2p_fastapi_common.context import get_async_session_maker
    from openg2p_fastapi_common.models import BaseORMModel
    from openg2p_registry_celery_worker.engine import Engine
    from openg2p_registry_core.models import (G2PRegisterChangeRequest, G2PRegisterDefinition, G2PRegisterSection,
                                             G2PRegisterUITab, G2PRegisterUITabSection, IncomingClassifiedData,
                                             IncomingEnrichedTransformedData, IncomingRawDataPayload)
    from openg2p_registry_extensions.register_domain.models import G2PRegisterDA
    from sqlalchemy import func, select, text
    from openg2p_registry_core.services import G2PChangeRequestSectionPayloadService
    from sqlalchemy.orm import Session

    if G2PChangeRequestSectionPayloadService.get_component() is None:
        G2PChangeRequestSectionPayloadService()  # creates change requests; the platform's worker does not start it
    database = Engine.get_engine()
    for table in BaseORMModel.metadata.tables.values():  # search indexes need pg_trgm; no task here searches
        table.indexes -= {index for index in table.indexes if "trgm" in str(index.dialect_options["postgresql"]["ops"])}
    BaseORMModel.metadata.create_all(database)
    now = datetime.now()
    with Session(database) as session:
        session.add_all([
            G2PRegisterDefinition(register_id=REGISTER, register_mnemonic="DA", register_subject="DAs",
                register_description="Synthetic DAs", register_purpose="REGISTER", register_rank=1,
                functional_id_generation_required=False, outgest_applicable=False, dedup_is_enabled=False,
                completion_score_required=False, has_image=False, requires_registrant_authentication=False),
            G2PRegisterSection(register_id=REGISTER, section_id=SECTION, section_register_id=REGISTER,
                section_mnemonic="test_identity", section_ui_schema={"panels": [{"widgets": [{"widget": "text", "widget-data-path": "first_name"}]}]}, no_of_verifications_required=0),
            G2PRegisterUITab(tab_id="tab", register_id=REGISTER, tab_label="da", tab_order=1,
                             is_active=True),
            G2PRegisterUITabSection(tab_section_id="binding", register_id=REGISTER, tab_id="tab",
                                    section_id=SECTION, section_order=1)])
        for number in range(CHANGES):
            da_id, key = f"DA-{number:010d}", f"change-{number}"
            session.add_all([
                G2PRegisterDA(internal_record_id=f"da-{number}", functional_record_id=da_id,
                    first_name="Synthetic", record_status="ACTIVE", record_name="Synthetic",
                    search_text="synthetic", created_by="test", created_at=now, last_approved_at=now,
                    last_approved_by="test"),
                IncomingClassifiedData(ingest_id=key, data_model_id="model", partner_id="PARTNER_TEST",
                    register_id=REGISTER, pipeline_action="UPDATE", section_id=SECTION,
                    internal_record_id=f"da-{number}", semantic_pattern_id="pattern", classified_date_time=now,
                    ingestion_status="PENDING", ingestion_number_of_attempts=0),
                IncomingRawDataPayload(ingest_id=key, raw_data_json={}),
                IncomingEnrichedTransformedData(ingest_id=key, transformed_data_json={
                    "test_identity": [{"first_name": "Renamed"}]})])
        session.commit()

    async def own_session():
        async with get_async_session_maker()() as session:
            await session.execute(text("SELECT 1"))

    own = []
    for loop in (ingest._loop, change._loop, ingest._loop):  # the extension's own sessions, from two tasks
        try:
            loop.run_until_complete(own_session())
            own.append("ok")
        except Exception as error:  # noqa: BLE001 - reported to the test
            own.append(type(error).__name__ + ": " + str(error)[:200])

    most = 0
    for number in range(CHANGES):
        for task, ingest_id in ((ingest.ingest_data_worker, "none"), (change.change_request_ingest_worker,
                                                                       f"change-{number}")):
            try:
                task(ingest_id)
            except Exception as error:  # noqa: BLE001 - the row records the attempt
                print(type(error).__name__, str(error)[:300], file=sys.stderr)
            with database.connect() as connection:
                most = max(most, connection.scalar(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")))

    with Session(database) as session:
        rows = [session.get(IncomingClassifiedData, f"change-{number}") for number in range(CHANGES)]
        print(json.dumps({
            "changes": [[row.ingestion_status, row.ingestion_number_of_attempts, row.ingestion_latest_error_code]
                        for row in rows],
            "change_requests": session.scalar(select(func.count()).select_from(G2PRegisterChangeRequest)),
            "own_session": own, "most_connections": most}))


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        worker_process()
    else:
        unittest.main()
