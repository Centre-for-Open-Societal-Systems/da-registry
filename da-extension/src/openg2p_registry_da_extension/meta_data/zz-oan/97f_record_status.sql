-- The record header of a development agent: name, DA-ID, status and the reason
-- for the status, as the platform's own header widget shows them (the same
-- header the Crop Sown register has).
--
-- The record section used to show the DA-ID alone, read-only. It is now the
-- one section whose change request makes a person Inactive, or Active again:
-- the request carries record_status and record_status_reason and nothing else
-- of the person (register_domain/services/record_status.py has the rules). An
-- inactive person is kept, with their history; the register list, search and
-- export show active people unless Inactive is asked for.
--
-- "Archived" is not offered: nothing in the platform or here treats it
-- differently from Inactive.
--
-- The change is applied like every other DA change, without an approval in the
-- registry: it is approved in DA Services (awe_meta_data/20_approval_stage.sql).
--
-- Idempotent: the section's schema is written whole.
UPDATE "public"."g2p_register_sections"
SET "section_ui_schema" = $schema${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "header-section",
       "widget-id": "registry-header",
       "widget-type": "group",
       "widget-data-path": {
        "name": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.record_name",
        "status": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.record_status",
        "createdAt": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.created_at",
        "createdBy": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.created_by",
        "functionalId": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.functional_record_id",
        "statusReason": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.record_status_reason",
        "lastApprovedAt": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.last_approved_at",
        "lastApprovedBy": "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.last_approved_by"
       },
       "widget-data-format": {"nameColor": "#ED7C22", "statusColors": {"ACTIVE": "#16A34A", "INACTIVE": "#D97706"}},
       "widget-field-config": {
        "status": {
         "data-source": {
          "type": "static",
          "options": [
           {"label": "Active", "value": "ACTIVE"},
           {"label": "Inactive", "value": "INACTIVE"}
          ]
         }
        }
       }
      }
     ],
     "panel-id": "panel_da_record",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "da_record_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "da_record",
 "section-title": "",
 "section-editable": true
}$schema$::jsonb
WHERE "section_id" = 'da_record_section_00'
  AND "register_id" = '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90';
