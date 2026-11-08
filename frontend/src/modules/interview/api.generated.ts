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
            /** Strengths */
            strengths: string[];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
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
        /** Report */
        Report: {
            /** Answer Refs */
            answer_refs: number[];
            /** Next Steps */
            next_steps: string[];
            /** Practice Topics */
            practice_topics: string[];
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
            report: components["schemas"]["Report"] | null;
            request: components["schemas"]["Start"];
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
            request: components["schemas"]["Start"];
            /** Revision */
            revision: number;
            /** Status */
            status: string;
            /** Updated At */
            updated_at: string;
        };
        /** Start */
        Start: {
            /** Material Id */
            material_id?: string | null;
            /**
             * Max Questions
             * @default 5
             */
            max_questions: number;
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
    sessions_web_api_interview_sessions_get: {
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
                    "application/json": components["schemas"]["SessionSummary"][];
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
}
