# DA Registry (OpenG2P)

The Development Agent (DA) Registry for OAN Ethiopia, built on the OpenG2P
registry platform. It holds the profile of every Development Agent: name,
Fayda ID, personal details, contact, education and position, and posting
(Region / Zone / Woreda / Kebele). DA workflow lives in the separate Frappe DA
Services, which read DA records from this registry.

This repository only adds the DA domain on top of the platform images; it
follows the same build model as the farmer registry.

How the registry reaches each environment, and the reporting views: [deployment](docs/deployment.md). How a
version is numbered and promoted: [release](docs/release.md). What changed: [CHANGELOG.md](CHANGELOG.md).

## Layout

| Path | What it is |
|---|---|
| `da-extension/` | Python extension: DA model, domain rules, ID prefix, file-import enricher, seed metadata, Jinja templates |
| `docker/*/Dockerfile` | Thin native registry-platform images for the DA APIs, worker/beat, UI and seed job |
| `ui/staff-ui/` | Pinned upstream Staff UI materialization with an empty DA override layer for future UI additions |
| `docker/db-seed/` | db-seed image: the extension's configuration only (metadata, AWE seed, templates) |
| `docker/local-dev/data-loaders/` | Local-only loader for the code lists (not a deployable image; they move to openg2p-data, see `docs/refactor/moves-to-openg2p-data/`) |
| `docker/local-dev/` | Config for the local stack (Keycloak, IAM, AWE, ID generator, Postgres, geo seed) |
| `import-templates/` | Blank CSV and Excel templates for bulk import (DA and Staff) |
| `docker-compose.yml` | Self-contained local stack |
| `Jenkinsfile`, `ci/pipelines/` | CI/CD: builds and pushes images to ECR (`eoan/da-registry/<component>-<RP version>`, tag `<version>-<branch>.<build>` from `init.yaml`); on `develop`, also upgrades the existing dev release `da-registry` (namespace `da-registry`) |
| `ci/deploy/` | The pinned central chart: `oan-chart.json` (oan-helm commit, chart version, archive and public-values SHA-256), `oan_chart.py` (download and verification), see `ci/deploy/README.md` |
| `ci/deploy-dev.sh` | The dev deploy the Jenkinsfile runs: verified chart and values, `helm upgrade --reset-values` on the existing release, never an install |
| `test/` | Unit tests of the chart pin consumer |

## The DA register

| | |
|---|---|
| Register mnemonic | `DA` |
| Tables | `g2p_register_das`, `g2p_register_history_das`, `g2p_intake_form_das` |
| DA-ID | `functional_record_id`, `DA-` + 10 digits, from the ID generator pool `da`, on approval |
| Fayda ID (FAN) | `foundational_id`, 16 digits (the number on the Fayda card, as in the farmer registry), required |
| Duplicate check | Fayda ID, exact match (shown to the approver) |
| Data in | Web intake form (one DA); file import, CSV or `.xlsx` (many DAs) |
| Data out | Partner API DCI search, each record under `da_details` (`templates/openg2p_da_to_dci.json.j2`) |

Fields, code lists and validation rules: see the design document
(`DA_Registry_Design_*.pdf`). The server-side rules are in
`register_domain/services/validation_rules.py` and apply to every entry path.

Designation, location and reporting is one section of the DA form
(`da_service_section_02`, `meta_data/zz-oan/97c_designation_location_reporting.sql`):
the designation, then the Work location down to the level the designation needs
(`location_depth.py`), then "Reports to". A person reports to someone of a
higher designation (Development agent < Senior DA < Supervisor < Executive
officer = Communication officer < Admin) in the same place at that person's
own level: a senior DA or a supervisor in the same Woreda (a senior DA works
in one Kebele and is reported to from the whole Woreda), an executive officer
in the same Zone; the administrator and a communication officer may be in any
place. The form lists only those people, and the server refuses any
other on a save, a change request, a file import, a DA Services push and on
submit (`reporting_line.py`, key `oan-reports-to-rank`). A link stored before
the rule is not refused until the person reported to, the designation or the
location changes.

Someone in another place: in the "Reports to" popup, "Show people from other
places" lists the people of a higher designation in every place. A person
chosen from another place needs a reason (at most 200 characters, for example
"Woreda supervisor on leave"), stored in `reports_to_reason` and shown on the
record page as "Other place: <reason>". With a reason the server checks the
designation only. Only the form or a registry staff user's change
request on `da_service_section_02` can give one; DA Services must not send it. A
file import and a DA Services push cannot give one: they are checked for the
place, except that a reason already approved still counts while a push keeps the
same `reports_to`. A file row refused for the place is told to register the
person on the form (decided 16 Dec 2026: the import sheet has no column for
the reason). A reason is stored only when the person
reported to is in another place.

**Active and inactive.** A person who left, or a record made by mistake, is made
Inactive, not deleted: on the record page, "Edit Details" on the header at the
top (name, DA-ID, status), choose Inactive and write the reason. The record
keeps its DA-ID and history and leaves the default list, search and export (use
the status filter to see it), and the person's Keycloak account is disabled
within a few minutes (`docs/keycloak-users.md`). The same header makes the
person Active again. Inactive needs a reason and is refused while active people
still report to the person; Active again is refused while someone else holds
their Fayda ID, email or phone number. The change is applied without an approval
in the registry, like every other DA change: it is approved in DA Services
(`docs/da-services-staff-api.md` §5.2).

## Bulk import (CSV / Excel)

Staff portal > Development Agents > Create New Submission > Import from file >
DA Import. Start from **Download sample file** in the dialog, or `import-templates/DA_Import_Template.xlsx` (drop-downs and
a "How to fill" sheet) or `.csv` (UTF-8). Old `.xls` is not supported.

Each row goes through the platform's ingestion pipeline: the
`DAImportFileEnricherService` maps headers to fields, labels to codes and
Region / Zone / Woreda / Kebele names to the Master Data kebele;
`templates/import_file_to_openg2p_da.json.j2` splits it into the intake
sections; the row becomes an intake submission with Source `CSV_IMPORT`.
A row that cannot be used is rejected with a readable reason, recorded in
`incoming_classified_data` (`transformation_latest_error_code` /
`ingestion_latest_error_code`); the other rows carry on.

Grandfather Name is required in a row, as on the form
(`meta_data/zz-oan/97g_grandfather_name_required.sql`; a DA Services push may
still leave it out, key `oan-optional-on-push`). Salutation stays optional.

Approval of imports (`register_domain/services/import_approval_workflow.py` and
`awe_service_token.py`): a submission created without a signed-in user (file
import, partner ingestion) is sent to the approval workflow with a Keycloak
client-credentials token (`DA_AWE_TOKEN_URL` / `DA_AWE_CLIENT_ID` /
`DA_AWE_CLIENT_SECRET`, falling back to the process's Master Data client), so it
gets the same two-level approval as a web-form submission (stage 1, then stage
2, see `docs/rbac-registry-roles.md`). Only after the second approval does the
DA reach the register and get a DA-ID. Nothing is approved automatically, and
no role approves a submission or a change request directly: the staff
endpoints that would do so answer `AWE_APPROVAL_REQUIRED`
(`register_domain/services/direct_approval.py`); only the approval task decides.

A Development Agent's own profile: a DA signs in to DA Services, not to the
registry. DA Services calls the staff API with its service account (role Data
Editor), finds the DA by DA-ID and lets them change only their own contact
details and, in the designation section, the joining date, specialisation and
Work location; the change request takes the normal two-stage
approval. See `docs/rbac-registry-roles.md` §5.

One DA per Fayda ID (`register_domain/services/fayda_uniqueness.py`): every save
of a DA record (web form, file import, DA Services push, change request) is
refused when its Fayda ID already belongs to an active DA or to another live
submission, with the reason ("Fayda ID … is already registered as DA-…"). The
record's own id is left out, so re-saving a section is not a duplicate. Rows of
one file that race each other are caught again at approval (the approver sees
the duplicate in the submission's deduplication results) and finally by the
unique index on active register rows.

One email and one phone number per person, across the DA and the Staff registers (`contact_uniqueness.py`): an email
is a person's sign-in, and Keycloak keeps one account per email; a phone number is how a person is reached. A save (web
form, file import, DA Services push, change request) is refused when the email or the phone number already belongs to
an active record of either register, to a submission of either register that is waiting for approval, or to a change
request of another record that is waiting for approval, with the reason ("This email is already registered as DA-…",
"This phone number is already registered as STAFF-…"; the value itself is left out, because the platform logs the
reason). A change request is asked again when it is applied. A draft, a
rejected submission and a record that is no longer active do not hold a value. Emails are compared without regard to
capitals and spaces; phone numbers by their nine national digits, so `0911234567`, `+251911234567` and `911234567` are
one number. Only the phone number itself is one person's: the Telegram and the alternate number may be shared. The form
is asked again when it is sent for approval, and two submits of one value take turns, so of two drafts or two rows of
one file with the same email or number only the first goes on. Each register table also has a unique index on the
emails, and one on the phone numbers, of its active records; an index is left out, with a warning at startup, where
active records already share a value. Those records are left as they are, and they can still be saved:
only a new or changed email or number is checked, so a record keeps the value it already has.

## The Staff register

A second register of the same registry: the staff of the Ministry of Agriculture
and the bureaus. It stands on its own beside the DA register; neither reads the
other's configuration, code lists, rules or tables, so a change to one changes
nothing for the other.

| What | Where |
|---|---|
| Register, form, record page, labels | `meta_data/zz-staff/10_staff_register.sql` (everything written out; nothing copied from DA) |
| Tables and fields | `register_domain/models/staff.py`, `register_domain/schemas/staff.py` (`g2p_register_staffs`, `g2p_register_history_staffs`, `g2p_intake_form_staffs`) |
| Rules of the form | `register_domain/services/g2p_register_domain_service_staff.py` |
| File import | `meta_data/zz-staff/20_staff_import.sql`, `ingestion_pipeline/enricher_services/g2p_staff_enricher_services.py`, `templates/import_file_to_openg2p_staff.json.j2` |

The form asks for the Department (`STAFF_DEPARTMENT`) and the Designation
(`STAFF_POSITION`, the field `position`): Master Data code lists made from the
Ministry's units and designations. Marital status is `DA_MARITAL_STATUS`, the
same list as the DA form. "Reports to" is
the Staff ID of an active record of the Staff register (the Minister reports to
no one). The Work location goes as far down as the level of the designation: none
for a federal one, then Region, Zone, Woreda and Kebele. It is in the same section
of the form as the designation, because a change request carries only the fields of
one section: a change to a designation of a deeper level must bring the Work location
down to that level, and is refused without it. The Staff ID is `STAFF-`
and 10 digits, from the ID generator pool `staff` (`docker/local-dev/id-generator.yaml`
locally, `registry.idgenerator` in the Helm values on a cluster).

Bulk import: Staff portal > Staff > Create New Submission > Import from file >
Staff Import, from **Download sample file** in the dialog, or `import-templates/Staff_Import_Template.xlsx` (drop-downs, a
"Lists" sheet and a "How to fill" sheet) or `.csv`. A row is refused with a
readable reason, the others carry on; an accepted row waits for approval like a
form someone typed in.

Approval. Registering a staff member, on the form or from a file, goes through
the same two stages as a development agent (`registry.intake_form.da`). A change
to a staff member is approved too, under the Staff register's own policy
`registry.change_request.staff` (`awe_meta_data/50_staff_change_request.sql`):
two stages (`alex.carter`, then `nina.patel`, plus `admin` on both), as for a
registration. These are the platform's example users: an environment's approvers
are set in the AWE admin portal, and the seed adds the two named users only to a
stage that has none. A change to a
development agent is still applied without an approval in the registry, because
DA Services approves it first.

One staff member per Fayda ID: a save (form, file import, change request) is
refused when the Fayda ID already belongs to an active staff record or to a staff
submission waiting for approval, and a unique index on the active records is the
last guard. The check is within the Staff register; the DA register has its own.

The list page labels a field by register ("Staff ID", not the registry-wide
"DA-ID") through one copied platform page,
`ui/staff-ui/overrides/src/app/[locale]/register/[type]/page.tsx`. It differs
from the platform's by a label lookup; `test/test_staff_ui_page_copy.py` holds
the difference and fails when the staff-ui pin (`ui/staff-ui/deps.json`) moves,
which is when the copy must be taken again.
The two Staff code lists are in the openg2p-data pack since its PR #92, the
commit db-seed pins. db-seed does not load code lists: a cluster's Master Data
has them once the Commons seed has loaded a pack at or after that PR.

## DA Services (Frappe) → registry

DA Services pushes each DA it has approved to the partner API
(`POST /partner/ingest_data?data_model=DA_SERVICES&...`); `DAServicesEnricherService`
maps its JSON to DA fields (location by Master Data `kebele_id` or names), and
the record goes through the same template, validation, duplicate guard and
two-level approval as a file import. The DA Services approver and record id are kept
(`upstream_approved_by`, `upstream_reference`). DA Services reads DAs back with
DCI search. Request format, field rules and open items:
[docs/da-services-api-contract.md](docs/da-services-api-contract.md).

## Run locally

Requires Docker with Compose v2.

```bash
docker compose up --build -d
```

Then open the staff portal at http://localhost:3101 and log in as `admin` /
`admin` (or `staff` / `staff`).

Host ports are chosen to run next to the Frappe DA Service and to avoid TCP
9000:

| Service | Port |
|---|---|
| Staff portal UI | 3101 |
| Staff API | 8101 |
| Partner API (DCI) | 8106 |
| Keycloak | 8090 |
| IAM | 8120 |
| AWE / AWE UI | 8130 / 8131 |
| Master data | 8142 |
| ID generator | 8050 |
| MinIO API / console | 9010 / 9011 |
| Postgres | 5442 |
| Redis | 6389 |

Seeding, in order: the geo-seed job loads the Ethiopia geo hierarchy into
Master Data; the codelist-seed job loads the dropdown code lists from the
openg2p-data pack (`packs/ETH-OAN`: `GENDER`, `MARITAL_STATUS`, `PREFIX` and the
`agriculture` domain's `DA_*` lists) into Master Data; db-seed loads the DA
metadata and AWE seed and, with `LOAD_SAMPLE_DATA=true`, enters the pack's
sample DAs (`samples/development_agents.json`) through the intake API with a
service account (`docker/db-seed/load_sample_data.py`) and approves each one
like any other register change: stage 1 as `alex.carter`, stage 2 as
`nina.patel`, signed in through the staff portal's sign-in (staff IAM, the
Keycloak login form, IAM's callback) with the sample users' password; never the
password grant, never a Keycloak change. Re-running skips the ones already
submitted. The sign-in follows the browser-facing IAM and Keycloak addresses,
which the local compose publishes as `localhost` and a container cannot reach,
so sample loading stays off locally (`LOAD_SAMPLE_DATA=false`) and runs on a
cluster. All sample and reference data comes from the COSS fork
of [openg2p-data](https://github.com/Centre-for-Open-Societal-Systems/openg2p-data)
at a pinned commit (`OPENG2P_DATA_REF`, a commit SHA in the Dockerfiles and the
compose file, never a branch). Nothing is generated or hardcoded in this repo.
No real personal data is used. To seed from a local openg2p-data checkout (for
example while a data PR is open), point the jobs at it:

```bash
OPENG2P_DATA_PATH=/path/to/openg2p-data OPENG2P_DATA_DIR=/openg2p-data-local \
  docker compose run --rm da-registry-codelist-seed && \
OPENG2P_DATA_PATH=/path/to/openg2p-data OPENG2P_DATA_DIR=/openg2p-data-local \
  docker compose run --rm da-registry-db-seed
```

On a cluster the Master Data db-seed image (openg2p-data's
`docker/master-data-db-seed`, `PACK_LOAD=codelists`, `PACK_DOMAINS=agriculture`)
loads the lists; with `dbSeed.loadSampleData=true` the registry's db-seed job
enters and approves the sample DAs with the settings the platform chart already
gives it (`STAFF_*`, `MDS_*`, the intake-seed approvers and
`INTAKE_SEED_PASSWORD` from `global.aweApproverUserPassword`) plus
`STAFF_IAM_URL`, the staff IAM the approvers' browser would use; without
`STAFF_IAM_URL` or the password nothing is submitted and the job fails. The
registry's Keycloak client needs the client role Intake Officer.

Validation is metadata-driven: required fields are the form's `widget-required`
flags (checked on section save and before a submission can be finalized), and
coded fields are checked against the Master Data lists the widgets declare
(`REGISTRY_STAFF_PORTAL_API_VALIDATE_ATTRIBUTE_VALUES`; imports resolve codes,
displays or translations through `code_lists.py`). Adding a value to a list
or making a field optional is a change in openg2p-data / the register
metadata, not in Python.

Local-only settings in `docker-compose.yml`: DCI search skips partner signature
and consent checks (`REGISTRY_PARTNER_API_SIGNATURE_VALIDATION_ENABLED` /
`..._CONSENT_ENFORCEMENT_ENABLED=false`) because the stack has no Partner
Management or Consent Manager. Keep both checks on in deployments.

## Tests

`bash ci/validate.sh` runs the checks GitHub and Jenkins run before a build: lint, every test in `test/` and a syntax
check of the shell scripts. It needs Python with `pytest`, `ruff`, `PyYAML` and `Jinja2`, and no network or cluster.
What checks a change, where it runs, the lint rules and the coverage baseline: [ci/README.md](ci/README.md).

The extension tests import the platform, so run them inside an image:

```bash
docker cp da-extension/tests da-registry-staff-api:/tmp/da-tests
docker exec -w /tmp da-registry-staff-api python -m unittest discover -s /tmp/da-tests -t /tmp
```

## Platform version

Platform images come from Docker Hub (`openg2p/openg2p-registry-*`), pinned to
`1.2.2-rc.614`, the same native release used by the refactored crop/livestock
registries. Keep the component Dockerfiles and chart dependency in step:

- `ARG RP_VERSION` in `docker/*/Dockerfile`
- `RP_VERSION` in `ci/pipelines/dev.groovy`
- the upstream staff-ui source revision in `ui/staff-ui/deps.json`
- `platformVersion` in `ci/deploy/oan-chart.json`, which must equal the `openg2p-registry`
  dependency of the pinned oan-helm chart (CI checks the archive); moving it means a new
  oan-helm chart release and a new pin
- the Master Data image (`openg2p/master-data-api:1.1.0`) and the ID generator image
  (`openg2p/openg2p-id-generator:1.1.2`) in `docker-compose.yml`, as in the livestock registry.
  The 1.2 staff UI reads geo levels through Master Data's `/geo/*` API, which 1.1.0 has.
- Master Data access: on 1.2 the registry services read geo and code lists over the
  Master Data API with a client-credentials token (`*_MASTER_DATA_API_URL`, `_TOKEN_URL`,
  `_CLIENT_ID`, `_CLIENT_SECRET`; locally the `da-registry-backend` Keycloak client). Without
  it the staff form saves DAs with empty Region / Zone / Woreda / Kebele names. In Helm the
  subchart sets these from `global.masterDataApiUrl` and `global.authClientId`, the celery
  worker included; the DA import enricher uses the same API, so no pod reads the Master
  Data database.

When the version moves, re-check:

- `da-extension/.../register_domain/temporary_platform_overrides.py`: the one
  temporary in-process workaround (IAM permission lookup across registries); the platform image is not modified. Drop each one once
  OpenG2P fixes it in the pinned platform image.

## Registry development

To add or change a register, table, section, widget or rule in `da-extension/`, read the
[developer guide](docs/development/building-a-register.md).

## Branches, environments and promotion

| Branch | Purpose | Deploys to |
| --- | --- | --- |
| `develop` | Integration branch. Every change is a pull request into `develop`. | New Dev |
| `staging` | What runs on staging. Changes only through the promote button. | staging |
| `main` | Released code; release tags are cut here. | (release) |

1. Branch from `develop` (`feat/...`, `fix/...`, `ci/...`, `docs/...`) and open the pull request against `develop`. Merge once the checks are green and the change is reviewed.
2. The merge builds and delivers to New Dev automatically.
3. **Promotion:** a maintainer runs **Promote branch** in Actions with `develop to staging` ([promote button](docs/deployment.md#promote-button)), so `staging` gets exactly the commits New Dev ran. The move of `staging` builds and delivers to staging. The button then raises the patch number in `init.yaml` on `develop`. Staging builds are started only by that move, never by a branch scan.
4. Never commit to `staging` directly. A fix goes into `develop` first and is promoted.
5. Release: **Promote branch** with `staging to main` after staging sign-off, then tag.

Requested protection (set by an organisation admin): on `develop` no force push and no deletion, but no required pull request or checks, because the promote button commits the new version there; on `staging` and `main` the commit status `promotion` from GitHub Actions required, no force push and no deletion, but no required pull request, because the promote button moves them directly. The default branch should be `develop`.

**This repository**

- Jenkins job: OAN Registries & Dashboard » da-registry
- `develop`: builds, publishes and deploys to New Dev (namespace `da-registry`)
- `staging`: promotes the chart and images New Dev ran for this tree to staging
- Versions: `eoan/<repo>/<component>-<platform version>:<init.yaml version>-develop.<build>` on `develop`; staging promotes those same digests under a `<version>-staging.<n>` chart; a release is `<version>` from `main` (OpenG2P versioning: `-develop.N`, `-rc.N` pre-releases)
