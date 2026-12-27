-- "Position" reads "Designation" on the DA form, the record page and the list
-- (2 Dec 2026). Only the words staff read change. The field is still
-- "position" and the list is still DA_POSITION with the same codes, so the API,
-- DA Services and stored records are not touched. The import sheet's column is
-- "Designation" too (import-templates/); a file with the old "Position"
-- heading still loads, the import reads either.
--
-- Explicit texts on the DA register's own rows, so it can run again; it sorts
-- before zz-staff/98_ethiopian_dates.sql, which runs last.
UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = replace(replace(replace("section_ui_schema"::text,
        '"widget-label": "Position"', '"widget-label": "Designation"'),
        '"panel-title": "Position"', '"panel-title": "Designation"'),
        '"section-title": "Position and reporting"', '"section-title": "Designation and reporting"')::jsonb,
    "section_description" = CASE WHEN "section_description" = 'Position and reporting'
                                 THEN 'Designation and reporting' ELSE "section_description" END
WHERE "register_id" = (SELECT d."register_id" FROM "public"."g2p_register_definitions" d WHERE d."register_mnemonic" = 'DA');

UPDATE "public"."g2p_register_schemas"
SET "search_result_schema" = replace("search_result_schema"::jsonb::text, '"display_label": "Position"', '"display_label": "Designation"')::json,
    "filter_schema" = replace("filter_schema"::jsonb::text, '"display_label": "Position"', '"display_label": "Designation"')::json
WHERE "register_id" = (SELECT d."register_id" FROM "public"."g2p_register_definitions" d WHERE d."register_mnemonic" = 'DA');

-- The label of the field wherever the staff portal names it by the field (the lists).
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) || '{"position": "Designation"}'::jsonb)::json
WHERE "language_code" = 'en';
