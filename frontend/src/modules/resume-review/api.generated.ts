// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/resume-review/import": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import File */
        post: operations["import_file_web_api_resume_review_import_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** History */
        get: operations["history_web_api_resume_review_jobs_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_resume_review_jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get */
        get: operations["get_web_api_resume_review_jobs__identifier__get"];
        put?: never;
        post?: never;
        /** Delete */
        delete: operations["delete_web_api_resume_review_jobs__identifier__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs/{identifier}/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Apply */
        post: operations["apply_web_api_resume_review_jobs__identifier__apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs/{identifier}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_web_api_resume_review_jobs__identifier__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs/{identifier}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preview */
        get: operations["preview_web_api_resume_review_jobs__identifier__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs/{identifier}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume */
        post: operations["resume_web_api_resume_review_jobs__identifier__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/resume-review/jobs/{identifier}/suggestions/{suggestion_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Choice */
        patch: operations["choice_web_api_resume_review_jobs__identifier__suggestions__suggestion_id__patch"];
        trace?: never;
    };
    "/web-api/resume-review/sources/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Inspect Source */
        get: operations["inspect_source_web_api_resume_review_sources__identifier__get"];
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
        /** Apply */
        Apply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Facts Confirmed
             * @constant
             */
            facts_confirmed: true;
            /**
             * Mode
             * @default new_version
             * @enum {string}
             */
            mode: "new_version" | "copy";
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Title */
            title: string;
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
        /** Basis */
        Basis: {
            /** Evidence Id */
            evidence_id: string;
            /** Quote */
            quote: string;
        };
        /** Block */
        Block: {
            /** Id */
            id: number;
            /** Section */
            section: string;
            /** Text */
            text: string;
        };
        /** Choice */
        Choice: {
            /**
             * Decision
             * @enum {string}
             */
            decision: "pending" | "accepted" | "rejected";
            /** Edited Replacement */
            edited_replacement?: string | null;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Facts Confirmed
             * @default false
             */
            facts_confirmed: boolean;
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
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation";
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
            /** Template */
            template?: ("classic" | "modern") | null;
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage?: {
                [key: string]: number;
            };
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
        /** History */
        History: {
            /** Created At */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Revision */
            revision: number;
            /** Source Revision */
            source_revision: number;
            /** Status */
            status: string;
            /** Title */
            title: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Import */
        Import: {
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Title */
            title: string;
        };
        /** Job */
        Job: {
            /** Blocks */
            blocks: components["schemas"]["Block"][];
            /** Can Resume */
            can_resume: boolean;
            /** Cancel Requested */
            cancel_requested: boolean;
            /** Created At */
            created_at: string;
            /** Error */
            error: string | null;
            /** Evidence */
            evidence: components["schemas"]["Evidence"][];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Original Body */
            original_body: string;
            /** Profile Hash */
            profile_hash: string;
            /** Questions */
            questions: string[];
            request: components["schemas"]["Start"];
            /** Revision */
            revision: number;
            /** Source Reviewed */
            source_reviewed: boolean;
            /** Stage */
            stage: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "interrupted" | "cancelled";
            /** Suggestions */
            suggestions: components["schemas"]["Suggestion"][];
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage: {
                [key: string]: number;
            };
        };
        /** MentorContext */
        MentorContext: {
            /** Candidate Index */
            candidate_index: number;
            /**
             * Discovery Id
             * Format: uuid
             */
            discovery_id: string;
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
        /** Preview */
        Preview: {
            /** Accepted Ids */
            accepted_ids: string[];
            /** Body */
            body: string;
            /** Diffs */
            diffs: {
                [key: string]: components["schemas"]["Segment"][];
            };
            /** Manual Ids */
            manual_ids: string[];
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
        /** Segment */
        Segment: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "same" | "removed" | "added";
            /** Text */
            text: string;
        };
        /** SourceInfo */
        SourceInfo: {
            /** Blocks */
            blocks: components["schemas"]["Block"][];
            document: components["schemas"]["DocumentRead"];
        };
        /** Start */
        Start: {
            /** Block Ids */
            block_ids?: number[];
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /** Document Revision */
            document_revision: number;
            /**
             * Language
             * @default zh
             * @enum {string}
             */
            language: "zh" | "en";
            /** Profile Revision */
            profile_revision: number;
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
        };
        /** Suggestion */
        Suggestion: {
            /** Basis */
            basis: components["schemas"]["Basis"][];
            /** Before */
            before: string;
            /** Block Id */
            block_id: number;
            /**
             * Decision
             * @default pending
             * @enum {string}
             */
            decision: "pending" | "accepted" | "rejected";
            /** Edited Replacement */
            edited_replacement?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Questions */
            questions: string[];
            /** Reason */
            reason: string;
            /** Replacement */
            replacement: string;
            /** Warnings */
            warnings?: string[];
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
    import_file_web_api_resume_review_import_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Import"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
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
    history_web_api_resume_review_jobs_get: {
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
    create_web_api_resume_review_jobs_post: {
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
    get_web_api_resume_review_jobs__identifier__get: {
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
    delete_web_api_resume_review_jobs__identifier__delete: {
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
    apply_web_api_resume_review_jobs__identifier__apply_post: {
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
                "application/json": components["schemas"]["Apply"];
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
    cancel_web_api_resume_review_jobs__identifier__cancel_post: {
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
    preview_web_api_resume_review_jobs__identifier__preview_get: {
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
                    "application/json": components["schemas"]["Preview"];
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
    resume_web_api_resume_review_jobs__identifier__resume_post: {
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
    choice_web_api_resume_review_jobs__identifier__suggestions__suggestion_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                suggestion_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Choice"];
            };
        };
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
    inspect_source_web_api_resume_review_sources__identifier__get: {
        parameters: {
            query: {
                revision: number;
            };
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
                    "application/json": components["schemas"]["SourceInfo"];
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
