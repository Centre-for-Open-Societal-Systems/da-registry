# Changelog

Notable changes to the DA Registry, newest first, in the format of [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions are the repository version in `init.yaml` (see [release](docs/release.md)). Before this file, the history is
the git log and the pull requests.

## [Unreleased]

### Added

- When staff change a date of birth in the DA or Staff register, the stored month and year of birth (Ethiopian calendar)
  change with it. A corrected date kept the old month and year before (`meta_data/zz-staff/99_birth_month_year_follow_date.sql`).
- A person whose import gave only the month and year of birth shows both, in the Ethiopian calendar, in the DA and Staff
  registers. They are read-only, no day is filled in, and they are hidden once there is a full date of birth
  (`meta_data/zz-staff/40_birth_month_and_year.sql`).
- A future date in a field for past dates shows its message and no longer breaks the page.
- A stored date can be removed again by deleting all its parts in the date box.
- A date left unfinished brings back the date from before it was entered, never a mixture of both, and "Enter the full date" stays until the date is finished, cleared or saved.
- Staff and DA staff-entered birth and joining dates use Gregorian pickers with read-only Ethiopian dates beside them.
- A person in the Staff register can get a Keycloak account, as a person in the DA register does: created under the
  Staff ID once the record is approved, with the mail to set a password (`keycloak_users.py`). It has its own switch,
  `STAFF_KEYCLOAK_USERS_ENABLED`, off by default, and its own roles, `STAFF_KEYCLOAK_ROLES`; without roles set the
  account has none. The DA accounts are as before. See "The Staff register" in `docs/keycloak-users.md`.
- A development agent can be made **Inactive**, and Active again, without deleting the record. The record section
  at the top of a DA's page is now the platform's record header (name, DA-ID, status and the reason for it; the same
  header the Crop Sown register has). The header names no picture, so the staff UI hides its empty picture slot
  (`ui/staff-ui/overrides/src/oan/widgets/register.ts`): the photo stays in Personal details. A change request on
  the header carries `record_status` and
  `record_status_reason` (`meta_data/zz-oan/97f_record_status.sql`). An inactive person keeps their DA-ID and history
  and leaves the default list, search and export. Rules (`register_domain/services/record_status.py`): Inactive
  needs a reason; a person whom active people still report to cannot be made inactive; Active again is refused while
  someone else holds the person's Fayda ID, email or phone number; the request changes nothing else. Archived is not
  offered. Like every other DA change it is applied without an approval in the registry: it is approved in DA
  Services, which sends it (decision of 15 Dec 2026). Until people lose `changeRequest:create` in the registry, anyone
  who holds it can make a DA inactive from the portal. API: `docs/da-services-staff-api.md` §5.2.
- The Keycloak account follows the record's status: within `DA_KEYCLOAK_RETRY_SECONDS` the worker disables the account
  of a person who is no longer active and ends its sessions, and enables it again when the person is active again
  (`keycloak_users.py`). Only an account under the record's own DA-ID is touched, and only one this code disabled is
  enabled again. New columns on `da_keycloak_users`, added by the worker itself: `account_closed`, `account_error`,
  `account_at`. `DA_KEYCLOAK_FOLLOW_STATUS=false` switches it off. See "A person who is made inactive" in
  `docs/keycloak-users.md`.
- A production release from `main`: `ci/deploy/oan-chart-prod.json` pins the staging rc ATI runs (`1.0.1-staging.1`)
  with ATI's values from oan-helm `environments/ati`, and a new operator job (`Jenkinsfile.operator`, on `main` only)
  with the actions `prod-dry-run` and `prod-deploy` deploys it to ATI (`ci/pipelines/prod.groovy`,
  `ci/deploy/deploy-prod.sh`): `--atomic`, a database backup reference required, and only from the pinned version or
  one listed in `upgradeFrom`. Rollback runbook: `docs/prod-rollback.md`. Guard: `test/test_prod_pin.py`.
- A second register, **Staff** (staff of the Ministry of Agriculture and the bureaus), beside the DA register and
  apart from it: its own tables, form, rules, list and file import, and a Staff ID (`STAFF-` and 10 digits). The form
  asks for the Department and the Designation, from two new Master Data lists (`STAFF_DEPARTMENT`, `STAFF_POSITION`).
  Needs, before it is used on a cluster: those two lists in the cluster's Master Data (they are in openg2p-data since
  its PR #92). See "The Staff register" in the README.
- A change to a staff member is approved in two stages (`registry.change_request.staff`) (`alex.carter`, then
  `nina.patel`, plus `admin` on both, as for a registration). The seed adds the two named users only to a stage that has no
  approver, so an environment's own approvers are kept. A change to a development agent is applied without an
  approval, as before.
- One staff member per Fayda ID, checked on every save, with a unique index on the active records. The refusal names the
  record or submission that holds the Fayda ID, not the number, so the import worker's log does not carry it.
- The Work location of a staff member is in the section of the designation ("Designation, reporting and work location"), so one
  change request carries both. A change to a designation of a deeper level (a Bureau Head made Zone Office Head) is
  refused unless the Work location goes down to the new level, and a change request for a staff member carries one row
  of changes. A record whose Work location already stops above its designation's level has it completed with the next
  change of that section.
- The chart pin moves to `openg2p-da-registry` 1.0.0-dev.24, whose ID generator issues IDs of type `staff`.
- `import-templates/Staff_Import_Template.xlsx` and `.csv`.
- One email and one phone number per person, across the DA and the Staff registers (DA-610): a record is refused when
  its email or its phone number already belongs to an active record of either register or to a submission waiting for
  approval or to a change request waiting for approval, on the web form, a file import, the DA Services push and a
  change request, and again when the form is sent for approval (also for file rows and pushes, which the worker submits)
  and when a change request is applied. Only a new or changed value is checked, so a record that already shared a value
  can still be saved. The reason names the field, not the value. Phone numbers are compared by their nine national digits, whichever way they are written; the Telegram
  and the alternate number are not compared. DA Services sees the two as the new exception types `DUPLICATE_EMAIL` and
  `DUPLICATE_PHONE`. Records that already share an email or a number are left as they are; see "One email and one
  phone number per person" in the README.
- Invite mail for a new Keycloak account: after the registry creates the account of an approved person, Keycloak
  mails them a link to set their own password. Nobody can sign in before the link is used. A mail that fails is
  recorded and tried again. On by default; `DA_KEYCLOAK_INVITE_EMAIL=false` switches it off for a realm without
  email settings. The local stack has a mail catcher (http://localhost:8025). See `docs/keycloak-users.md`.
- `ci/validate.sh` runs every test in `test/`, in GitHub and in Jenkins (#85).
- Guard tests for contracts between files that nothing checks at runtime (#86):
  - every field the widgets, schemas, templates and reporting views use is a column, and every dropdown list is in
    the pinned openg2p-data;
  - every seed INSERT has ON CONFLICT;
  - consent scope ids are releasable by the DCI search response;
  - `search_text` is built from real columns;
  - AWE policy keys join across the registry and AWE seeds;
  - every copy of the platform version follows the pin.
- A lint over every Python file with the rules in `ruff.toml`, and a coverage report of the extension tests, with no
  minimum yet. `ci/README.md`: where each check runs (#87).
- `docs/deployment.md`, including the reporting views, `docs/release.md` and this changelog.
- "Reports to" on the DA form lists only the active people of a higher designation (Development agent < Senior DA <
  Supervisor < Executive officer = Communication officer < Admin) who work in the same place at their own level: a
  senior DA or a supervisor in the same Woreda (a senior DA works in one Kebele and is reported to from the whole
  Woreda), an executive officer in the same Zone; the administrator and a communication officer in any place. A person
  chosen before who no longer fits is cleared when the designation or the location changes. The server refuses any other
  person on a save, a change request, a file import, a DA Services push (`INVALID_FIELD`) and on submit
  (`reporting_line.py`, key `oan-reports-to-rank` in `97c_designation_location_reporting.sql`), and again when a change
  request is approved (`Cannot apply this change. Reports to: …`). A link stored before is not refused until the person
  reported to, the designation or the location changes.
- "Reports to" someone in another place, from the form or a registry staff user's change request (DA Services must not
  send it): the popup's "Show people from
  other places" lists the people of a higher designation in every place, and a person chosen from another place needs a
  reason (up to 200 characters), stored in the new DA column `reports_to_reason` (register, history and intake tables;
  added to an existing database when the staff API starts) and shown on the record page as "Other place: <reason>". With
  a reason the server checks the designation only, on a save, a change request on `da_service_section_02` and on submit.
  A file import and a DA Services push cannot carry a reason and are checked for the place, except that an approved
  reason still counts while a push keeps the same `reports_to`. A reason is stored only when the person reported to is in another place. Needs
  `97c_designation_location_reporting.sql` run again (the `reports_to` widget's data path becomes `{value, reason}`) and
  a new staff UI image.
- For DA Services (Frappe): in the form layout (`docs/da-services-staff-api.md` §2.1), a widget of type
  `oan-sub-heading` is a text-only heading with no `widget-data-path` and no value (show its label, send nothing), and
  the `reports_to` widget's `widget-data-path` is an object `{value, reason}`, whose `reason` is `reports_to_reason`.

### Changed

- The staff portal shows the ARTI logo and tab icon: openg2p-data is pinned to `7c216d4` (its PR #119; was
  `ab99646`). The fallback images and the logo in the registry configuration seed use the ARTI alternate logo and
  sunrise symbol.
- The browser tab shows the square OAN icon of the openg2p-data theme: db-seed pins openg2p-data `ab99646` (its PR
  #115; was `b0ab8ef`), and its theme sets the registry configuration's favicon in place of
  `/images/common/oan_favicon.png`.
- **Grandfather Name is required** on the DA form and in the DA import file
  (`meta_data/zz-oan/97g_grandfather_name_required.sql`). The staff API refuses a new submission, and a change that
  empties it, without it: a caller of the intake endpoints (DA Services included) must send `last_name`. A DA
  Services push through the partner API may still leave it out (key `oan-optional-on-push`, `required_fields.py`);
  its contract is unchanged. Records already in the register are not changed; one without a grandfather name is
  asked for it the next time its Personal details are edited. Salutation stays optional. The Staff register is as
  it was.
- The DA import sheet (`import-templates/DA_Import_Template.xlsx` and `.csv`): the example row names a person
  reported to; the notes say who a person may report to (a higher designation, in the same Woreda or Zone) and that
  an executive officer's location is Region and Zone; the Salutation drop-down offers Miss and Ms and the Gender
  drop-down Other, as the form does. The columns are the same 23.
- A person who reports to someone of another Woreda or Zone is registered on the form, not from a file (decided
  16 Dec 2026): the sheet has no column for the reason. A file row refused for the place now says so: "... register
  them on the form, which asks for the reason." (`reporting_line.py`). A DA Services push is told what it was.
- The Work location no longer shows a Country box (DA-607): Ethiopia, the one country, is chosen for the user and the
  boxes start at the Region. The stored location still begins with the country. DA and Staff forms.
- The DA form has one section "Designation, location and reporting" (`da_service_section_02`, after the contact
  details, before Education): the designation, the Work location and "Reports to", one under the other. The Work
  location section (`da_location_section_03`) is removed, so a change of designation and the location it needs go in
  one change request. The reseed moves the old section's change requests (pending ones too), their documents and the
  version history to `da_service_section_02`, so a pending one can still be decided there; it is checked against the reporting rule when approved, and one that
  breaks it can only be rejected (check in `docs/release.md`).
  The import template sends the location in `da_service`, and DA Services sends a Kebele transfer on
  `da_service_section_02` (`docs/da-services-staff-api.md` §2.1, §2.3c).
- The DA form, record page, list and import sheet say **Designation** where they said Position. The field
  (`position`), the `DA_POSITION` list and its codes are unchanged, and a file with the old "Position" heading still
  loads.
- Gender takes the Gen1 codes of the shared Master Data list (openg2p-data PR #94): `MALE` is `Male` and `FEMALE` is
  `Female` (`OTHER` and `UNKNOWN` are unchanged; no other list the DA and Staff forms use changed codes). The reseed
  moves the stored gender of the DA and Staff registers, their history, their intake forms and their change requests
  waiting for approval (`zz-oan/97e_gender_gen1_codes.sql`, `zz-staff/30_gender_gen1_codes.sql`; a re-run changes
  nothing). An old code still coming in (a record saved again, a change request, a file row, a DA Services push) is
  accepted and stored as the list has it (`register_domain/codelists.py`), also through the platform's coded-value
  check when it is on; a change request is applied with the code the list has. So an old DA whose gender was `MALE` can save
  their personal details again against a Master Data that has `Male`. The salutation rule (DA-593) lists `Male` and
  `Female`. DA Services should send `Male` and `Female` (`docs/da-services-api-contract.md`).
- db-seed pins openg2p-data `6fd66b5` (its PR #94; was `15e18cb`), so the sample DAs carry the new gender codes. It
  stops before PR #97, which replaces the geography with Gen1's own codes; the DA's location codes, location rules and
  sample postings are not moved to it yet. The sample loader sends each coded field as the Master Data list spells it
  (the pack's people now hold `married`, the DA form's `DA_MARITAL_STATUS` has `MARRIED`).
- db-seed pins openg2p-data `15e18cb` (the merge of its PR #92; was `34b2394`), the first develop commit with every
  list the forms name (`STAFF_DEPARTMENT`, `STAFF_POSITION`, `DA_MARITAL_STATUS`, `DA_RELATIONSHIP`). The pin feeds
  the sample DAs and the theme, which are unchanged; Master Data gets its lists from the Commons seed.
- DA-601: the home address takes up to 200 characters (was 100), on the form and in the API, for DA and Staff.
- DA-590: the Fayda ID (FAN) box on the DA and Staff forms keeps digits only, so a FAN typed or pasted the way the
  card prints it (with spaces or dashes) is accepted. It still needs exactly 16 digits.
- DA-598: the joining date must come after the date of birth, for DA and Staff: on the form (the two pickers bound
  each other), on save, submit and change request, in a file import and in a DA Services push (listed as
  `INVALID_FIELD`). With only the month and year of birth it is compared by Ethiopian month, or by year when only the
  year is known. No minimum age.
- DA-603: a DA has at most one Father and one Mother among its family members / dependents (`REL_FATHER`,
  `REL_MOTHER`; `oan-once-per-record` on the relationship column). The rule applies on form save and submit and on
  change requests from the staff portal and DA Services. A DA that already has two is not blocked from other changes.
- Education: each certificate or document file of an education record has a name (`title`, up to 100 characters,
  `nameMaxLength` in the column's `oan-file-rules`). In the "Add education record" dialog the name is typed first,
  then "Add file"; a saved file's name can be changed. The Education table shows the names instead of "Attached".
  The name is required for every new file, on the form and in the staff API (DA Services: send `title` with a new
  file, see `docs/da-services-staff-api.md` §2.3b); files saved before have none and do not block a save.

### Removed

- The shared first password of a Keycloak account (`DA_KEYCLOAK_INITIAL_PASSWORD`, `DA_KEYCLOAK_FORCE_PASSWORD_CHANGE`).
  The registry no longer gives an account a password; the settings do nothing if a deployment still sets them, and
  accounts made earlier keep the password they have. A realm needs its email settings before this is deployed to it.

### Fixed

- The staff and partner APIs keep idle connections longer than the ingress and the screens do. Before, they closed them after 2 seconds, and a request sent at that moment failed.
- The rules for unfinished and refused dates also hold in the date box of widget package 1.2.0, which has a field each for day, month and year.
- The Celery worker opens a new database connection at every use. Its tasks run on separate event loops and shared
  pooled connections, so an attempt could fail with "attached to a different loop".
- The ARTI logo in the staff portal header shows 32 px tall and no longer overflows the header: openg2p-data is
  pinned to `228300d` (its PR #120; was `7c216d4`).
- New Executive Officers got a Keycloak account without the `oan-client` role and without the set-password mail. The
  role `executive` was renamed `Executive` in Keycloak on 8 Dec 2026, and the dev setting (`DA_KEYCLOAK_ROLES` in
  `ci/deploy-dev.sh`) still had the old name; it now says `oan-client:Executive`. Staging and ATI take the setting
  from oan-helm, where it needs the same correction. Two changes keep a renamed role from doing this again
  (`keycloak_users.py`): a role name that differs from Keycloak's only in upper and lower case is found and given,
  with a warning in the worker's log (two roles that differ only in case are not guessed between); and an account
  that an earlier run made and could not finish is invited once its record succeeds. Before, the retry found the
  account under its DA-ID, took it for one Keycloak already had (`LINKED`) and never sent the mail. It is now
  recognised by having nothing to sign in with, and its row says `CREATED`. An account found by its email under
  another username is still never mailed. See `docs/keycloak-users.md`.
- One record could keep every later record from its Keycloak account and its set-password mail. When Keycloak
  refused a record's request (403, or a 5xx) the worker took Keycloak to be down, stopped the run without recording
  anything and started the next run at the same record, so nobody after it got an account, and nothing in the
  database said why. Such a record now fails with the reason and the run goes on; three refusals in a row stop the
  run, and the next run takes the records never tried first. Keycloak out of reach (no connection, no token) still
  touches no record, and the reason is now kept in the new one-row table `da_keycloak_runs` (`stopped_reason`,
  `stopped_since`). A failed account or mail is tried again with growing waits (2 minutes to 6 hours) for
  `DA_KEYCLOAK_RETRY_DAYS` (default 7) instead of ten times in twenty minutes, and a mail step that cannot reach
  Keycloak no longer uses up the tries. A failure given up under the old limit of ten tries is tried again after this
  change, every 6 hours until it has had the new number of tries. `docs/keycloak-users.md` has the three queries
  that answer "why did this person get no account or no mail".

- A DA or Staff record whose stored joining date is before its date of birth could not be opened ("Something went
  wrong", React error #185): the two date pickers bound each other, and the platform's date widget set each other's
  error forever. The pickers no longer bound each other (87_joining_after_birth.sql takes the bounds off; the Staff
  form has none). The API still refuses a joining date on or before the date of birth on every save (DA-598).

- The log line the import enricher writes for each file row and each DA Services record no longer carries the Fayda
  ID. It names the Kebele and, for DA Services, the record's `reference_id`.
- DA-600: a family member's name takes up to 100 characters (was 300), on the form and in the API.
- DA-599: the Name, Father's name and Grandfather's name boxes stop at 100 characters, the limit the API already
  applied, for DA and Staff. The API message now says what to do: `Name: use 100 characters or fewer (this one has
  101).`
- DA-593: the salutation and the gender must match, for DA and Staff: Mr with Male; Mrs, Ms and Miss with Female; Dr
  or no salutation with any gender, so a gender other than Male or Female takes Dr or none
  (`oan-gender-for-salutation` on the salutation widget, `97d_salutation_and_gender.sql`). Codes are compared without
  regard to case. Checked on save, change request (against the stored value of the other field), file import and DA
  Services push; the form shows the API's message when the section is saved. A record saved before is checked only
  when its salutation or gender changes.
- DA-602: a Spouse (`REL_SPOUSE`) among the family members / dependents only while the DA is Married, and a DA with a
  Spouse stays Married (`oan-marital-status-for` on the relationship column, `90_dependents.sql`). Checked on a form
  save of either section, on submit, and on a change request of the list or of the marital status. A DA saved before
  with a Spouse and another status is not blocked from other changes. File import and the DA Services push carry no
  dependents.
- DA-612: rejecting a submission or a change request needs a remark. In the staff UI Reject stays off until the
  message box has text, and the message after a rejection says "Rejection submitted" (new translation
  `toast_rejection_submitted`), not "Approval decision submitted successfully" (overrides of `ApprovalCard.tsx` and
  `useSubmitApprovalDecision.ts`). The staff API refuses a reject decision without a comment
  (`/awe/submit_task_decision`). A decision made in the AWE portal itself is not checked. Needs a new staff UI image.

### Known issues

- The import template writes `source` into each education record, and the Qualification register has no `source`
  column, so it is never stored.
- The local stack (`docker-compose.yml`, `docker/local-dev/data-loaders`) pins openg2p-data `dc7e7bf`, not the
  `6fd66b5` db-seed uses, so local dropdowns differ from the deployed ones. Local Master Data still has `MALE` and
  `FEMALE`: a save stores those, but the reseed moves stored rows to `Male` and `Female`, which the local gender
  dropdown does not list until the local pin moves too.
- The sanity check's denied scope `qualifications` is never a key of the DCI response, so it cannot detect a leak.
- `scripts/bump-rp-version.sh` is out of date ([release](docs/release.md#changing-the-platform-version)).
