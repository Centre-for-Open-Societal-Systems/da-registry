-- Staff register: staff members of the Ministry of Agriculture and the bureaus.
-- In a folder of its own (zz-staff), which the seed runs after zz-oan: the DA
-- overlays there are not for this register.
--
-- The register stands on its own. Everything of it is written out here: the
-- register definition, the list / search / filter schema, the five sections of
-- the form, the record tab and the intake form. Nothing is read from the DA
-- register's rows, so a change to the DA form changes nothing here, and a
-- change here changes nothing for DA. (The form started as the form of a
-- development agent; it is Staff's own now and is edited here.)
--
-- Department and Designation (the field "position") are Master Data code
-- lists (STAFF_DEPARTMENT, STAFF_POSITION), made from the Ministry's units and designations; Marital
-- status is the registry's DA_MARITAL_STATUS list, the same five values for
-- both registers. Gender and Salutation are the common lists.
-- Not here yet: Education and Family members (they need child registers).
--
-- Ids: register ...4a10, intake form ...4a11, intake form tab ...4a12; section
-- and tab ids start with "staff_". The Staff ID ("STAFF-" and 10 digits) comes
-- from the ID generator pool "staff" (id-generator.yaml / registry.idgenerator
-- in the Helm values) and register_domain/id_generator.
--
-- Approval. Registering a staff member (web form or file import) uses the
-- two-stage policy registry.intake_form.da, the same stages and approvers as
-- a development agent. A change to a staff member has a policy of its own,
-- registry.change_request.staff, with the same two stages and approvers
-- (awe_meta_data/50_staff_change_request.sql): a change to a development
-- agent is applied without an approval here, a change to staff is not.

-- 1. Register definition
INSERT INTO "public"."g2p_register_definitions" ("register_id","register_mnemonic","register_subject","register_description","master_register_id","register_rank","functional_id_generation_required","register_purpose","program_id","program_mnemonic","register_icon","has_image","dedup_is_enabled","dedup_threshold_score","completion_score_required","outgest_applicable","requires_registrant_authentication","registrant_authentication_validity_days","registrant_re_auth_warning_days_before") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','Staff','Staff','Staff register: the list of staff members and their identity',NULL,2,'TRUE','REGISTER',NULL,NULL,'','FALSE','TRUE',70,'FALSE','FALSE','FALSE',730,30)
ON CONFLICT ("register_id") DO UPDATE SET
    "register_mnemonic" = EXCLUDED."register_mnemonic", "register_subject" = EXCLUDED."register_subject",
    "register_description" = EXCLUDED."register_description", "register_rank" = EXCLUDED."register_rank",
    "functional_id_generation_required" = EXCLUDED."functional_id_generation_required",
    "register_purpose" = EXCLUDED."register_purpose", "has_image" = EXCLUDED."has_image",
    "dedup_is_enabled" = EXCLUDED."dedup_is_enabled", "dedup_threshold_score" = EXCLUDED."dedup_threshold_score",
    "completion_score_required" = EXCLUDED."completion_score_required", "outgest_applicable" = EXCLUDED."outgest_applicable";

-- 2. List columns, search and filters
INSERT INTO "public"."g2p_register_schemas" ("register_id","deduplicate_schema","search_result_schema","filter_schema") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10',
$staff$[
 {
  "field_name": "foundational_id",
  "match_type": "exact",
  "weight": 1.0
 }
]$staff$::json,
$staff$[
 {
  "order": 1,
  "field_name": "functional_record_id",
  "display_label": "Staff ID"
 },
 {
  "order": 2,
  "field_name": "foundational_id",
  "display_label": "Fayda ID (FAN)"
 },
 {
  "order": 3,
  "field_name": "mobile_number",
  "display_label": "Phone number"
 },
 {
  "order": 4,
  "field_name": "position",
  "display_label": "Designation"
 },
 {
  "order": 5,
  "field_name": "woreda_name",
  "display_label": "Woreda"
 },
 {
  "order": 6,
  "field_name": "kebele_name",
  "display_label": "Kebele"
 }
]$staff$::json,
$staff$[
 {
  "order": 1,
  "field_name": "first_name",
  "filter_type": "text",
  "display_label": "Name",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 2,
  "field_name": "foundational_id",
  "filter_type": "text",
  "display_label": "Fayda ID (FAN)",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 3,
  "field_name": "mobile_number",
  "filter_type": "text",
  "display_label": "Phone number",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 4,
  "field_name": "region_name",
  "filter_type": "text",
  "display_label": "Region",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 5,
  "field_name": "woreda_name",
  "filter_type": "text",
  "display_label": "Woreda",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 6,
  "field_name": "kebele_name",
  "filter_type": "text",
  "display_label": "Kebele",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 7,
  "field_name": "department",
  "filter_type": "dropdown",
  "display_label": "Department",
  "options_source": [
   {
    "label": "Ministry of Agriculture",
    "value": "MINISTRY_OF_AGRICULTURE"
   },
   {
    "label": "Agriculture and Horticulture Development Sector State Minister Office",
    "value": "AGRICULTURE_AND_HORTICULTURE_DEVELOPMENT_SECTOR_STATE_MINISTER_OFFICE"
   },
   {
    "label": "Crop Development Lead Executive Office",
    "value": "CROP_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Plant Protection Lead Executive Office",
    "value": "PLANT_PROTECTION_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Horticulture Development Lead Executive Office",
    "value": "HORTICULTURE_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Cotton Development Lead Executive Office",
    "value": "COTTON_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Agriculture and Horticulture Extension Lead Executive Office",
    "value": "AGRICULTURE_AND_HORTICULTURE_EXTENSION_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Livestock and Fisheries Resource Development Sector State Minister Office",
    "value": "LIVESTOCK_AND_FISHERIES_RESOURCE_DEVELOPMENT_SECTOR_STATE_MINISTER_OFFICE"
   },
   {
    "label": "Feed Resource Development Lead Executive Office",
    "value": "FEED_RESOURCE_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Animal Health and Veterinary Public Health Lead Executive Office",
    "value": "ANIMAL_HEALTH_AND_VETERINARY_PUBLIC_HEALTH_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Livestock and Fisheries Development Lead Executive Office",
    "value": "LIVESTOCK_AND_FISHERIES_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Livestock and Fisheries Extension Lead Executive Office",
    "value": "LIVESTOCK_AND_FISHERIES_EXTENSION_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Natural Resource Development Sector State Minister Office",
    "value": "NATURAL_RESOURCE_DEVELOPMENT_SECTOR_STATE_MINISTER_OFFICE"
   },
   {
    "label": "Rural Land Administration and Use Lead Executive Office",
    "value": "RURAL_LAND_ADMINISTRATION_AND_USE_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Natural Resource Development, Protection and Utilization Lead Executive Office",
    "value": "NATURAL_RESOURCE_DEVELOPMENT_PROTECTION_AND_UTILIZATION_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Small Holders Irrigation Development Lead Executive Office",
    "value": "SMALL_HOLDERS_IRRIGATION_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Soil Resource Development Lead Executive Office",
    "value": "SOIL_RESOURCE_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Agricultural Investment and Input Supply Sector State Minister Office",
    "value": "AGRICULTURAL_INVESTMENT_AND_INPUT_SUPPLY_SECTOR_STATE_MINISTER_OFFICE"
   },
   {
    "label": "Agricultural Input Supply and Distribution Lead Executive Office",
    "value": "AGRICULTURAL_INPUT_SUPPLY_AND_DISTRIBUTION_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Agricultural Mechanization Lead Executive Office",
    "value": "AGRICULTURAL_MECHANIZATION_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Agricultural Investment Product Marketing Lead Executive Office",
    "value": "AGRICULTURAL_INVESTMENT_PRODUCT_MARKETING_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Urban Agriculture Development Lead Executive Office",
    "value": "URBAN_AGRICULTURE_DEVELOPMENT_LEAD_EXECUTIVE_OFFICE"
   },
   {
    "label": "Lead Executive for Policy and Strategy Study and Research",
    "value": "LEAD_EXECUTIVE_FOR_POLICY_AND_STRATEGY_STUDY_AND_RESEARCH"
   },
   {
    "label": "Food Security Coordination Office",
    "value": "FOOD_SECURITY_COORDINATION_OFFICE"
   },
   {
    "label": "Food and Nutrition Office",
    "value": "FOOD_AND_NUTRITION_OFFICE"
   },
   {
    "label": "Chief Executive Office",
    "value": "CHIEF_EXECUTIVE_OFFICE"
   },
   {
    "label": "Information and Communication Technology Executive Office",
    "value": "INFORMATION_AND_COMMUNICATION_TECHNOLOGY_EXECUTIVE_OFFICE"
   },
   {
    "label": "Procurement Executive Office",
    "value": "PROCUREMENT_EXECUTIVE_OFFICE"
   },
   {
    "label": "Finance Executive Office",
    "value": "FINANCE_EXECUTIVE_OFFICE"
   },
   {
    "label": "Competency and Human Resource Administration Executive Office",
    "value": "COMPETENCY_AND_HUMAN_RESOURCE_ADMINISTRATION_EXECUTIVE_OFFICE"
   },
   {
    "label": "Strategic Affairs Executive Office",
    "value": "STRATEGIC_AFFAIRS_EXECUTIVE_OFFICE"
   },
   {
    "label": "Organizational Change Executive Office",
    "value": "ORGANIZATIONAL_CHANGE_EXECUTIVE_OFFICE"
   },
   {
    "label": "Women, Children and Youth Inclusion Executive Office",
    "value": "WOMEN_CHILDREN_AND_YOUTH_INCLUSION_EXECUTIVE_OFFICE"
   },
   {
    "label": "Basic Service Executive Office",
    "value": "BASIC_SERVICE_EXECUTIVE_OFFICE"
   },
   {
    "label": "Head of Ministry Office",
    "value": "HEAD_OF_MINISTRY_OFFICE"
   },
   {
    "label": "Public Relation and Communication Executive Office",
    "value": "PUBLIC_RELATION_AND_COMMUNICATION_EXECUTIVE_OFFICE"
   },
   {
    "label": "Legal Service Executive Office",
    "value": "LEGAL_SERVICE_EXECUTIVE_OFFICE"
   },
   {
    "label": "Audit Executive Office",
    "value": "AUDIT_EXECUTIVE_OFFICE"
   },
   {
    "label": "Ethics and Anti-Corruption Executive Office",
    "value": "ETHICS_AND_ANTI_CORRUPTION_EXECUTIVE_OFFICE"
   },
   {
    "label": "Ethiopian Agricultural Transformation Institute (ATI)",
    "value": "ETHIOPIAN_AGRICULTURAL_TRANSFORMATION_INSTITUTE_ATI"
   },
   {
    "label": "Ethiopian Institute of Agricultural Research (EIAR)",
    "value": "ETHIOPIAN_INSTITUTE_OF_AGRICULTURAL_RESEARCH_EIAR"
   },
   {
    "label": "Ethiopian Agricultural Authority (EAA)",
    "value": "ETHIOPIAN_AGRICULTURAL_AUTHORITY_EAA"
   },
   {
    "label": "Ethiopian Cooperative Commission",
    "value": "ETHIOPIAN_COOPERATIVE_COMMISSION"
   },
   {
    "label": "Ethiopian Coffee and Tea Authority",
    "value": "ETHIOPIAN_COFFEE_AND_TEA_AUTHORITY"
   },
   {
    "label": "Animal Health Institute (AHI)",
    "value": "ANIMAL_HEALTH_INSTITUTE_AHI"
   },
   {
    "label": "Livestock Development Institute (LDI)",
    "value": "LIVESTOCK_DEVELOPMENT_INSTITUTE_LDI"
   },
   {
    "label": "Ethiopian Forestry Development (EFD)",
    "value": "ETHIOPIAN_FORESTRY_DEVELOPMENT_EFD"
   },
   {
    "label": "Ethiopian Biodiversity Institute (EBI)",
    "value": "ETHIOPIAN_BIODIVERSITY_INSTITUTE_EBI"
   },
   {
    "label": "Oromia Bureau of Agriculture",
    "value": "OROMIA_BUREAU_OF_AGRICULTURE"
   },
   {
    "label": "Amhara Bureau of Agriculture",
    "value": "AMHARA_BUREAU_OF_AGRICULTURE"
   },
   {
    "label": "Amhara Livestock and Fisheries Resources Development Bureau",
    "value": "AMHARA_LIVESTOCK_AND_FISHERIES_RESOURCES_DEVELOPMENT_BUREAU"
   },
   {
    "label": "Tigray Bureau of Agriculture and Rural Development",
    "value": "TIGRAY_BUREAU_OF_AGRICULTURE_AND_RURAL_DEVELOPMENT"
   },
   {
    "label": "Afar Agriculture and Natural Resource Development Bureau",
    "value": "AFAR_AGRICULTURE_AND_NATURAL_RESOURCE_DEVELOPMENT_BUREAU"
   },
   {
    "label": "Afar Bureau of Livestock and Fishery Resource Development",
    "value": "AFAR_BUREAU_OF_LIVESTOCK_AND_FISHERY_RESOURCE_DEVELOPMENT"
   },
   {
    "label": "Sidama Agriculture Bureau",
    "value": "SIDAMA_AGRICULTURE_BUREAU"
   },
   {
    "label": "Sidama Livestock Resource Development Bureau",
    "value": "SIDAMA_LIVESTOCK_RESOURCE_DEVELOPMENT_BUREAU"
   },
   {
    "label": "South Ethiopia Region Bureau of Agriculture",
    "value": "SOUTH_ETHIOPIA_REGION_BUREAU_OF_AGRICULTURE"
   },
   {
    "label": "Central Ethiopia Region Bureau of Agriculture",
    "value": "CENTRAL_ETHIOPIA_REGION_BUREAU_OF_AGRICULTURE"
   },
   {
    "label": "South West Ethiopia Peoples Region Bureau of Agriculture",
    "value": "SOUTH_WEST_ETHIOPIA_PEOPLES_REGION_BUREAU_OF_AGRICULTURE"
   },
   {
    "label": "Somali Regional State Bureau of Agriculture",
    "value": "SOMALI_REGIONAL_STATE_BUREAU_OF_AGRICULTURE"
   },
   {
    "label": "Benishangul Gumuz Regional State Agriculture Bureau",
    "value": "BENISHANGUL_GUMUZ_REGIONAL_STATE_AGRICULTURE_BUREAU"
   },
   {
    "label": "Gambella Region Agriculture and Natural Resources Bureau",
    "value": "GAMBELLA_REGION_AGRICULTURE_AND_NATURAL_RESOURCES_BUREAU"
   },
   {
    "label": "Harari Region Agricultural Bureau, Livestock and Fishery Office",
    "value": "HARARI_REGION_AGRICULTURAL_BUREAU_LIVESTOCK_AND_FISHERY_OFFICE"
   },
   {
    "label": "Dire Dawa Agriculture, Water, Mines and Energy Bureau",
    "value": "DIRE_DAWA_AGRICULTURE_WATER_MINES_AND_ENERGY_BUREAU"
   },
   {
    "label": "Addis Ababa Farmers and Urban Agriculture Development Commission",
    "value": "ADDIS_ABABA_FARMERS_AND_URBAN_AGRICULTURE_DEVELOPMENT_COMMISSION"
   },
   {
    "label": "Bureau Sector Wing (Crops, Livestock, Natural Resources)",
    "value": "BUREAU_SECTOR_WING_CROPS_LIVESTOCK_NATURAL_RESOURCES"
   },
   {
    "label": "Directorate",
    "value": "DIRECTORATE"
   },
   {
    "label": "Zone Agriculture Office",
    "value": "ZONE_AGRICULTURE_OFFICE"
   },
   {
    "label": "Woreda Agriculture Office",
    "value": "WOREDA_AGRICULTURE_OFFICE"
   },
   {
    "label": "Woreda Extension Team",
    "value": "WOREDA_EXTENSION_TEAM"
   },
   {
    "label": "Woreda Supervision",
    "value": "WOREDA_SUPERVISION"
   },
   {
    "label": "Woreda Technical Team",
    "value": "WOREDA_TECHNICAL_TEAM"
   },
   {
    "label": "Farmer Training Centre",
    "value": "FARMER_TRAINING_CENTRE"
   }
  ],
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 8,
  "field_name": "position",
  "filter_type": "dropdown",
  "display_label": "Designation",
  "options_source": [
   {
    "label": "Minister",
    "value": "MINISTER"
   },
   {
    "label": "State Minister",
    "value": "STATE_MINISTER"
   },
   {
    "label": "Lead Executive Officer",
    "value": "LEAD_EXECUTIVE_OFFICER"
   },
   {
    "label": "Lead Executive for Policy and Strategy Study and Research",
    "value": "LEAD_EXECUTIVE_FOR_POLICY_AND_STRATEGY_STUDY_AND_RESEARCH"
   },
   {
    "label": "Head of Food Security Coordination Office",
    "value": "HEAD_OF_FOOD_SECURITY_COORDINATION_OFFICE"
   },
   {
    "label": "Head of Food and Nutrition Office",
    "value": "HEAD_OF_FOOD_AND_NUTRITION_OFFICE"
   },
   {
    "label": "Chief Executive Officer",
    "value": "CHIEF_EXECUTIVE_OFFICER"
   },
   {
    "label": "Executive Officer",
    "value": "EXECUTIVE_OFFICER"
   },
   {
    "label": "Head of Ministry Office",
    "value": "HEAD_OF_MINISTRY_OFFICE"
   },
   {
    "label": "Director General",
    "value": "DIRECTOR_GENERAL"
   },
   {
    "label": "Commissioner",
    "value": "COMMISSIONER"
   },
   {
    "label": "Bureau Head",
    "value": "BUREAU_HEAD"
   },
   {
    "label": "Deputy Bureau Head",
    "value": "DEPUTY_BUREAU_HEAD"
   },
   {
    "label": "Office Head",
    "value": "OFFICE_HEAD"
   },
   {
    "label": "Deputy Commissioner",
    "value": "DEPUTY_COMMISSIONER"
   },
   {
    "label": "Director",
    "value": "DIRECTOR"
   },
   {
    "label": "Zone Office Head",
    "value": "ZONE_OFFICE_HEAD"
   },
   {
    "label": "Woreda Office Head",
    "value": "WOREDA_OFFICE_HEAD"
   },
   {
    "label": "Woreda Extension Team Leader",
    "value": "WOREDA_EXTENSION_TEAM_LEADER"
   },
   {
    "label": "Woreda Supervisor",
    "value": "WOREDA_SUPERVISOR"
   },
   {
    "label": "Subject Matter Specialist",
    "value": "SUBJECT_MATTER_SPECIALIST"
   },
   {
    "label": "FTC Head",
    "value": "FTC_HEAD"
   },
   {
    "label": "Development Agent",
    "value": "DEVELOPMENT_AGENT"
   }
  ],
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 9,
  "field_name": "source",
  "filter_type": "dropdown",
  "display_label": "Source",
  "options_source": [
   {
    "label": "Web intake",
    "value": "WEB_INTAKE"
   },
   {
    "label": "File import",
    "value": "CSV_IMPORT"
   }
  ],
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 10,
  "field_name": "region_code",
  "filter_type": "text",
  "display_label": "Region code (Master Data)",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 11,
  "field_name": "zone_code",
  "filter_type": "text",
  "display_label": "Zone code (Master Data)",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 12,
  "field_name": "woreda_code",
  "filter_type": "text",
  "display_label": "Woreda code (Master Data)",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 13,
  "field_name": "kebele_code",
  "filter_type": "text",
  "display_label": "Kebele code (Master Data)",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 14,
  "field_name": "geo_lowest_level_value_id",
  "filter_type": "text",
  "display_label": "Kebele ID",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 15,
  "field_name": "last_approved_at",
  "filter_type": "date_range",
  "display_label": "Approved since",
  "allowed_operators": [
   "gt",
   "gte",
   "lt",
   "lte",
   "between"
  ]
 },
 {
  "order": 16,
  "field_name": "record_status",
  "filter_type": "dropdown",
  "display_label": "Record status",
  "options_source": [
   {
    "label": "Active",
    "value": "ACTIVE"
   },
   {
    "label": "Inactive",
    "value": "INACTIVE"
   },
   {
    "label": "Archived",
    "value": "ARCHIVED"
   }
  ],
  "allowed_operators": [
   "eq",
   "in"
  ]
 }
]$staff$::json)
ON CONFLICT ("register_id") DO UPDATE SET
    "deduplicate_schema" = EXCLUDED."deduplicate_schema", "search_result_schema" = EXCLUDED."search_result_schema",
    "filter_schema" = EXCLUDED."filter_schema";

-- 3. The sections of the form
INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_record_section_00','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10',FALSE,'staff_record','Staff record identifiers (Staff ID; system generated, read-only)',FALSE,0,FALSE,0,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "functional_record_id",
       "widget-type": "input",
       "widget-label": "Staff ID",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.functional_record_id"
      }
     ],
     "panel-id": "panel_staff_record",
     "panel-title": "Staff record",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_record_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_record",
 "section-title": "Staff record",
 "section-editable": false
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_identity_section_01','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10',FALSE,'staff_identity','Staff personal details',FALSE,0,FALSE,35,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "header-section",
       "widget-id": "da_photo",
       "widget-type": "group",
       "widget-label": "Photo",
       "widget-variant": "oan-profile-photo",
       "widget-readonly": false,
       "widget-required": false,
       "widget-data-path": {
        "image": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.record_image_document_id",
        "imageUrl": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.record_image_url"
       },
       "widget-data-format": {
        "imageSize": 160,
        "jpegQuality": 0.85,
        "maxDimension": 1024
       },
       "widget-data-validation": {
        "maxSizeKb": 2048
       }
      }
     ],
     "panel-id": "panel_staff_photo",
     "panel-title": "Photo",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "select",
       "widget-id": "prefix",
       "widget-type": "input",
       "widget-label": "Salutation",
       "widget-readonly": false,
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.prefix",
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "params": {
         "page_size": 500,
         "attribute_id": "PREFIX"
        },
        "service": "attributes",
        "endpoint": "values",
        "labelKey": "value_display",
        "valueKey": "value_id"
       }
      },
      {
       "widget": "text",
       "widget-id": "first_name",
       "widget-type": "input",
       "widget-label": "Name",
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.first_name",
       "widget-data-validation": {
        "pattern": "^[A-Za-z\\u1200-\\u137F][A-Za-z\\u1200-\\u137F\\s'-]*$",
        "patternMessage": "Use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only."
       }
      },
      {
       "widget": "text",
       "widget-id": "middle_name",
       "widget-type": "input",
       "widget-label": "Father's name",
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.middle_name",
       "widget-data-validation": {
        "pattern": "^[A-Za-z\\u1200-\\u137F][A-Za-z\\u1200-\\u137F\\s'-]*$",
        "patternMessage": "Use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only."
       }
      },
      {
       "widget": "text",
       "widget-id": "last_name",
       "widget-type": "input",
       "widget-label": "Grandfather's name",
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.last_name",
       "widget-data-validation": {
        "pattern": "^[A-Za-z\\u1200-\\u137F][A-Za-z\\u1200-\\u137F\\s'-]*$",
        "patternMessage": "Use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only."
       }
      }
     ],
     "panel-id": "panel_staff_names",
     "panel-title": "Name",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "foundational_id",
       "widget-type": "input",
       "widget-label": "Fayda ID (FAN)",
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.foundational_id",
       "widget-data-validation": {
        "pattern": "^[0-9]{16}$",
        "patternMessage": "Enter the Fayda ID (FAN) as exactly 16 digits."
       }
      },
      {
       "widget": "select",
       "widget-id": "gender",
       "widget-type": "input",
       "widget-label": "Gender",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.gender",
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "params": {
         "page_size": 500,
         "attribute_id": "GENDER"
        },
        "service": "attributes",
        "endpoint": "values",
        "labelKey": "value_display",
        "valueKey": "value_id"
       }
      },
      {
       "widget": "select",
       "widget-id": "marital_status",
       "widget-type": "input",
       "widget-label": "Marital status",
       "widget-readonly": false,
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.marital_status",
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "params": {
         "page_size": 500,
         "attribute_id": "DA_MARITAL_STATUS"
        },
        "service": "attributes",
        "endpoint": "values",
        "labelKey": "value_display",
        "valueKey": "value_id"
       }
      },
      {
       "widget": "date",
       "widget-id": "birth_date",
       "widget-type": "input",
       "widget-label": "Date of birth",
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.birth_date",
       "widget-data-format": {
        "calendar": "ethiopic",
        "dateFormat": "DD/MM/YYYY",
        "inputMethod": "picker",
        "dateConstraint": "past-only"
       },
       "widget-data-options": {
        "actions": [
         {
          "action": "require",
          "condition": {
           "field": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.birth_year_ec",
           "operator": "empty"
          }
         }
        ],
        "maxDate": "today",
        "minDate": "1927-09-12",
        "maxDateMessage": "Enter a date of birth that has passed.",
        "minDateMessage": "Enter a date of birth in 1920 of the Ethiopian calendar or later."
       }
      }
     ],
     "panel-id": "panel_staff_personal",
     "panel-title": "Personal",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_identity_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_identity",
 "section-title": "Personal details",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_contact_section_04','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10',FALSE,'staff_contact','Staff contact details and home address',FALSE,0,FALSE,20,
$staff${
 "panels": [
  {
   "panels": [
    {
     "panels": [
      {
       "widgets": [
        {
         "widget": "text",
         "widget-id": "mobile_number",
         "widget-type": "input",
         "widget-label": "Phone number",
         "widget-required": true,
         "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.mobile_number",
         "widget-data-validation": {
          "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
          "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
         }
        },
        {
         "widget": "text",
         "widget-id": "telegram_number",
         "widget-type": "input",
         "widget-label": "Telegram number",
         "widget-required": false,
         "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.telegram_number",
         "widget-data-validation": {
          "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
          "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
         }
        },
        {
         "widget": "text",
         "widget-id": "alternate_number",
         "widget-type": "input",
         "widget-label": "Other phone number",
         "widget-required": false,
         "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.alternate_number",
         "widget-data-validation": {
          "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
          "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
         }
        }
       ],
       "panel-id": "panel_staff_phones",
       "panel-title": "Phone",
       "panel-orientation": "vertical"
      },
      {
       "widgets": [
        {
         "widget": "text",
         "widget-id": "email",
         "widget-type": "input",
         "widget-label": "Email",
         "widget-required": true,
         "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.email",
         "widget-data-validation": {
          "pattern": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$",
          "patternMessage": "Enter a valid email address."
         }
        }
       ],
       "panel-id": "panel_staff_email",
       "panel-title": "Email",
       "panel-orientation": "vertical"
      }
     ],
     "panel-id": "staff_contact_row",
     "panel-orientation": "horizontal"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "address_line_1",
       "widget-type": "input",
       "widget-label": "Home address",
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.address_line_1",
       "widget-data-validation": {
        "maxLength": 100
       }
      }
     ],
     "panel-id": "staff_home_address_row",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_contact_layout",
   "panel-orientation": "vertical"
  }
 ],
 "section-id": "staff_contact",
 "section-title": "Contact details and home address",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_service_section_02','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10',FALSE,'staff_service','Staff department, designation and reporting',FALSE,0,FALSE,25,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "select",
       "widget-id": "department",
       "widget-type": "input",
       "widget-label": "Department",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.department",
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "params": {
         "page_size": 500,
         "attribute_id": "STAFF_DEPARTMENT"
        },
        "service": "attributes",
        "endpoint": "values",
        "labelKey": "value_display",
        "valueKey": "value_id"
       }
      },
      {
       "widget": "select",
       "widget-id": "position",
       "widget-type": "input",
       "widget-label": "Designation",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.position",
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "params": {
         "page_size": 500,
         "attribute_id": "STAFF_POSITION"
        },
        "service": "attributes",
        "endpoint": "values",
        "labelKey": "value_display",
        "valueKey": "value_id"
       }
      },
      {
       "widget": "date",
       "widget-id": "joined_date",
       "widget-type": "input",
       "widget-label": "Joining date",
       "widget-readonly": false,
       "widget-required": false,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.joined_date",
       "widget-data-format": {
        "calendar": "ethiopic",
        "dateFormat": "DD/MM/YYYY",
        "inputMethod": "picker",
        "dateConstraint": "past-only"
       },
       "widget-data-options": {
        "maxDate": "today",
        "maxDateMessage": "Enter a joining date that has passed."
       }
      }
     ],
     "panel-id": "panel_staff_position",
     "panel-title": "Department and designation",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "oan-reports-to",
       "widget-id": "reports_to",
       "oan-lookup": {
        "page_size": 10,
        "register_id": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10",
        "position_attribute": "STAFF_POSITION"
       },
       "widget-type": "input",
       "widget-label": "Reports to (ID)",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.reports_to",
       "widget-data-options": {
        "actions": [
         {
          "action": "hide",
          "condition": {
           "field": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.position",
           "value": "MINISTER",
           "operator": "equals"
          }
         }
        ]
       }
      }
     ],
     "panel-id": "panel_staff_reports_to",
     "panel-title": "Reports to",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_professional_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_service",
 "section-title": "Designation and reporting",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_location_section_03','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10',FALSE,'staff_location','Staff work location',FALSE,0,FALSE,20,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "geo-hierarchy",
       "widget-id": "staff_geo_hierarchy",
       "widget-type": "input",
       "widget-label": "Region, zone, woreda and kebele",
       "widget-required": false,
       "widget-data-path": {
        "value": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.geo_lowest_level_value_id",
        "hierarchy": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.geo_code_hierarchy_json"
       },
       "widget-geo-layout": {
        "columnSpan": 1
       },
       "oan-location-depth": {
        "field": "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10.position",
        "levels": {
         "DIRECTOR": "region",
         "FTC_HEAD": "kebele",
         "MINISTER": "none",
         "BUREAU_HEAD": "region",
         "OFFICE_HEAD": "region",
         "COMMISSIONER": "none",
         "STATE_MINISTER": "none",
         "DIRECTOR_GENERAL": "none",
         "ZONE_OFFICE_HEAD": "zone",
         "DEVELOPMENT_AGENT": "kebele",
         "EXECUTIVE_OFFICER": "none",
         "WOREDA_SUPERVISOR": "woreda",
         "DEPUTY_BUREAU_HEAD": "region",
         "WOREDA_OFFICE_HEAD": "woreda",
         "DEPUTY_COMMISSIONER": "region",
         "LEAD_EXECUTIVE_OFFICER": "none",
         "CHIEF_EXECUTIVE_OFFICER": "none",
         "HEAD_OF_MINISTRY_OFFICE": "none",
         "SUBJECT_MATTER_SPECIALIST": "woreda",
         "WOREDA_EXTENSION_TEAM_LEADER": "woreda",
         "HEAD_OF_FOOD_AND_NUTRITION_OFFICE": "none",
         "HEAD_OF_FOOD_SECURITY_COORDINATION_OFFICE": "none",
         "LEAD_EXECUTIVE_FOR_POLICY_AND_STRATEGY_STUDY_AND_RESEARCH": "none"
        },
        "default": "kebele"
       },
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "service": "master-data",
        "levelsEndpoint": "get-all-g2p-geo-levels",
        "valuesEndpoint": "geo-level-values"
       },
       "widget-data-options": {}
      }
     ],
     "panel-id": "panel_staff_geo",
     "panel-column-span": 1,
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "panel_staff_location_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_location",
 "section-title": "Work location",
 "section-editable": true,
 "section-column-span": 2,
 "section-supporting-documents": []
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

-- 4. Record page: tab and its sections
INSERT INTO "public"."g2p_register_ui_tabs" ("tab_id","register_id","tab_label","tab_order","is_active") VALUES
('staff_details_tab','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_details',0,'TRUE')
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."g2p_register_ui_tab_sections" ("tab_section_id","register_id","tab_id","section_id","section_order") VALUES
('staff_tab_section_record','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_details_tab','staff_record_section_00',5),
('staff_tab_section_identity','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_details_tab','staff_identity_section_01',10),
('staff_tab_section_contact','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_details_tab','staff_contact_section_04',15),
('staff_tab_section_service','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_details_tab','staff_service_section_02',17),
('staff_tab_section_location','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','staff_details_tab','staff_location_section_03',25)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 5. Intake form, its tab and the tab's sections
INSERT INTO "public"."g2p_intake_form_definitions" ("form_id","register_id","form_mnemonic","form_description","number_of_verifications","used_only_in_ingestion_pipeline") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a11','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','Staff registration','Staff registration',1,'FALSE')
ON CONFLICT ("form_id") DO UPDATE SET
    "form_mnemonic" = EXCLUDED."form_mnemonic", "form_description" = EXCLUDED."form_description",
    "number_of_verifications" = EXCLUDED."number_of_verifications";

INSERT INTO "public"."g2p_intake_form_ui_tabs" ("tab_id","form_id","tab_label","tab_order") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a12','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a11','Staff registration',1)
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order";

INSERT INTO "public"."g2p_intake_form_ui_tab_sections" ("tab_section_id","tab_id","section_id","section_order") VALUES
('staff_intake_section_identity','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a12','staff_identity_section_01',10),
('staff_intake_section_contact','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a12','staff_contact_section_04',15),
('staff_intake_section_service','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a12','staff_service_section_02',17),
('staff_intake_section_location','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a12','staff_location_section_03',30)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 6. Approval (see the note at the top)
INSERT INTO "public"."g2p_registry_awe_policy_configurations" ("awe_policy_config_id","policy_scope","register_id","intake_form_id","section_id","policy_type","policy_key","context_field_names") VALUES
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a30','REGISTER','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','','','registry.change_request','registry.change_request.staff',NULL),
('7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a31','INTAKE_FORM','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a11','','registry.intake_form','registry.intake_form.da',NULL)
ON CONFLICT ("awe_policy_config_id") DO UPDATE SET
    "policy_scope" = EXCLUDED."policy_scope", "register_id" = EXCLUDED."register_id",
    "intake_form_id" = EXCLUDED."intake_form_id", "section_id" = EXCLUDED."section_id",
    "policy_type" = EXCLUDED."policy_type", "policy_key" = EXCLUDED."policy_key";

-- 7. Labels. The staff portal labels a field by its name, one label for the
-- whole registry; the register list (ui/staff-ui override of
-- register/[type]/page.tsx) takes "<key>_staff" first, so the Staff list reads
-- "Staff ID" where the DA list reads "DA-ID" / "Development agent ID".
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "staff": "Staff",
 "staff_details": "Staff details",
 "functional_record_id_staff": "Staff ID",
 "department": "Department",
 "position": "Designation"
}'::jsonb)::json
WHERE "language_code" = 'en';

UPDATE "public"."registry_languages"
SET "core_translation" = (COALESCE("core_translation"::jsonb, '{}'::jsonb) || '{"id_staff": "Staff ID"}'::jsonb)::json
WHERE "language_code" = 'en';

-- The designations as the Staff list names them. The list shows the stored code
-- of a value and names it by a translation; "<code>_staff" is read first, so a
-- code the DA register also has (EXECUTIVE_OFFICER, DEVELOPMENT_AGENT) keeps
-- the DA wording on the DA list. The same names as the STAFF_POSITION list.
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "MINISTER_staff": "Minister",
 "STATE_MINISTER_staff": "State Minister",
 "LEAD_EXECUTIVE_OFFICER_staff": "Lead Executive Officer",
 "LEAD_EXECUTIVE_FOR_POLICY_AND_STRATEGY_STUDY_AND_RESEARCH_staff": "Lead Executive for Policy and Strategy Study and Research",
 "HEAD_OF_FOOD_SECURITY_COORDINATION_OFFICE_staff": "Head of Food Security Coordination Office",
 "HEAD_OF_FOOD_AND_NUTRITION_OFFICE_staff": "Head of Food and Nutrition Office",
 "CHIEF_EXECUTIVE_OFFICER_staff": "Chief Executive Officer",
 "EXECUTIVE_OFFICER_staff": "Executive Officer",
 "HEAD_OF_MINISTRY_OFFICE_staff": "Head of Ministry Office",
 "DIRECTOR_GENERAL_staff": "Director General",
 "COMMISSIONER_staff": "Commissioner",
 "BUREAU_HEAD_staff": "Bureau Head",
 "DEPUTY_BUREAU_HEAD_staff": "Deputy Bureau Head",
 "OFFICE_HEAD_staff": "Office Head",
 "DEPUTY_COMMISSIONER_staff": "Deputy Commissioner",
 "DIRECTOR_staff": "Director",
 "ZONE_OFFICE_HEAD_staff": "Zone Office Head",
 "WOREDA_OFFICE_HEAD_staff": "Woreda Office Head",
 "WOREDA_EXTENSION_TEAM_LEADER_staff": "Woreda Extension Team Leader",
 "WOREDA_SUPERVISOR_staff": "Woreda Supervisor",
 "SUBJECT_MATTER_SPECIALIST_staff": "Subject Matter Specialist",
 "FTC_HEAD_staff": "FTC Head",
 "DEVELOPMENT_AGENT_staff": "Development Agent"
}'::jsonb)::json
WHERE "language_code" = 'en';
