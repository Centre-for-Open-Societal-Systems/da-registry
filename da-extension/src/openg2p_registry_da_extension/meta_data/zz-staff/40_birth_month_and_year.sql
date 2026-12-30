-- A file import or a push may know only the month and year of birth, in the
-- Ethiopian calendar. The forms ask for one full date of birth, so such a
-- record showed no birth at all. Both person sections (DA and Staff) now show
-- the month and the year, read-only, while there is no full date of birth.
-- The day stays unknown: nothing here fills it in.
--
-- With a full date the two lines are hidden: the Ethiopian date beside the
-- date of birth says the same. They are display only, so the rule "the date
-- of birth is required unless there is a year of birth" stays as it is.
-- The edit form of the platform opens every field of an editable section, also
-- a read-only one; the "disable" action keeps these two closed there.
--
-- The two lines have widget ids of their own: 50_birth_date_picker.sql turns
-- the ids birth_month_ec and birth_year_ec into the date of birth. Sorts
-- before 98_ethiopian_dates.sql, which puts the Ethiopian date next to the
-- date of birth. Replay-safe: lines of an earlier run are replaced.
CREATE OR REPLACE FUNCTION pg_temp.known_birth_parts(node jsonb, register_id text)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
  field_actions jsonb := jsonb_build_object('actions', jsonb_build_array(
    jsonb_build_object('action', 'show', 'condition',
      jsonb_build_object('field', register_id || '.birth_date', 'operator', 'empty')),
    jsonb_build_object('action', 'disable', 'condition',
      jsonb_build_object('field', register_id || '.birth_date', 'operator', 'notEquals', 'value', '__never__'))));
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(parts.item ORDER BY a.ord, parts.subord), '[]'::jsonb)
      INTO result
    FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord)
    CROSS JOIN LATERAL jsonb_array_elements(
      CASE
        WHEN a.value ->> 'widget-id' IN ('known_birth_month', 'known_birth_year') THEN '[]'::jsonb
        WHEN a.value ->> 'widget-id' = 'birth_date' THEN jsonb_build_array(
          a.value,
          jsonb_build_object(
            'widget', 'select', 'widget-id', 'known_birth_month', 'widget-type', 'input',
            'widget-label', 'Month of birth (Ethiopian calendar)',
            'widget-readonly', true, 'widget-required', false,
            'widget-data-path', register_id || '.birth_month_ec',
            'widget-data-options', field_actions,
            'widget-data-source', jsonb_build_object('type', 'static', 'options', '[
              {"label": "Meskerem (1)", "value": 1}, {"label": "Tikimt (2)", "value": 2},
              {"label": "Hidar (3)", "value": 3}, {"label": "Tahsas (4)", "value": 4},
              {"label": "Tir (5)", "value": 5}, {"label": "Yekatit (6)", "value": 6},
              {"label": "Megabit (7)", "value": 7}, {"label": "Miyazya (8)", "value": 8},
              {"label": "Ginbot (9)", "value": 9}, {"label": "Sene (10)", "value": 10},
              {"label": "Hamle (11)", "value": 11}, {"label": "Nehase (12)", "value": 12},
              {"label": "Pagume (13)", "value": 13}]'::jsonb)),
          jsonb_build_object(
            'widget', 'number', 'widget-id', 'known_birth_year', 'widget-type', 'input',
            'widget-label', 'Year of birth (Ethiopian calendar)',
            'widget-readonly', true, 'widget-required', false,
            'widget-data-path', register_id || '.birth_year_ec',
            'widget-data-options', field_actions,
            'widget-data-format', '{"textAlign": "left", "allowSigned": false, "numericType": "integer", "decimalPlaces": 0, "thousandSeparator": ""}'::jsonb))
        ELSE jsonb_build_array(pg_temp.known_birth_parts(a.value, register_id))
      END
    ) WITH ORDINALITY AS parts(item, subord);
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.known_birth_parts(value, register_id)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = pg_temp.known_birth_parts("section_ui_schema"::jsonb, "section_register_id")
WHERE "section_id" IN ('da_identity_section_01', 'staff_identity_section_01');

DO $$
DECLARE
  wrong text;
BEGIN
  SELECT string_agg(expected.section_id, ', ') INTO wrong
  FROM (VALUES ('da_identity_section_01'), ('staff_identity_section_01')) AS expected(section_id)
  LEFT JOIN "public"."g2p_register_sections" s ON s."section_id" = expected.section_id
  WHERE COALESCE((SELECT count(*) FROM jsonb_path_query(s."section_ui_schema"::jsonb,
          'strict $.** ? (@."widget-id" == "known_birth_month" || @."widget-id" == "known_birth_year")')), 0) <> 2;
  IF wrong IS NOT NULL THEN
    RAISE EXCEPTION 'Sections without one month and one year of birth: %', wrong;
  END IF;
END $$;
