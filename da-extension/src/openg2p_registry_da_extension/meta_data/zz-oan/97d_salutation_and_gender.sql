-- The salutation and the gender match (DA-593).
--
-- "oan-gender-for-salutation" on the salutation widget lists the genders each
-- salutation (Master Data list PREFIX) goes with (list GENDER): Mr with Male;
-- Mrs, Ms and Miss with Female; Dr, with an empty list, with any gender. A
-- salutation not listed, and no salutation, also go with any gender, so a
-- gender other than Male or Female takes Dr or no salutation. The API reads
-- the key (salutation_gender.py) on a save, a change request, a file import
-- and a DA Services push; the form shows the API's message when the section
-- is saved.
--
-- Idempotent: the widget whose id is prefix gets the key again.
CREATE OR REPLACE FUNCTION pg_temp.da_salutation_gender(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(pg_temp.da_salutation_gender(value) ORDER BY ord), '[]'::jsonb)
      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.da_salutation_gender(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    IF result ->> 'widget-id' = 'prefix' THEN
      result := jsonb_set(result, '{oan-gender-for-salutation}', jsonb_build_object(
        'MR', jsonb_build_array('MALE'),
        'MRS', jsonb_build_array('FEMALE'),
        'MS', jsonb_build_array('FEMALE'),
        'MISS', jsonb_build_array('FEMALE'),
        'DR', jsonb_build_array()));
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = pg_temp.da_salutation_gender("section_ui_schema"::jsonb)
WHERE "section_id" = 'da_identity_section_01';
