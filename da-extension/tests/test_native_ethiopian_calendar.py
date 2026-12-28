"""Entered dates use the Gregorian widget with a read-only Ethiopian twin.

The date input remains the platform's native widget. A registered OAN twin
shows the Ethiopian date without saving it. The metadata sets Gregorian on
every editable date.
"""

import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SQL = Path(__file__).resolve().parents[1] / "src/openg2p_registry_da_extension/meta_data/zz-staff/98_ethiopian_dates.sql"
STAFF_SEED = SQL.parent / "10_staff_register.sql"
DATE_SEED = re.compile(
    r"(?:'widget'\s*,\s*'date'|\"widget\"\s*:\s*\"date\"|"
    r"@\.widget\s*==\s*\"date\"|'calendar'\s*,\s*'ethiopic')"
)


def test_staff_ui_is_built_on_a_platform_with_the_calendar():
    assert json.loads((ROOT / "ui/staff-ui/deps.json").read_text())["ref"] in {"29d2a2397ef9fa09308561e15ae9aa444a4fcd7c"}


def test_no_overlay_replaces_the_date_widget():
    overrides = ROOT / "ui/staff-ui/overrides/src"
    assert not (overrides / "features/activity").exists()
    for path in overrides.rglob("*.ts*"):
        text = path.read_text(encoding="utf-8")
        assert "register({ widget: 'date'" not in text, path
        assert "EthiopianDateInput" not in text, path


def test_metadata_sets_gregorian_and_adds_a_read_only_ethiopian_twin():
    text = SQL.read_text(encoding="utf-8")
    assert "'{\"calendar\": \"gregory\"}'::jsonb" in text
    assert "'widget', 'oan-ethiopian-twin'" in text
    assert "'widget-twin-save', false" in text
    assert "Staff-entered dates not on the Gregorian calendar" in text


def test_staff_seed_does_not_set_an_ethiopian_date_picker():
    text = STAFF_SEED.read_text(encoding="utf-8")
    assert text.count('"calendar": "gregory"') == 2
    assert '"calendar": "ethiopic"' not in text


def test_date_seed_runs_after_every_other_seed_that_sets_a_date():
    metadata = SQL.parent.parent
    seed_files = sorted(metadata.rglob("*.sql"), key=lambda path: path.relative_to(metadata).as_posix())
    later_date_seeds = [
        path.relative_to(metadata).as_posix()
        for path in seed_files
        if path != SQL
        and path.relative_to(metadata).as_posix() > SQL.relative_to(metadata).as_posix()
        and DATE_SEED.search(path.read_text(encoding="utf-8"))
    ]
    assert later_date_seeds == []
