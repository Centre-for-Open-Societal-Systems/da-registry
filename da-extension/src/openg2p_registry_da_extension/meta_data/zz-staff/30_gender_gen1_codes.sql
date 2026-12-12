-- Gender takes the Gen1 codes in the Staff register: MALE is Male and FEMALE
-- is Female, as zz-oan/97e_gender_gen1_codes.sql does for the DA register.
--
-- The openg2p-data pack renamed the shared Master Data list GENDER (PR #94;
-- OTHER and UNKNOWN are unchanged). No other list the Staff form uses changed
-- codes: PREFIX, DA_MARITAL_STATUS, STAFF_DEPARTMENT and STAFF_POSITION are as
-- they were.
--
-- Moves the gender of the Staff register, its history and its intake forms,
-- and of the Staff change requests waiting for approval (PENDING), which are
-- applied as they were sent; a decided request is left as it was. Gender is in
-- no search_text and no record name. A table or column that does not exist yet
-- is skipped.
--
-- The moves are register_domain/codelists.py RENAMED["GENDER"];
-- tests/test_gender_gen1_codes.py checks this file against it. Only an old code
-- is ever rewritten, so a re-run changes nothing. An old code coming in (form,
-- change request, file import) is stored as the list has it
-- (choice_check.move_renamed_codes, code_of in g2p_staff_enricher_services.py).

BEGIN;

CREATE OR REPLACE FUNCTION pg_temp.gender_gen1(code text) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT moves.new_code
  FROM (VALUES
    ('MALE', 'Male'),
    ('FEMALE', 'Female')
  ) AS moves(old_code, new_code)
  WHERE moves.old_code = code
$$;

-- 1. Stored rows.
DO $$
DECLARE
  t text;
  moved bigint;
BEGIN
  FOREACH t IN ARRAY ARRAY['g2p_register_staffs', 'g2p_register_history_staffs', 'g2p_intake_form_staffs'] LOOP
    IF to_regclass('"public".' || quote_ident(t)) IS NOT NULL THEN
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_schema = 'public' AND table_name = t AND column_name = 'gender') THEN
        EXECUTE format('UPDATE "public".%I SET "gender" = pg_temp.gender_gen1("gender")
                        WHERE pg_temp.gender_gen1("gender") IS NOT NULL', t);
        GET DIAGNOSTICS moved = ROW_COUNT;
        IF moved > 0 THEN
          RAISE NOTICE 'Gender: % rows of % moved to the Gen1 codes', moved, t;
        END IF;
      END IF;
    END IF;
  END LOOP;
END $$;

-- 2. Staff change requests waiting for approval. The payload is a JSON array of
-- rows; a row's gender is moved, nothing else in it changes.
DO $$
DECLARE
  moved bigint;
BEGIN
  IF to_regclass('"public"."g2p_register_change_requests"') IS NULL
     OR to_regclass('"public"."g2p_register_change_request_payloads"') IS NULL THEN
    RETURN;
  END IF;
  UPDATE "public"."g2p_register_change_request_payloads" AS p
  SET "change_payload" = (
    SELECT json_agg(
      CASE WHEN jsonb_typeof(t.e) = 'object' AND jsonb_typeof(t.e -> 'gender') = 'string'
                AND pg_temp.gender_gen1(t.e ->> 'gender') IS NOT NULL
           THEN jsonb_set(t.e, '{gender}', to_jsonb(pg_temp.gender_gen1(t.e ->> 'gender')))
           ELSE t.e END
      ORDER BY t.ord)
    FROM jsonb_array_elements(p."change_payload"::jsonb) WITH ORDINALITY AS t(e, ord)
  )
  FROM "public"."g2p_register_change_requests" AS r
  WHERE r."change_request_id" = p."change_request_id"
    AND r."approval_status" = 'PENDING'
    AND r."section_register_id" = '7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10'
    AND json_typeof(p."change_payload") = 'array'
    AND EXISTS (SELECT 1 FROM jsonb_array_elements(p."change_payload"::jsonb) AS x(e)
                WHERE jsonb_typeof(x.e) = 'object' AND jsonb_typeof(x.e -> 'gender') = 'string'
                  AND pg_temp.gender_gen1(x.e ->> 'gender') IS NOT NULL);
  GET DIAGNOSTICS moved = ROW_COUNT;
  IF moved > 0 THEN
    RAISE NOTICE 'Gender: % pending change requests of % moved to the Gen1 codes', moved, 'Staff';
  END IF;
END $$;

-- The function goes with this file, so a replay in the same session starts clean.
DROP FUNCTION pg_temp.gender_gen1(text);

COMMIT;
