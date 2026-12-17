// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/interview/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_web_api_interview_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/guided-sessions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start */
        post: operations["start_web_api_interview_guided_sessions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/prepared-sessions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start */
        post: operations["start_web_api_interview_prepared_sessions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/questions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Listing */
        get: operations["listing_web_api_interview_questions_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_interview_questions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/questions/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_interview_questions__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Edit */
        patch: operations["edit_web_api_interview_questions__identifier__patch"];
        trace?: never;
    };
    "/web-api/interview/questions/{identifier}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Versions */
        get: operations["versions_web_api_interview_questions__identifier__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/questions/{identifier}/versions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Version */
        get: operations["version_web_api_interview_questions__identifier__versions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/questions/from-session": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Question */
        post: operations["import_question_web_api_interview_questions_from_session_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Sessions */
        get: operations["sessions_web_api_interview_sessions_get"];
        put?: never;
        /** Start */
        post: operations["start_web_api_interview_sessions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Session */
        get: operations["session_web_api_interview_sessions__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions/{identifier}/{action}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** State */
        post: operations["state_web_api_interview_sessions__identifier___action__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions/{identifier}/answers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Answer */
        post: operations["answer_web_api_interview_sessions__identifier__answers_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions/{identifier}/finish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Finish */
        post: operations["finish_web_api_interview_sessions__identifier__finish_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions/{identifier}/practice-links": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Links */
        get: operations["links_web_api_interview_sessions__identifier__practice_links_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/sessions/{identifier}/rounds/{number}/reanswer": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reanswer */
        post: operations["reanswer_web_api_interview_sessions__identifier__rounds__number__reanswer_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/video/follow-up": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Follow Up */
        post: operations["follow_up_web_api_interview_video_follow_up_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/interview/video/follow-up/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Receipt */
        get: operations["receipt_web_api_interview_video_follow_up__identifier__get"];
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
        /** Action */
        Action: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Answer */
        Answer: {
            /** Expected Revision */
            expected_revision: number;
            /** Question Number */
            question_number: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Text */
            text: string;
        };
        /** BankQuestion */
        BankQuestion: {
            /**
             * Answer Notes
             * @default
             */
            answer_notes: string;
            /**
             * Archived
             * @default false
             */
            archived: boolean;
            /**
             * Category
             * @default
             */
            category: string;
            /** Created At */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            origin?: components["schemas"]["FrozenOrigin"] | null;
            /** Prompt */
            prompt: string;
            /** Revision */
            revision: number;
            /**
             * School
             * @default
             */
            school: string;
            /**
             * Source Kind
             * @default personal
             * @enum {string}
             */
            source_kind: "official" | "recollection" | "personal" | "ai";
            /**
             * Source Quote
             * @default
             */
            source_quote: string;
            /**
             * Source Title
             * @default
             */
            source_title: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
            /** Tags */
            tags?: string[];
            /**
             * Track
             * @default comprehensive
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
            /** Updated At */
            updated_at: string;
            /** Year */
            year?: number | null;
        };
        /** Capabilities */
        Capabilities: {
            /**
             * Max Questions
             * @default 10
             */
            max_questions: number;
            /**
             * Note
             * @default AI生成练习题；反馈仅针对本次回答，不是院校真题、标准答案或录取判断。
             */
            note: string;
            /** Ready */
            ready: boolean;
        };
        /** Criterion */
        Criterion: {
            /** Comment */
            comment: string;
            /**
             * Name
             * @enum {string}
             */
            name: "切题程度" | "表达结构" | "依据与边界" | "反思深度";
            /** Quote */
            quote: string;
            /** Score */
            score: number;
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
        /** Feedback */
        Feedback: {
            /** Answer Outline */
            answer_outline: string;
            /** Criteria */
            criteria: components["schemas"]["Criterion"][];
            /** Improvements */
            improvements: string[];
            /** Retry Prompt */
            retry_prompt?: string | null;
            /** Strengths */
            strengths: string[];
        };
        /** FollowUpRequest */
        FollowUpRequest: {
            /** Attempt */
            attempt: number;
            /** Focus */
            focus: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
            /**
             * Track
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
            /** Turns */
            turns: components["schemas"]["SpokenTurn"][];
        };
        /** FrozenOrigin */
        FrozenOrigin: {
            /** Material */
            material: {
                [key: string]: unknown;
            } | null;
            /** Profile Revision */
            profile_revision: number | null;
            /** Question Number */
            question_number: number;
            /** Question Source */
            question_source?: {
                [key: string]: unknown;
            } | null;
            /** Round */
            round: {
                [key: string]: unknown;
            };
            /** Session Created At */
            session_created_at: string;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
        };
        /** GuidedStart */
        GuidedStart: {
            /** Application Id */
            application_id?: string | null;
            /** Application Revision */
            application_revision?: number | null;
            /**
             * Goal
             * @enum {string}
             */
            goal: "resume" | "full";
            /**
             * Material Id
             * Format: uuid
             */
            material_id: string;
            /** Material Revision */
            material_revision: number;
            /**
             * Medium
             * @enum {string}
             */
            medium: "text" | "video";
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** ImportQuestion */
        ImportQuestion: {
            /** Question Number */
            question_number: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
        };
        /** MaterialReference */
        MaterialReference: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Revision */
            revision: number;
            /** Title */
            title: string;
        };
        /** PreparedStart */
        PreparedStart: {
            /**
             * Context Note
             * @default
             */
            context_note: string;
            /** Material Id */
            material_id?: string | null;
            /** Material Revision */
            material_revision?: number | null;
            /**
             * Max Questions
             * @default 5
             */
            max_questions: number;
            /**
             * Medium
             * @default text
             * @enum {string}
             */
            medium: "text" | "voice";
            /**
             * Mentor Context
             * @default
             */
            mentor_context: string;
            /**
             * Mode
             * @default quick
             * @enum {string}
             */
            mode: "quick" | "structured";
            /** Previous Question Number */
            previous_question_number?: number | null;
            /** Previous Session Id */
            previous_session_id?: string | null;
            /** Profile Revision */
            profile_revision: number;
            /** Question Id */
            question_id?: string | null;
            /** Question Revision */
            question_revision?: number | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Review Step Index */
            review_step_index?: number | null;
            /**
             * Target
             * @default
             */
            target: string;
            /**
             * Track
             * @default comprehensive
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
        };
        /** Question */
        Question: {
            /** Evidence Ids */
            evidence_ids: string[];
            /** Prompt */
            prompt: string;
            /** Purpose */
            purpose: string;
            /**
             * Topic
             * @enum {string}
             */
            topic: "research" | "foundations" | "english" | "motivation";
        };
        /** QuestionCreate */
        QuestionCreate: {
            /**
             * Answer Notes
             * @default
             */
            answer_notes: string;
            /**
             * Archived
             * @default false
             */
            archived: boolean;
            /**
             * Category
             * @default
             */
            category: string;
            /** Prompt */
            prompt: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * School
             * @default
             */
            school: string;
            /**
             * Source Kind
             * @default personal
             * @enum {string}
             */
            source_kind: "official" | "recollection" | "personal" | "ai";
            /**
             * Source Quote
             * @default
             */
            source_quote: string;
            /**
             * Source Title
             * @default
             */
            source_title: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
            /** Tags */
            tags?: string[];
            /**
             * Track
             * @default comprehensive
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
            /** Year */
            year?: number | null;
        };
        /** QuestionEdit */
        QuestionEdit: {
            /**
             * Answer Notes
             * @default
             */
            answer_notes: string;
            /**
             * Archived
             * @default false
             */
            archived: boolean;
            /**
             * Category
             * @default
             */
            category: string;
            /** Expected Revision */
            expected_revision: number;
            /** Prompt */
            prompt: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * School
             * @default
             */
            school: string;
            /**
             * Source Kind
             * @default personal
             * @enum {string}
             */
            source_kind: "official" | "recollection" | "personal" | "ai";
            /**
             * Source Quote
             * @default
             */
            source_quote: string;
            /**
             * Source Title
             * @default
             */
            source_title: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
            /** Tags */
            tags?: string[];
            /**
             * Track
             * @default comprehensive
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
            /** Year */
            year?: number | null;
        };
        /** QuestionPage */
        QuestionPage: {
            /** Items */
            items: components["schemas"]["BankQuestion"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Reanswer */
        Reanswer: {
            /** Text */
            text: string;
        };
        /** Report */
        Report: {
            /** Answer Refs */
            answer_refs: number[];
            /** Next Steps */
            next_steps: string[];
            /** Practice Topics */
            practice_topics: string[];
            /** Score */
            score?: number | null;
            /** Strengths */
            strengths: string[];
            /** Summary */
            summary: string;
        };
        /** Round */
        Round: {
            /** Answer */
            answer?: string | null;
            /** Answered At */
            answered_at?: string | null;
            feedback?: components["schemas"]["Feedback"] | null;
            /** Number */
            number: number;
            question: components["schemas"]["Question"];
            /** Second Answer */
            second_answer?: string | null;
            /** Stage */
            stage?: string | null;
        };
        /** Session */
        Session: {
            /** Can Retry */
            can_retry: boolean;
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
            material: components["schemas"]["MaterialReference"] | null;
            /** Model */
            model: string | null;
            /** Model Requests */
            model_requests: number;
            /** Preparation */
            preparation?: {
                [key: string]: unknown;
            } | null;
            report: components["schemas"]["Report"] | null;
            request: components["schemas"]["SessionSettings"];
            /** Revision */
            revision: number;
            /** Rounds */
            rounds: components["schemas"]["Round"][];
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "generating" | "ready" | "paused" | "error" | "completed" | "cancelled";
            /** Total Tokens */
            total_tokens: number;
            /** Updated At */
            updated_at: string;
        };
        /** SessionSettings */
        SessionSettings: {
            /**
             * Context Note
             * @default
             */
            context_note: string;
            /** Material Id */
            material_id?: string | null;
            /**
             * Max Questions
             * @default 5
             */
            max_questions: number;
            /**
             * Medium
             * @default text
             * @enum {string}
             */
            medium: "text" | "voice";
            /**
             * Mentor Context
             * @default
             */
            mentor_context: string;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Target
             * @default
             */
            target: string;
            /**
             * Track
             * @default comprehensive
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
        };
        /** SessionSummary */
        SessionSummary: {
            /** Created At */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Model Requests */
            model_requests: number;
            request: components["schemas"]["SessionSettings"];
            /** Revision */
            revision: number;
            /** Status */
            status: string;
            /** Updated At */
            updated_at: string;
        };
        /** SpokenTurn */
        SpokenTurn: {
            /** Answer */
            answer: string;
            /** Question */
            question: string;
        };
        /** Start */
        Start: {
            /**
             * Context Note
             * @default
             */
            context_note: string;
            /** Material Id */
            material_id?: string | null;
            /**
             * Max Questions
             * @default 5
             */
            max_questions: number;
            /**
             * Medium
             * @default text
             * @enum {string}
             */
            medium: "text" | "voice";
            /**
             * Mentor Context
             * @default
             */
            mentor_context: string;
            /** Profile Revision */
            profile_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Target
             * @default
             */
            target: string;
            /**
             * Track
             * @default comprehensive
             * @enum {string}
             */
            track: "comprehensive" | "research" | "foundations" | "english";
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
        /** VideoReceipt */
        VideoReceipt: {
            /** Attempt */
            attempt: number;
            /** Error */
            error: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Question */
            question: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "done" | "failed";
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
    capabilities_web_api_interview_capabilities_get: {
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
    start_web_api_interview_guided_sessions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GuidedStart"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Session"];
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
    start_web_api_interview_prepared_sessions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PreparedStart"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Session"];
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
    listing_web_api_interview_questions_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
                query?: string;
                scope?: "active" | "archived" | "all";
            };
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
                    "application/json": components["schemas"]["QuestionPage"];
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
    create_web_api_interview_questions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuestionCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BankQuestion"];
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
    read_web_api_interview_questions__identifier__get: {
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
                    "application/json": components["schemas"]["BankQuestion"];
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
    edit_web_api_interview_questions__identifier__patch: {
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
                "application/json": components["schemas"]["QuestionEdit"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BankQuestion"];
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
    versions_web_api_interview_questions__identifier__versions_get: {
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
                    "application/json": components["schemas"]["BankQuestion"][];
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
    version_web_api_interview_questions__identifier__versions__revision__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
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
                    "application/json": components["schemas"]["BankQuestion"];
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
    import_question_web_api_interview_questions_from_session_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ImportQuestion"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BankQuestion"];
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
    sessions_web_api_interview_sessions_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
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
                    "application/json": components["schemas"]["SessionSummary"][];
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
    start_web_api_interview_sessions_post: {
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
                    "application/json": components["schemas"]["Session"];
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
    session_web_api_interview_sessions__identifier__get: {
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
                    "application/json": components["schemas"]["Session"];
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
    state_web_api_interview_sessions__identifier___action__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                action: "pause" | "resume" | "retry" | "cancel";
                identifier: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Action"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Session"];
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
    answer_web_api_interview_sessions__identifier__answers_post: {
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
                "application/json": components["schemas"]["Answer"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Session"];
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
    finish_web_api_interview_sessions__identifier__finish_post: {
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
                "application/json": components["schemas"]["Action"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Session"];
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
    links_web_api_interview_sessions__identifier__practice_links_get: {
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
                    "application/json": components["schemas"]["SessionSummary"][];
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
    reanswer_web_api_interview_sessions__identifier__rounds__number__reanswer_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                number: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Reanswer"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Session"];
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
    follow_up_web_api_interview_video_follow_up_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FollowUpRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VideoReceipt"];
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
    receipt_web_api_interview_video_follow_up__identifier__get: {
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
                    "application/json": components["schemas"]["VideoReceipt"];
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
