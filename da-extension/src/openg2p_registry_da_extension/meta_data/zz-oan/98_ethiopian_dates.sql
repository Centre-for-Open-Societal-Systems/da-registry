-- Editable date fields use the Gregorian calendar, with a read-only Ethiopian
-- date beside each one. The twin derives its display from the Gregorian field;
-- it never saves a value. The stored dates and server-derived birth_month_ec
-- and birth_year_ec remain unchanged. Keep date limits and required actions on
-- the Gregorian input. Read-only dates and older sections stay untouched.
--
-- Run last so legacy metadata and sections rewritten by earlier seeds receive
-- the same widget. Normalize old Ethiopian-only widget variants first, then
-- make the transformation replay-safe by replacing any previously generated
-- twin for each editable date.
CREATE OR REPLACE FUNCTION pg_temp.oan_ethiopian_dates(node jsonb)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  result jsonb;
BEGIN
  IF jsonb_typeof(node) = 'array' THEN
    SELECT COALESCE(jsonb_agg(item ORDER BY ord, subord), '[]'::jsonb)
      INTO result
    FROM (
      SELECT child.item, a.ord, child.subord
      FROM jsonb_array_elements(node) WITH ORDINALITY AS a(value, ord)
      CROSS JOIN LATERAL (
        SELECT pg_temp.oan_ethiopian_dates(a.value) AS item, 1 AS subord
        WHERE jsonb_typeof(a.value) = 'object'
          AND a.value->>'widget' IN ('date', 'oan-next-due-date', 'oan-ethiopian-date-input')
          AND COALESCE((a.value->>'widget-readonly')::boolean, false) = false
        UNION ALL
        SELECT jsonb_build_object(
          'widget', 'oan-ethiopian-twin',
          'widget-id', COALESCE(a.value->>'widget-id', a.value->>'column-key', 'date') || '_ethiopian_twin',
          'widget-type', 'input',
          'widget-label', 'Ethiopian date',
          'widget-readonly', true,
          'widget-required', false,
          'widget-gregorian-field', jsonb_extract_path_text(a.value, 'widget-data-path'),
          'widget-twin-save', false,
          'widget-data-path', jsonb_extract_path_text(a.value, 'widget-data-path')
        ), 2
        WHERE jsonb_typeof(a.value) = 'object'
          AND a.value->>'widget' IN ('date', 'oan-next-due-date', 'oan-ethiopian-date-input')
          AND COALESCE((a.value->>'widget-readonly')::boolean, false) = false
        UNION ALL
        SELECT pg_temp.oan_ethiopian_dates(a.value), 1
        WHERE NOT (
          jsonb_typeof(a.value) = 'object'
          AND a.value->>'widget' IN ('date', 'oan-next-due-date', 'oan-ethiopian-date-input')
          AND COALESCE((a.value->>'widget-readonly')::boolean, false) = false
        )
          AND COALESCE(a.value->>'widget', '') <> 'oan-ethiopian-twin'
      ) AS child(item, subord)
    ) AS expanded;
  ELSIF jsonb_typeof(node) = 'object' THEN
    SELECT COALESCE(jsonb_object_agg(key, pg_temp.oan_ethiopian_dates(value)), '{}'::jsonb)
      INTO result FROM jsonb_each(node);
    -- Metadata seeded before the native date widget used an OAN widget variant
    -- and table-cell alias; both return to the native Gregorian date widget.
    IF result->>'widget' = 'oan-ethiopian-date-input' THEN
      result := result || '{"widget": "date"}'::jsonb;
    END IF;
    IF result->>'widget-variant' = 'ethiopian' THEN
      result := result - 'widget-variant';
    END IF;
    IF result->>'widget' IN ('date', 'oan-next-due-date')
       AND COALESCE((result->>'widget-readonly')::boolean, false) = false THEN
      result := jsonb_set(result, '{widget-data-format}',
        CASE WHEN jsonb_typeof(result->'widget-data-format') = 'object'
             THEN result->'widget-data-format' ELSE '{}'::jsonb END
        || '{"calendar": "gregory"}'::jsonb);
    END IF;
  ELSE
    result := node;
  END IF;
  RETURN result;
END $$;

UPDATE "public"."g2p_register_sections"
SET section_ui_schema = pg_temp.oan_ethiopian_dates(section_ui_schema)
WHERE section_ui_schema IS NOT NULL;

DO $$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(DISTINCT s.section_id || '.' || COALESCE(w->>'widget-id', w->>'column-key'), ', ')
    INTO missing
  FROM "public"."g2p_register_sections" s,
       jsonb_path_query(s.section_ui_schema,
         'lax $.** ? (@.widget == "date" || @.widget == "oan-next-due-date" || @.widget == "oan-ethiopian-date-input")') w
  WHERE COALESCE((w->>'widget-readonly')::boolean, false) = false
    AND (w #>> '{widget-data-format,calendar}' IS DISTINCT FROM 'gregory'
         OR w->>'widget' = 'oan-ethiopian-date-input'
         OR w->>'widget-variant' = 'ethiopian');
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'Staff-entered dates not on the Gregorian calendar: %', missing;
  END IF;
END $$;
