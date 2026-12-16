-- Grandfather Name is required on the DA form (16 Dec 2026). The Salutation
-- stays optional.
--
-- "widget-required" on the widget of Personal details: the staff UI marks it,
-- and the API refuses a form, a change request that empties it, and a row of
-- an import file without it (required_fields.py reads the same flag;
-- import-templates/DA_Import_Template says so).
--
-- "oan-optional-on-push": a DA Services push may still leave it out, as its
-- contract says (docs/da-services-api-contract.md); required_fields.py reads
-- the key. Records already in the register are not changed: one without a
-- grandfather name is asked for it the next time its Personal details are
-- edited.
--
-- Idempotent: the widget whose id is last_name gets the two keys again.
CREATE OR REPLACE FUNCTION pg_temp.da_grandfather_name_required(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.da_grandfather_name_required(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.da_grandfather_name_required(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF result ->> 'widget-id' = 'last_name' THEN
      result := jsonb_set(result, '{widget-required}', 'true'::jsonb);
      result := jsonb_set(result, '{oan-optional-on-push}', 'true'::jsonb);
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = pg_temp.da_grandfather_name_required("section_ui_schema"::jsonb)
WHERE "section_id" = 'da_identity_section_01';
