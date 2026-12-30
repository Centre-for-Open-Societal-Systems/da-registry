-- The stored month and year of birth (Ethiopian calendar) follow the date of
-- birth when staff change it on the form. A change request is applied as it
-- was sent, so without this a corrected date kept the old month and year.
--
-- The Ethiopian date line beside the date of birth does it on the screen
-- (EthiopianTwinWidget.tsx, "oan-parts-path"); the form sends the two fields
-- because 40_birth_month_and_year.sql put them in the section. Sorts after
-- 98_ethiopian_dates.sql, which makes that line anew on every run.
CREATE OR REPLACE FUNCTION pg_temp.birth_parts_follow_date(node jsonb, register_id text)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.birth_parts_follow_date(value, register_id) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF node ->> 'widget-id' = 'birth_date_ethiopian_twin' THEN
    result := node || jsonb_build_object('oan-parts-path', jsonb_build_object(
      'month', register_id || '.birth_month_ec', 'year', register_id || '.birth_year_ec'));
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.birth_parts_follow_date(value, register_id)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = pg_temp.birth_parts_follow_date("section_ui_schema"::jsonb, "section_register_id")
WHERE "section_id" IN ('da_identity_section_01', 'staff_identity_section_01');

DO $$
BEGIN
  IF (SELECT count(*) FROM "public"."g2p_register_sections"
      WHERE "section_id" IN ('da_identity_section_01', 'staff_identity_section_01')
        AND jsonb_path_exists("section_ui_schema"::jsonb,
          'strict $.** ? (@."widget-id" == "birth_date_ethiopian_twin" && exists(@."oan-parts-path"))')) <> 2 THEN
    RAISE EXCEPTION 'The month and year of birth do not follow the date of birth in both person sections';
  END IF;
END $$;
