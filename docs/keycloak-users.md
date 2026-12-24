# Keycloak accounts for the people in the DA register

Everyone in the DA register (development agents, supervisors, officers, the
administrator) signs in to DA Services with a Keycloak account. The registry
creates that account when a record is approved, so nobody is onboarded twice.
The code is `da-extension/src/openg2p_registry_da_extension/keycloak_users.py`;
it runs in the celery worker.

It is **off by default**. Nothing changes in Keycloak until
`DA_KEYCLOAK_USERS_ENABLED` is `true`.

## The Staff register

A person in the Staff register gets an account in the same way: when the
record is approved and has its Staff ID, with the same invite mail, retries and
table. Everything in this document holds for them, with these differences:

- It has its own switch, `STAFF_KEYCLOAK_USERS_ENABLED`, off by default. The two
  registers are switched on and off separately. Switching it on also creates
  (and mails) an account for every active staff record that is already there.
- The username is the Staff ID, for example `STAFF-1234567890`.
- The roles come from `STAFF_KEYCLOAK_ROLES`, never from `DA_KEYCLOAK_ROLES`:
  `EXECUTIVE_OFFICER` is a position of both registers and a different post in
  each. Without the setting the account is created with no role from the
  registry: the person can sign in, and an administrator gives the roles. Roles
  are given once, when the account is created or linked; setting them later does
  not reach the accounts already made.
- The attribute `da_record_id` holds the staff record's own id. An application
  that opens a DA record by it finds none for a staff member.
- A person whose email is on the Keycloak account of an earlier DA record (a
  development agent who became staff) is not given that account: the row fails
  with `already belongs to another record`, for an administrator to settle.

## What the registry creates

| Keycloak field | Value |
|---|---|
| Username | The DA-ID, for example `DA-4071727521`. Keycloak stores usernames in lower case; sign-in is not case sensitive. |
| First name | The record's name |
| Last name | Father's name and grandfather's name |
| Email | The record's email |
| Attribute `da_record_id` | The record's `internal_record_id`: the id the staff API opens and changes a record by (`get_subject_record`, change requests) |
| Roles | By position, from `DA_KEYCLOAK_ROLES` |
| Password | None. The registry never sets one, and no two accounts ever share one: the person sets their own through the invite mail. |

## The invite mail

Keycloak mails each account the registry has just created a link to set its
own password (Keycloak's "Update Your
Account" mail, action Update Password). The mail carries a link and no
password. The person opens the link, types a new password, and can then sign
in; the link works once, for `DA_KEYCLOAK_INVITE_LINK_SECONDS` (3 days by
default).

- The account has no password until then, so nobody can sign in before the
  link is used.
- Only an account created here is invited, and only once. An account Keycloak
  already had keeps its password and gets no mail, and so does every account
  made before the setting was switched on.
- A record without an email gets its account and no mail (`invite_status`
  `NO_EMAIL`); set the password in Keycloak for that person.
- The link goes to whoever reads the record's mailbox. Approvers should check
  the email on the record: a wrong address hands the account to someone else.
- The realm needs its email settings (Realm settings > Email). A mail that
  could not be sent does not undo the account; it is tried again for
  `DA_KEYCLOAK_RETRY_DAYS` (see "When it runs").
- `DA_KEYCLOAK_INVITE_EMAIL=false` switches the mail off, for a realm without
  email settings. Accounts are still created, without a password: an
  administrator sets each one in Keycloak (Users > Credentials), or sends the
  mail from there once the realm can send mail.

A username or an email Keycloak already has is not created again: the
attribute and the roles are put on that account, and its password is left
alone. One case is still invited: an account under the record's DA-ID that has
nothing to sign in with (Users > Credentials is empty). An earlier run made
it and failed before its mail, for example on a role Keycloak did not have,
so once the record succeeds its row says `CREATED` and the mail is sent. An
account found by its email under another username is never mailed. An account that already carries another record's id is not touched:
the record fails with the reason, because two people in the register share an
email. The registry refuses a shared email when a record is saved (README,
"One email and one phone number per person"), but it compares only active
records and waiting submissions and change requests. Records that shared an
email before that rule are found here, and so is a new record that has the
email of a record that is no longer active: that record keeps its Keycloak
account, which is not disabled (see below).

## When it runs

- Right after the platform's worker gives an approved record its DA-ID.
- Every `DA_KEYCLOAK_RETRY_SECONDS` (default 600) it looks again for what is
  due: records without an account yet, and failures whose wait is over.
- In batches of `DA_KEYCLOAK_BATCH` (default 25), one run at a time across
  workers: records never tried first (oldest first), then the failures that are
  due. Switching it on in an environment that already has records creates their
  accounts batch by batch.

A failure, of an account or of a mail, is tried again after a wait that grows:
`DA_KEYCLOAK_RETRY_SECONDS` (not less than 2 minutes), then 5 minutes, 15
minutes, 1 hour, 3 hours, and every 6 hours after that, for
`DA_KEYCLOAK_RETRY_DAYS` (default 7). After that it is left for an
administrator ("Seeing what happened"). A mail server down for an afternoon, or
a right missing for a day, loses nobody: the next try after the repair goes
through.

One record never holds up the others. When Keycloak refuses a record's request
(403, or a 5xx), that record fails with the reason and the run goes on to the
next one. Three such refusals in a row are Keycloak's trouble, not the
records': the run stops there and the next one carries on. When Keycloak cannot
be reached at all, or gives the service account no token, no record is touched
and no try is counted.

An approval never waits for Keycloak and never fails because of it.

## A person who is made inactive

The account follows the record's status (the record header in the registry,
README "Active and inactive"). At its next run, so within
`DA_KEYCLOAK_RETRY_SECONDS`:

- The account of a person who is no longer active is **disabled** and its
  sessions are ended: no new sign-in, and no new token for a session that was
  open. Nothing is deleted: the account keeps its roles and its password.
- When the person is made active again, the account is **enabled** again. Only
  an account this code disabled is enabled: one an administrator disabled by
  hand stays as they left it.
- An account that is not the record's own is left alone. That is an account
  found by its email under another username when the record was linked: it may
  be someone's login for other work. The row says so in `account_error`.

The row of the record in `da_keycloak_users` keeps it: `account_closed` (true
while this code holds the account disabled), `account_error` (what Keycloak
said when the last try failed, or why the account was left alone) and
`account_at`. A try that Keycloak refuses is made again after 15 minutes.
`DA_KEYCLOAK_FOLLOW_STATUS=false` switches this off.

```sql
-- People who are not active and whose account is still open, or could not be closed:
SELECT d.functional_record_id, d.record_status, k.account_closed, k.account_error, k.account_at
FROM g2p_register_das d JOIN da_keycloak_users k ON k.internal_record_id = d.internal_record_id
WHERE d.record_status <> 'ACTIVE' AND (NOT k.account_closed OR k.account_error IS NOT NULL);
```

## What an administrator sets up once

1. **Rights of the service account.** The worker signs in to Keycloak as the
   client it already uses for Master Data (`da-registry-backend`; another one
   can be named with `DA_KEYCLOAK_CLIENT_ID` and `DA_KEYCLOAK_CLIENT_SECRET`).
   Give its service account these roles of the client `realm-management`, in
   the realm the users are in: `manage-users`, `view-users`, `query-users`,
   and `view-clients` (needed to give client roles).
2. **The attribute.** Add `da_record_id` to the realm's user profile
   (Realm settings → User profile), with view and edit permission for
   **admin only**. A user who could edit it could point their account at
   another person's record. Another name can be set with
   `DA_KEYCLOAK_RECORD_ATTRIBUTE`; DA Services must read the same name.
3. **The token.** For DA Services to find the attribute in the token, its
   Keycloak client needs a "User attribute" mapper for `da_record_id`. This is
   set on DA Services' client, not by the registry.
4. **Settings of the celery worker** (Helm: `registry.celeryWorker.envVars`):

| Setting | Meaning |
|---|---|
| `DA_KEYCLOAK_USERS_ENABLED` | `true` to switch it on |
| `DA_KEYCLOAK_ROLES` | JSON, position code → roles; `*` is every position. A role is `client-id:Role name` or a realm role: `{"*": ["da-services:User"], "SUPERVISOR": ["da-services:Supervisor"]}`. Write a name as Keycloak has it. A name that differs only in upper and lower case (`executive` for `Executive`) is still found, with a warning in the worker's log (`Keycloak has no role 'executive' ...; giving 'Executive'`) |
| `STAFF_KEYCLOAK_USERS_ENABLED` | `true` to switch it on for the Staff register |
| `STAFF_KEYCLOAK_ROLES` | The same as `DA_KEYCLOAK_ROLES`, for the designations of the Staff register: `{"*": ["oan-client:Grievance Officer"]}` |
| `DA_KEYCLOAK_INVITE_EMAIL` | On unless `false`: Keycloak mails each new account a link to set its own password (see "The invite mail"). Needs the realm's email settings. |
| `DA_KEYCLOAK_FOLLOW_STATUS` | On unless `false`: the account of a person who is made inactive is disabled, and enabled again when they are active again (see "A person who is made inactive") |
| `DA_KEYCLOAK_INVITE_ACTIONS` | Default `UPDATE_PASSWORD`; comma separated Keycloak required actions, for example `UPDATE_PASSWORD,VERIFY_EMAIL` |
| `DA_KEYCLOAK_INVITE_LINK_SECONDS` | How long the link works. Default 259200 (3 days) |
| `DA_KEYCLOAK_INVITE_CLIENT_ID`, `DA_KEYCLOAK_INVITE_REDIRECT_URI` | Optional, both together: where the person lands after the link, a client of the realm and one of its valid redirect URIs |
| `DA_KEYCLOAK_ADMIN_URL` | `https://<keycloak>/admin/realms/<realm>`; by default taken from the token URL the worker already has |
| `DA_KEYCLOAK_TOKEN_URL`, `DA_KEYCLOAK_CLIENT_ID`, `DA_KEYCLOAK_CLIENT_SECRET` | Only when the account is not the Master Data client |
| `DA_KEYCLOAK_RECORD_ATTRIBUTE` | Default `da_record_id` |
| `DA_KEYCLOAK_BATCH`, `DA_KEYCLOAK_RETRY_SECONDS` | Defaults 25 and 600: records per run, and how often it looks again (also the first wait after a failure) |
| `DA_KEYCLOAK_RETRY_DAYS` | Default 7: for how long a failure is tried again, with growing waits |
| `DA_KEYCLOAK_MAX_ATTEMPTS` | Not set by default: the number of tries follows from the two settings above (34 with 120 seconds and 7 days). Set it only to cap the tries |

There is no first password to configure. Earlier versions gave every new
account the same one (`DA_KEYCLOAK_INITIAL_PASSWORD`, with
`DA_KEYCLOAK_FORCE_PASSWORD_CHANGE`); both settings are gone and do nothing if
a deployment still sets them. Accounts made then keep the password they have.

## Seeing what happened

The table `da_keycloak_users` in the registry database has one row per record:

| Column | Meaning |
|---|---|
| `status` | `CREATED` (a new account), `LINKED` (an account Keycloak already had), `FAILED` |
| `keycloak_user_id` | The account's id in Keycloak |
| `attempts`, `last_error`, `updated_at` | For a failure: how often it was tried, why, and when |

A record still failing after `DA_KEYCLOAK_RETRY_DAYS` is not tried again; to
retry it, delete its row. Common reasons:

| `last_error` | What to do |
|---|---|
| `Keycloak did not keep the attribute 'da_record_id': add it to the realm's user profile` | Step 2 above |
| `Keycloak has no role ...` / `Keycloak has no client ...` | Correct `DA_KEYCLOAK_ROLES`, or create the role. The record is tried again by itself and the person then gets the invite mail |
| `Keycloak has no role ..., and more than one that differs only in upper and lower case (...)` | Write the role's name in `DA_KEYCLOAK_ROLES` exactly as Keycloak has it |
| `the Keycloak account '...' already belongs to another record (...): two people cannot share an email` | Correct the email of one of the two records, then delete the failed row |
| `Keycloak refused the user (400): ...` | The record's name or email does not pass the realm's user profile rules |
| `POST /users answered 500: ...` (or another request) | Keycloak failed on this record's request; what it said follows the colon. If every record shows it, look at Keycloak itself |
| `the service account may not ... (403): it needs the realm-management roles ...` | Give the service account the roles of step 1 |

The invite mail has its own columns on the same row: `invite_status`
(`PENDING`, `SENT`, `FAILED`, `NO_EMAIL`; empty for an account that is not
invited), `invite_attempts`, `invite_error` and `invite_at`. A failed mail is
tried again by the same growing waits, for `DA_KEYCLOAK_RETRY_DAYS`; to send
one again after that, set its `invite_status` to `PENDING` and
`invite_attempts` to 0 (or send it from Keycloak: Users > Credentials >
Credential reset).

| `invite_error` | What to do |
|---|---|
| `... execute-actions-email answered 500: ...` | The realm has no working email settings, or the mail server refused the mail; what Keycloak said follows the colon |
| `the service account may not PUT ... (403)` | The service account lacks `manage-users` |
| `Keycloak did not send the invite mail (400): ...` | The account has no email, or is disabled |

When Keycloak cannot be reached, or gives the service account no token, no
row of a record is written and no try is counted: the worker log says
`Keycloak users: stopped, ...`, the next run tries again, and the reason is
kept in the one row of the table `da_keycloak_runs`:

| Column | Meaning |
|---|---|
| `last_run_at`, `last_ok_at` | The last run, and the last run that did not stop |
| `stopped_reason` | Why the last run stopped; empty when it did not |
| `stopped_since` | Since when the runs have been stopping |

The same row says so when a run stopped because Keycloak refused three records
(or three mails) in a row. Three questions answer "why did this person get no
account or no mail":

```sql
-- 1. Are the runs stopping, since when, and why?
SELECT last_run_at, last_ok_at, stopped_since, stopped_reason FROM da_keycloak_runs;

-- 2. What is failing now, and what was given up (compare attempts with the number of tries)?
SELECT functional_record_id, status, attempts, last_error, updated_at,
       invite_status, invite_attempts, invite_error, invite_at
FROM da_keycloak_users
WHERE status = 'FAILED' OR invite_status = 'FAILED'
ORDER BY updated_at;

-- 3. Approved records with a DA-ID and no row yet (they wait for the next run):
SELECT d.functional_record_id, d.created_at
FROM g2p_register_das d
LEFT JOIN da_keycloak_users k ON k.internal_record_id = d.internal_record_id
WHERE d.record_status = 'ACTIVE' AND d.functional_record_id NOT LIKE 'TEMP-%' AND k.internal_record_id IS NULL;
```

## Not covered

- A later change of name, email or position in the register is not carried to
  the account.
- The email of a person who is inactive is free for a new person in the register, but their disabled
  account still holds it in Keycloak: the new person's account then fails with `already belongs to another
  record`. Change the email on the old account in Keycloak, or use another email.
- Accounts are not removed.

## Local stack

`docker/local-dev/keycloak-init.sh` gives `da-registry-backend` the rights and
adds the attribute, and points the realm's email settings at the local mail
catcher (`mailpit`). `docker-compose.yml` switches the worker's setting on. The
invite mails never leave the machine: read them, and open their links, at
http://localhost:8025.
