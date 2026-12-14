// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/profile-intake": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_web_api_profile_intake_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/assist/{operation}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Assistance */
        post: operations["assistance_web_api_profile_intake_assist__operation__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/basic": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Basic */
        put: operations["basic_web_api_profile_intake_basic_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_profile_intake_confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Draft */
        post: operations["draft_web_api_profile_intake_draft_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/original/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Original Confirm */
        post: operations["original_confirm_web_api_profile_intake_original_confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/original/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Original Draft */
        post: operations["original_draft_web_api_profile_intake_original_draft_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/original/revisions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Original Revision */
        get: operations["original_revision_web_api_profile_intake_original_revisions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/original/state": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Original State */
        get: operations["original_state_web_api_profile_intake_original_state_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/original/visit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Original Visit */
        post: operations["original_visit_web_api_profile_intake_original_visit_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/records/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Record */
        put: operations["record_web_api_profile_intake_records__identifier__put"];
        post?: never;
        /** Delete Record */
        delete: operations["delete_record_web_api_profile_intake_records__identifier__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Review */
        post: operations["review_web_api_profile_intake_review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/revisions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Revision */
        get: operations["revision_web_api_profile_intake_revisions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/validate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Validate */
        post: operations["validate_web_api_profile_intake_validate_post"];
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
        /** Application */
        Application: {
            /**
             * Notes
             * @default
             */
            notes: string;
            /** Progress */
            progress?: string[];
        } & {
            [key: string]: unknown;
        };
        /** AssistStatus */
        AssistStatus: {
            /**
             * Provider
             * @default deepseek
             * @constant
             */
            provider: "deepseek";
            /** Ready */
            ready: boolean;
            /** Requested Model */
            requested_model: string;
            /**
             * Scope
             * @default configuration_only
             * @constant
             */
            scope: "configuration_only";
        };
        /** AssistWrite */
        AssistWrite: {
            /**
             * Consent
             * @constant
             */
            consent: true;
            /** Payload */
            payload: {
                [key: string]: unknown;
            };
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Background */
        Background: {
            /** Cohort */
            cohort?: number | null;
            /** Entry Year */
            entry_year?: number | null;
            /**
             * Grade Scale
             * @default
             */
            grade_scale: string;
            /** Grade Value */
            grade_value?: number | null;
            /**
             * Major
             * @default
             */
            major: string;
            /**
             * Qualification
             * @default
             */
            qualification: string;
            /** Rank */
            rank?: number | null;
            /**
             * Rank Basis
             * @default
             */
            rank_basis: string;
            /**
             * School
             * @default
             */
            school: string;
        } & {
            [key: string]: unknown;
        };
        /** Basic */
        Basic: {
            /** Application Progress */
            application_progress?: string[];
            /**
             * Birth Date
             * @default
             */
            birth_date: string;
            /**
             * Email
             * @default
             */
            email: string;
            /** Entry Year */
            entry_year?: number | null;
            /**
             * Ethnicity
             * @default
             */
            ethnicity: string;
            /** Form Fields */
            form_fields?: {
                [key: string]: string;
            };
            /**
             * Gender
             * @default
             */
            gender: string;
            /**
             * Id Number
             * @default
             */
            id_number: string;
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
            /**
             * Political Status
             * @default
             */
            political_status: string;
            /**
             * Qualification
             * @default
             */
            qualification: string;
            /**
             * Undergraduate End
             * @default
             */
            undergraduate_end: string;
            /**
             * Undergraduate Start
             * @default
             */
            undergraduate_start: string;
        };
        /** BasicWrite */
        BasicWrite: {
            basic: components["schemas"]["Basic"];
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Career */
        Career: {
            /**
             * Notes
             * @default
             */
            notes: string;
            /** Routes */
            routes?: string[];
        } & {
            [key: string]: unknown;
        };
        /** Constraints */
        Constraints: {
            /**
             * Description
             * @default
             */
            description: string;
            /** Hard Constraints */
            hard_constraints?: {
                [key: string]: unknown;
            };
            /**
             * Mode
             * @default
             */
            mode: string;
        } & {
            [key: string]: unknown;
        };
        /** Contact */
        Contact: {
            /**
             * Email
             * @default
             */
            email: string;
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
        /** DraftRead */
        DraftRead: {
            /** Revision */
            revision: number;
            student_profile: components["schemas"]["StudentProfile"];
            /** Updated At */
            updated_at: string;
        };
        /** DraftWrite */
        DraftWrite: {
            /** Expected Revision */
            expected_revision: number;
            student_profile: components["schemas"]["StudentProfile"];
        };
        /** English */
        English: {
            /** Languages */
            languages?: string[];
            /**
             * Notes
             * @default
             */
            notes: string;
        } & {
            [key: string]: unknown;
        };
        /** Evidence */
        Evidence: {
            /**
             * Independently Verified
             * @default false
             * @constant
             */
            independently_verified: false;
            /** Path */
            path: string;
            /**
             * Source
             * @default user_confirmed_self_report
             * @constant
             */
            source: "user_confirmed_self_report";
        };
        /** Experience */
        Experience: {
            /** Independent Outcomes */
            independent_outcomes?: {
                [key: string]: unknown;
            }[];
            /**
             * Manual Story
             * @default
             */
            manual_story: string;
            /** Projects */
            projects?: {
                [key: string]: unknown;
            }[];
            /**
             * Status
             * @default
             */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** Goal */
        Goal: {
            /** Goals */
            goals?: string[];
            /**
             * Primary
             * @default
             */
            primary: string;
        } & {
            [key: string]: unknown;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Interests */
        Interests: {
            /** Accepted Topics */
            accepted_topics?: string[];
            /**
             * Clarity
             * @default
             */
            clarity: string;
            /**
             * Custom Topic
             * @default
             */
            custom_topic: string;
            /** Future Goal */
            future_goal?: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** Issue */
        Issue: {
            /** Field */
            field: string;
            /** Message */
            message: string;
        };
        /** Location */
        Location: {
            /**
             * Mode
             * @default
             */
            mode: string;
            /**
             * Notes
             * @default
             */
            notes: string;
            /** Preferred Regions */
            preferred_regions?: string[];
        } & {
            [key: string]: unknown;
        };
        /** Methods */
        Methods: {
            /** Accepted Methods */
            accepted_methods?: string[];
            /**
             * Primary
             * @default
             */
            primary: string;
        } & {
            [key: string]: unknown;
        };
        /** Notes */
        Notes: {
            /**
             * Notes
             * @default
             */
            notes: string;
        } & {
            [key: string]: unknown;
        };
        /** OriginalConfirmWrite */
        OriginalConfirmWrite: {
            /**
             * Allow Incomplete
             * @default false
             */
            allow_incomplete: boolean;
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            /**
             * Data Processing Consent
             * @constant
             */
            data_processing_consent: true;
            /** Expected Revision */
            expected_revision: number;
            /** Profile */
            profile: {
                [key: string]: unknown;
            };
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Review Changes */
            review_changes?: components["schemas"]["ProfileCorrection"][];
            /** State */
            state: {
                [key: string]: unknown;
            };
        };
        /** OriginalDraftRead */
        OriginalDraftRead: {
            /** Draft Revision */
            draft_revision: number;
            /** State */
            state: {
                [key: string]: unknown;
            };
            /** Updated At */
            updated_at: string;
        };
        /** OriginalDraftWrite */
        OriginalDraftWrite: {
            /** Expected Revision */
            expected_revision: number;
            /** State */
            state: {
                [key: string]: unknown;
            };
        };
        /** OriginalRevisionRead */
        OriginalRevisionRead: {
            /** Profile */
            profile: {
                [key: string]: unknown;
            } | null;
            record: components["schemas"]["ProfileRead"];
            /** State */
            state: {
                [key: string]: unknown;
            } | null;
        };
        /** OriginalStateRead */
        OriginalStateRead: {
            ai: components["schemas"]["AssistStatus"];
            /** Draft Revision */
            draft_revision: number;
            /** Last Saved At */
            last_saved_at?: string | null;
            latest: components["schemas"]["ProfileRead"] | null;
            /** Profile Revision */
            profile_revision: number;
            /**
             * Questionnaire Complete
             * @default false
             */
            questionnaire_complete: boolean;
            /** State */
            state: {
                [key: string]: unknown;
            } | null;
        };
        /** Path */
        Path: {
            /** Accepted Paths */
            accepted_paths?: string[];
            /**
             * Primary
             * @default
             */
            primary: string;
        } & {
            [key: string]: unknown;
        };
        /** Priorities */
        Priorities: {
            /**
             * Primary
             * @default
             */
            primary: string;
            /** Selected */
            selected?: string[];
        } & {
            [key: string]: unknown;
        };
        /** ProfileCorrection */
        ProfileCorrection: {
            /**
             * Field
             * @enum {string}
             */
            field: "experience" | "topic" | "regions" | "guidance" | "career" | "supplement";
            /** Record Id */
            record_id?: string | null;
            /** Value */
            value: string;
        };
        /** ProfileRead */
        ProfileRead: {
            /**
             * Agent
             * @default data-acquisition
             * @constant
             */
            agent: "data-acquisition";
            /**
             * Agent Version
             * @default 1.0.0
             * @constant
             */
            agent_version: "1.0.0";
            basic?: components["schemas"]["Basic"] | null;
            /**
             * Contract Version
             * @default profile-intake.v1
             * @constant
             */
            contract_version: "profile-intake.v1";
            /** Created At */
            created_at: string;
            /** Evidence */
            evidence: components["schemas"]["Evidence"][];
            /** Gaps */
            gaps: string[];
            /**
             * Model Requests
             * @default 0
             * @constant
             */
            model_requests: 0;
            /** Original Profile */
            original_profile?: {
                [key: string]: unknown;
            } | null;
            /** Profile Hash */
            profile_hash: string;
            /** Profile Revision */
            profile_revision: number;
            /** Questionnaire State */
            questionnaire_state?: {
                [key: string]: unknown;
            } | null;
            /** Resume Records */
            resume_records?: components["schemas"]["ResumeRecord"][] | null;
            /**
             * Schema Version
             * @default baoyan_student_profile.v1.0
             * @constant
             */
            schema_version: "baoyan_student_profile.v1.0";
            /**
             * Search Requests
             * @default 0
             * @constant
             */
            search_requests: 0;
            /**
             * Status
             * @default complete
             * @constant
             */
            status: "complete";
            student_profile: components["schemas"]["StudentProfile"];
            /**
             * Submission Id
             * Format: uuid
             */
            submission_id: string;
        };
        /** ProfileStatus */
        ProfileStatus: {
            draft: components["schemas"]["DraftRead"] | null;
            latest: components["schemas"]["ProfileRead"] | null;
            /**
             * Questionnaire Started
             * @default false
             */
            questionnaire_started: boolean;
            /** Revisions */
            revisions: components["schemas"]["RevisionSummary"][];
        };
        /** ProfileWrite */
        ProfileWrite: {
            /**
             * Allow Incomplete
             * @default false
             */
            allow_incomplete: boolean;
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            contact?: components["schemas"]["Contact"] | null;
            /**
             * Data Processing Consent
             * @constant
             */
            data_processing_consent: true;
            /** Expected Revision */
            expected_revision: number;
            /** Original Profile */
            original_profile?: {
                [key: string]: unknown;
            } | null;
            /** Questionnaire State */
            questionnaire_state?: {
                [key: string]: unknown;
            } | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Review Changes */
            review_changes?: components["schemas"]["ProfileCorrection"][];
            student_profile: components["schemas"]["StudentProfile"];
        };
        /** RecordWrite */
        RecordWrite: {
            /** Expected Revision */
            expected_revision: number;
            record: components["schemas"]["ResumeRecord"];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** ResumeRecord */
        ResumeRecord: {
            /**
             * Category
             * @enum {string}
             */
            category: "education" | "language" | "research" | "project" | "publication" | "competition" | "honor" | "skill" | "internship" | "student_work";
            /** Description */
            description?: string[];
            /** Details */
            details?: {
                [key: string]: unknown;
            };
            /**
             * End Month
             * @default
             */
            end_month: string;
            /**
             * Featured
             * @default false
             */
            featured: boolean;
            /**
             * Featured Order
             * @default 0
             */
            featured_order: number;
            /** File Ids */
            file_ids?: string[];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Level
             * @default
             */
            level: string;
            /** Name */
            name: string;
            /**
             * Organization
             * @default
             */
            organization: string;
            /**
             * Role
             * @default
             */
            role: string;
            /**
             * Source Key
             * @default
             */
            source_key: string;
            /** Source Section */
            source_section?: ("background" | "english" | "experience" | "skills") | null;
            /**
             * Start Month
             * @default
             */
            start_month: string;
        };
        /** ReviewExperience */
        ReviewExperience: {
            /** Contribution */
            contribution: string;
            /** Name */
            name: string;
        };
        /** ReviewReply */
        ReviewReply: {
            /** Changes */
            changes: components["schemas"]["ProfileCorrection"][];
            /** Question */
            question: string;
            /** Record Previews */
            record_previews?: {
                [key: string]: components["schemas"]["ReviewExperience"];
            };
            /** Summary */
            summary: string;
        };
        /** ReviewTurn */
        ReviewTurn: {
            /** Answers */
            answers: string[];
            /**
             * Consent
             * @constant
             */
            consent: true;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Mode
             * @enum {string}
             */
            mode: "questionnaire" | "edit";
            /** Questions */
            questions?: string[];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Student Profile */
            student_profile?: {
                [key: string]: unknown;
            } | null;
        };
        /** RevisionSummary */
        RevisionSummary: {
            /** Created At */
            created_at: string;
            /** Profile Hash */
            profile_hash: string;
            /** Profile Revision */
            profile_revision: number;
            /**
             * Submission Id
             * Format: uuid
             */
            submission_id: string;
        };
        /** Strategy */
        Strategy: {
            /**
             * Strategy
             * @default
             */
            strategy: string;
        } & {
            [key: string]: unknown;
        };
        /** StudentProfile */
        StudentProfile: {
            application?: components["schemas"]["Application"];
            background?: components["schemas"]["Background"];
            career?: components["schemas"]["Career"];
            constraints?: components["schemas"]["Constraints"];
            english?: components["schemas"]["English"];
            experience?: components["schemas"]["Experience"];
            goal?: components["schemas"]["Goal"];
            guidance?: components["schemas"]["Notes"];
            interests?: components["schemas"]["Interests"];
            location?: components["schemas"]["Location"];
            materials?: components["schemas"]["Notes"];
            methods?: components["schemas"]["Methods"];
            path?: components["schemas"]["Path"];
            priorities?: components["schemas"]["Priorities"];
            skills?: components["schemas"]["Notes"];
            strategy?: components["schemas"]["Strategy"];
            supplement?: components["schemas"]["Notes"];
            transition?: components["schemas"]["Transition"];
        };
        /** Transition */
        Transition: {
            /**
             * Cross Scope
             * @default
             */
            cross_scope: string;
            /** Target Discipline */
            target_discipline?: {
                [key: string]: unknown;
            };
            /**
             * Target Name
             * @default
             */
            target_name: string;
        } & {
            [key: string]: unknown;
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
        /** ValidationRead */
        ValidationRead: {
            /** Complete */
            complete: boolean;
            /** Issues */
            issues: components["schemas"]["Issue"][];
        };
        /** VersionWrite */
        VersionWrite: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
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
    status_web_api_profile_intake_get: {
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
                    "application/json": components["schemas"]["ProfileStatus"];
                };
            };
        };
    };
    assistance_web_api_profile_intake_assist__operation__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                operation: "parse-resume" | "suggest-fields" | "clarify-direction" | "analyze-profile" | "polish-resume";
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AssistWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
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
    basic_web_api_profile_intake_basic_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BasicWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileRead"];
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
    confirm_web_api_profile_intake_confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProfileWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileRead"];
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
    draft_web_api_profile_intake_draft_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DraftWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DraftRead"];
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
    original_confirm_web_api_profile_intake_original_confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["OriginalConfirmWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileRead"];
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
    original_draft_web_api_profile_intake_original_draft_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["OriginalDraftWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OriginalDraftRead"];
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
    original_revision_web_api_profile_intake_original_revisions__revision__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                revision: number;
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
                    "application/json": components["schemas"]["OriginalRevisionRead"];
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
    original_state_web_api_profile_intake_original_state_get: {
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
                    "application/json": components["schemas"]["OriginalStateRead"];
                };
            };
        };
    };
    original_visit_web_api_profile_intake_original_visit_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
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
        };
    };
    record_web_api_profile_intake_records__identifier__put: {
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
                "application/json": components["schemas"]["RecordWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileRead"];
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
    delete_record_web_api_profile_intake_records__identifier__delete: {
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
                "application/json": components["schemas"]["VersionWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileRead"];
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
    review_web_api_profile_intake_review_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReviewTurn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewReply"];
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
    revision_web_api_profile_intake_revisions__revision__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                revision: number;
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
                    "application/json": components["schemas"]["ProfileRead"];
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
    validate_web_api_profile_intake_validate_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StudentProfile"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ValidationRead"];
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
