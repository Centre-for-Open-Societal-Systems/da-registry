-- The joining date comes after the date of birth (DA-598). No minimum age: the
-- FSD sets none (decision of 28 Oct 2026).
--
-- The API checks it on every save, change request, file import and DA
-- Services push (domain_validation_utils.py, joined_before_birth), also for a
-- record that has only the month and year of birth, and refuses the save.
--
-- The two pickers do not bound each other. They did (minDateField on the
-- joining date, maxDateField on the date of birth), but the platform's date
-- widget sets its error again on every render while the other field breaks the
-- bound, and the two widgets set each other's error in turn: a record saved
-- with a joining date before the date of birth could not be opened (React error
-- #185, "Maximum update depth exceeded"). The API check keeps the rule for
-- every channel.
--
-- This file takes the bounds off a database seeded with them, and puts back
-- the date of birth's own message for its "today" limit
-- (50_birth_date_picker.sql). It runs after 50 (date of birth) and 85
-- (Position and reporting), which build the two widgets. Idempotent.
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
    IF result ->> 'widget-id' = 'joined_date' AND result -> 'widget-data-options' ? 'minDateField' THEN
      result := jsonb_set(result, '{widget-data-options}',
        (result -> 'widget-data-options') - 'minDateField' - 'minDateMessage');
    ELSIF result ->> 'widget-id' = 'birth_date' AND result -> 'widget-data-options' ? 'maxDateField' THEN
      result := jsonb_set(result, '{widget-data-options}',
        ((result -> 'widget-data-options') - 'maxDateField')
          || jsonb_build_object('maxDateMessage', 'Enter a date of birth that has passed.'));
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
  IF EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
             WHERE "section_id" IN ('da_identity_section_01', 'da_service_section_02')
               AND jsonb_path_exists("section_ui_schema"::jsonb,
                 'lax $.** ? (exists(@."widget-data-options"."minDateField") || exists(@."widget-data-options"."maxDateField"))')) THEN
    RAISE EXCEPTION 'A DA date picker is still bound by another field';
  END IF;
END $$;
