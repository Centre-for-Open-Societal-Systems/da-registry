# DA registry: everything that touches the platform

Yash Sontakke · 28 October 2026 · registry-platform `1.2.2-rc.614`, branch `feature/da-on-refactor`

What Aruna asked for on 27 October: one list of every place where the DA
extension overrides, wraps or otherwise depends on the OpenG2P platform's
internals, so that a platform upgrade (or an upstream fix) tells us what to
re-check or remove. No platform image or file is patched; everything below
lives inside the extension (`da-extension/src/openg2p_registry_da_extension/`)
and is installed at start-up by `app.py`. Each entry is idempotent (a marker
stops a double install) and covered by a unit test that skips when the
platform is not importable.

How to use this file: on every platform version bump, run the extension's
tests inside the new images (section "Re-check on upgrade"), then walk the
table; when an upstream fix lands, delete the entry and its code.

## 1. Temporary overrides (kept on the user's decision of 29 Oct 2026)

Three live in `register_domain/temporary_platform_overrides.py`, installed by one call in `app.py`. Each has a docstring block with the bug, the platform version checked (1.2.2-rc.614; signatures re-checked, unchanged for every method DA overrides), what breaks without it and "remove when OpenG2P fixes it". None of these classes is a registered component and none of the behaviours is a setting on rc.614, so there is no subclass or configuration alternative. The fourth, the DataPolicyMiddleware own-record policy, is row D3 below. (should go upstream, then be deleted)

The partner-API ingest reply (a `datetime` in the header made every `POST /partner/ingest_data` answer 500) is no longer worked around in code: every data model in `meta_data/data-models/data_models.sql` carries the DCI response template, which makes the platform serialise the reply.

Removed 29 Oct 2026: the celery worker NullPool engine (a 12-row import measured the same with and without it: all rows in approval in ~116 s, two `attached to a different loop` errors the platform retries; the error comes from elsewhere in the platform, to report upstream), the DataPolicyMiddleware own-record policy (a DA's access to their own profile is enforced by DA Services through its service account, `docs/rbac-registry-roles.md` §5), and the FilterBuilder override for `"true"`/`"false"` strings. No DA filter is boolean (the register metadata and the platform define none), so it never applied.

| # | Where | Platform anchor | What it does | Why | Upstream status |
|---|---|---|---|---|---|
| P1 | `register_domain/temporary_platform_overrides.py` `install_scoped_permission_lookup` | `iam_core...ResolvePermissionMiddleware.dispatch` and `_fetch_permissions_for_roles` (wrapped) | resolves a user's permissions for this registry's own IAM application only (`/user-access/get_application_permissions_for_user?application_mnemonic=<client>`) | IAM matched role names across every registry on the shared Keycloak, so a farmer-registry role could grant DA permissions and vice versa | not reported yet |
| P2 | `register_domain/temporary_platform_overrides.py` `install_history_change_request_source` | SQLAlchemy `load` listener on `openg2p_registry_core.models.G2PRegisterHistory` (propagates to every history class); no method reassigned | converts the stored `change_request_source` text to `ChangeRequestSourceEnum` with `set_committed_value` (row not marked changed; unknown values left as stored) | the platform maps the column as `String` but `G2PRegisterService.get_record_history` reads `.value`, so the History view failed on every tab (`SYS-ERR-001`); same fix as farmer-registry #177, cropsown #165, livestock #125 | not reported yet; same code on registry-platform develop |
| P3 | `register_domain/temporary_platform_overrides.py` `install_history_without_change_request` | `openg2p_registry_core.schemas.register_payload.RecordHistoryData.change_request_id` (field made `Optional[str]`, model and its containers rebuilt) | lets record history return rows an intake approval wrote, which have a `submission_id` and no `change_request_id` | the schema declares `change_request_id: str`, so every tab of a record created by an intake failed (`SYS-ERR-001`, "Input should be a valid string"); same fix as farmer-registry #179, cropsown #167, livestock #127 | not reported yet; same schema on registry-platform develop |

## 2. DA behaviour the platform has no hook for (overrides by design; candidates for platform features)

| # | Where | Platform anchor | What it does | Why | If the platform changes |
|---|---|---|---|---|---|
| D1 | `register_domain/services/da_intake_guard.py` `install_da_intake_guard` | subclass of `G2PIntakeFormDataService`, instance inserted at the front of `openg2p_fastapi_common.context.component_registry`; overrides `save_intake_form_submission_with_session` and `finalize_submission_with_session`; uses `_get_section_or_error`, `_records_for_validation`, `_get_submission_or_error`, `_resolve_intake_form_class`, `_get_intake_rows`, `_get_form_sections`, `_build_section_payloads` | required fields (metadata `widget-required`) checked for a new record on save and for the whole submission on finalize | the platform validates only the fields a request carries and nothing at finalize; an empty submission reached the approvers | this is the pattern Asmit asked for (subclass ahead in the registry). Suggest upstream: run the required-widget check at finalize in the platform. If the private helpers are renamed, the subclass fails at call time; the unit test `test_required_fields.py::TestGuard` catches the override points |
| D2 | `register_domain/services/import_approval_workflow.py` `install_da_import_approval_workflow` | subclass of `G2PAweIntegrationService`, registered ahead of it in the component registry; overrides `start_intake_submission_workflow` | file imports and DA Services pushes (no user token) start the approval workflow with the worker's Keycloak service token (`awe_service_token.py`); nothing is approved automatically | the platform starts an approval only with a user's bearer token; unattended ingestion had none, so imports were silently left PENDING with no task | supported pattern (subclass ahead in the registry). Suggest upstream: a service-token path for unattended submissions. Align env names with the farmer extension's `REGISTRY_CELERY_WORKERS_AWE_*` |
| D3a | `register_domain/services/direct_approval.py`, `da_intake_guard.py` `DAIntakeFormDataService`, `da_change_request.py` `DAChangeRequestService` | subclasses of `G2PIntakeFormDataService` and `G2PRegisterChangeRequestService` registered ahead of the platform's; `approve_submission` and `approve_change_request` raise `AWE_APPROVAL_REQUIRED` | no role, the administrator included, approves a submission or a change request directly; only the approval task decides. The workflow paths (`approve_submission_with_session`, `approve_change_request_from_awe_webhook`, `_approve_change_request_core`) stay open | the platform exposes two staff endpoints that write to the register on one user's say-so, and every register change must go through the two-stage approval | supported pattern; same guard as the other OAN registries |
| D4 | `register_domain/services/g2p_register_domain_service_da.py` | `G2PRegisterDomainService` subclass registered through `G2PRegisterDomainFactory` (the platform's own extension point) | DA validation (Fayda FAN, phones, email, EC dates, one DA per Fayda, flattened geo names/codes) | normal extension code | supported hook; nothing to re-check beyond the tests |
| D5 | `ingestion_pipeline/enricher_services/` | `G2PPayloadEnricherInterface` (the platform's own extension point) | Excel/CSV rows and DA Services messages → DA fields | normal extension code | supported hook |

## 3. Platform internals read without wrapping (break only if the platform renames them)

| # | Where | What is used | Why |
|---|---|---|---|
| R1 | `ingestion_pipeline/enricher_services/code_lists.py`, `master_data_api.py` | `G2PAttributeValueValidator.field_map_from_ui_schema` (platform helper, public classmethod) and the Master Data API `/attributes/get_attribute_values` with the worker's client credentials (the platform chart's `*_MASTER_DATA_API_URL` / `_TOKEN_URL` / `_CLIENT_ID` / `_CLIENT_SECRET`) | the list each dropdown uses and its values, so imports accept exactly what the form accepts |
| R2 | `ingestion_pipeline/enricher_services/g2p_da_enricher_services.py` `_MasterDataGeo`, `master_data_api.py` | Master Data API `/geo/get_all_geo_levels` and `/geo/get_geo_level_values` (one call per level, cached, as the platform's own Master Data client does) | Kebele lookup by name or id for imports and DA Services pushes; the platform's geo service looks units up by id only. No pod reads the Master Data database |
| R3 | `register_domain/services/required_fields.py` | model `G2PRegisterSection.section_ui_schema` and the widget keys `widget-required`, `widget-label`, `widget-data-path` | required fields from the metadata (single source for the UI and the server) |
| R4 | `staff_api/da_ingest_status_controller.py`, `register_domain/services/push_status.py`, `exceptions.py` | ingestion tables `incoming_raw_data`, `incoming_classified_data`, `incoming_enriched_transformed_data`, `g2p_intake_form_submissions` read by SQL; staff API `RequestResponseHelper` and `iam_core` `require_permissions` | staff API `POST /da/get_push_status` and `/da/search_exceptions` for DA Services (permission `incomingMessage:view`) |
| R5 | `temporary_platform_overrides.py`, `import_approval_workflow.py` | `openg2p_registry_core.config.Settings` prefixes (`REGISTRY_STAFF_PORTAL_API_`, `REGISTRY_PARTNER_API_`, `REGISTRY_CELERY_WORKERS_`) and rc.557 setting names (`..._DCI_ALLOWED_SEARCH_FIELDS`, `..._VALIDATE_ATTRIBUTE_VALUES`, `..._AWE_*`, `..._MASTER_DATA_*`) | configuration; rc.544 → rc.557 already renamed one of them (`DCI_EXPRESSION_ALLOWED_FIELDS`) |
| R6 | `meta_data/`, `awe_meta_data/` seeds | platform tables and the register-metadata JSON shapes (`widget-data-source` type `api` / service `attributes`, `filter_schema`, `search_result_schema`), AWE tables `approval_policy` / `approval_stage` / `approver_rule` | configuration; every INSERT has `ON CONFLICT` so a re-seed on a new platform is safe |
| R7 | `ui/staff-ui/` | upstream staff-ui pinned by commit in `deps.json`; `overrides/` adds OAN's widgets and metadata keys (section 3b) | Known platform-UI issue, not fixed here: Next on a section with nothing entered makes no request but shows "Saved"; the server refuses the submit |

## 3b. Staff UI widgets and metadata keys of OAN's own (deviations to accept)

The upstream staff UI renders a widget by its `widget` type from its registry
and reads the standard `widget-*` keys. Where the DA form needs something the
platform has no widget or key for, `ui/staff-ui/overrides/src/oan/widgets/`
registers one of OAN's own (`register.ts`), and the metadata carries a key of
OAN's own. The API reads the same keys, so a rule holds whatever client sends
the data. Each row is a deviation from the stock platform, listed here so it
can be accepted or replaced.

| # | Widget / key | Where | What it does | Why the stock platform is not enough | Upstream candidate |
|---|---|---|---|---|---|
| U1 | widget `oan-reports-to`, keys `oan-lookup`, `oan-reports-to-rank`, `oan-optional-keys` | `ReportsToWidget.tsx`, `85_position_and_reporting.sql`, `97c_designation_location_reporting.sql`; API `_validate_reports_to`, `_validate_reports_to_reason`, `reporting_line.py`, `required_fields.py` | "Reports to": pick a person from a paged, searchable list of the register (10 a page, filter by position), with their name and position shown; on the DA form only the active people of a higher designation in the same Kebele, Woreda or Zone at their own level, and a person chosen before who no longer fits is cleared when the designation or location changes. "Show people from other places" drops the place; a person of another place needs a reason, written through the object data path `{value, reason}` (`reports_to`, `reports_to_reason`); `oan-optional-keys: ["reason"]` keeps the reason out of the widget's required | `register-lookup` / `parent-lookup` link a child register to its parent and show no position filter or person details | a register-lookup with search, a filter and display fields |
| U2 | widget `oan-select-by-right`, keys `oan-value-rights`, `oan-change-roles` | `SelectByRightWidget.tsx`, `position_rights.py` | a select offering some values only to users with a permission | the stock select has no per-value permission | permissions on select options. Both keys are off in the metadata today (85 header) |
| U3 | widget type `geo-hierarchy` registered over upstream's, key `oan-location-depth` | `GeoByPositionWidget.tsx`, `95_work_location.sql` (the widget sits in the designation section since `97c_designation_location_reporting.sql`); API `location_depth.py`, `required_fields.py` | Work location down to the level the position needs (Kebele / Woreda / none), clearing what a new position does not take | the stock geo widget has no "down to level" option, and its show / hide / require rules keep only the last of several, so a rule over more than one value cannot be written | a "lowest level" option on the geo widget, and rules that combine |
| U4 | U3's way of hiding the levels | `GeoByPositionWidget.tsx` | the boxes below the position's level are hidden with CSS (`nth-child` under `.GeoHierarchyWidget`) and the required star is added with CSS | the stock widget renders every level and is either required to the last level or not required at all | goes with U3; breaks if upstream changes the widget's markup (re-check on upgrade) |
| U5 | widget `oan-file-list-cell`, key `oan-file-rules`; `dialog-table` registered over upstream's | `FileListCellWidget.tsx`, `RecordFilesTableWidget.tsx`, `80_qualification_list.sql`; API `g2p_register_domain_service_qualification.py` | several certificates in one table cell, with type and size limits, listed with a View button | the table's popup drops `widget-data-options` for its cells, and a cell holds one file | file limits on table cells |
| U6 | `header-section` registered over upstream's, `widget-variant: oan-profile-photo` | `ProfilePhotoWidget.tsx`, `60_profile_photo.sql` | the profile photo with its upload rules | upstream uploads a section's photo only for `header-section` | a photo widget |
| U7 | key `oan-optional-on-import` | `required_fields.py` | a field required on the form, optional in a file import or a push | the metadata has one required flag for every channel | not used by DA today |
| U8 | `parent-lookup` registered over upstream's; `RecordFilesTableWidget` hands the table the file column as `parent-lookup` with `widget-variant: oan-file-list-cell`; key `nameMaxLength` in `oan-file-rules` | `register.ts`, `RecordFilesTableWidget.tsx`, `FileNamesCell.tsx`, `FileListCellWidget.tsx`; API `check_title` | each certificate has a name (`title`, required for a new file); the Education table shows the names instead of "Attached" | the table draws a cell as text except a select or a `parent-lookup`, so only a `parent-lookup` cell can be our widget. The variant is told apart by the widget id: the dialog field is `…-dlg-<n>-…`, a table cell `…-view-row-…` and reads the row's value from `widget-data-default` (DialogTableWidget at the pinned commit). Every other `parent-lookup` is upstream's | a cell widget per column in the table; breaks quietly if upstream changes these ids (re-check on upgrade) |

On every platform version bump, open the DA form and check U1 to U6 and U8 (the
re-check list in section 4, step 4).

## 4. Re-check on upgrade

1. Bump `RP_VERSION` (Dockerfiles, `Jenkinsfile`, `ci/deploy/oan-chart.json` after the oan-helm chart release), build the images.
2. In each image run the extension tests: `python -m pytest /app/da-extension/tests` (staff-api runs all; partner-api `test_temporary_platform_overrides.py`, `test_push_status.py`, `test_code_lists.py`; worker `test_temporary_platform_overrides.py`, `test_awe_service_token.py`, `test_import_approval_workflow.py`, `test_direct_approval.py`, `test_import_enricher.py`, `test_da_services_enricher.py`, `test_code_lists.py`). A missing anchor fails or skips there.
3. Start the stack and read the start-up logs: each `install_*` logs once.
4. Re-run the validation list in `pr8-validation-da.md` (form → two-stage approval → DA-ID; change request; search filters; partner push; DCI; import; UI).
5. For every entry in section 1, check the platform's release notes: if the bug is fixed, delete the override and its test.
