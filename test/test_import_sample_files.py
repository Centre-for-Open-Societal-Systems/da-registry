"""Guard: the Import from file dialog offers a sample file for each import configuration.

ui/staff-ui/overrides/src/oan/sampleFiles.ts maps the data model of each import configuration to a template in
import-templates/, and the staff UI image serves those files (docker/staff-ui/Dockerfile). The mapping, the seeded
configurations, the template files and the Dockerfile must agree. This reads repository files, so it runs on the
repository checkout (ci/validate.sh), not inside an image build.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data"
SAMPLE_FILES_TS = ROOT / "ui/staff-ui/overrides/src/oan/sampleFiles.ts"
DOCKERFILE = ROOT / "docker/staff-ui/Dockerfile"
CONFIG_ROW = re.compile(r"\('[^']+','[^']+','[^']+','([^']+)','[^']*','[^']*'\)")


def sample_files():
    """data model id -> template file name, as written in sampleFiles.ts."""
    block = re.search(r"SAMPLE_FILES[^=]*=\s*\{(.*?)\};", SAMPLE_FILES_TS.read_text(), re.S).group(1)
    return dict(re.findall(r"'([^']+)':\s*'([^']+)'", block))


def test_every_import_configuration_has_a_sample_file():
    seeded = set()
    for path in META.rglob("*.sql"):
        for statement in re.findall(r'INSERT INTO "public"\."g2p_registry_import_file_configurations".*?;', path.read_text(), re.S):
            seeded.update(CONFIG_ROW.findall(statement))
    assert seeded, "no import configuration found in the seed"
    assert set(sample_files()) == seeded


def test_each_sample_file_is_in_import_templates_and_copied_into_the_image():
    dockerfile = DOCKERFILE.read_text()
    for name in sample_files().values():
        assert (ROOT / "import-templates" / name).is_file(), name
        assert f"COPY import-templates/{name} ./.app/public/import-templates/" in dockerfile, name
