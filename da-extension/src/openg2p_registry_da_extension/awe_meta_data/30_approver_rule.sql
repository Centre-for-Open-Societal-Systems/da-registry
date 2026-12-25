-- Default approvers for the DA stages, the platform's example users plus the
-- administrator: Stage 1 = alex.carter or admin, Stage 2 = nina.patel or admin
-- (seeded into the local Keycloak by docker/local-dev/keycloak-init.sh). The
-- stages are 'any-n' with one decision (20_approval_stage.sql), so either
-- listed user completes a stage. They make the workflow testable on a fresh
-- stack; they are not the real approvers.
-- Real approvers are configured per environment in the AWE admin portal,
-- for example a `role` rule (Keycloak client role such as Operations
-- Administrator or Intake Validator on da-registry-staff-portal, AWE's
-- service account needs view-users and view-clients) or named users.
-- Nothing in this repository names an environment's approvers.
-- Stage ids: 3fd0/3fd2 = change request, 3fd1/3fd3 = intake form.
INSERT INTO "public"."approver_rule" (
    "id", "stage_id", "rule_type", "rule_value", "kind", "required", "created_at", "updated_at"
)
SELECT v."id", v."stage_id", v."rule_type", v."rule_value"::json, v."kind",
       v."required"::boolean, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe0', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd0', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe2', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd2', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe1', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd1', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe3', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd3', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe4', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd0', 'user', '{"user_id": "admin"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe5', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd1', 'user', '{"user_id": "admin"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe6', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd2', 'user', '{"user_id": "admin"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fe7', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd3', 'user', '{"user_id": "admin"}', 'approver', 'FALSE', NOW(), NOW())
) AS v("id","stage_id","rule_type","rule_value","kind","required","created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_stage" s WHERE s.id = v."stage_id")
ON CONFLICT ("id") DO UPDATE SET
    "stage_id"   = EXCLUDED."stage_id",
    "rule_type"  = EXCLUDED."rule_type",
    "rule_value" = EXCLUDED."rule_value",
    "kind"       = EXCLUDED."kind",
    "required"   = EXCLUDED."required",
    "updated_at" = NOW();

-- Role-based policies (validator, then data supervisor). Each stage is satisfied by one decision (any-n, 1) from the
-- stage's role or from Operations Administrator on this registry's staff portal client. Self-approval and repeat
-- approvers are allowed. Bound in meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql.
INSERT INTO "public"."approver_rule" (
    "id", "stage_id", "rule_type", "rule_value", "kind", "required", "created_at", "updated_at"
)
SELECT v."id", v."stage_id", v."rule_type", v."rule_value"::json, v."kind",
       v."required"::boolean, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('b45bc782-4c34-5f9e-9a78-f328e18aa21c', 'cef1f724-7127-5a7a-aef3-5fbd4445bb3c', 'role', '{"role": "Intake Validator", "client": "da-registry-staff-portal"}', 'approver', 'FALSE', NOW(), NOW()),
    ('41844e29-9664-52f9-996b-565ce0556918', 'cef1f724-7127-5a7a-aef3-5fbd4445bb3c', 'role', '{"role": "Operations Administrator", "client": "da-registry-staff-portal"}', 'approver', 'FALSE', NOW(), NOW()),
    ('6b149542-7fe0-5241-ab0b-a3aceaea7a8e', '427cec9d-3ec2-5346-8068-e2d0ec2fba48', 'role', '{"role": "Data Supervisor", "client": "da-registry-staff-portal"}', 'approver', 'FALSE', NOW(), NOW()),
    ('675702e5-8cbf-531b-858e-7063afdded43', '427cec9d-3ec2-5346-8068-e2d0ec2fba48', 'role', '{"role": "Operations Administrator", "client": "da-registry-staff-portal"}', 'approver', 'FALSE', NOW(), NOW())
) AS v("id","stage_id","rule_type","rule_value","kind","required","created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_stage" s WHERE s.id = v."stage_id")
ON CONFLICT ("id") DO UPDATE SET
    "stage_id"   = EXCLUDED."stage_id",
    "rule_type"  = EXCLUDED."rule_type",
    "rule_value" = EXCLUDED."rule_value",
    "kind"       = EXCLUDED."kind",
    "required"   = EXCLUDED."required",
    "updated_at" = NOW();
