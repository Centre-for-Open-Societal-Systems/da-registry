-- Staff register: file import (CSV / XLSX) through the platform's import
-- pipeline. Shown in the staff portal under Staff > Create New Submission >
-- Import from file > Staff Import.
--
-- A chain of its own, apart from the DA import: its own data model
-- (STAFF_IMPORT_FILE), key paths, pattern, enricher
-- (StaffImportFileEnricherService) and template
-- (import_file_to_openg2p_staff.json.j2). A row becomes a submission of the
-- Staff intake form with Source CSV_IMPORT and goes for approval like one
-- typed in. Ids: ...4a20 to ...4a24.

-- The template that splits a row into the sections of the Staff form.
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a20','import_file_to_openg2p_staff.json.j2','templates','import_file_to_openg2p_staff.json.j2','seeder','2026-12-02 00:00:00')
ON CONFLICT ("document_id") DO NOTHING;

-- The import worker always names this model, so the pattern is only there
-- because the column is NOT NULL. The reply uses the registry's common
-- response template.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21','STAFF_IMPORT_FILE','$.data_model=>^STAFF_IMPORT_FILE$','1f0953d4-f0fb-4336-a126-4d0519a74ffc','TRUE')
ON CONFLICT ("data_model_mnemonic") DO UPDATE SET "pattern_for_data_model" = EXCLUDED."pattern_for_data_model",
  "response_template_document_id" = EXCLUDED."response_template_document_id";

INSERT INTO "public"."incoming_model_key_paths" ("key_path_id","data_model_id","key_path_for_message_id","key_path_for_sender","key_path_for_signature","key_path_for_signature_payload","is_list","key_path_for_list_elements") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a22','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21','$.headers.message_id','$.headers.sender_id','$.headers.signature','$.body','FALSE','$.body')
ON CONFLICT ("key_path_id") DO NOTHING;

INSERT INTO "public"."incoming_model_semantic_patterns" ("semantic_pattern_id","data_model_id","register_id","intake_form_id","section_id","pattern_for_register","pattern_for_intake_form","pattern_for_section","key_path_for_business_payload","raw_payload_enricher_class") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a23','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a11',NULL,NULL,'$.headers.sender_id=>^Staff Portal$',NULL,'$.body','StaffImportFileEnricherService')
ON CONFLICT ("semantic_pattern_id") DO UPDATE SET
    "key_path_for_business_payload" = EXCLUDED."key_path_for_business_payload",
    "raw_payload_enricher_class" = EXCLUDED."raw_payload_enricher_class";

INSERT INTO "public"."incoming_templates" ("template_id","register_id","data_model_id","template_document_id","jsonld_expansion_required","created_at","updated_at") VALUES
('IN-TMPL-STAFF-IMPORT','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a20','FALSE','2026-12-02 00:00:00',NULL)
ON CONFLICT ("template_id") DO UPDATE SET "template_document_id" = EXCLUDED."template_document_id";

INSERT INTO "public"."g2p_registry_import_file_configurations" ("import_file_configuration_id","register_id","form_id","data_model_id","import_file_template_mnemonic","import_file_template_description") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a24','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a11','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21','Staff Import','Staff from a CSV or Excel (.xlsx) file')
ON CONFLICT ("import_file_configuration_id") DO UPDATE SET
    "import_file_template_mnemonic" = EXCLUDED."import_file_template_mnemonic",
    "import_file_template_description" = EXCLUDED."import_file_template_description";
