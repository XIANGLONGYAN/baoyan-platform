// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/information-search/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Search */
        post: operations["search_web_api_information_search_search_post"];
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
        /** EvidencePoint */
        EvidencePoint: {
            /** Excerpt */
            excerpt: string;
            /** Source Url */
            source_url: string;
            /** Topic */
            topic: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** InformationQuery */
        InformationQuery: {
            /** Candidate Indices */
            candidate_indices?: number[] | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Query */
            query: string;
            /** Sources */
            sources?: ("official" | "wechat" | "qq" | "xiaohongshu" | "zhihu")[] | null;
        };
        /** Mentor */
        Mentor: {
            /** Department */
            department: string;
            /** Name */
            name: string;
            /** School */
            school: string;
        };
        /** SearchBlock */
        SearchBlock: {
            /** Blocked Sources */
            blocked_sources: ("official" | "wechat" | "qq" | "xiaohongshu" | "zhihu")[];
            mentor?: components["schemas"]["Mentor"] | null;
            /** Points */
            points: components["schemas"]["EvidencePoint"][];
            /** Sources */
            sources: components["schemas"]["Source"][];
            /**
             * Status
             * @enum {string}
             */
            status: "evidence" | "no_evidence" | "source_blocked";
            /** Unattributed Sources */
            unattributed_sources?: components["schemas"]["Source"][];
            /** Unavailable Reasons */
            unavailable_reasons?: {
                [key: string]: "not_configured" | "quota_unavailable";
            };
        };
        /** SearchResponse */
        SearchResponse: {
            /** Blocks */
            blocks: components["schemas"]["SearchBlock"][];
        };
        /** Source */
        Source: {
            /** Bucket */
            bucket?: ("university" | "selected" | "unverified") | null;
            /** Created At */
            created_at?: number | null;
            /** Edited At */
            edited_at?: number | null;
            /** Evidence Url */
            evidence_url?: string | null;
            /**
             * Excerpt
             * @default
             */
            excerpt: string;
            /**
             * Platform
             * @enum {string}
             */
            platform: "official" | "wechat" | "qq" | "xiaohongshu" | "zhihu";
            /**
             * Publisher
             * @default
             */
            publisher: string;
            /**
             * Read Status
             * @enum {string}
             */
            read_status: "readable" | "verification_required" | "unavailable" | "excerpt_only";
            /** Retrieval Method */
            retrieval_method?: ("browser" | "official_reader") | null;
            /** Title */
            title: string;
            /** Url */
            url: string;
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
    search_web_api_information_search_search_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InformationQuery"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SearchResponse"];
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
