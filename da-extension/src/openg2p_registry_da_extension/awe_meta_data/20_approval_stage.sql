-- Approval stages for the two DA policies, the same shape in every OAN
-- registry: two stages (First approval, then Second approval), each completed
-- by any one of its listed approvers (mode 'any-n', one decision). The
-- approvers are in 30_approver_rule.sql.
--
-- Registering a DA (web form, file import, DA Services push) goes through both
-- stages: policy registry.intake_form.da.
--
-- A change to an existing DA is not approved again in the registry: it is made
-- and approved in DA Services (Supervisor, then Administrator), which then
-- sends the change request. Both stages of registry.change_request.da
-- therefore carry skip_if = always true; the workflow engine marks them
-- skipped, approves the request when it is created and the registry applies
-- the change through the usual callback. Set skip_if back to null on a stage
-- (here or in the AWE admin portal) to make the registry approve changes
-- again. Whoever holds changeRequest:create can then change a DA from the
-- registry as well, so give that permission to the DA Services administrators
-- only (docs/rbac-registry-roles.md).
--
-- The upsert sets name, mode and skip_if on stages seeded earlier. Approvers
-- for a real environment (Woreda supervisors, Keycloak role rules) are
-- configured in the AWE admin portal after deployment (decision of
-- 27-28 Oct 2026, Faiz / Asmit: AWE is configuration).
-- Stage ids: 3fd0/3fd2 = change request, 3fd1/3fd3 = intake form.
INSERT INTO "public"."approval_stage" (
    "id", "policy_id", "stage_order", "name", "mode", "mode_value", "sla_hours",
    "parallel_group", "skip_if", "on_empty", "on_breach", "escalation_rules_json",
    "created_at", "updated_at"
)
SELECT v."id", v."policy_id", v."stage_order"::int, v."name", v."mode",
       v."mode_value"::int, v."sla_hours"::int, v."parallel_group"::int,
       v."skip_if"::json, v."on_empty", v."on_breach",
       v."escalation_rules_json"::json, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd0', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fc0', 1, 'First approval', 'any-n', 1, NULL, NULL, '{"==": [1, 1]}', 'block', NULL, 'null', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd2', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fc0', 2, 'Second approval', 'any-n', 1, NULL, NULL, '{"==": [1, 1]}', 'block', NULL, 'null', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd1', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fc1', 1, 'First approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd3', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fc1', 2, 'Second approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW())
) AS v("id","policy_id","stage_order","name","mode","mode_value","sla_hours",
        "parallel_group","skip_if","on_empty","on_breach","escalation_rules_json",
        "created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_policy" p WHERE p.id = v."policy_id")
ON CONFLICT ("id") DO UPDATE SET
    "name"       = EXCLUDED."name",
    "mode"       = EXCLUDED."mode",
    "mode_value" = EXCLUDED."mode_value",
    "skip_if"    = EXCLUDED."skip_if",
    "updated_at" = NOW();

-- Role-based policies (validator, then data supervisor). Each stage is satisfied by one decision (any-n, 1) from the
-- stage's role or from Operations Administrator on this registry's staff portal client. Self-approval and repeat
-- approvers are allowed. Bound in meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql.
INSERT INTO "public"."approval_stage" (
    "id", "policy_id", "stage_order", "name", "mode", "mode_value", "sla_hours",
    "parallel_group", "skip_if", "on_empty", "on_breach", "escalation_rules_json",
    "created_at", "updated_at"
)
SELECT v."id", v."policy_id", v."stage_order"::int, v."name", v."mode", v."mode_value"::int, v."sla_hours"::int, v."parallel_group"::int,
       v."skip_if"::json, v."on_empty", v."on_breach", v."escalation_rules_json"::json, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('cef1f724-7127-5a7a-aef3-5fbd4445bb3c', '89e7ba09-18c8-5da7-928f-4dc56b2b25b3', 1, 'L1 - Intake Validator', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('427cec9d-3ec2-5346-8068-e2d0ec2fba48', '89e7ba09-18c8-5da7-928f-4dc56b2b25b3', 2, 'L2 - Data Supervisor', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW())
) AS v("id","policy_id","stage_order","name","mode","mode_value","sla_hours",
        "parallel_group","skip_if","on_empty","on_breach","escalation_rules_json",
        "created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_policy" p WHERE p.id = v."policy_id")
ON CONFLICT ("id") DO UPDATE SET
    "name"       = EXCLUDED."name",
    "mode"       = EXCLUDED."mode",
    "mode_value" = EXCLUDED."mode_value",
    "skip_if"    = EXCLUDED."skip_if",
    "updated_at" = NOW();
