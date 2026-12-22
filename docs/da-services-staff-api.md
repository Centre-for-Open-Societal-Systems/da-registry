# DA Services ↔ DA Registry: staff API

For the DA Services (Frappe) team. How DA Services lets a signed-in person add
one DA through a form, approve or reject it, and search and view DAs, using the
registry's **staff API**.

The partner API (bulk import and push status) is in
[da-services-api-contract.md](da-services-api-contract.md). The difference:

| | Partner API | Staff API (this document) |
|---|---|---|
| Who calls | The DA Services system | A person, through the Frappe backend |
| Auth | Partner signature | The person's Keycloak token |
| Used for | Bulk import, push status, DCI search | Single DA form, approval, search and view |
| Approval | Two-level approval in the registry (stage 1, stage 2), same as the form | Two-level approval in the registry |
| Recorded as | `system` / partner | The person's name |

Every call below was run end to end against the local stack on
registry-platform `1.2.2-rc.557`; the JSON is taken from those runs and trimmed.

| | Local stack | Deployment |
|---|---|---|
| Staff API | `http://localhost:8101` | TODO(devops) |
| Master Data API (Kebele picker) | `http://localhost:8142` | TODO(devops) |
| Keycloak | `http://localhost:8090`, realm `staff` | Common Keycloak (to be confirmed) |

---

## 1. Calling the staff API

### Token

Every call carries the signed-in person's Keycloak access token:
`Authorization: Bearer <token>`. The registry reads the person's name, roles
and (later) Woreda scope from it. DA Services should obtain this token when the
user signs in through Keycloak and pass it through; it must come from the same
realm the registry trusts.

For local testing only, a token can be fetched with the password grant:

```
POST http://localhost:8090/realms/staff/protocol/openid-connect/token
Content-Type: application/x-www-form-urlencoded

grant_type=password&client_id=iam-staff-portal&client_secret=dev-iam-staff-secret&username=admin&password=admin
```

Local users: `admin / admin` (staff admin, can approve), `staff / staff`.

### CSRF

The staff API checks a double-submit CSRF token on every POST. Send any random
value both as a header and as a cookie with the same name:

```
X-CSRF-Token: 4c1f0e9a7b2d4e65a0c3b8f1d2e7a6c9
Cookie: X-CSRF-Token=4c1f0e9a7b2d4e65a0c3b8f1d2e7a6c9
```

A missing or mismatched pair answers `G2P-AUT-403 Forbidden. CSRF token missing or invalid.`

### Request and response envelope

All calls are `POST` with this body:

```json
{
  "request_header": {
    "request_id": "6b0f2c…",
    "request_timestamp": "2026-10-13T09:00:00",
    "sender_app_mnemonic": "da-services",
    "sender_app_url": "https://da-services.example"
  },
  "request_body": {
    "request_payload": { "…": "call-specific" },
    "pagination_request": {"current_page": 1, "page_size": 20, "search_text": "", "sort_by": "", "filter_by": ""}
  }
}
```

`pagination_request` is only needed on list and search calls. Every response:

```json
{
  "response_header": {"request_id": "6b0f2c…", "response_status": "SUCCESS",
                      "response_error_code": "", "response_error_message": "", "response_timestamp": "…"},
  "response_body": {"pagination_response": {"number_of_items": 1, "number_of_pages": 1},
                    "response_payload": { "…": "call-specific" }}
}
```

Check `response_header.response_status`, not only the HTTP code: a rejected
field comes back as HTTP 200 with `"response_status": "ERROR"` and the reason,
for example `REQ-VAL-001 Fayda ID (FAN) must be exactly 16 digits`.

### Fixed ids

| Name | Value |
|---|---|
| `register_id` (DA register) | `6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90` |
| `form_id` (DA intake form) | `6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f91` |

---

## 2. Single DA form

```
render_intake_form → save_intake_form_submission (one call per section) → finalize_intake_form_submission
```

### 2.1 Get the form layout

```
POST /intake-form-metadata/render_intake_form
request_payload: {"form_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f91"}
```

The response lists `tabs[].sections[]`; each section has a `section_id` and a
`section_ui_schema` with its widgets (`widget-id` = field name,
`widget-required`, `widget-readonly`, and for drop-downs
`widget-data-source.options`). Draw the form from it, so a field added in the
registry shows up without a Frappe change. Two exceptions (from 10 Dec 2026):

- A widget of type `oan-sub-heading` (`heading_designation`,
  `heading_work_location`, `heading_reporting` in `da_service_section_02`) is
  a text-only heading. It has no `widget-data-path` and no value: show its
  `widget-label`, send nothing for it.
- The `widget-data-path` of `reports_to` is an object,
  `{"value": "<register>.reports_to", "reason": "<register>.reports_to_reason"}`,
  not a string: `value` is `reports_to` and `reason` is `reports_to_reason`,
  which has no widget of its own (§2.3c).

Today the DA form has five sections, in this order:

| `section_id` | Fields (required in **bold**) |
|---|---|
| `da_identity_section_01` | `prefix` (goes with `gender`: `MR` with `Male`; `MRS`, `MS`, `MISS` with `Female`; `DR` or none with any), **`first_name`** (Name), **`middle_name`** (Father's name), **`last_name`** (Grandfather's name, required from 16 Dec 2026), each up to 100 characters, **`foundational_id`** (Fayda FAN, 16 digits; spaces and dashes are removed), **`gender`**, `marital_status` (`MARRIED` while the DA has a `REL_SPOUSE` dependent), **`birth_date`** (`YYYY-MM-DD`, before `joined_date`; the registry fills `birth_month_ec` and `birth_year_ec` from it), or `birth_month_ec` (1–13) and **`birth_year_ec`** (EC, not in the future) when only those are known |
| `da_contact_section_04` | **`mobile_number`**, `telegram_number`, `alternate_number`, **`email`**, `address_line_1` (home address, one line, up to 200 characters) |
| `da_service_section_02` | Designation, location and reporting, one under the other: **`position`**, `specialisation`, `joined_date`; then the Work location, **`da_geo_hierarchy`**: Region / Zone / Woreda / Kebele, saved as `geo_lowest_level_value_id` + `geo_code_hierarchy_json`; then `reports_to` and `reports_to_reason` (§2.3c). How far down depends on the position: to the Kebele for `DEVELOPMENT_AGENT` and `SENIOR_DA`, to the Woreda for `SUPERVISOR` (`geo_lowest_level_value_id` is then the Woreda's id), to the Zone for `EXECUTIVE_OFFICER` (then the Zone's id), none for `ADMIN` and `COMMUNICATION_OFFICER`. The rule is the widget's `oan-location-depth`. A deeper value is cut back to the position's level and a location for a position that has none is emptied; a location that stops above the level is refused ("Work location: choose the Kebele"). Until 10 Dec 2026 the Work location was a section of its own, `da_location_section_03`; the upgrade moves its change requests (pending ones too) and history to this section |
| `da_qualification_section_05` | Education: a **list**; at least one record for a development agent and a senior DA (§2.3b) |
| `da_dependent_section_06` | Family members / dependents: a list, may be empty, with at most one Father and one Mother, and a Spouse only for a married DA (§2.3b) |

Drop-down codes (send the code, not the label):

The coded fields take a `value_id` of the Master Data list the widget
declares (§2.2b); read the lists from Master Data rather than copying them.
As seeded today:

| Field | Master Data list | Values today |
|---|---|---|
| `prefix` | `PREFIX` | `MR`, `MRS`, `MISS`, `MS`, `DR` |
| `gender` | `GENDER` | `Male`, `Female`, `OTHER`, `UNKNOWN` (the Gen1 codes since openg2p-data PR #94; the old `MALE` and `FEMALE` are still accepted and stored as `Male` and `Female`) |
| `marital_status` | `DA_MARITAL_STATUS` | `SINGLE`, `MARRIED`, `WIDOWED`, `DIVORCED`, `SEPARATED` (optional; there is no `UNKNOWN`: leave it empty) |
| `education_level` | `DA_EDUCATION_LEVEL` | `CERTIFICATE`, `DIPLOMA`, `DEGREE`, `MASTERS` |
| `specialisation` | `DA_SPECIALISATION` | `CROP_PRODUCTION`, `LIVESTOCK`, `NATURAL_RESOURCES`, `AGRONOMY`, `HORTICULTURE`, `OTHER` |
| `position` | `DA_POSITION` | `DEVELOPMENT_AGENT`, `SENIOR_DA`, `SUPERVISOR`, `COMMUNICATION_OFFICER`, `EXECUTIVE_OFFICER`, `ADMIN` |
| `relationship` (dependents) | `DA_RELATIONSHIP` | `REL_SPOUSE`, `REL_SON`, `REL_DAUGHTER`, `REL_FATHER`, `REL_MOTHER`, `REL_BROTHER`, `REL_SISTER`, `REL_OTHER` |

A value that is not in the list answers `response_status: ERROR` with
`record 0: position='X' is not a value of DA_POSITION (permitted: ...)`.

Phone numbers are Ethiopian (`0911234567` or `+251911234567`).

### 2.2 The Kebele picker

The location values come from the Master Data API (same token and CSRF pair):

```
POST /geo/get_all_geo_levels        request_payload: {}
POST /geo/get_geo_level_values      request_payload: {"level_id": "level-region", "parent_level_value_id": ""}
```

Call `get_geo_level_values` level by level (`level-region` → `level-zone` →
`level-woreda` → `level-kebele`), passing the chosen value as
`parent_level_value_id`. Save the chosen chain like this:

```json
{
  "geo_lowest_level_value_id": "kebele-ET010101101001",
  "geo_code_hierarchy_json": {
    "lowest_level_value_id": "kebele-ET010101101001",
    "hierarchy": [
      {"level": "region", "level_id": "level-region", "level_mnemonic": "region", "level_value_id": "region-ET01",            "level_value_mnemonic": "Tigray"},
      {"level": "zone",   "level_id": "level-zone",   "level_mnemonic": "zone",   "level_value_id": "zone-ET0101",           "level_value_mnemonic": "North Western"},
      {"level": "woreda", "level_id": "level-woreda", "level_mnemonic": "woreda", "level_value_id": "woreda-ET010101",       "level_value_mnemonic": "Tahtay Adiyabo"},
      {"level": "kebele", "level_id": "level-kebele", "level_mnemonic": "kebele", "level_value_id": "kebele-ET010101101001", "level_value_mnemonic": "Adi Hageray"}
    ]
  }
}
```

### 2.2b Dropdown values (code lists)

Every dropdown on the form reads Master Data too, same token and CSRF pair.
The lists live in the openg2p-data country pack (`ETH-OAN`), nothing is
hardcoded in the registry; a value is added or renamed there, never in code.

```
POST /attributes/get_attribute_values
request_payload: {"attribute_id": "DA_SPECIALISATION"}
pagination_request: {"current_page": 1, "page_size": 500, "search_text": "", "sort_by": "", "filter_by": ""}
```

| Form field (saved as) | `attribute_id` |
|---|---|
| `prefix` | `PREFIX` |
| `gender` | `GENDER` |
| `marital_status` | `DA_MARITAL_STATUS` |
| `education_level` (qualification) | `DA_EDUCATION_LEVEL` |
| `specialisation` | `DA_SPECIALISATION` |
| `position` | `DA_POSITION` |
| `source` | `DA_SOURCE` |

Each item has `value_id` (what you save), `value_display` (what you show) and
`sort_order`. Fetch the lists once per session; they change only through a
Master Data change request.

### 2.3 Save each section

```
POST /intake-form-data/save_intake_form_submission
```

The first call creates the submission and the DA record:

```json
{
  "submission_id": null,
  "section_id": "da_identity_section_01",
  "section_register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "form_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f91",
  "register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "section_payload": [{
    "edit_action": "ADD", "internal_record_id": "", "link_internal_record_id": "",
    "prefix": "DR", "first_name": "Selam", "middle_name": "Tesfaye", "last_name": "Gebru",
    "foundational_id": "9311889065919921", "gender": "Female", "marital_status": "MARRIED",
    "birth_month_ec": 4, "birth_year_ec": 1987
  }]
}
```

Response (trimmed): keep `submission_id` and the record's `internal_record_id`.

```json
{
  "submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8",
  "application_reference": "2026OCT13-12690-5460",
  "draft_status": "DRAFT", "approval_status": "PENDING",
  "submission_source": "STAFF_PORTAL", "created_by": "Staff Admin",
  "section_payloads": [{"section_id": "da_identity_section_01",
    "records": [{"internal_record_id": "0cafd44c-bf23-4d4b-aad2-67d4672f5456", "functional_record_id": null, "…": "…"}]}]
}
```

**Every following section updates the same record**: pass the
`submission_id`, `"edit_action": "UPDATE"` and that `internal_record_id`.
Sending `ADD` again creates a second, empty DA record in the submission.

```json
{
  "submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8",
  "section_id": "da_contact_section_04",
  "section_register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "form_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f91",
  "register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "section_payload": [{
    "edit_action": "UPDATE", "internal_record_id": "0cafd44c-bf23-4d4b-aad2-67d4672f5456", "link_internal_record_id": "",
    "mobile_number": "0913919921", "email": "selam.9921@example.org"
  }]
}
```

Each save validates its section and answers `ERROR` with the reason if a
field is wrong, so errors can be shown next to the section the user just filled.

The identity section is also refused when the Fayda ID already belongs to
another DA, so the user learns it before the form goes to approval:

```
REQ-VAL-001  Fayda ID 9311860312139936 is already registered as DA-9298471467.
REQ-VAL-001  Fayda ID 9311412345678901 is already in submission 2026OCT05-091557.
```

Saving the same submission again with its own Fayda ID is fine.

The contact section is refused in the same way when the email or the phone
number already belongs to another active DA or staff member, to a submission
waiting for approval, or to a change request waiting for approval (one email
and one phone number per person, across the DA and the Staff registers).
Phone numbers are compared by their nine national digits, so `0911234567`,
`+251911234567` and `911234567` are one number; the Telegram and the alternate
number are not compared. The reason names the field, not the value:

```
REQ-VAL-001  This phone number is already registered as STAFF-1234567890. Two people cannot share a phone number: enter this person's own number.
REQ-VAL-001  This email is already in submission 2026DEC04-13332-6706, which is waiting for a decision.
```

What a save checks (all answer HTTP 200 with `response_status: ERROR` and the
reason in `response_error_message`):

- A **new** record (`edit_action: ADD`) must carry every required field of
  that section; a required field left out or blank answers
  `Required: Name, Father Name, ...` (the labels of the section's `*` fields,
  from the form metadata). An `UPDATE` may carry only the fields that change;
  a required field sent blank is still refused.
- Formats: Fayda ID 16 digits and not already registered, Ethiopian phone
  numbers, email, month 1–13, year not in the future.
- Email and phone number not already another person's (above).
- Coded fields must hold a Master Data value (§2.2b).

### 2.3b Education records and dependents (lists)

These two sections are lists: each record is a row of its own register, linked
to the person. A development agent and a senior DA have **at least one**
education record; for the other positions it is optional. Anyone may have any
number of dependents (none is fine). Save each record with the section's own
register id as `section_register_id` and the person's `internal_record_id` as
`link_internal_record_id`:

| `section_id` | `section_register_id` | Fields (required in **bold**) |
|---|---|---|
| `da_qualification_section_05` | `6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fa0` | **`education_level`**, **`passout_year`** (Ethiopian calendar year, 1950 to this year), `certificates` (up to 3 files, 2 MB each, each with a name: `title`) |
| `da_dependent_section_06` | `6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fb0` | **`member_name`** (one box, full name, up to 100 characters), **`relationship`** (`DA_RELATIONSHIP`; at most one `REL_FATHER` and one `REL_MOTHER` per DA; `REL_SPOUSE` only when the DA's `marital_status` is `MARRIED`), `date_of_birth` (`YYYY-MM-DD`, not in the future) |

```json
{
  "submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8",
  "section_id": "da_qualification_section_05",
  "section_register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fa0",
  "form_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f91",
  "register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "section_payload": [{
    "edit_action": "ADD", "internal_record_id": "",
    "link_internal_record_id": "0cafd44c-bf23-4d4b-aad2-67d4672f5456",
    "education_level": "DEGREE", "passout_year": 2008
  }]
}
```

Send one record per item in `section_payload`; `UPDATE` with the record's own
`internal_record_id` changes one, `DELETE` removes it. A save of a list section
replaces the submission's list for that section: a saved record left out of
`section_payload` is deleted, so send the whole list.

**Certificates** of a record are a list of at most three files. Each file has a
name, `title` ("BSc degree certificate"), up to 100 characters; names need not
differ. A new file goes inline as `{"__type": "File", "name": "degree.pdf",
"type": "application/pdf", "size": 12345, "lastModified": 0, "data": "<base64>",
"title": "BSc degree certificate"}`; the registry stores it (PDF, JPG, PNG or
WebP, up to 2 MB) and keeps `[{"document_id": "...", "name": "degree.pdf",
"title": "BSc degree certificate"}]`. `name` stays the file's own name (its type
is read from it). A file uploaded first with `/documents/upload_documents` and
sent as `{"document_id", "name", "title"}` must exist and passes the same type
and size check. To keep a saved file send it back as it was read; a new `title`
on it renames it. The registry keeps the file and its name only: a
certificate's issuer, dates and verification stay in DA Services, so send a
certificate only once DA Services has verified it.

Changed on 10 Dec 2026: `title` is **required** for each new file, inline or by
a `document_id` the record does not carry yet. Without it, or with more than
100 characters, the save or change request answers `response_status: ERROR`
with `Certificates & documents: enter a name for degree.pdf, for example BSc
degree certificate.` A file saved before this date may have no `title`; sent
back as it was read it is accepted.

**Dependents** have no status in the registry; send one once DA Services has
approved it. A DA has at most one Father (`REL_FATHER`) and one Mother
(`REL_MOTHER`). A save or change request that would give a second one answers
`response_status: ERROR` with `Family members / dependents: a development agent
can have only one Father. Edit the Father already in the list instead of adding
another.` To replace a parent, send an `UPDATE` of the saved record, or a
`DELETE` of it and an `ADD` in the same change request.

A Spouse (`REL_SPOUSE`) is accepted only when the DA's `marital_status` is
`MARRIED`; otherwise the save, the submit or the change request answers
`Family members / dependents: a Spouse can be added only when the marital
status is Married (it is Single). Set the marital status in the personal
details first, or choose another relationship.` The other way round, a
`marital_status` other than `MARRIED` (or none) while the DA has a Spouse
answers `Marital status: the family members / dependents list has a Spouse, so
the marital status must be Married. Remove the Spouse from the list first.` So
set Married before adding a Spouse, and remove the Spouse before changing the
status. A DA saved with a Spouse and another status before this rule is not
blocked from other changes.

**Photo**: upload the image first (`POST /documents/upload_documents`, bucket
`documents`; PNG, JPG or WEBP up to 5 MB) and send the returned `document_id`
as `record_image_document_id` on `da_identity_section_01` (a save or a change
request). `null` removes the photo. Reads return a short-lived link in
`record_image_url`.

**The record's one-value fields** `education_level` and `passout_year` still
exist (search, filters, DA Services reads). The registry fills them from the
person's main education record: the one with the latest passout year. A file
import or a push that sends one of each creates the first education record
from them.

An education record no longer carries `position`, `specialisation` or
`joined_date`: a person holds one position, so they are fields of the record
itself (§2.3c). Until 17 Nov 2026 they were sent with each education record.

### 2.3c Designation, location and reporting

One entry per person, saved on `da_service_section_02` with the DA register's
own id as `section_register_id` (like the contact section). The section holds
the Work location too (`geo_lowest_level_value_id`, `geo_code_hierarchy_json`,
§2.1): a change of designation and the location it needs go in one request.

| Field | Rule |
|---|---|
| **`position`** | A `DA_POSITION` code. Required. |
| `specialisation` | A `DA_SPECIALISATION` code. **Required** when the position is `DEVELOPMENT_AGENT` or `SENIOR_DA`. For any other position the form hides it and the registry empties it. |
| `joined_date` | `YYYY-MM-DD`, not in the future, after the date of birth (by day with `birth_date`, else by Ethiopian month, or year when only `birth_year_ec` is known). A change of either date alone is checked against the stored other one. Optional. |
| `reports_to` | The DA-ID of the person this one reports to, for example `DA-4071727521`. **Required** for every position but `ADMIN`, on a form, in a file import and in a push: a file row or a push without it, or with a DA-ID no one has, is refused and stays in the exceptions list (§4 of the push contract); it does not go to approval. For `ADMIN` the registry empties it. |
| `reports_to_reason` | Why the person reported to works in another place, for example `Woreda supervisor on leave`. Up to 200 characters, trimmed; blank is none. Stored only when it is needed: it is emptied when `reports_to` is empty or the person reported to works in this person's place. Only from the form or a registry staff user's change request on `da_service_section_02`; a file import and a push cannot send it, and DA Services must not send it (self-service included, `rbac-registry-roles.md` §6). See "Someone in another place" below. |

**Who may give a position.** For now any position may be given and changed
through the form, a file import or a push. Rules that keep the positions above
Senior DA to an administrator, and keep a development agent from changing their
own position, exist and will be switched on later
(`docs/rbac-registry-roles.md` section 6). In self-service for a development
agent, do not send `position` or `reports_to` already now.

`reports_to` must be the DA-ID exactly as the register has it, of an **active**
record, and not the person's own:

- `Reports to: no one in the register has the ID DA-0000000000. Choose the person from the list.`
- `Reports to: DA-… is no longer active in the register. Choose another person.`
- `Reports to: a person cannot report to themselves. Choose another person.`

**Who may be reported to** (`oan-reports-to-rank` on the `reports_to` widget,
from 10 Dec 2026). A person of a higher designation, ranked from the lowest:
`DEVELOPMENT_AGENT` < `SENIOR_DA` < `SUPERVISOR` < `EXECUTIVE_OFFICER` =
`COMMUNICATION_OFFICER` < `ADMIN`. A development agent may report to anyone
above; an executive officer or a communication officer to `ADMIN` only. And
in the same place at that person's own level: a senior DA or a supervisor in
the same Woreda (a senior DA works in one Kebele and is reported to from the
whole Woreda), an executive officer in the same Zone, compared
by the Master Data ids in `geo_code_hierarchy_json`; `ADMIN` and
`COMMUNICATION_OFFICER` anywhere. Checked on a save, a change request, a file
import, a push and on submit, when `reports_to`, `position` or the location is
new or changed, and again when a change request is approved (§5); a link stored
before that breaks the rule is not refused until one of them changes:

- `Reports to: DA-… does not hold a designation above this person's. Choose a person of a higher designation.`
- `Reports to: DA-… works in another Woreda. Choose a person of this Woreda.` (Woreda for a senior DA or a
  supervisor, Zone for an executive officer; from the form it goes on `Or, to keep this person, give the reason
  they are in another place.`)
- `Reports to: choose this person's Work location first, down to the Woreda.`

**Someone in another place** (from 10 Dec 2026). On the form, a person may
report to someone of a higher designation who works in another place, with the
reason in `reports_to_reason`: in the "Reports to" popup, "Show people from
other places" lists the people above this one in every place; a person chosen
who does not work in this one's place needs a "Reason" (shown under their name
and designation, and on the record page as "Other place: <reason>"). With a
reason, the place is not checked; the designation still is. Choosing a person
of this place, or none, clears the reason on the form; a reason sent for a
person of this place, or with no `reports_to`, is not stored. A stored reason
counts for the person it was given for only: a change request with a new
`reports_to` and no `reports_to_reason` is checked for the place. The reason is
a field of `da_service_section_02` (the widget's data path is
`{"value": "<register>.reports_to", "reason": "<register>.reports_to_reason"}`),
so a registry staff user's change request on that section may carry it. DA
Services must not send it, also not on a self-service change request
(`rbac-registry-roles.md` §6). A file import and a DA Services push cannot carry
it (their template and fields do not name it). While a push keeps the same
`reports_to`, the reason already approved for that person still counts, so the
place is not checked; a push with another `reports_to` empties it and is checked
for the place.

- `Reports to, reason for another place: too long. Enter 200 characters or fewer.`

The registry stores the DA-ID only. To show the person's name and position,
look the DA-ID up (§4): `search_text` = the DA-ID, take the item whose
`functional_record_id` is that DA-ID; its `record_name` is the name and its
`display_fields` hold the position code. To list the people someone may
report to, use the same search once per level, for example for a development
agent's supervisors: `"filter_by": "{\"position\": {\"in\": [\"SUPERVISOR\"]}, \"woreda_code\": {\"eq\": \"ET010101\"}, \"record_status\": {\"eq\": \"ACTIVE\"}}"`
(`<level>_code` is the code of the person's own location at that level: the
part of its Master Data id after the first `-`). The level is the one the
person reported to is matched at, not where they work: `woreda_code` for
`SENIOR_DA` and `SUPERVISOR`, `zone_code` for `EXECUTIVE_OFFICER`. For `ADMIN`
and `COMMUNICATION_OFFICER` leave the location out.

### 2.4 Submit for approval

```
POST /intake-form-data/finalize_intake_form_submission
request_payload: {"submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8"}
```

The submission becomes `draft_status: FINAL`, `approval_status: PENDING`, and
the registry opens an approval request (`awe_request_id`). There is no DA-ID yet.

A submission with a section missing, or a required field still empty in any
section, is refused: `Cannot submit for approval. Required: Phone Number,
Email, Region / Zone / Woreda / Kebele` (whatever is missing). A submission
of a development agent or a senior DA with no education record is refused with
`Education: add at least one row`. Save every section first.

The email and the phone number are asked again here, because a draft does not
hold them: of two drafts with one value, the first submitted goes on and the
second is refused with `Cannot submit for approval. This phone number is
already in submission …` (or `This email …`).

To read a submission at any time:

```
POST /intake-form-data/get_intake_form_submission
request_payload: {"submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8"}
```

To list submissions (for example the "My submissions" screen):

```
POST /intake-form-data/search_in_intake_form_submissions
request_payload: {"register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90", "form_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f91"}
pagination_request: {"current_page": 1, "page_size": 20, "search_text": "", "sort_by": "", "filter_by": ""}
```

---

## 3. Approval

Approval runs in the registry's approval engine (AWE). The Approve and Reject
buttons in DA Services call these endpoints with the approver's token; the
decision is recorded under the approver's name.

```
list_my_tasks → (show the submission and its duplicates) → claim_task → submit_task_decision
```

### 3.1 The approver's queue

```
POST /awe/list_my_tasks
request_payload: {"status": "open"}
```

```json
{"data": {"items": [{
  "id": "96b93006-db57-4792-a874-80509e4bd37e",
  "request_id": "86f86621-58dd-4817-b6c9-3cf2fc1fc96c",
  "stage_order": 1, "status": "open", "kind": "approver", "assignee": "admin",
  "artifact_type": "registry.intake_form",
  "context": {"record_name": "Selam Tesfaye Gebru", "intake_form_mnemonic": "DA Intake",
              "register_mnemonic": "DA", "submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8"},
  "created_at": "2026-10-13T03:31:36.035606Z"
}]}}
```

`context.submission_id` links the task to the submission: open it with
`get_intake_form_submission`. The tasks of one submission are also available
with `POST /awe/list_tasks_for_request` and `{"request_id": "<awe_request_id>"}`.

### 3.2 Show duplicates before approving

```
POST /intake-form-data/get_deduplication_intake_form_register_results
request_payload: {"submission_id": "385e2322-226d-49b4-8c11-e77ca017bcc8"}
```

An empty list means no match. A match looks like this:

```json
[{"internal_record_id": "089127e9-e914-4981-965c-89d0e7b3b5b8", "match_score": 100.0,
  "field_matches": {"foundational_id": {"incoming": "9311960214350002", "candidate": "9311960214350002",
                                         "similarity": 1.0, "match_type": "EXACT"}}}]
```

The same match can appear more than once; show each `internal_record_id` once.
Do not let an approver approve a 100% match on `foundational_id`: the registry
holds one active DA per Fayda ID, so that approval would never produce a DA.

### 3.3 Approve or reject

Claim the task, then submit the decision:

```
POST /awe/claim_task
request_payload: {"task_id": "96b93006-db57-4792-a874-80509e4bd37e"}

POST /awe/submit_task_decision
request_payload: {
  "task_id": "96b93006-db57-4792-a874-80509e4bd37e",
  "action": "approve",
  "comment": "Checked against the Fayda card",
  "artifact_id": "385e2322-226d-49b4-8c11-e77ca017bcc8",
  "artifact_type": "registry.intake_form",
  "current_stage": 1
}
```

`action` is `approve` or `reject`. A rejection needs a reason in `comment`:
without one it answers `Message: write why you reject this request. A
rejection needs a remark.` `current_stage` is the task's `stage_order`. There is no "send
back for changes" action; a rejected DA is entered again as a new submission.

`approve_intake_form_submission` (without AWE) is refused because the form
requires a verification step; use the task decision above.

### 3.4 After the decision

About 15–30 seconds after an approval the registry writes the DA to the
register and issues the DA-ID. For a few seconds the record can show a
placeholder `functional_record_id` starting with `TEMP-`; treat only a value
starting with `DA-` as the DA-ID. `get_intake_form_submission` then shows
`approval_status: APPROVED`, `approved_by` and
`register_ingest_process_status: PROCESSED`. Rely on `approval_status`; the
`awe_request_status_summary` field is not updated after the decision.

The DA keeps the same `internal_record_id` in the register, so fetch the DA-ID with:

```
POST /register-data/get_subject_record
request_payload: {"subject_register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
                  "subject_record_id": "0cafd44c-bf23-4d4b-aad2-67d4672f5456"}
```

```json
{"internal_record_id": "0cafd44c-bf23-4d4b-aad2-67d4672f5456",
 "functional_record_id": "DA-5187236562",
 "record_status": "ACTIVE", "record_name": "Selam Tesfaye Gebru",
 "foundational_id": "9311889065919921", "first_name": "Selam", "middle_name": "Tesfaye", "last_name": "Gebru",
 "prefix": "DR", "gender": "Female", "marital_status": "MARRIED", "birth_month_ec": 4, "birth_year_ec": 1987,
 "mobile_number": "0913919921", "email": "selam.9921@example.org",
 "education_level": "DEGREE", "specialisation": "CROP_PRODUCTION", "position": "DEVELOPMENT_AGENT",
 "joined_date": "2018-09-11", "source": "WEB_INTAKE",
 "geo_lowest_level_value_id": "kebele-ET010101101001",
 "last_approved_at": "2026-10-13T03:32:05.810553", "last_approved_by": "Staff Admin"}
```

The approval history (for an audit trail on the screen):

```
POST /awe/get_request_events
request_payload: {"request_id": "86f86621-58dd-4817-b6c9-3cf2fc1fc96c"}
```

returns events in order: `request_created`, `stage_started`,
`stage_completed` (with the `actor`), then `request_approved` or `request_rejected`.

---

## 4. Search and view DAs

```
POST /register-data/search_in_a_register
request_payload: {"register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90"}
pagination_request: {"current_page": 1, "page_size": 20, "search_text": "9311889065919921", "sort_by": "", "filter_by": ""}
```

`search_text` matches DA-ID, Fayda ID, names, phone and email; send `""` to
list all. It must be present, even when empty. Each item has
`internal_record_id`, `functional_record_id` (DA-ID), `foundational_id`,
`record_name`, `last_approved_at` and `display_fields` (DA-ID, Fayda ID, phone,
position, Woreda, Kebele); open one with `get_subject_record` (§3.4).

### 4.1 Filters (list a Woreda's DAs, sync changes)

`filter_by` is a JSON **string** of `{"<field>": {"<operator>": value}}`. Use
codes, not names: 23 Woreda names and 790 Kebele names repeat.

```
"filter_by": "{\"woreda_code\": {\"eq\": \"ET010101\"}}"
"filter_by": "{\"woreda_code\": {\"in\": [\"ET010101\", \"ET010102\"]}}"
"filter_by": "{\"kebele_code\": {\"eq\": \"ET010101101001\"}}"
"filter_by": "{\"geo_lowest_level_value_id\": {\"eq\": \"kebele-ET010101101001\"}}"
"filter_by": "{\"last_approved_at\": {\"gte\": \"2026-10-27\"}}"
"filter_by": "{\"woreda_code\": {\"eq\": \"ET010101\"}, \"last_approved_at\": {\"gte\": \"2026-10-27\"}}"
```

| Field | Operators | Value |
|---|---|---|
| `region_code`, `zone_code`, `woreda_code` | `eq`, `in` | Master Data P-code (`ET01`, `ET0101`, `ET010101`) |
| `kebele_code` | `eq`, `in` | Kebele code: its Master Data id without the `kebele-` prefix (`ET010101101001`); the same place as `geo_lowest_level_value_id` |
| `geo_lowest_level_value_id` | `eq`, `in` | Kebele id from the Kebele picker (§2.2) |
| `last_approved_at` | `gt`, `gte`, `lt`, `lte`, `between` | ISO date; **compared by day**, the time part is ignored |
| `record_status` | `eq`, `in` | `ACTIVE` (default when absent), `INACTIVE`, `ARCHIVED` |
| `first_name`, `foundational_id`, `mobile_number`, `region_name`, `woreda_name`, `kebele_name` | `eq`, `contains` | text |
| `education_level`, `specialisation`, `position`, `source` | `eq`, `in` | the dropdown codes |

Every record (`get_subject_record`, the list) carries the four codes
`region_code`, `zone_code`, `woreda_code` and `kebele_code`. Kebeles have no
P-code in Master Data, so `kebele_code` is the Kebele's id without its prefix.
Do not derive a Woreda from a Kebele code.

Two platform behaviours to code for:

- A field that is not in this list is **ignored, not rejected**: the call
  answers 200 with the unfiltered list (and a WARNING in the registry log), so
  a typo in a field name looks like "no filter". A value the platform cannot
  parse (for example a bad date) answers HTTP 200 with
  `response_header.response_status: "ERROR"`, `response_error_code: "REQ-VAL-000"`
  and the reason in `response_error_message`; always check `response_status`.
- `last_approved_at` is a day filter. For "changed since the last sync", pass
  the date of the last run and skip, on your side, the records whose
  `last_approved_at` (full timestamp in each item) you already have. Approval
  and change-request approval both update `last_approved_at`.

---

## 5. Profile edit (change requests)

A change to a registered DA (new phone number, transfer to another Kebele, a
corrected name) is a change request on one section of the DA record. It goes
through the same approval as a new DA, and the register changes only when it
is approved.

```
POST /change-requests/create_change_request
request_payload: {
  "register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "tab_id": "da_details_tab",
  "section_id": "da_contact_section_04",
  "section_register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "internal_record_id": "ca58485f-5496-487e-8bea-0daf7887fd73",
  "change_payload": [{"internal_record_id": "ca58485f-5496-487e-8bea-0daf7887fd73",
                      "edit_action": "UPDATE", "mobile_number": "0914000222"}]
}
```

`internal_record_id` is the DA's id in the register (§3.4). Send only the
fields that change, in the section they belong to (§2.1); a Kebele transfer
is `da_service_section_02` with a new `geo_lowest_level_value_id` and
`geo_code_hierarchy_json`, and is refused when the person reported to no longer
fits (§2.3c). The same field rules apply as on the form, including
the Fayda ID, email and phone number checks. A new email or phone number is
held by the change request while it waits for approval, and asked again when
it is applied. If someone else took it meanwhile, the change is not applied:
the approval decision itself still answers success and AWE shows the stage
approved, but the change request stays `PENDING` (read it with
get_change_request). The reason (`Cannot apply this change. This phone number
is already registered as …`) is kept only as the error of the registry's
processing of AWE's approval (AWE event log, staff API log). Close that change
request with `/change-requests/reject_change_request` (permission
changeRequest:approve), which frees the section and the value, then correct
the value with a new change request.

The same holds for "Reports to" on `da_service_section_02`: when the change
request is applied, the person reported to is checked again (designation and
place, §2.3c), for the same changes as on the save. If they no longer fit (for
example they moved or changed designation meanwhile), the change is not applied
and stays `PENDING`, with `Cannot apply this change. Reports to: …`. Reject it
and send a new one.

An education record or a dependent is a change request on its
list section (§2.3b): `section_id` and `section_register_id` of the list,
`internal_record_id` of the DA, and in `change_payload` the record with
`edit_action` `ADD` (with `link_internal_record_id` = the DA),
`UPDATE` or `DELETE` (with the record's own `internal_record_id`). A change
request that would give the DA a second Father or Mother, or a Spouse while
the DA is not Married, is refused (§2.3b). A change request of `marital_status`
away from `MARRIED` while the DA has a Spouse is refused too.

Response (trimmed):

```json
{"change_request_id": "9e68d3a3-8f56-496b-85c0-da4177ae3e6e", "approval_status": "PENDING",
 "awe_request_id": "e9c85237-00f2-401a-8bdf-44abe0b91a91", "record_name": "Selam Tesfaye Gebru",
 "section_id": "da_contact_section_04", "created_by": "Staff Admin"}
```

Only one pending change request is allowed per DA and section; a second one
answers `A pending change request already exists for this record and section`.

**Decide it in AWE**, exactly as in §3.3, with the change request as the artifact:

```
POST /awe/submit_task_decision
request_payload: {"task_id": "…", "action": "approve", "comment": "Phone confirmed with the DA",
                  "artifact_id": "9e68d3a3-8f56-496b-85c0-da4177ae3e6e",
                  "artifact_type": "registry.change_request", "current_stage": 1}
```

The task shows in `list_my_tasks` with `artifact_type: registry.change_request`.
On approval the register is updated within a few seconds; on rejection it
stays as it was. Read the result with:

```
POST /change-requests/get_change_request
request_payload: {"change_request_id": "9e68d3a3-8f56-496b-85c0-da4177ae3e6e"}
```

(`approval_status`: `PENDING`, `APPROVED` or `REJECTED`, with `approved_by`.)

Do not use `/change-requests/approve_change_request` or `reject_change_request`
directly: the registry refuses them (`AWE_APPROVAL_REQUIRED`); only the
approval task decides.

### 5.1 A DA editing their own profile

A Development Agent signs in to DA Services, not to the registry. DA Services
makes the calls above with its **service account** (client credentials, role
Data Editor), finds the DA by their DA-ID, and lets them change only their own
record and only the contact and designation sections. The steps, the
Keycloak client and what DA Services must enforce are in
`docs/rbac-registry-roles.md` section 5.

### 5.2 Making a DA inactive, and active again

A person who left, or a record made by mistake, is not deleted: the record is
made **Inactive**. It keeps its DA-ID and its history, leaves the default list,
search and export (§4.1, `record_status`), and its Keycloak account is disabled
within a few minutes, so the person can no longer sign in
(`docs/keycloak-users.md`). Made **Active** again, all of that is undone.

It is a change request on the record section, with the status and its reason
and nothing else:

```
POST /change-requests/create_change_request
request_payload: {
  "register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "tab_id": "da_details_tab",
  "section_id": "da_record_section_00",
  "section_register_id": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90",
  "internal_record_id": "ca58485f-5496-487e-8bea-0daf7887fd73",
  "change_payload": [{"internal_record_id": "ca58485f-5496-487e-8bea-0daf7887fd73", "edit_action": "UPDATE",
                      "record_status": "INACTIVE", "record_status_reason": "Left the service"}]
}
```

Like every other DA change it is applied without an approval in the registry:
approve it in DA Services first, then send it. The register changes within a
few seconds (`get_change_request` → `APPROVED`).

| Rule | Refusal (`REQ-VAL-001`) |
|---|---|
| `record_status` is `ACTIVE` or `INACTIVE`, written so | `Status: choose Active or Inactive.` |
| `INACTIVE` needs `record_status_reason`, up to 200 characters | `Status: write why this person is made inactive.` |
| No active person may still report to someone who is made inactive: give them another `reports_to` first (§2.3c) | `Status: 2 active people report to this person (DA-…, DA-…). Give them another person to report to first, then make this person inactive.` |
| `ACTIVE` again only while no one else holds the person's Fayda ID, email or phone number (they are free for a new person while the record is inactive) | `Cannot make this person active again. This email is already registered as DA-….` |
| The request carries the status and its reason only | `The record status section changes only the status and its reason; 'email' cannot be changed here.` |

An inactive person is not in the default list: find them with
`"filter_by": "{\"record_status\": {\"eq\": \"INACTIVE\"}}"` (§4.1), or keep their
`internal_record_id`; `get_subject_record` answers for either status. The same
checks run again when the change is applied.

---

## 6. Not covered yet

- **Approver roles and Woreda scope**: today only registry administrators get
  approval tasks. A Woreda approver role, with rows limited to the approver's
  Woreda, follows once the approver is confirmed.
- **Token**: DA Services signs users in through `oan_auth_service`; the
  registry accepts tokens from its Keycloak `staff` realm. How the two meet
  (shared Keycloak or token exchange) is still to be decided.
