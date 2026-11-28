// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/api/xhs/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_api_xhs_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/connection/qr": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Connection Qr */
        post: operations["connection_qr_api_xhs_connection_qr_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/connection/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Connection Status */
        post: operations["connection_status_api_xhs_connection_status_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/tasks": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** History */
        get: operations["history_api_xhs_tasks_get"];
        put?: never;
        /** Submit */
        post: operations["submit_api_xhs_tasks_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/tasks/{task_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_api_xhs_tasks__task_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/tasks/{task_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_api_xhs_tasks__task_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/tasks/{task_id}/demo-login-qr": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Demo Login Qr */
        post: operations["demo_login_qr_api_xhs_tasks__task_id__demo_login_qr_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/xhs/tasks/{task_id}/retry-login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Retry Login */
        post: operations["retry_login_api_xhs_tasks__task_id__retry_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_health_get"];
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
        /** ConnectionStatus */
        ConnectionStatus: {
            /**
             * Status
             * @enum {string}
             */
            status: "logged_in" | "not_logged_in" | "unknown";
        };
        /** Counts */
        Counts: {
            /**
             * Model Rounds
             * @default 0
             */
            model_rounds: number;
            /**
             * Notes Read
             * @default 0
             */
            notes_read: number;
            /**
             * Searches
             * @default 0
             */
            searches: number;
            /**
             * Tool Calls
             * @default 0
             */
            tool_calls: number;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Issue */
        Issue: {
            /** Code */
            code: string;
            /** Message */
            message: string;
        };
        /** Limits */
        Limits: {
            /**
             * Max Model Rounds
             * @default 6
             */
            max_model_rounds: number;
            /**
             * Max Notes
             * @default 5
             */
            max_notes: number;
            /**
             * Max Searches
             * @default 3
             */
            max_searches: number;
            /**
             * Max Tool Calls
             * @default 12
             */
            max_tool_calls: number;
            /**
             * Timeout Seconds
             * @default 300
             */
            timeout_seconds: number;
        };
        /** LoginDemoQr */
        LoginDemoQr: {
            /** Expires At */
            expires_at?: number | null;
            /** Image */
            image?: string | null;
            /** Qr Id */
            qr_id?: string | null;
        };
        /** ResearchRequest */
        ResearchRequest: {
            /** Discipline */
            discipline?: string | null;
            /** Keywords */
            keywords?: string[];
            limits?: components["schemas"]["Limits"];
            /**
             * Mode
             * @default research
             * @enum {string}
             */
            mode: "collect" | "research";
            /** Model Choice */
            model_choice?: ("deepseek-flash" | "gpt-6.2-sol" | "configured") | null;
            /** Phase */
            phase?: string | null;
            /** Question */
            question?: string | null;
            /** School */
            school?: string | null;
            /**
             * Summarize
             * @default false
             */
            summarize: boolean;
        };
        /** ResearchResult */
        ResearchResult: {
            /** Answer */
            answer?: string | null;
            counts?: components["schemas"]["Counts"];
            /**
             * Coverage
             * @default 仅本次关键词搜索的有限结果；图片内容未识别，不代表平台全部相关信息。
             */
            coverage: string;
            skill?: components["schemas"]["SkillVersion"] | null;
            /** Sources */
            sources?: components["schemas"]["SourceRecord"][];
            /** Warnings */
            warnings?: components["schemas"]["Issue"][];
        };
        /** SkillVersion */
        SkillVersion: {
            /** Name */
            name: string;
            /** Sha256 */
            sha256: string;
        };
        /** SourceRecord */
        SourceRecord: {
            /** Detail Error */
            detail_error?: string | null;
            /**
             * Detail Read
             * @default false
             */
            detail_read: boolean;
            /** Fetched At */
            fetched_at: string;
            /** Image Urls */
            image_urls?: string[];
            /**
             * Images Read
             * @default false
             */
            images_read: boolean;
            /** Note Id */
            note_id: string;
            /** Published At Raw */
            published_at_raw?: number | string | null;
            /** Queries */
            queries?: string[];
            /** Source Url */
            source_url: string;
            /** Text */
            text?: string | null;
            /**
             * Text Truncated
             * @default false
             */
            text_truncated: boolean;
            /** Title */
            title: string;
        };
        /** TaskRecord */
        TaskRecord: {
            /**
             * Cancel Requested
             * @default false
             */
            cancel_requested: boolean;
            /** Created At */
            created_at: string;
            error?: components["schemas"]["Issue"] | null;
            /** Finished At */
            finished_at?: string | null;
            /** Id */
            id: string;
            /**
             * Login Demo Qr Available
             * @default false
             */
            login_demo_qr_available: boolean;
            /**
             * Login Retry Available
             * @default false
             */
            login_retry_available: boolean;
            /**
             * Login Retry Exhausted
             * @default false
             */
            login_retry_exhausted: boolean;
            /** Owner Id */
            owner_id: string;
            request: components["schemas"]["ResearchRequest"];
            result?: components["schemas"]["ResearchResult"];
            /** Stage */
            stage: string;
            /** Started At */
            started_at?: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "cancelled" | "interrupted";
            /** Updated At */
            updated_at: string;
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
        /** WorkspaceCapabilities */
        WorkspaceCapabilities: {
            /**
             * Collection Enabled
             * @default true
             */
            collection_enabled: boolean;
            /** Default Model */
            default_model?: ("deepseek-flash" | "gpt-6.2-sol" | "configured") | null;
            /** Model Configured */
            model_configured: boolean;
            /** Model Options */
            model_options?: ("deepseek-flash" | "gpt-6.2-sol" | "configured")[];
            /**
             * Scope
             * @default configuration_only
             * @constant
             */
            scope: "configuration_only";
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
    capabilities_api_xhs_capabilities_get: {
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
                    "application/json": components["schemas"]["WorkspaceCapabilities"];
                };
            };
        };
    };
    connection_qr_api_xhs_connection_qr_post: {
        parameters: {
            query?: {
                replace_qr?: string | null;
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
                    "application/json": components["schemas"]["LoginDemoQr"];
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
    connection_status_api_xhs_connection_status_post: {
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
                    "application/json": components["schemas"]["ConnectionStatus"];
                };
            };
        };
    };
    history_api_xhs_tasks_get: {
        parameters: {
            query?: {
                limit?: number;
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
                    "application/json": components["schemas"]["TaskRecord"][];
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
    submit_api_xhs_tasks_post: {
        parameters: {
            query?: never;
            header?: {
                "idempotency-key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ResearchRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TaskRecord"];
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
    status_api_xhs_tasks__task_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task_id: string;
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
                    "application/json": components["schemas"]["TaskRecord"];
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
    cancel_api_xhs_tasks__task_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task_id: string;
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
                    "application/json": components["schemas"]["TaskRecord"];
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
    demo_login_qr_api_xhs_tasks__task_id__demo_login_qr_post: {
        parameters: {
            query?: {
                replace_qr?: string | null;
            };
            header?: never;
            path: {
                task_id: string;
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
                    "application/json": components["schemas"]["LoginDemoQr"];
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
    retry_login_api_xhs_tasks__task_id__retry_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task_id: string;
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
                    "application/json": components["schemas"]["TaskRecord"];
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
    health_health_get: {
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
                    "application/json": unknown;
                };
            };
        };
    };
}
