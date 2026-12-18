// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/mentor-outreach/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_web_api_mentor_outreach_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** History */
        get: operations["history_web_api_mentor_outreach_jobs_get"];
        put?: never;
        /** Start */
        post: operations["start_web_api_mentor_outreach_jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get */
        get: operations["get_web_api_mentor_outreach_jobs__identifier__get"];
        put?: never;
        post?: never;
        /** Delete */
        delete: operations["delete_web_api_mentor_outreach_jobs__identifier__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/application": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Adopt */
        post: operations["adopt_web_api_mentor_outreach_jobs__identifier__application_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_web_api_mentor_outreach_jobs__identifier__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/drafts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Drafts */
        get: operations["drafts_web_api_mentor_outreach_jobs__identifier__drafts_get"];
        put?: never;
        /** Generate */
        post: operations["generate_web_api_mentor_outreach_jobs__identifier__drafts_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/paper-search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Paper Search */
        post: operations["paper_search_web_api_mentor_outreach_jobs__identifier__paper_search_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/papers/{paper_id}/reading": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Reading */
        get: operations["reading_web_api_mentor_outreach_jobs__identifier__papers__paper_id__reading_get"];
        /** Save Reading */
        put: operations["save_reading_web_api_mentor_outreach_jobs__identifier__papers__paper_id__reading_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/papers/{paper_id}/reading/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reading Summary */
        post: operations["reading_summary_web_api_mentor_outreach_jobs__identifier__papers__paper_id__reading_summary_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume */
        post: operations["resume_web_api_mentor_outreach_jobs__identifier__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-outreach/jobs/{identifier}/sources/{ref}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Source */
        get: operations["source_web_api_mentor_outreach_jobs__identifier__sources__ref__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** Adopt */
        Adopt: {
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            /** Expected Revision */
            expected_revision?: number | null;
            /**
             * Material Id
             * Format: uuid
             */
            material_id: string;
            /** Material Revision */
            material_revision: number;
            /** Project Id */
            project_id?: string | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Quote */
        baoyan__modules__mentor_matching__discovery__Quote: {
            /** Quote */
            quote: string;
            /** Source Id */
            source_id: string;
        };
        /** Quote */
        baoyan__modules__mentor_matching__outreach__schemas__Quote: {
            /** Quote */
            quote: string;
            /** Source Id */
            source_id: string;
        };
        /** Basics */
        Basics: {
            /**
             * Email
             * @default
             */
            email: string;
            /** Extra Lines */
            extra_lines?: string[];
            /**
             * Intent
             * @default
             */
            intent: string;
            /**
             * Name
             * @default
             */
            name: string;
            /**
             * Phone
             * @default
             */
            phone: string;
        };
        /** CandidateRead */
        CandidateRead: {
            /**
             * Annual Admissions Verified
             * @default false
             */
            annual_admissions_verified: boolean;
            /**
             * Citation Check
             * @default excerpt_presence_only
             */
            citation_check: string;
            /** Department */
            department: string;
            /** Email */
            email?: string | null;
            /** Fit Reason */
            fit_reason: string;
            /** Identity Evidence */
            identity_evidence: components["schemas"]["baoyan__modules__mentor_matching__discovery__Quote"][];
            /** Name */
            name: string;
            /** Official Profile */
            official_profile?: string | null;
            /** Preparation */
            preparation: string;
            /** Profile Fact Ids */
            profile_fact_ids: string[];
            /** Research Evidence */
            research_evidence: components["schemas"]["baoyan__modules__mentor_matching__discovery__Quote"][];
            /** School */
            school: string;
            /** Unknowns */
            unknowns?: string[];
        };
        /** Capabilities */
        Capabilities: {
            /**
             * Note
             * @default 检索公开论文线索；作者身份、内容层级和时效须本人核对。只生成草稿，不发送邮件。
             */
            note: string;
            /** Ready */
            ready: boolean;
        };
        /** ChecklistItem */
        ChecklistItem: {
            /**
             * Done
             * @default false
             */
            done: boolean;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Material Id */
            material_id?: string | null;
            /** Material Revision */
            material_revision?: number | null;
            /** Title */
            title: string;
        };
        /** Contact */
        Contact: {
            /** Happened At */
            happened_at?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @default note
             * @enum {string}
             */
            kind: "draft" | "sent" | "reply" | "note";
            /** Note */
            note: string;
            /**
             * Person
             * @default
             */
            person: string;
        };
        /** CopyContext */
        CopyContext: {
            /**
             * Purpose
             * @enum {string}
             */
            purpose: "target" | "short" | "long" | "translation" | "general";
            /**
             * Source Document Id
             * Format: uuid
             */
            source_document_id: string;
            /** Source Revision */
            source_revision: number;
            /** Source Title */
            source_title: string;
            /** Target */
            target: string;
        };
        /** DocumentRead */
        DocumentRead: {
            /** Application Id */
            application_id?: string | null;
            /** Body */
            body: string;
            content?: components["schemas"]["ResumeContent"] | null;
            copy_context?: components["schemas"]["CopyContext"] | null;
            /** Created At */
            created_at: string;
            /** Evidence */
            evidence?: components["schemas"]["Evidence"][];
            /** Evidence Ids */
            evidence_ids?: string[];
            file_origin?: components["schemas"]["FileOrigin"] | null;
            /** Folder Id */
            folder_id?: string | null;
            form?: components["schemas"]["FormContent"] | null;
            /**
             * Generation Version
             * @default materials.v1
             */
            generation_version: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package";
            /**
             * Language
             * @default zh
             */
            language: string;
            mentor_context?: components["schemas"]["MentorContext"] | null;
            /** Missing Information */
            missing_information?: string[];
            /** Model */
            model?: string | null;
            ppt_content?: components["schemas"]["PptContent"] | null;
            /** Profile Hash */
            profile_hash?: string | null;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Requirements
             * @default
             */
            requirements: string;
            /** Reviewed */
            reviewed: boolean;
            /** Revision */
            revision: number;
            revision_context?: components["schemas"]["RevisionContext"] | null;
            /** Submission Plan Id */
            submission_plan_id?: string | null;
            /** Template */
            template?: string | null;
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage?: {
                [key: string]: number;
            };
        };
        /** DocumentSummary */
        DocumentSummary: {
            /** Application Id */
            application_id?: string | null;
            /** Folder Id */
            folder_id?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package";
            /** Profile Revision */
            profile_revision?: number | null;
            /** Reviewed */
            reviewed: boolean;
            /** Revision */
            revision: number;
            /** Template */
            template?: string | null;
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
        };
        /** Entry */
        Entry: {
            /** Bullets */
            bullets?: string[];
            /**
             * End
             * @default
             */
            end: string;
            /** Id */
            id: string;
            /**
             * Meta
             * @default
             */
            meta: string;
            /** Pairs */
            pairs?: components["schemas"]["Pair"][];
            /**
             * Start
             * @default
             */
            start: string;
            /**
             * Subtitle
             * @default
             */
            subtitle: string;
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** Evidence */
        Evidence: {
            /** Confirmed */
            confirmed: boolean;
            /** Field Path */
            field_path?: string | null;
            /** Id */
            id: string;
            /**
             * Role
             * @default unspecified
             * @enum {string}
             */
            role: "unspecified" | "self_report" | "preference" | "target_time" | "eligibility_status" | "task_requirements" | "attachment" | "mentor_research";
            /** Source */
            source: string;
            /** Text */
            text: string;
        };
        /** FileOrigin */
        FileOrigin: {
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /** Filename */
            filename: string;
            /** Sha256 */
            sha256: string;
            /** Warning */
            warning?: string | null;
        };
        /** FormContent */
        FormContent: {
            /** Application Id */
            application_id?: string | null;
            /** Fields */
            fields: components["schemas"]["FormField"][];
            /**
             * Format
             * @enum {string}
             */
            format: "docx" | "pdf";
            /** Item Id */
            item_id?: string | null;
            /** Output File Id */
            output_file_id?: string | null;
            /** Photo File Id */
            photo_file_id?: string | null;
            /** Tables */
            tables?: components["schemas"]["PreviewTable"][];
            /**
             * Template File Id
             * Format: uuid
             */
            template_file_id: string;
        };
        /** FormField */
        FormField: {
            /** Id */
            id: string;
            /**
             * Kind
             * @default short
             * @enum {string}
             */
            kind: "short" | "long" | "photo";
            /** Label */
            label: string;
            /**
             * Limit Unit
             * @default characters
             * @enum {string}
             */
            limit_unit: "characters" | "words";
            /**
             * Manual
             * @default false
             */
            manual: boolean;
            /**
             * Max Length
             * @default 6000
             */
            max_length: number;
            /**
             * Min Length
             * @default 0
             */
            min_length: number;
            /** Options */
            options?: string[];
            /** Pdf States */
            pdf_states?: {
                [key: string]: string;
            };
            /** Placeholder */
            placeholder?: string | null;
            position: components["schemas"]["Position"];
            /** Profile Field */
            profile_field?: string | null;
            /**
             * Source
             * @default missing
             * @enum {string}
             */
            source: "profile" | "ai" | "missing";
            /**
             * Value
             * @default
             */
            value: string;
        };
        /** Generate */
        Generate: {
            /** Attachment Ids */
            attachment_ids?: string[];
            /**
             * Language
             * @default zh
             * @enum {string}
             */
            language: "zh" | "en";
            /** Match Index */
            match_index?: number | null;
            /** Note Ids */
            note_ids?: number[];
            /**
             * Paper Author Confirmed
             * @default false
             */
            paper_author_confirmed: boolean;
            /** Paper Ids */
            paper_ids?: string[];
            /** Profile Revision */
            profile_revision?: number | null;
            /** Project Ids */
            project_ids?: number[];
            /** Project Signatures */
            project_signatures?: string[];
            /** Reading Paper Ids */
            reading_paper_ids?: string[];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Requirements
             * @default
             */
            requirements: string;
            /**
             * Target Confirmed
             * @constant
             */
            target_confirmed: true;
            /**
             * Use My Reason
             * @default false
             */
            use_my_reason: boolean;
            /**
             * Use Profile
             * @default true
             */
            use_profile: boolean;
            /**
             * Use Research
             * @default false
             */
            use_research: boolean;
        };
        /** History */
        History: {
            /** Created At */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Profile Revision */
            profile_revision?: number | null;
            /** School */
            school: string;
            /** Status */
            status: string;
            /** Target Name */
            target_name: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** IntentSnapshot */
        IntentSnapshot: {
            /** Contact Email */
            contact_email: string;
            /**
             * Identity Changed
             * @default false
             */
            identity_changed: boolean;
            /** Matches */
            matches?: components["schemas"]["SavedMatch"][];
            /**
             * My Reason
             * @default
             */
            my_reason: string;
            /** Notes */
            notes: components["schemas"]["ResearchNote"][];
            /** Research */
            research: string;
            /** Revision */
            revision: number;
        };
        /** Job */
        Job: {
            /** Can Resume */
            can_resume: boolean;
            /** Cancel Requested */
            cancel_requested: boolean;
            /** Created At */
            created_at: string;
            /** Error */
            error: string | null;
            /** Gaps */
            gaps: string[];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            intent_snapshot?: components["schemas"]["IntentSnapshot"] | null;
            /** Lookback Start */
            lookback_start: string;
            /** Papers */
            papers: components["schemas"]["Paper"][];
            /** Profile Facts */
            profile_facts: components["schemas"]["Evidence"][];
            /** Profile Hash */
            profile_hash: string;
            /** Projects */
            projects?: components["schemas"]["ProjectLead"][];
            request: components["schemas"]["Start"];
            /** Sources */
            sources: components["schemas"]["Source"][];
            /** Stage */
            stage: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "interrupted" | "cancelled";
            target: components["schemas"]["CandidateRead"];
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: string[];
        };
        /** MaterialReference */
        MaterialReference: {
            /**
             * Item Id
             * Format: uuid
             */
            item_id: string;
            /**
             * Material Id
             * Format: uuid
             */
            material_id: string;
            /** Revision */
            revision: number;
            /** Title */
            title: string;
        };
        /** MentorContext */
        MentorContext: {
            /** Candidate Index */
            candidate_index?: number | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Intent Id */
            intent_id?: string | null;
            /** Mentor Name */
            mentor_name: string;
            /** Paper Ids */
            paper_ids: string[];
            /**
             * Preparation Id
             * Format: uuid
             */
            preparation_id: string;
            /** School */
            school: string;
            /** Source Refs */
            source_refs: string[];
            /**
             * Verification
             * @default user_attested
             * @constant
             */
            verification: "user_attested";
        };
        /** Offer */
        Offer: {
            /**
             * Conditions
             * @default
             */
            conditions: string;
            /** Confirm By */
            confirm_by?: string | null;
            /**
             * Decision
             * @default pending
             * @enum {string}
             */
            decision: "pending" | "accepted" | "declined";
            /**
             * Degree
             * @default
             */
            degree: string;
            /**
             * Funding
             * @default
             */
            funding: string;
            /**
             * Location
             * @default
             */
            location: string;
            /**
             * Mentor
             * @default
             */
            mentor: string;
            /**
             * Notes
             * @default
             */
            notes: string;
        };
        /** Pair */
        Pair: {
            /**
             * Label
             * @default
             */
            label: string;
            /**
             * Value
             * @default
             */
            value: string;
        };
        /** Paper */
        Paper: {
            /**
             * Article Url
             * @default
             */
            article_url: string;
            author_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"] | null;
            /** Content Evidence */
            content_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"][];
            /**
             * Content Level
             * @enum {string}
             */
            content_level: "metadata" | "abstract" | "excerpt";
            date_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"] | null;
            /**
             * Download Url
             * @default
             */
            download_url: string;
            /** Fit Note */
            fit_note: string;
            /** Id */
            id: string;
            /** Profile Fact Ids */
            profile_fact_ids: string[];
            /** Published Year */
            published_year: number | null;
            /** Title */
            title: string;
            title_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"];
            /** Unknowns */
            unknowns: string[];
        };
        /** Position */
        Position: {
            /** Column */
            column?: number | null;
            /** Page */
            page?: number | null;
            /** Paragraph */
            paragraph?: number | null;
            /** Pdf Field */
            pdf_field?: string | null;
            /** Row */
            row?: number | null;
            /** Table */
            table?: number | null;
        };
        /** PptContent */
        PptContent: {
            /** Slides */
            slides: components["schemas"]["Slide"][];
        };
        /** PreviewCell */
        PreviewCell: {
            /**
             * Colspan
             * @default 1
             */
            colspan: number;
            /** Column */
            column: number;
            /** Field Id */
            field_id?: string | null;
            /** Row */
            row: number;
            /**
             * Rowspan
             * @default 1
             */
            rowspan: number;
            /** Text */
            text: string;
        };
        /** PreviewTable */
        PreviewTable: {
            /** Cells */
            cells: components["schemas"]["PreviewCell"][];
            /** Columns */
            columns: number;
            /** Rows */
            rows: number;
        };
        /** ProjectData */
        ProjectData: {
            /**
             * Archived
             * @default false
             */
            archived: boolean;
            /** Checklist */
            checklist?: components["schemas"]["ChecklistItem"][];
            /** Contacts */
            contacts?: components["schemas"]["Contact"][];
            /**
             * Cycle
             * @default 预推免
             */
            cycle: string;
            /** Deadline */
            deadline?: string | null;
            /**
             * Department
             * @default
             */
            department: string;
            /** Follow Up At */
            follow_up_at?: string | null;
            /** Interview At */
            interview_at?: string | null;
            /**
             * Material Requirements
             * @default
             */
            material_requirements: string;
            /**
             * Notes
             * @default
             */
            notes: string;
            offer?: components["schemas"]["Offer"] | null;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Program
             * @default
             */
            program: string;
            /** School */
            school: string;
            /** Source Url */
            source_url?: string | null;
            /**
             * Stage
             * @default planning
             * @enum {string}
             */
            stage: "planning" | "preparing" | "submitted" | "interview" | "waitlist" | "offer" | "rejected" | "withdrawn";
        };
        /** ProjectLead */
        ProjectLead: {
            evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"];
            /**
             * Fit Note
             * @default
             */
            fit_note: string;
            /**
             * Period
             * @default
             */
            period: string;
            /** Title */
            title: string;
        };
        /** ProjectRead */
        ProjectRead: {
            /** Change */
            change: string;
            /** Created At */
            created_at: string;
            data: components["schemas"]["ProjectData"];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Material Refs */
            material_refs: components["schemas"]["MaterialReference"][];
            /** Profile Hash */
            profile_hash: string | null;
            /** Revision */
            revision: number;
            /** Updated At */
            updated_at: string;
        };
        /** ReadingNote */
        ReadingNote: {
            /** File Id */
            file_id?: string | null;
            /**
             * Model Summary
             * @default
             */
            model_summary: string;
            /** Paper Id */
            paper_id: string;
            /**
             * Reflection
             * @default
             */
            reflection: string;
            /**
             * Revision
             * @default 0
             */
            revision: number;
            /**
             * Text Truncated
             * @default false
             */
            text_truncated: boolean;
        };
        /** ReadingSummary */
        ReadingSummary: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /**
             * Paper Confirmed
             * @constant
             */
            paper_confirmed: true;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** ReadingWrite */
        ReadingWrite: {
            /** Expected Revision */
            expected_revision: number;
            /** Reflection */
            reflection: string;
        };
        /** ResearchNote */
        ResearchNote: {
            /**
             * Id
             * @default
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "paper" | "project" | "training";
            /**
             * Period
             * @default
             */
            period: string;
            /** Source */
            source: string;
            /** Text */
            text: string;
        };
        /** ResumeContent */
        ResumeContent: {
            basics?: components["schemas"]["Basics"];
            /** Sections */
            sections?: components["schemas"]["Section"][];
        };
        /** RevisionContext */
        RevisionContext: {
            /** Accepted Ids */
            accepted_ids: string[];
            /** Choice Revision */
            choice_revision: number;
            /** Manual Ids */
            manual_ids: string[];
            /**
             * Mode
             * @enum {string}
             */
            mode: "new_version" | "copy";
            /**
             * Review Id
             * Format: uuid
             */
            review_id: string;
            /**
             * Source Document Id
             * Format: uuid
             */
            source_document_id: string;
            /** Source Revision */
            source_revision: number;
        };
        /** SavedMatch */
        SavedMatch: {
            /** Candidate Index */
            candidate_index: number;
            /**
             * Discovery Id
             * Format: uuid
             */
            discovery_id: string;
            /**
             * Match Question
             * @default
             */
            match_question: string;
            /** Profile Facts */
            profile_facts?: components["schemas"]["Evidence"][];
            /** Profile Hash */
            profile_hash?: string | null;
            /** Profile Revision */
            profile_revision?: number | null;
            target: components["schemas"]["CandidateRead"];
        };
        /** Section */
        Section: {
            /** Entries */
            entries?: components["schemas"]["Entry"][];
            /** Id */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "education" | "research" | "projects" | "publications" | "awards" | "skills" | "custom";
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** Slide */
        Slide: {
            /** Bullets */
            bullets?: string[];
            /** Id */
            id?: string;
            /**
             * Layout
             * @default bullets
             * @enum {string}
             */
            layout: "cover" | "agenda" | "section" | "bullets" | "two_column" | "timeline" | "closing";
            /**
             * Notes
             * @default
             */
            notes: string;
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** Source */
        Source: {
            /** Fetched At */
            fetched_at: string;
            /** Id */
            id: string;
            /** Sha256 */
            sha256: string;
            /**
             * Text Truncated
             * @default false
             */
            text_truncated: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** SourceSnapshot */
        SourceSnapshot: {
            /** Fetched At */
            fetched_at: string;
            /** Id */
            id: string;
            /** Sha256 */
            sha256: string;
            /** Text */
            text: string;
            /**
             * Text Truncated
             * @default false
             */
            text_truncated: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** Start */
        Start: {
            /** Candidate Index */
            candidate_index?: number | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Intent Id */
            intent_id?: string | null;
            /**
             * Max Pages
             * @default 4
             */
            max_pages: number;
            /**
             * Max Searches
             * @default 2
             */
            max_searches: number;
            /** Paper Urls */
            paper_urls?: string[];
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    capabilities_web_api_mentor_outreach_capabilities_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Capabilities"];
                };
            };
        };
    };
    history_web_api_mentor_outreach_jobs_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["History"][];
                };
            };
        };
    };
    start_web_api_mentor_outreach_jobs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Start"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_web_api_mentor_outreach_jobs__identifier__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_web_api_mentor_outreach_jobs__identifier__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    adopt_web_api_mentor_outreach_jobs__identifier__application_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Adopt"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProjectRead"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_web_api_mentor_outreach_jobs__identifier__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    drafts_web_api_mentor_outreach_jobs__identifier__drafts_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocumentSummary"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    generate_web_api_mentor_outreach_jobs__identifier__drafts_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Generate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocumentRead"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paper_search_web_api_mentor_outreach_jobs__identifier__paper_search_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reading_web_api_mentor_outreach_jobs__identifier__papers__paper_id__reading_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                paper_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReadingNote"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_reading_web_api_mentor_outreach_jobs__identifier__papers__paper_id__reading_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                paper_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReadingWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReadingNote"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reading_summary_web_api_mentor_outreach_jobs__identifier__papers__paper_id__reading_summary_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                paper_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReadingSummary"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReadingNote"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resume_web_api_mentor_outreach_jobs__identifier__resume_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    source_web_api_mentor_outreach_jobs__identifier__sources__ref__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                ref: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SourceSnapshot"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
