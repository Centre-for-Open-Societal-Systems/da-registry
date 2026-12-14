# Production rollback

Production is release `da-registry` in namespace `da-registry` on ATI's oan-cluster, deployed by the operator actions
on `main` ([deployment](deployment.md#production)). This page is what to do before `prod-deploy`, and when a release
has to go back.

## What a Helm rollback does and does not undo

| Changed by an upgrade | Undone by `--atomic` or `helm rollback` |
| --- | --- |
| Kubernetes objects, images, values | Yes |
| Tables, columns and indexes added at staff API startup (`create_migrate`, `startup_migration.py`: e.g. the Staff register's tables, `reports_to_reason`, the unique Fayda ID, email and phone indexes) | No. Additive; older images ignore them. A unique index also binds older images: drop it if a rollback must accept duplicates again. |
| Seed and data changes of the db-seed hook (`meta_data/`, `awe_meta_data/`, e.g. `zz-oan/97e_gender_gen1_codes.sql` moves stored `MALE`/`FEMALE` to `Male`/`Female`) | **No.** Rows are rewritten in place. |
| Keycloak accounts made for approved records, and the IAM registration (hooks) | No |

So when an upgrade's startup or hooks changed the database, going back needs the database backup as well.

## Before `prod-deploy`

1. Record the revision to return to: `helm -n da-registry history da-registry --max 3`. Use the last revision with
   status `deployed`. A `failed` revision cannot be a rollback target.
2. Back up `da_registry` and `da_registry_idgenerator` (`pg_dump -Fc` on the registry database host), with a checksum,
   copied off the host. Note the reference.
3. Review the changes between the running chart's source commit and the pinned one (`sourceCommit` in
   `ci/deploy/oan-chart-prod.json`; the running one is `oan.org/source-commit` of its chart): `git log` and
   `git diff --stat` of `da-extension/src/openg2p_registry_da_extension/{app.py,startup_migration.py,meta_data,awe_meta_data}`
   and the `CHANGELOG.md` entries between them, which name what a cluster needs first (Master Data lists, Keycloak
   settings). Mark each change as additive or one-way.
4. Run `prod-dry-run`, then `prod-deploy` with `PROD_BACKUP_REF` set to the reference from step 2.

## Going back

| Situation | What to do |
| --- | --- |
| `prod-deploy` failed | `--atomic` already restored the previous revision. Check `helm -n da-registry history da-registry` and the pods. If the db-seed hook had started, check the one-way changes from step 3; if any ran, continue as in the last row. |
| Deployed, bad, no one-way change | Pin the previous version again in `oan-chart-prod.json` (add the running one to `upgradeFrom`) through a pull request to `main`, then `prod-dry-run` and `prod-deploy`. In an emergency the `admin` operator may run `helm -n da-registry rollback da-registry <revision> --wait --timeout 15m` first, then revert the pin in git the same day. |
| Deployed, bad, a one-way change ran | Close intake. Restore the backup from step 2, then `helm -n da-registry rollback da-registry <revision> --wait --timeout 15m`, then revert the pin in git. Keycloak accounts made in between stay; remove them in Keycloak if their records are gone. |

Do not use the "Return to this version" commands of oan-helm `releases/history/staging/`: they apply the staging
values and `--reset-values`, which would replace ATI's settings.

## After any rollback

- The running image digests equal those of the previous chart (`kubectl -n da-registry get pods -o jsonpath=...imageID`).
- The db-seed hook finished (`kubectl -n da-registry logs job/da-registry-db-seed`; the DA chart has no sanity hook),
  and a staff user can sign in at `https://da-registry-oan.ati.gov.et`.
- Record the rollback, the backup reference and the revisions in the release ticket.
