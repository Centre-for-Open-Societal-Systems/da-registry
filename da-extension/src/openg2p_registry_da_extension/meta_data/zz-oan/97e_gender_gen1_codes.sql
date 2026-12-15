-- Gender takes the Gen1 codes: MALE is Male and FEMALE is Female.
--
-- The openg2p-data pack renamed the shared Master Data list GENDER (PR #94,
-- "ETH-OAN: Gen2 values take the Gen1 code and name"; OTHER and UNKNOWN are
-- unchanged) and left each registry to move what it stores. Until this runs,
-- a DA stored with MALE cannot save their personal details against a Master
-- Data that has Male ("Gender: 'MALE' is not one of the choices"). No other
-- list the DA form uses changed codes: PREFIX and the DA_* lists are as they
-- were, and the form's marital status reads DA_MARITAL_STATUS
-- (97_marital_status.sql), not the recoded MARITAL_STATUS.
--
-- Moves the gender of the DA register, its history and its intake forms
-- (drafts and submissions waiting for approval), and of the DA change requests
-- waiting for approval (PENDING), which are applied as they were sent; a
-- decided request is left as it was. Gender is in no search_text and no record
-- name. A table or column that does not exist yet (a new database, before the
-- staff API first starts) is skipped. The other register's rows move in its
-- own seed folder.
--
-- The moves are register_domain/codelists.py RENAMED["GENDER"];
-- tests/test_gender_gen1_codes.py checks this file against it. Only an old code
-- is ever rewritten, so a re-run changes nothing. The registry also reads an old
-- code coming in (form, change request, file import, DA Services push) as the
-- list has it (choice_check.py), so it does not matter when this runs.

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
  FOREACH t IN ARRAY ARRAY['g2p_register_das', 'g2p_register_history_das', 'g2p_intake_form_das'] LOOP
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

-- 2. DA change requests waiting for approval. The payload is a JSON array of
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
    AND r."section_register_id" = '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90'
    AND json_typeof(p."change_payload") = 'array'
    AND EXISTS (SELECT 1 FROM jsonb_array_elements(p."change_payload"::jsonb) AS x(e)
                WHERE jsonb_typeof(x.e) = 'object' AND jsonb_typeof(x.e -> 'gender') = 'string'
                  AND pg_temp.gender_gen1(x.e ->> 'gender') IS NOT NULL);
  GET DIAGNOSTICS moved = ROW_COUNT;
  IF moved > 0 THEN
    RAISE NOTICE 'Gender: % pending change requests of % moved to the Gen1 codes', moved, 'DA';
  END IF;
END $$;

-- The function goes with this file, so a replay in the same session starts clean.
DROP FUNCTION pg_temp.gender_gen1(text);

COMMIT;
