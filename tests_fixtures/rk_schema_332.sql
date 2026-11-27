-- Schema-only fixture from fresh historical 332, no client data.
CREATE TABLE alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER REFERENCES cases(id) ON DELETE CASCADE,
            alert_date TEXT NOT NULL,
            alert_type TEXT NOT NULL DEFAULT 'Inne',
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            source_type TEXT DEFAULT '',
            source_id INTEGER,
            assigned_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            repeat_rule TEXT DEFAULT '',
            created_by TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE appointment_assignees (
      appointment_id INTEGER NOT NULL REFERENCES case_appointments(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      PRIMARY KEY(appointment_id,user_id)
    );
CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER,
                entity_type TEXT NOT NULL DEFAULT '',
                entity_id INTEGER,
                action TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                author TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE case_appointments (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      title TEXT NOT NULL,
      appointment_date TEXT NOT NULL,
      appointment_time TEXT NOT NULL DEFAULT '',
      kind TEXT NOT NULL DEFAULT 'Termin ustalony',
      location TEXT NOT NULL DEFAULT '',
      notes TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','done','cancelled')),
      created_by TEXT NOT NULL DEFAULT '',
      updated_by TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE case_assertions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            statement TEXT NOT NULL,
            side TEXT NOT NULL DEFAULT 'nasze',
            status TEXT NOT NULL DEFAULT 'do udowodnienia',
            legal_significance TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE case_auto_tags (
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            tag TEXT NOT NULL COLLATE NOCASE,
            reason TEXT DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(case_id,tag)
        );
CREATE TABLE case_category_assignments(
      case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      category_id INTEGER NOT NULL REFERENCES case_category_catalog(id) ON DELETE RESTRICT,
      PRIMARY KEY(case_id,category_id));
CREATE TABLE case_category_catalog(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL UNIQUE COLLATE NOCASE,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE case_checklist_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                label TEXT NOT NULL,
                is_done INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                template_id INTEGER,
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            , completed_at TEXT DEFAULT '', completed_by TEXT DEFAULT '');
CREATE TABLE case_claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            claim_type TEXT NOT NULL DEFAULT 'Roszczenie główne',
            title TEXT NOT NULL,
            principal_cents INTEGER NOT NULL DEFAULT 0,
            interest_cents INTEGER NOT NULL DEFAULT 0,
            costs_cents INTEGER NOT NULL DEFAULT 0,
            paid_cents INTEGER NOT NULL DEFAULT 0,
            awarded_cents INTEGER NOT NULL DEFAULT 0,
            settlement_cents INTEGER NOT NULL DEFAULT 0,
            currency TEXT NOT NULL DEFAULT 'PLN',
            status TEXT NOT NULL DEFAULT 'dochodzone',
            notes TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE case_entities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE RESTRICT,
                role TEXT NOT NULL DEFAULT 'Uczestnik',
                notes TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE case_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assertion_id INTEGER NOT NULL REFERENCES case_assertions(id) ON DELETE CASCADE,
            evidence_type TEXT NOT NULL DEFAULT 'Dokument',
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'do przeprowadzenia',
            document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
            source_reference TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE case_external_signatures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                label TEXT NOT NULL,
                signature TEXT NOT NULL,
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE case_generated_summary (
            case_id INTEGER PRIMARY KEY REFERENCES cases(id) ON DELETE CASCADE,
            description TEXT NOT NULL DEFAULT '',
            stage_summary TEXT NOT NULL DEFAULT '',
            next_action_summary TEXT NOT NULL DEFAULT '',
            fingerprint TEXT NOT NULL DEFAULT '',
            generated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE case_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                note TEXT NOT NULL,
                author TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE case_relations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                target_case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                relation_type TEXT NOT NULL DEFAULT 'related',
                note TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CHECK (source_case_id <> target_case_id)
            );
CREATE TABLE case_strategy (
            case_id INTEGER PRIMARY KEY REFERENCES cases(id) ON DELETE CASCADE,
            main_goal TEXT NOT NULL DEFAULT '',
            minimum_variant TEXT NOT NULL DEFAULT '',
            opponent_position TEXT NOT NULL DEFAULT '',
            our_arguments TEXT NOT NULL DEFAULT '',
            opponent_arguments TEXT NOT NULL DEFAULT '',
            response_arguments TEXT NOT NULL DEFAULT '',
            risks TEXT NOT NULL DEFAULT '',
            hearing_plan TEXT NOT NULL DEFAULT '',
            motions_to_make TEXT NOT NULL DEFAULT '',
            witness_questions TEXT NOT NULL DEFAULT '',
            settlement_position TEXT NOT NULL DEFAULT '',
            watchouts TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE case_tags (
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                PRIMARY KEY(case_id, tag_id)
            );
CREATE TABLE cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signature TEXT DEFAULT '',
                internal_signature TEXT DEFAULT '',
                client TEXT DEFAULT '',
                title TEXT NOT NULL,
                court TEXT DEFAULT '',
                department TEXT DEFAULT '',
                category TEXT DEFAULT '',
                subject TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                next_step TEXT DEFAULT '',
                next_date TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            , waiting_for TEXT DEFAULT '', lead_user_id INTEGER, closed_edit_unlocked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE checklist_template_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                template_id INTEGER NOT NULL REFERENCES checklist_templates(id) ON DELETE CASCADE,
                label TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0
            );
CREATE TABLE checklist_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE correspondence_events (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       correspondence_id INTEGER NOT NULL REFERENCES correspondence_records(id) ON DELETE CASCADE,
       action TEXT NOT NULL,
       details TEXT NOT NULL DEFAULT '',
       actor TEXT NOT NULL DEFAULT '',
       occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE correspondence_records (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
       direction TEXT NOT NULL CHECK(direction IN ('outgoing','incoming')),
       status TEXT NOT NULL DEFAULT 'prepared',
       channel TEXT NOT NULL DEFAULT 'other',
       subject TEXT NOT NULL,
       counterparty TEXT NOT NULL DEFAULT '',
       reference_number TEXT NOT NULL DEFAULT '',
       sent_on TEXT NOT NULL DEFAULT '',
       delivered_on TEXT NOT NULL DEFAULT '',
       received_on TEXT NOT NULL DEFAULT '',
       answered_on TEXT NOT NULL DEFAULT '',
       response_expected INTEGER NOT NULL DEFAULT 0,
       expected_reply_on TEXT NOT NULL DEFAULT '',
       document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
       draft_id INTEGER REFERENCES writing_projects(id) ON DELETE SET NULL,
       dispatch_receipt_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
       delivery_receipt_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
       reply_to_id INTEGER REFERENCES correspondence_records(id) ON DELETE SET NULL,
       followup_task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
       notes TEXT NOT NULL DEFAULT '',
       created_by TEXT NOT NULL DEFAULT '',
       updated_by TEXT NOT NULL DEFAULT '',
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE deadline_suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
            source_text TEXT NOT NULL DEFAULT '',
            suggested_title TEXT NOT NULL DEFAULT '',
            base_date TEXT DEFAULT '',
            days INTEGER,
            rule TEXT NOT NULL DEFAULT 'calendar',
            legal_basis TEXT DEFAULT '',
            confidence TEXT NOT NULL DEFAULT 'do weryfikacji',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(document_id,source_text,suggested_title)
        );
CREATE TABLE deleted_appointments(
       id INTEGER PRIMARY KEY,
       payload_json TEXT NOT NULL,
       deleted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       deleted_by TEXT NOT NULL DEFAULT ''
    );
CREATE TABLE dev3_calendar_links (
       provider TEXT NOT NULL CHECK(provider IN ('google','outlook')),
       appointment_id INTEGER NOT NULL REFERENCES case_appointments(id) ON DELETE CASCADE,
       external_id TEXT NOT NULL, etag TEXT NOT NULL DEFAULT '',
       synced_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       PRIMARY KEY(provider,appointment_id),UNIQUE(provider,external_id)
    );
CREATE TABLE dev3_calendar_pending (
       id INTEGER PRIMARY KEY,provider TEXT NOT NULL,external_id TEXT NOT NULL,
       title TEXT NOT NULL,start_at TEXT NOT NULL,end_at TEXT NOT NULL,
       payload_hash TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','dismissed')),
       UNIQUE(provider,external_id)
    );
CREATE TABLE dev3_case_stage (
       case_id INTEGER PRIMARY KEY REFERENCES cases(id) ON DELETE CASCADE,
       stage TEXT NOT NULL DEFAULT 'intake', note TEXT NOT NULL DEFAULT '',
       updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
       updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE dev3_portal_items (
       id INTEGER PRIMARY KEY,origin TEXT NOT NULL DEFAULT 'manual_import',
       external_ref TEXT NOT NULL UNIQUE, signature TEXT NOT NULL DEFAULT '',
       document_title TEXT NOT NULL DEFAULT '',event_date TEXT NOT NULL DEFAULT '',
       details TEXT NOT NULL DEFAULT '',case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
       reviewed INTEGER NOT NULL DEFAULT 0 CHECK(reviewed IN (0,1)),
       imported_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE dev3_stage_log (
       id INTEGER PRIMARY KEY,case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
       old_stage TEXT NOT NULL,new_stage TEXT NOT NULL,note TEXT NOT NULL DEFAULT '',
       user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE dev3_time_entries (
       id INTEGER PRIMARY KEY,case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
       user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
       activity_date TEXT NOT NULL,minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 1440),
       description TEXT NOT NULL DEFAULT '',billable INTEGER NOT NULL DEFAULT 1 CHECK(billable IN (0,1)),
       rate_grosze INTEGER NOT NULL DEFAULT 0 CHECK(rate_grosze BETWEEN 0 AND 100000000),
       source TEXT NOT NULL DEFAULT 'manual' CHECK(source IN ('manual','timer')),
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE dev3_time_running (
       user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
       case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
       description TEXT NOT NULL DEFAULT '',
       started_at TEXT NOT NULL
    );
CREATE TABLE dev3_vault_files (
       id INTEGER PRIMARY KEY,case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
       owner_id INTEGER NOT NULL REFERENCES users(id),
       title TEXT NOT NULL,original_name TEXT NOT NULL,stored_name TEXT NOT NULL UNIQUE,
       byte_length INTEGER NOT NULL, digest_sha256 TEXT NOT NULL,
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE dev3_vault_grants (
       file_id INTEGER NOT NULL REFERENCES dev3_vault_files(id) ON DELETE CASCADE,
       user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
       PRIMARY KEY(file_id,user_id)
    );
CREATE TABLE dev4_action_log (
            id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE dev4_time_corrections (
            id INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES dev3_time_entries(id) ON DELETE CASCADE,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            previous_value TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE dev4_time_voids (
            entry_id INTEGER PRIMARY KEY REFERENCES dev3_time_entries(id) ON DELETE CASCADE,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            explanation TEXT NOT NULL DEFAULT ''
        );
CREATE TABLE dev5_calendar_changes(
        id INTEGER PRIMARY KEY,
        provider TEXT NOT NULL,external_id TEXT NOT NULL,
        appointment_id INTEGER NOT NULL REFERENCES case_appointments(id) ON DELETE CASCADE,
        data_hash TEXT NOT NULL, title TEXT NOT NULL,start_at TEXT NOT NULL,end_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','dismissed')),
        cancelled INTEGER NOT NULL DEFAULT 0, missing INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(provider,external_id)
      );
CREATE TABLE dev5_calendar_publish_intents (
         provider TEXT NOT NULL CHECK(provider IN ('google','outlook')),
         appointment_id INTEGER NOT NULL REFERENCES case_appointments(id) ON DELETE CASCADE,
         request_id TEXT NOT NULL,
         PRIMARY KEY(provider,appointment_id), UNIQUE(provider,request_id)
     );
CREATE TABLE dev5_calendar_remote_state(
        provider TEXT NOT NULL, external_id TEXT NOT NULL, data_hash TEXT NOT NULL,
        PRIMARY KEY(provider,external_id)
      );
CREATE TABLE dev5_case_grants (
        case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        permission TEXT NOT NULL CHECK(permission IN ('read','edit')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(case_id,user_id)
    );
CREATE TABLE dev5_vault_journal (
       op_id TEXT PRIMARY KEY, stored_name TEXT NOT NULL,
       file_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('rotate','delete')),
       state TEXT NOT NULL CHECK(state IN ('prepared','committed')),
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
      );
CREATE TABLE document_case_links (
        document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        created_by TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (document_id, case_id)
    );
CREATE TABLE document_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            event_date TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL DEFAULT 'Dotyczy',
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE document_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            version_no INTEGER NOT NULL,
            stored_name TEXT NOT NULL DEFAULT '',
            original_name TEXT NOT NULL DEFAULT '',
            file_hash TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(document_id,version_no)
        );
CREATE TABLE documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                doc_date TEXT DEFAULT '',
                received_date TEXT DEFAULT '',
                doc_type TEXT DEFAULT 'Inne',
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                stored_name TEXT DEFAULT '',
                original_name TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            , delivered_date TEXT DEFAULT '', sender TEXT DEFAULT '', document_author TEXT DEFAULT '', tags TEXT DEFAULT '', linked_task_id INTEGER, file_hash TEXT DEFAULT '', extracted_text TEXT DEFAULT '', indexed_at TEXT DEFAULT '', doc_status TEXT DEFAULT 'Aktywny', ocr_used INTEGER NOT NULL DEFAULT 0, ocr_status TEXT DEFAULT '', ocr_language TEXT DEFAULT '', parent_document_id INTEGER, attachment_order INTEGER NOT NULL DEFAULT 0);
CREATE TABLE draft_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            doc_type TEXT NOT NULL DEFAULT 'Pismo procesowe',
            content TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_by TEXT DEFAULT '',
            updated_by TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE draft_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES writing_projects(id) ON DELETE CASCADE,
            version_no INTEGER NOT NULL,
            title TEXT NOT NULL,
            doc_type TEXT DEFAULT '',
            status TEXT DEFAULT '',
            due_date TEXT DEFAULT '',
            content TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            stored_name TEXT DEFAULT '',
            original_name TEXT DEFAULT '',
            change_note TEXT DEFAULT '',
            created_by TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(project_id,version_no)
        );
CREATE TABLE entities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_type TEXT NOT NULL DEFAULT 'person',
                display_name TEXT NOT NULL,
                first_name TEXT DEFAULT '',
                last_name TEXT DEFAULT '',
                company_name TEXT DEFAULT '',
                pesel TEXT DEFAULT '',
                nip TEXT DEFAULT '',
                krs TEXT DEFAULT '',
                email TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                address TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                event_date TEXT DEFAULT '',
                event_type TEXT DEFAULT 'Czynność',
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE immutable_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER,
                entity_type TEXT NOT NULL DEFAULT '',
                entity_id INTEGER,
                action TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                author TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                user_id INTEGER,
                remote_addr TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE inbox_analysis_jobs (
        inbox_id INTEGER PRIMARY KEY REFERENCES inbox_items(id) ON DELETE CASCADE,
        state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','processing','ready','error')),
        error TEXT NOT NULL DEFAULT '',
        attempts INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE inbox_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL UNIQUE,
            file_hash TEXT NOT NULL,
            extracted_text TEXT NOT NULL DEFAULT '',
            ocr_status TEXT NOT NULL DEFAULT '',
            ocr_used INTEGER NOT NULL DEFAULT 0,
            ocr_language TEXT NOT NULL DEFAULT '',
            suggestions_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'pending',
            document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
            created_by TEXT NOT NULL DEFAULT '',
            reviewed_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT DEFAULT ''
        );
CREATE TABLE law_acts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE COLLATE NOCASE,
            short_title TEXT NOT NULL,
            title TEXT NOT NULL,
            publisher TEXT NOT NULL DEFAULT 'DU',
            year INTEGER,
            position INTEGER,
            display_address TEXT DEFAULT '',
            source_date TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            change_date TEXT DEFAULT '',
            status TEXT DEFAULT '',
            local_text TEXT DEFAULT '',
            local_text_hash TEXT DEFAULT '',
            last_checked_at TEXT DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE law_articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            act_id INTEGER NOT NULL REFERENCES law_acts(id) ON DELETE CASCADE,
            article_key TEXT NOT NULL,
            heading TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            UNIQUE(act_id,article_key)
        );
CREATE TABLE law_case_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            act_id INTEGER NOT NULL REFERENCES law_acts(id) ON DELETE CASCADE,
            article_id INTEGER REFERENCES law_articles(id) ON DELETE CASCADE,
            article_key_text TEXT DEFAULT '',
            note TEXT DEFAULT '',
            created_by TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(case_id,act_id,article_id)
        );
CREATE TABLE parties (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                role TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            , entity_id INTEGER);
CREATE TABLE powers_of_attorney (
        document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
        principal TEXT NOT NULL DEFAULT '',
        representative TEXT NOT NULL DEFAULT '',
        authorization_scope TEXT NOT NULL DEFAULT '',
        granted_on TEXT NOT NULL DEFAULT '',
        validity_status TEXT NOT NULL DEFAULT 'do weryfikacji',
        notes TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE process_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                event_date TEXT DEFAULT '',
                event_type TEXT DEFAULT 'Inna czynność',
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                court TEXT DEFAULT '',
                signature TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'done',
                document_id INTEGER,
                next_date TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE recycle_bin (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_type TEXT NOT NULL,
                entity_id INTEGER,
                case_id INTEGER,
                label TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL,
                deleted_by TEXT NOT NULL DEFAULT '',
                deleted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE saved_views (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            target TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id,name)
        );
CREATE TABLE side_case_dependencies (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      parent_case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      child_case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      needed_item TEXT NOT NULL,
      note TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'waiting' CHECK(status IN ('waiting','received','not_needed')),
      document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
      created_by TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(parent_case_id,child_case_id),
      CHECK(parent_case_id<>child_case_id)
    );
CREATE TABLE smart_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL,
            source_id INTEGER NOT NULL,
            target_type TEXT NOT NULL,
            target_id INTEGER NOT NULL,
            relation_type TEXT NOT NULL DEFAULT 'powiązane z',
            note TEXT DEFAULT '',
            auto_created INTEGER NOT NULL DEFAULT 0,
            created_by TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(case_id,source_type,source_id,target_type,target_id,relation_type)
        );
CREATE TABLE system_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            check_type TEXT NOT NULL,
            result TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_by TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE
            );
CREATE TABLE task_assignees (
      task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      PRIMARY KEY(task_id,user_id)
    );
CREATE TABLE task_dependencies (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          requirement_type TEXT NOT NULL CHECK(requirement_type IN ('task','document','sidecase')),
          reference_id INTEGER NOT NULL CHECK(reference_id > 0),
          note TEXT NOT NULL DEFAULT '',
          created_by TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(task_id, requirement_type, reference_id)
        );
CREATE TABLE task_dependency_overrides (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          unresolved_snapshot TEXT NOT NULL,
          reason TEXT NOT NULL,
          actor TEXT NOT NULL,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                due_date TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open',
                priority TEXT NOT NULL DEFAULT 'normal',
                depends_on TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            , assigned_user_id INTEGER, deadline_base_date TEXT DEFAULT '', deadline_days INTEGER, deadline_rule TEXT DEFAULT '', deadline_source TEXT DEFAULT '', deadline_manual INTEGER NOT NULL DEFAULT 0, completed_at TEXT DEFAULT '', completed_by TEXT DEFAULT '', task_type TEXT DEFAULT 'Zadanie');
CREATE TABLE user_case_pins (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id,case_id)
            );
CREATE TABLE user_case_recent (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                opened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id,case_id)
            );
CREATE TABLE user_case_view_preferences (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
            last_tab TEXT NOT NULL DEFAULT 'dashboard',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id,case_id)
        );
CREATE TABLE user_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                author_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                function TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE ux6_case_phases(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        label TEXT NOT NULL CHECK(length(label) BETWEEN 1 AND 100),
        state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','done')),
        description TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE ux6_custom_choices(
        kind TEXT NOT NULL, value TEXT NOT NULL COLLATE NOCASE,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(kind,value)
    );
CREATE TABLE workflow_proposals (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      review_id INTEGER NOT NULL REFERENCES workflow_reviews(id) ON DELETE CASCADE,
      kind TEXT NOT NULL DEFAULT 'Zadanie',
      title TEXT NOT NULL,
      priority TEXT NOT NULL DEFAULT 'normal',
      source_excerpt TEXT NOT NULL DEFAULT '',
      rationale TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
      final_title TEXT NOT NULL DEFAULT '',
      final_kind TEXT NOT NULL DEFAULT '',
      final_due_date TEXT NOT NULL DEFAULT '',
      final_basis TEXT NOT NULL DEFAULT '',
      final_base_date TEXT NOT NULL DEFAULT '',
      final_calculation TEXT NOT NULL DEFAULT '',
      task_id INTEGER,
      decided_by TEXT NOT NULL DEFAULT '',
      decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
CREATE TABLE workflow_reviews (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      source_type TEXT NOT NULL CHECK(source_type IN ('document','draft')),
      source_id INTEGER NOT NULL,
      case_id INTEGER,
      source_title TEXT NOT NULL DEFAULT '',
      source_hash TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','closed','superseded')),
      analyzed_by TEXT NOT NULL DEFAULT '',
      analyzed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      reviewed_at TEXT NOT NULL DEFAULT ''
    );
CREATE TABLE writing_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                doc_type TEXT DEFAULT 'Pismo procesowe',
                status TEXT NOT NULL DEFAULT 'Roboczy',
                due_date TEXT DEFAULT '',
                content TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                stored_name TEXT DEFAULT '',
                original_name TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                updated_by TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE content(value TEXT);
PRAGMA user_version=332;
