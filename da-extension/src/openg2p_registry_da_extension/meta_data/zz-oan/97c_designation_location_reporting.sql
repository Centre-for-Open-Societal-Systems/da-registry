-- Designation, Work location and "Reports to" in one section of the DA form
-- (10 Dec 2026), as the Staff register has them.
--
-- The Work location was a section of its own (da_location_section_03, last on
-- the form). A change request carries only the fields of its section, so a
-- change of designation could not bring the Work location the new designation
-- needs, nor a "Reports to" that fits both. They are one section now,
-- da_service_section_02, in the place of the designation section: after the
-- contact details, before Education.
--
-- Top to bottom: designation, specialisation and joining date; the Work
-- location; the person reported to. A section lays its top panels side by
-- side, so the three parts are panels of one vertical panel and stack. The
-- parts are taken as earlier files left them: the designation and "Reports to"
-- panels of 85_position_and_reporting.sql (with the words of 87 and 97b), and
-- the geo widget of 95_work_location.sql, unchanged: its "oan-location-depth"
-- still decides how far down the location goes for each designation, and its
-- one column (widget-geo-layout.columnSpan 1) is what GeoByPositionWidget
-- hides the deeper boxes by.
--
-- Someone in another place: in the "Reports to" popup, "Show people from
-- other places" drops the place (not the designation); a person chosen from
-- another place needs a reason, stored in reports_to_reason (at most 200
-- characters). The widget's data path is an object for that:
-- {"value": "<register>.reports_to", "reason": "<register>.reports_to_reason"},
-- with "oan-optional-keys": ["reason"] (required_fields.py). A file import and
-- a DA Services push cannot bring a reason.
--
-- Who may be chosen as "Reports to" (reporting_line.py, ReportsToWidget.tsx):
-- a person of a higher designation, ranked from the lowest:
--
--   Development agent < Senior DA < Supervisor
--     < Executive officer = Communication officer < Admin
--
-- working in the same place: a senior DA in the same Woreda (a senior DA works
-- in one Kebele but is reported to from the whole Woreda, "match" below), a
-- supervisor in the same Woreda, an executive officer in the same Zone; the
-- administrator and a communication officer anywhere. The levels are not
-- written here: they are copied from the geo widget's "oan-location-depth" on
-- every run, for the form; the server reads that key itself.
--
-- The old section's rows are deleted, here and on every run, because the base
-- files (register-metadata/) insert them again. Before that, the rows that
-- name the old section move to da_service_section_02: change requests (pending
-- ones can still be approved, and do not hold back later ones of the record),
-- their documents and verifications, the version history and the section's
-- documents. The new section has all the fields the old one had.
--
-- Idempotent: the section is laid out again from its parts each time.
WITH service AS (
  SELECT s."section_ui_schema"::jsonb AS ui
  FROM "public"."g2p_register_sections" s
  WHERE s."section_id" = 'da_service_section_02'
),
parts AS (
  SELECT
    jsonb_path_query_first(service.ui, '$.** ? (@."panel-id" == "panel_da_position")') AS position_panel,
    jsonb_path_query_first(service.ui, '$.** ? (@."panel-id" == "panel_da_reports_to")') AS reports_to_panel,
    -- The geo widget: from the Work location section while the base files
    -- bring it back, else from where an earlier run put it.
    COALESCE(
      (SELECT jsonb_path_query_first(l."section_ui_schema"::jsonb, '$.** ? (@."widget-id" == "da_geo_hierarchy")')
       FROM "public"."g2p_register_sections" l WHERE l."section_id" = 'da_location_section_03'),
      jsonb_path_query_first(service.ui, '$.** ? (@."widget-id" == "da_geo_hierarchy")')) AS geo
  FROM service
)
UPDATE "public"."g2p_register_sections" s
SET "section_ui_schema" = jsonb_build_object(
      'section-id', COALESCE(s."section_ui_schema"::jsonb ->> 'section-id', 'da_service'),
      'section-title', 'Designation, location and reporting',
      'section-editable', true,
      'panels', jsonb_build_array(jsonb_build_object(
        'panel-id', 'da_designation_location_reporting',
        'panel-orientation', 'vertical',
        -- Each part opens with a sub-heading (oan-sub-heading, a text-only widget of
        -- the staff UI overrides: the platform does not show panel titles).
        'panels', jsonb_build_array(
          jsonb_set(parts.position_panel, '{widgets}',
            jsonb_build_array(jsonb_build_object('widget', 'oan-sub-heading', 'widget-id', 'heading_designation', 'widget-label', 'Designation', 'oan-divider', false))
            || (SELECT COALESCE(jsonb_agg(w), '[]'::jsonb) FROM jsonb_array_elements(parts.position_panel -> 'widgets') w
                WHERE w ->> 'widget' IS DISTINCT FROM 'oan-sub-heading')),
          jsonb_build_object(
            'panel-id', 'panel_da_geo', 'panel-title', 'Work location', 'panel-orientation', 'vertical',
            'widgets', jsonb_build_array(jsonb_build_object('widget', 'oan-sub-heading', 'widget-id', 'heading_work_location', 'widget-label', 'Work location', 'oan-divider', true), parts.geo)),
          jsonb_set(jsonb_set(jsonb_set(jsonb_set(parts.reports_to_panel, '{widgets}',
            jsonb_build_array(jsonb_build_object('widget', 'oan-sub-heading', 'widget-id', 'heading_reporting', 'widget-label', 'Reporting', 'oan-divider', true))
            || (SELECT COALESCE(jsonb_agg(w), '[]'::jsonb) FROM jsonb_array_elements(parts.reports_to_panel -> 'widgets') w
                WHERE w ->> 'widget' IS DISTINCT FROM 'oan-sub-heading')),
            '{widgets,1,oan-reports-to-rank}', jsonb_build_object(
            'field', parts.geo #>> '{oan-location-depth,field}',
            'ranks', jsonb_build_array(
              jsonb_build_array('DEVELOPMENT_AGENT'),
              jsonb_build_array('SENIOR_DA'),
              jsonb_build_array('SUPERVISOR'),
              jsonb_build_array('EXECUTIVE_OFFICER', 'COMMUNICATION_OFFICER'),
              jsonb_build_array('ADMIN')),
            -- The place at which people report to a designation, where it is not
            -- the designation's own level: a senior DA works in one Kebele and is
            -- reported to from the whole Woreda.
            'match', jsonb_build_object('SENIOR_DA', 'woreda'),
            'location', jsonb_build_object(
              'hierarchy', parts.geo #>> '{widget-data-path,hierarchy}',
              'levels', parts.geo #> '{oan-location-depth,levels}',
              'default', parts.geo #> '{oan-location-depth,default}'))),
            -- The person, and the reason when they work in another place. The
            -- reason is a field the section carries, so a change request on
            -- this section may bring it; it is asked for only then, so it is
            -- not part of the widget's "required".
            '{widgets,1,widget-data-path}', jsonb_build_object(
              'value', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.reports_to',
              'reason', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.reports_to_reason')),
            '{widgets,1,oan-optional-keys}', '["reason"]'::jsonb))))),
    "section_description" = 'Designation, location and reporting',
    "section_weightage" = 45
FROM parts
WHERE s."section_id" = 'da_service_section_02'
  AND parts.position_panel IS NOT NULL
  AND parts.reports_to_panel IS NOT NULL
  AND parts.geo IS NOT NULL;

-- Rows that name the old Work location section move to the new one, once its
-- widget is in da_service_section_02. Both sections are on da_details_tab, so
-- tab_id stays. A table that does not exist yet (a new database) is skipped.
DO $$
DECLARE
  t text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
                 WHERE "section_id" = 'da_service_section_02'
                   AND jsonb_path_exists("section_ui_schema"::jsonb, '$.** ? (@."widget-id" == "da_geo_hierarchy")')) THEN
    RETURN;
  END IF;
  FOREACH t IN ARRAY ARRAY[
    'g2p_register_change_requests', 'g2p_change_request_documents', 'g2p_register_verifications',
    'g2p_register_history_das', 'g2p_register_document_history', 'g2p_register_section_documents'
  ] LOOP
    IF to_regclass('"public".' || quote_ident(t)) IS NOT NULL THEN
      EXECUTE format('UPDATE "public".%I SET "section_id" = %L WHERE "section_id" = %L',
                     t, 'da_service_section_02', 'da_location_section_03');
    END IF;
  END LOOP;
END $$;

-- The old Work location section, once its widget is in da_service_section_02.
DELETE FROM "public"."g2p_register_ui_tab_sections"
WHERE "tab_section_id" = 'da_tab_section_location'
  AND EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
              WHERE "section_id" = 'da_service_section_02'
                AND jsonb_path_exists("section_ui_schema"::jsonb, '$.** ? (@."widget-id" == "da_geo_hierarchy")'));

DELETE FROM "public"."g2p_intake_form_ui_tab_sections"
WHERE "tab_section_id" = 'da_intake_section_location'
  AND EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
              WHERE "section_id" = 'da_service_section_02'
                AND jsonb_path_exists("section_ui_schema"::jsonb, '$.** ? (@."widget-id" == "da_geo_hierarchy")'));

DELETE FROM "public"."g2p_register_sections"
WHERE "section_id" = 'da_location_section_03'
  AND EXISTS (SELECT 1 FROM "public"."g2p_register_sections"
              WHERE "section_id" = 'da_service_section_02'
                AND jsonb_path_exists("section_ui_schema"::jsonb, '$.** ? (@."widget-id" == "da_geo_hierarchy")'));

DO $$
DECLARE
  ui jsonb;
BEGIN
  IF EXISTS (SELECT 1 FROM "public"."g2p_register_sections" WHERE "section_id" = 'da_location_section_03') THEN
    RAISE EXCEPTION 'The DA Work location is still a section of its own';
  END IF;
  -- Nested: the inner query is planned only once the table is known to exist.
  IF to_regclass('"public"."g2p_register_change_requests"') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM "public"."g2p_register_change_requests" WHERE "section_id" = 'da_location_section_03') THEN
      RAISE EXCEPTION 'A DA change request is still on the old Work location section';
    END IF;
  END IF;
  SELECT "section_ui_schema"::jsonb INTO ui FROM "public"."g2p_register_sections" WHERE "section_id" = 'da_service_section_02';
  IF jsonb_array_length(COALESCE(ui -> 'panels', '[]'::jsonb)) <> 1
     OR ui #>> '{panels,0,panel-orientation}' IS DISTINCT FROM 'vertical' THEN
    RAISE EXCEPTION 'The DA designation section is not one vertical panel';
  END IF;
  IF (SELECT array_agg(p ->> 'panel-id' ORDER BY n) FROM jsonb_array_elements(ui #> '{panels,0,panels}') WITH ORDINALITY AS a(p, n))
     IS DISTINCT FROM ARRAY['panel_da_position', 'panel_da_geo', 'panel_da_reports_to'] THEN
    RAISE EXCEPTION 'The DA designation section does not hold designation, location and reporting in that order';
  END IF;
  IF ui #> '{panels,0,panels,1,widgets,1,oan-location-depth}' IS NULL THEN
    RAISE EXCEPTION 'The DA Work location has no oan-location-depth';
  END IF;
  IF ui #>> '{panels,0,panels,2,widgets,1,widget-id}' IS DISTINCT FROM 'reports_to'
     OR ui #> '{panels,0,panels,2,widgets,1,oan-reports-to-rank}' IS NULL THEN
    RAISE EXCEPTION 'The DA Reports to has no oan-reports-to-rank';
  END IF;
  IF ui #>> '{panels,0,panels,2,widgets,1,widget-data-path,reason}' IS DISTINCT FROM '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.reports_to_reason'
     OR ui #>> '{panels,0,panels,2,widgets,1,widget-data-path,value}' IS DISTINCT FROM '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.reports_to' THEN
    RAISE EXCEPTION 'The DA Reports to does not write the reason for another place';
  END IF;
END $$;
