-- The joining date comes after the date of birth (DA-598). No minimum age: the
-- FSD sets none (decision of 28 Oct 2026).
--
-- The two pickers bound each other: the joining date cannot be before the date
-- of birth, and the date of birth cannot be after the joining date. The
-- platform's bound includes the day itself, so a joining date on the day of
-- birth is refused by the API on save (domain_validation_utils.py,
-- joined_before_birth), which also checks a record that has only the month and
-- year of birth (a file import or a DA Services push).
--
-- A file of its own, after 50 (date of birth) and 85 (Position and reporting,
-- rebuilt on every run), so a database that already has the date of birth
-- picker gets the bounds too. Idempotent: the options are merged in again.
CREATE OR REPLACE FUNCTION pg_temp.da_joined_after_birth(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.da_joined_after_birth(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.da_joined_after_birth(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF result ->> 'widget-id' = 'joined_date' THEN
      result := jsonb_set(result, '{widget-data-options}',
        COALESCE(result -> 'widget-data-options', '{}'::jsonb) || jsonb_build_object(
          'minDateField', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.birth_date',
          'minDateMessage', 'Enter a joining date after the date of birth.'));
    ELSIF result ->> 'widget-id' = 'birth_date' THEN
      result := jsonb_set(result, '{widget-data-options}',
        COALESCE(result -> 'widget-data-options', '{}'::jsonb) || jsonb_build_object(
          'maxDateField', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.joined_date',
          'maxDateMessage', 'Enter a date of birth before the joining date.'));
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = pg_temp.da_joined_after_birth("section_ui_schema"::jsonb)
WHERE "section_id" IN ('da_identity_section_01', 'da_service_section_02');

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
                 WHERE "section_id" = 'da_service_section_02'
                   AND jsonb_path_exists("section_ui_schema"::jsonb,
                     'lax $.** ? (@."widget-id" == "joined_date" && exists(@."widget-data-options"."minDateField"))')) THEN
    RAISE EXCEPTION 'The DA joining date is not bound by the date of birth';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
                 WHERE "section_id" = 'da_identity_section_01'
                   AND jsonb_path_exists("section_ui_schema"::jsonb,
                     'lax $.** ? (@."widget-id" == "birth_date" && exists(@."widget-data-options"."maxDateField"))')) THEN
    RAISE EXCEPTION 'The DA date of birth is not bound by the joining date';
  END IF;
END $$;
