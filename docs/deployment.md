# Deployment

How the DA Registry reaches each environment, and where the detailed procedures are. Each change goes through
Jenkins. Never run `helm` or `psql` against an environment by hand.

## What is deployed

| Release | Namespace | What it is |
| --- | --- | --- |
| `da-registry` | `da-registry` | The chart `helm/openg2p-da-registry`, which wraps the OpenG2P `openg2p-registry` chart at the platform version in its `appVersion`. It runs the six platform images built here: staff-api, staff-ui, partner-api, celery (worker and beat), db-seed and sanity-tests. It also carries the [reporting views](#reporting-views) and the sample-approver password hook. |

DA builds no connector and no dashboard images ([`ci/image_names.py`](../ci/image_names.py)). The chart still has
`dashboardApi` and `dashboardUi` templates, off by default. Image names follow `ci/image_names.py`. The shared Commons
services (Keycloak, AWE, Master Data, MinIO, PostgreSQL) are separate releases with their own delivery.

On install and on every upgrade, the post-install hooks replay the seed (`meta_data/`, `awe_meta_data/`), re-apply
the reporting views when they are on, and run the sanity smoke tests (`test/sanity`). The seed is written to be
replayed: every INSERT has ON CONFLICT (`test/test_seed_on_conflict.py`).

## Environments

| | Dev (New Dev) | Staging | Production |
| --- | --- | --- | --- |
| Source branch | `develop` | `staging` | `main` |
| Pipeline | [`ci/pipelines/dev.groovy`](../ci/pipelines/dev.groovy) | [`ci/pipelines/staging.groovy`](../ci/pipelines/staging.groovy) | [`ci/pipelines/main.groovy`](../ci/pipelines/main.groovy) promotes a release candidate (deploys nothing); operator job ([`Jenkinsfile.operator`](../Jenkinsfile.operator)) actions `prod-dry-run`, `prod-deploy` → [`ci/pipelines/prod.groovy`](../ci/pipelines/prod.groovy) |
| Namespace, release | `da-registry`, `da-registry` | `da-registry`, `da-registry` | `da-registry`, `da-registry` (ATI's oan-cluster) |
| Registry UI | `https://da-registry.development.oanstaging.com` | `https://da-registry.qa.oanstaging.com` | `https://da-registry-oan.ati.gov.et` |
| Values | oan-helm `environments/dev/values/da.yaml` | oan-helm `environments/staging/values/da.yaml` | oan-helm `environments/ati/values/{domain,hosts/da,da}.yaml` at the pinned commit |
| Chart installed | the chart the build packaged; [`oan-chart.json`](../ci/deploy/oan-chart.json) for a deploy run by hand | the rc of the chart develop built from the same tree | the release candidate pinned in [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) |

### Dev

A develop build checks the chart pin, runs `ci/validate.sh`, builds and pushes the images, waits for every GitHub
check of the commit to be green, packages the chart with the images
([`ci/deploy/package-chart.sh`](../ci/deploy/package-chart.sh)) and upgrades the release with that chart
([`ci/deploy-dev.sh`](../ci/deploy-dev.sh)). It then publishes the chart to oan-helm `repository/develop/`
([`ci/deploy/publish-chart.sh`](../ci/deploy/publish-chart.sh)). Other branches and pull requests build and push the
images and stop there. The details, and a deploy by hand from the pin, are in [`ci/deploy/README.md`](../ci/deploy/README.md).

`ci/deploy-dev.sh` only upgrades: it never installs, uninstalls or touches a database. It switches on every workload
the build produces and the reporting views, and, for dev only, the Keycloak accounts for approved people
([keycloak-users.md](keycloak-users.md)). Jenkins reaches the cluster as the ServiceAccount `da-registry-ci`, which
can act in namespace `da-registry` only ([`k8s/da-registry-newdev-rbac.yaml`](../k8s/da-registry-newdev-rbac.yaml)).

DA has no operator pipeline: there is no publish-only or fresh-install job. `scripts/uninstall-registry.sh` removes a
release and its databases by hand; it is not run by any pipeline.

### Staging

A merge into `staging` from `develop` builds nothing. After the green-checks gate, it promotes the chart develop built
from the same tree: the same image digests under an rc version, deployed with oan-helm `scripts/ci/deliver_staging.sh`
and the staging values. If develop never built the tree, the build fails, so staging only runs what New Dev ran
first. `LOAD_SAMPLE_DATA` (off by default) loads the sample records.

### Main (release candidate)

A merge into `main` from `staging` builds and deploys nothing ([`ci/pipelines/main.groovy`](../ci/pipelines/main.groovy),
[`ci/release/promote_rc.py`](../ci/release/promote_rc.py)). After the green-checks gate, it promotes the chart staging
ran from the same tree: the same image digests get the tag `<init.yaml version>-rc.<build>` in ECR, and the chart is
packaged again under that version and published to oan-helm `repository/main/`. If staging never ran the tree, the
build fails. Production moves to a release candidate only through a new pin in `oan-chart-prod.json` and the operator
job below.

### Promote button

In Actions, run **Promote branch** and pick `develop to staging` or `staging to main`. It moves the target branch to the
newest commit of the source branch, without a pull request or a merge commit. It never forces.

- It refuses when a check of that commit is missing, running or red, and names it.
- It refuses when the target branch has commits that the source branch lacks, and lists them. Merge the target branch
  back into the source branch first, with a merge commit.
- With nothing to promote it says so and ends green. A new version number alone is nothing to promote.
- After `develop to staging` it raises the patch number in [`init.yaml`](../init.yaml) with one commit on `develop` and
  starts the checks for that commit that a push to `develop` starts (`PUSH_CHECKS` in `promote.yml`; add a new workflow
  there), because the New Dev build waits for them. A number that already differs from the one on `staging` stays.
  `staging to main` changes no number.
- It ends red when `staging` moved but the number could not be raised, and says so. Run it again: when `staging` has the
  same number as `develop`, it only raises the number. If there is newer content on `develop` by then, it asks for
  another run once the checks of the new commit are green.
- The move starts no GitHub workflow that runs on a push. The checks of the commit are the ones it already has.
- When all checks are green, and right before the move, it sets the commit status `promotion` on that commit. A rule on
  `staging` and `main` can require this status from GitHub Actions, and forbid force pushes and deletion. It cannot
  require the checks themselves: GitHub does not accept a check that was started by hand or by the button.
- The button uses the token of the workflow run, so no branch rule on `develop` may require a pull request or checks
  before a push.

### Production

Production is ATI's oan-cluster. Nothing reaches it on a merge: a separate operator job
([`Jenkinsfile.operator`](../Jenkinsfile.operator), [`ci/pipelines/operator.groovy`](../ci/pipelines/operator.groovy)),
on `main` only, runs it; a person starts it and the Jenkins `admin` user approves each run.

| `OPERATOR_ACTION` (on `main`) | Effect |
| --- | --- |
| `prod-dry-run` | `helm upgrade --dry-run=server` of the pinned chart with ATI's values. Changes nothing. |
| `prod-deploy` | Upgrades the release to the pinned chart, `--atomic --wait --timeout 30m`. Needs `PROD_BACKUP_REF`, the reference of the database backup taken for this deploy ([prod rollback](prod-rollback.md)). |

[`ci/deploy/oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) pins:

- the chart: an rc of oan-helm's **staging channel** (`<version>-staging.<n>`, or the `<version>-rc.<n>` line staging
  published before), so production runs only what UAT ran, from `repository/main/` (older release candidates `repository/staging/`) at a full commit, with its
  SHA-256, source commit and platform version;
- the values: ATI's `environments/ati` files at one oan-helm commit, each with its SHA-256, and `hosts-check.sh`
  from the same commit. A change in oan-helm reaches production only through a new pin;
- `upgradeFrom`: the versions production may be upgraded from. Staging rcs are numbered by the staging Jenkins build,
  a counter that can restart, so version order cannot tell an upgrade from a downgrade. A deploy runs only when
  production runs the pinned version or one listed here;
- the kubeconfig credential (`prod-da-kubeconfig`) and ATI's API server.

[`ci/deploy/deploy-prod.sh`](../ci/deploy/deploy-prod.sh) checks, before Helm changes anything: the kubeconfig,
the archive and values checksums, the running release against the pin, the Secrets and database router that oan-helm
`environments/ati/install/da.sh` checks, and every web address with `hosts-check.sh`. The first install on ATI stays
with `da.sh` in oan-helm. [`test/test_prod_pin.py`](../test/test_prod_pin.py) guards the pin.

To move production to a new rc: pin it (with the oan-helm commit whose ATI values match it), list the version
production runs in `upgradeFrom`, review the changes between the two source commits (and what the CHANGELOG says a
cluster needs first), and run `prod-dry-run`.

## Reporting views

Two materialized views flatten the register for reports, so a report never reads the `g2p_register_*` tables and a
schema change is absorbed in this repository. They are defined in
[`docker/db-seed/reporting_views.sql`](../docker/db-seed/reporting_views.sql), which ships in the db-seed image.

| View | One row per | Columns |
| --- | --- | --- |
| `da_rpt_da` | DA (`g2p_register_das`) | DA-ID, record status, gender, position and specialisation (code and label), joining date, the DA-ID they report to, source, registration and last-approval dates, region/zone/woreda/kebele codes and names |
| `da_rpt_da_qualification` | education record (`g2p_register_qualifications`) | level (code and label) and passout year, with the DA's record status, position, specialisation and location carried down from `da_rpt_da` |

- **No personal data.** Only the DA-ID and the reports-to DA-ID: no names, Fayda ID, phone numbers, e-mail or dates of
  birth.
- **Every record status** is kept; a report filters on `record_status`.
- **Location.** The codes come from the record's code columns, or from `geo_code_hierarchy_json` for a record approved
  before those columns were filled.
- **Labels** come from `g2p_attribute_values` where the platform still has it; otherwise the label falls back to the
  stored code.

**How they run.** The hook `templates/reporting-views.yaml` applies the file on every install and upgrade, after
waiting for the register tables and columns the staff-api migrations create. The CronJob
`templates/reporting-views-refresh.yaml` refreshes them in dependency order (`da_rpt_da` first, `CONCURRENTLY` so reports keep reading the old rows), every 30 minutes by default
(`reporting.views.refreshSchedule`), and logs each run to `reporting_refresh_log` (kept 90 days). Both run in the
db-seed image. They are off in the chart (`reporting.views.enabled: false`) and switched on by the dev deploy. The
oan-helm staging values do not set `reporting.views.enabled`, so staging appears to run without them; to be confirmed.

**How they are tested** (in `ci/validate.sh`, no database):

- `test/test_db_seed_reporting_views.py`: the image carries the file after the seed cleanup, the file can be re-applied,
  views drop in dependency order, no personal data is carried, the hook waits for every table and column the views
  read, the legacy label table is optional, the refresh job matches the views, and they are off by default and on in
  the dev deploy.
- `test/test_metadata_consistency.py`: every column the views read is a column of the DA or Qualification model.

They have not been run against PostgreSQL 16 in CI.

## Gates before a deploy

- Every GitHub check of the commit is green ([`ci/deploy/require-green-checks.sh`](../ci/deploy/require-green-checks.sh)),
  for both dev and staging. This includes `ci/validate.sh`, the extension tests and the chart lint and render
  ([ci/README.md](../ci/README.md)).
- The chart pin is checked on every build (`test/test_oan_chart.py`). A deploy by hand installs only the chart archive
  and values pinned in `oan-chart.json`, checked by SHA-256 (`ci/deploy/oan_chart.py`).
- The public values must list the object store host in the staff UI's image CSP, or reading them fails
  ([`ci/deploy/README.md`](../ci/deploy/README.md)).

## Rollback and recovery

- Dev: if the upgrade fails or one of the three application Deployments does not roll out, `ci/deploy-dev.sh` saves
  `deploy-failure-<build>.txt` (history, pods, events, logs, jobs; Jenkins archives it), rolls Helm back to the last
  `deployed` revision and fails the build. It does not use `--atomic`, so the evidence is kept. A release left
  `pending-*` by an interrupted run stops the deploy before anything changes.
- Staging: if the upgrade fails on a release that had a deployed revision, `deliver_staging.sh` rolls Helm back to
  it.
- A Helm rollback restores the chart and values, not data that hooks or users wrote. Data is restored only from a
  backup, and no pipeline takes one yet.
- Production: `prod-deploy` is `--atomic`, so a failed upgrade returns to the previous revision's objects and images.
  Startup migrations and the db-seed hook are not undone. See [prod rollback](prod-rollback.md).
