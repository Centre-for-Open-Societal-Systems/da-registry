# Keycloak accounts for the people in the DA register

Everyone in the DA register (development agents, supervisors, officers, the
administrator) signs in to DA Services with a Keycloak account. The registry
creates that account when a record is approved, so nobody is onboarded twice.
The code is `da-extension/src/openg2p_registry_da_extension/keycloak_users.py`;
it runs in the celery worker.

It is **off by default**. Nothing changes in Keycloak until
`DA_KEYCLOAK_USERS_ENABLED` is `true`.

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
  could not be sent does not undo the account; it is tried again.
- `DA_KEYCLOAK_INVITE_EMAIL=false` switches the mail off, for a realm without
  email settings. Accounts are still created, without a password: an
  administrator sets each one in Keycloak (Users > Credentials), or sends the
  mail from there once the realm can send mail.

A username or an email Keycloak already has is not created again: the
attribute and the roles are put on that account, and its password is left
alone. An account that already carries another record's id is not touched:
the record fails with the reason, because two people in the register share an
email. The registry refuses a shared email when a record is saved (README,
"One email and one phone number per person"), but it compares only active
records and waiting submissions and change requests. Records that shared an
email before that rule are found here, and so is a new record that has the
email of a record that is no longer active: that record keeps its Keycloak
account, which is not disabled (see below).

## When it runs

- Right after the platform's worker gives an approved record its DA-ID.
- Every `DA_KEYCLOAK_RETRY_SECONDS` (default 600) for records that failed.
- In batches of `DA_KEYCLOAK_BATCH` (default 25), oldest record first, one run
  at a time across workers. Switching it on in an environment that already has
  records creates their accounts batch by batch.

An approval never waits for Keycloak and never fails because of it.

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
| `DA_KEYCLOAK_ROLES` | JSON, position code → roles; `*` is every position. A role is `client-id:Role name` or a realm role: `{"*": ["da-services:User"], "SUPERVISOR": ["da-services:Supervisor"]}` |
| `DA_KEYCLOAK_INVITE_EMAIL` | On unless `false`: Keycloak mails each new account a link to set its own password (see "The invite mail"). Needs the realm's email settings. |
| `DA_KEYCLOAK_INVITE_ACTIONS` | Default `UPDATE_PASSWORD`; comma separated Keycloak required actions, for example `UPDATE_PASSWORD,VERIFY_EMAIL` |
| `DA_KEYCLOAK_INVITE_LINK_SECONDS` | How long the link works. Default 259200 (3 days) |
| `DA_KEYCLOAK_INVITE_CLIENT_ID`, `DA_KEYCLOAK_INVITE_REDIRECT_URI` | Optional, both together: where the person lands after the link, a client of the realm and one of its valid redirect URIs |
| `DA_KEYCLOAK_ADMIN_URL` | `https://<keycloak>/admin/realms/<realm>`; by default taken from the token URL the worker already has |
| `DA_KEYCLOAK_TOKEN_URL`, `DA_KEYCLOAK_CLIENT_ID`, `DA_KEYCLOAK_CLIENT_SECRET` | Only when the account is not the Master Data client |
| `DA_KEYCLOAK_RECORD_ATTRIBUTE` | Default `da_record_id` |
| `DA_KEYCLOAK_BATCH`, `DA_KEYCLOAK_MAX_ATTEMPTS`, `DA_KEYCLOAK_RETRY_SECONDS` | Defaults 25, 10, 600 |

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

A record that failed `DA_KEYCLOAK_MAX_ATTEMPTS` times is not tried again; to
retry it, delete its row. Common reasons:

| `last_error` | What to do |
|---|---|
| `Keycloak did not keep the attribute 'da_record_id': add it to the realm's user profile` | Step 2 above |
| `Keycloak has no role ...` / `Keycloak has no client ...` | Correct `DA_KEYCLOAK_ROLES`, or create the role |
| `the Keycloak account '...' already belongs to another record (...): two people cannot share an email` | Correct the email of one of the two records, then delete the failed row |
| `Keycloak refused the user (400): ...` | The record's name or email does not pass the realm's user profile rules |

The invite mail has its own columns on the same row: `invite_status`
(`PENDING`, `SENT`, `FAILED`, `NO_EMAIL`; empty for an account that is not
invited), `invite_attempts`, `invite_error` and `invite_at`. A failed mail is
tried again every `DA_KEYCLOAK_RETRY_SECONDS`, up to
`DA_KEYCLOAK_MAX_ATTEMPTS` times; to send one again, set its `invite_status`
to `PENDING` and `invite_attempts` to 0.

| `invite_error` | What to do |
|---|---|
| `... execute-actions-email answered 500` | The realm has no working email settings, or the mail server refused the mail |
| `the service account may not PUT ... (403)` | The service account lacks `manage-users` |
| `Keycloak did not send the invite mail (400): ...` | The account has no email, or is disabled |

When Keycloak cannot be reached, or the service account lacks a right, no row
is written and no attempt is counted: the worker log says
`Keycloak users: stopped, ...` and the next run tries again.

## Not covered

- A later change of name, email or position in the register is not carried to
  the account.
- An account is not disabled when its record stops being active.
- Accounts are not removed.

## Local stack

`docker/local-dev/keycloak-init.sh` gives `da-registry-backend` the rights and
adds the attribute, and points the realm's email settings at the local mail
catcher (`mailpit`). `docker-compose.yml` switches the worker's setting on. The
invite mails never leave the machine: read them, and open their links, at
http://localhost:8025.
