"""Required structural profile from actual clean schema 332 (166c48e),
333 (85dfb4d), and 334. FTS indexes are optional/rebuildable.
Not a cryptographic proof of origin; extra columns for upgraded DBs are allowed.
"""

PROFILE_332 = {
    'alerts': frozenset('id case_id alert_date alert_type title description priority status source_type source_id assigned_user_id repeat_rule created_by created_at updated_at'.split()),
    'app_settings': frozenset('key value updated_at'.split()),
    'appointment_assignees': frozenset('appointment_id user_id'.split()),
    'audit_log': frozenset('id case_id entity_type entity_id action description author created_at'.split()),
    'case_appointments': frozenset('id case_id title appointment_date appointment_time kind location notes status created_by updated_by created_at updated_at'.split()),
    'case_assertions': frozenset('id case_id statement side status legal_significance notes sort_order is_archived created_by updated_by created_at updated_at'.split()),
    'case_auto_tags': frozenset('case_id tag reason updated_at'.split()),
    'case_category_assignments': frozenset('case_id category_id'.split()),
    'case_category_catalog': frozenset('id name created_at'.split()),
    'case_checklist_items': frozenset('id case_id label is_done sort_order template_id created_by updated_by created_at updated_at completed_at completed_by'.split()),
    'case_claims': frozenset('id case_id claim_type title principal_cents interest_cents costs_cents paid_cents awarded_cents settlement_cents currency status notes created_by updated_by created_at updated_at'.split()),
    'case_entities': frozenset('id case_id entity_id role notes created_by updated_by created_at'.split()),
    'case_evidence': frozenset('id assertion_id evidence_type title status document_id source_reference notes is_archived created_by created_at'.split()),
    'case_external_signatures': frozenset('id case_id label signature created_by updated_by created_at updated_at'.split()),
    'case_generated_summary': frozenset('case_id description stage_summary next_action_summary fingerprint generated_at'.split()),
    'case_notes': frozenset('id case_id note author created_at'.split()),
    'case_relations': frozenset('id source_case_id target_case_id relation_type note created_by updated_by created_at'.split()),
    'case_strategy': frozenset('case_id main_goal minimum_variant opponent_position our_arguments opponent_arguments response_arguments risks hearing_plan motions_to_make witness_questions settlement_position watchouts updated_by updated_at'.split()),
    'case_tags': frozenset('case_id tag_id'.split()),
    'cases': frozenset('id signature internal_signature client title court department category subject status next_step next_date notes created_by updated_by created_at updated_at waiting_for lead_user_id closed_edit_unlocked'.split()),
    'checklist_template_items': frozenset('id template_id label sort_order'.split()),
    'checklist_templates': frozenset('id name category created_by created_at'.split()),
    'correspondence_events': frozenset('id correspondence_id action details actor occurred_at'.split()),
    'correspondence_records': frozenset('id case_id direction status channel subject counterparty reference_number sent_on delivered_on received_on answered_on response_expected expected_reply_on document_id draft_id dispatch_receipt_id delivery_receipt_id reply_to_id followup_task_id notes created_by updated_by created_at updated_at'.split()),
    'deadline_suggestions': frozenset('id case_id document_id source_text suggested_title base_date days rule legal_basis confidence status created_at'.split()),
    'deleted_appointments': frozenset('id payload_json deleted_at deleted_by'.split()),
    'dev3_calendar_links': frozenset('provider appointment_id external_id etag synced_at'.split()),
    'dev3_calendar_pending': frozenset('id provider external_id title start_at end_at payload_hash created_at status'.split()),
    'dev3_case_stage': frozenset('case_id stage note updated_by updated_at'.split()),
    'dev3_portal_items': frozenset('id origin external_ref signature document_title event_date details case_id reviewed imported_by created_at'.split()),
    'dev3_stage_log': frozenset('id case_id old_stage new_stage note user_id created_at'.split()),
    'dev3_time_entries': frozenset('id case_id user_id activity_date minutes description billable rate_grosze source created_at'.split()),
    'dev3_time_running': frozenset('user_id case_id description started_at'.split()),
    'dev3_vault_files': frozenset('id case_id owner_id title original_name stored_name byte_length digest_sha256 created_at'.split()),
    'dev3_vault_grants': frozenset('file_id user_id'.split()),
    'dev4_action_log': frozenset('id case_id user_id action details created_at'.split()),
    'dev4_time_corrections': frozenset('id entry_id user_id previous_value created_at'.split()),
    'dev4_time_voids': frozenset('entry_id user_id created_at explanation'.split()),
    'dev5_calendar_changes': frozenset('id provider external_id appointment_id data_hash title start_at end_at status cancelled missing created_at'.split()),
    'dev5_calendar_publish_intents': frozenset('provider appointment_id request_id'.split()),
    'dev5_calendar_remote_state': frozenset('provider external_id data_hash'.split()),
    'dev5_case_grants': frozenset('case_id user_id permission created_at'.split()),
    'dev5_vault_journal': frozenset('op_id stored_name file_id kind state created_at'.split()),
    'document_case_links': frozenset('document_id case_id created_by created_at'.split()),
    'document_events': frozenset('id document_id case_id event_date event_type title description is_archived created_by created_at'.split()),
    'document_versions': frozenset('id document_id version_no stored_name original_name file_hash title description created_by created_at'.split()),
    'documents': frozenset('id case_id doc_date received_date doc_type title description stored_name original_name created_by updated_by created_at delivered_date sender document_author tags linked_task_id file_hash extracted_text indexed_at doc_status ocr_used ocr_status ocr_language parent_document_id attachment_order'.split()),
    'draft_templates': frozenset('id name doc_type content notes created_by updated_by created_at updated_at'.split()),
    'draft_versions': frozenset('id project_id version_no title doc_type status due_date content notes stored_name original_name change_note created_by created_at'.split()),
    'entities': frozenset('id entity_type display_name first_name last_name company_name pesel nip krs email phone address notes created_by updated_by created_at updated_at'.split()),
    'events': frozenset('id case_id event_date event_type title description created_by updated_by created_at'.split()),
    'immutable_audit': frozenset('id case_id entity_type entity_id action description author username user_id remote_addr created_at'.split()),
    'inbox_analysis_jobs': frozenset('inbox_id state error attempts updated_at'.split()),
    'inbox_items': frozenset('id original_name stored_name file_hash extracted_text ocr_status ocr_used ocr_language suggestions_json status document_id created_by reviewed_by created_at reviewed_at'.split()),
    'law_acts': frozenset('id code short_title title publisher year position display_address source_date source_url change_date status local_text local_text_hash last_checked_at updated_at'.split()),
    'law_articles': frozenset('id act_id article_key heading body sort_order'.split()),
    'law_case_links': frozenset('id case_id act_id article_id article_key_text note created_by created_at'.split()),
    'parties': frozenset('id case_id name role notes created_by updated_by created_at entity_id'.split()),
    'powers_of_attorney': frozenset('document_id principal representative authorization_scope granted_on validity_status notes created_by updated_at'.split()),
    'process_events': frozenset('id case_id event_date event_type title description court signature status document_id next_date created_by updated_by created_at updated_at'.split()),
    'recycle_bin': frozenset('id entity_type entity_id case_id label payload_json deleted_by deleted_at'.split()),
    'saved_views': frozenset('id user_id name target created_at'.split()),
    'side_case_dependencies': frozenset('id parent_case_id child_case_id needed_item note status document_id created_by created_at updated_at'.split()),
    'smart_links': frozenset('id case_id source_type source_id target_type target_id relation_type note auto_created created_by created_at'.split()),
    'system_checks': frozenset('id check_type result details created_by created_at'.split()),
    'tags': frozenset('id name'.split()),
    'task_assignees': frozenset('task_id user_id'.split()),
    'task_dependencies': frozenset('id task_id requirement_type reference_id note created_by created_at'.split()),
    'task_dependency_overrides': frozenset('id task_id unresolved_snapshot reason actor created_at'.split()),
    'tasks': frozenset('id case_id title due_date status priority depends_on notes created_by updated_by created_at assigned_user_id deadline_base_date deadline_days deadline_rule deadline_source deadline_manual completed_at completed_by task_type'.split()),
    'user_case_pins': frozenset('user_id case_id created_at'.split()),
    'user_case_recent': frozenset('user_id case_id opened_at'.split()),
    'user_case_view_preferences': frozenset('user_id case_id last_tab updated_at'.split()),
    'user_sessions': frozenset('token_hash user_id expires_at created_at last_seen'.split()),
    'users': frozenset('id username author_name password_hash password_salt role function is_active created_at updated_at'.split()),
    'ux6_case_phases': frozenset('id case_id label state description created_by created_at updated_at'.split()),
    'ux6_custom_choices': frozenset('kind value created_at'.split()),
    'workflow_proposals': frozenset('id review_id kind title priority source_excerpt rationale status final_title final_kind final_due_date final_basis final_base_date final_calculation task_id decided_by decided_at'.split()),
    'workflow_reviews': frozenset('id source_type source_id case_id source_title source_hash status analyzed_by analyzed_at reviewed_at'.split()),
    'writing_projects': frozenset('id case_id title doc_type status due_date content notes stored_name original_name created_by updated_by created_at updated_at'.split()),
}

PROFILE_333 = {**PROFILE_332, "rk_ocr_jobs": frozenset("attempts error force_ocr generation kind record_id state updated_at".split())}
PROFILE_334 = {**PROFILE_333,
    "writing_projects": PROFILE_333["writing_projects"] | {"file_hash"},
    "draft_versions": PROFILE_333["draft_versions"] | {"file_hash"},
}
PROFILE_335 = {**PROFILE_334,
    'case_billing_terms': frozenset('case_id stage payload revision'.split()),
    'case_billing_items': frozenset('id case_id stage kind day amount label void created_at'.split()),
    'case_billing_time': frozenset('entry_id stage court_label'.split()),
    'case_billing_history': frozenset('id case_id stage action payload actor created_at'.split()),
}
PROFILE_336 = {**PROFILE_335,
    'billing_clients': frozenset('entity_id cycle rate revision'.split()),
    'billing_client_cases': frozenset('entity_id case_id'.split()),
    'billing_client_entries': frozenset('entry_id entity_id client_label vat'.split()),
    'billing_periods': frozenset('id entity_id date_from date_to status invoice payload actor created_at void_reason'.split()),
    'billing_period_locks': frozenset('entry_id period_id'.split()),
    'billing_team_requests': frozenset('token user_id entry_id'.split()),
}
PROFILES = {332: PROFILE_332, 333: PROFILE_333, 334: PROFILE_334, 335: PROFILE_335, 336: PROFILE_336}



LEGACY_COLUMNS = frozenset(
    'id document_id version_no stored_name original_name note created_by created_at'.split()
)
_EXPECTED = {
    'id': ('INTEGER', 0, 1),
    'document_id': ('INTEGER', 1, 0),
    'version_no': ('INTEGER', 1, 0),
    'stored_name': ('TEXT', 1, 0),
    'original_name': ('TEXT', 1, 0),
    'note': ('TEXT', 0, 0),
    'created_by': ('TEXT', 0, 0),
    'created_at': ('TEXT', 1, 0),
}


def is_legacy_332(con, version, ident):
    if version != 332 or ident != 0:
        return False
    obj = con.execute("SELECT type FROM sqlite_master WHERE name='document_versions'").fetchone()
    if obj is None or obj[0] != 'table':
        return False
    actual = {r[1]: (str(r[2]).upper(), r[3], r[5])
              for r in con.execute('PRAGMA table_info(document_versions)')}
    return actual == _EXPECTED
