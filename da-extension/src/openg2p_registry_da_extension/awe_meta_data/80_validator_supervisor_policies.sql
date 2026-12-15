-- Role-based approval policies: L1 validator, then L2 data supervisor. Each stage is satisfied by one
-- decision (any-n, 1) from the stage's role or from Operations Administrator, on this registry's staff
-- portal client. Self-approval and repeat approvers are allowed (both flags FALSE), as in the default
-- policies. Everything is insert-only: a policy that already exists (same key and version) is left alone,
-- so edits made in AWE survive a re-seed. Bound to the registers in g2p_registry_awe_policy_configurations.
INSERT INTO public.approval_policy (id,policy_key,version,name,description,status,artifact_type,created_by,forbid_self_approval,forbid_repeat_approvers,created_at,updated_at)
SELECT md5('vs-policy:' || v.policy_key)::uuid::text, v.policy_key, 1, v.name, NULL, 'active', v.artifact_type, 'seed', FALSE, FALSE, NOW(), NOW()
FROM (VALUES
('registry.intake_form.da.validator-supervisor','da intake form: Intake Validator then Data Supervisor','registry.intake_form')) AS v(policy_key,name,artifact_type)
ON CONFLICT (policy_key,version) DO NOTHING;

INSERT INTO public.approval_stage (id,policy_id,stage_order,name,mode,mode_value,sla_hours,parallel_group,skip_if,on_empty,on_breach,escalation_rules_json,created_at,updated_at)
SELECT md5('vs-stage:' || v.policy_key || ':' || v.stage_order)::uuid::text, p.id, v.stage_order, v.name, 'any-n', 1, CAST(NULL AS integer), CAST(NULL AS integer), 'null', 'block', CAST(NULL AS integer), 'null', NOW(), NOW()
FROM (VALUES
('registry.intake_form.da.validator-supervisor',1,'L1 - Intake Validator'),
('registry.intake_form.da.validator-supervisor',2,'L2 - Data Supervisor')) AS v(policy_key,stage_order,name)
JOIN public.approval_policy p ON p.policy_key=v.policy_key AND p.version=1
WHERE NOT EXISTS (SELECT 1 FROM public.approval_stage s WHERE s.policy_id=p.id AND s.stage_order=v.stage_order)
ON CONFLICT (id) DO NOTHING;

INSERT INTO public.approver_rule (id,stage_id,rule_type,rule_value,kind,required,created_at,updated_at)
SELECT md5('vs-rule:' || s.id || ':' || v.role)::uuid::text, s.id, 'role',
       json_build_object('role', v.role, 'client', 'da-registry-staff-portal'),
       'approver', FALSE, NOW(), NOW()
FROM (VALUES
('registry.intake_form.da.validator-supervisor',1,'Intake Validator'),
('registry.intake_form.da.validator-supervisor',1,'Operations Administrator'),
('registry.intake_form.da.validator-supervisor',2,'Data Supervisor'),
('registry.intake_form.da.validator-supervisor',2,'Operations Administrator')) AS v(policy_key,stage_order,role)
JOIN public.approval_policy p ON p.policy_key=v.policy_key AND p.version=1
JOIN public.approval_stage s ON s.policy_id=p.id AND s.stage_order=v.stage_order
ON CONFLICT (id) DO NOTHING;
