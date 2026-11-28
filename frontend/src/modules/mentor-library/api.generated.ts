// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/mentor-library/attachments/{attachment_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Attachment */
        get: operations["attachment_web_api_mentor_library_attachments__attachment_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/facets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Facets */
        get: operations["facets_web_api_mentor_library_facets_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/mentors": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Search */
        get: operations["search_web_api_mentor_library_mentors_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/mentors/{mentor_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Detail */
        get: operations["detail_web_api_mentor_library_mentors__mentor_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/mentors/{mentor_id}/reviews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Reviews */
        get: operations["reviews_web_api_mentor_library_mentors__mentor_id__reviews_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/recommendations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** History */
        get: operations["history_web_api_mentor_library_recommendations_get"];
        put?: never;
        /** Recommend */
        post: operations["recommend_web_api_mentor_library_recommendations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/recommendations/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Recommendation */
        get: operations["recommendation_web_api_mentor_library_recommendations__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/recommendations/{identifier}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_web_api_mentor_library_recommendations__identifier__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/recommendations/{identifier}/compare": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Compare */
        post: operations["compare_web_api_mentor_library_recommendations__identifier__compare_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/recommendations/{identifier}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume */
        post: operations["resume_web_api_mentor_library_recommendations__identifier__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Source */
        get: operations["source_web_api_mentor_library_sources__source_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-library/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_web_api_mentor_library_status_get"];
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
        /** Candidate */
        Candidate: {
            /**
             * Condition Status
             * @enum {string}
             */
            condition_status: "satisfied" | "unknown";
            /** Evidence */
            evidence: {
                [key: string]: unknown;
            }[];
            /** Explanation */
            explanation?: string | null;
            /** Matched Terms */
            matched_terms: string[];
            mentor: components["schemas"]["MentorSummary"];
            /** Score */
            score: number;
            /** Warnings */
            warnings: string[];
        };
        /** Compare */
        Compare: {
            /** Mentor Ids */
            mentor_ids: string[];
        };
        /** Comparison */
        Comparison: {
            /** Candidates */
            candidates: components["schemas"]["Candidate"][];
            /** Dataset Version */
            dataset_version: string;
            /** Profile Revision */
            profile_revision: number;
            /**
             * Recommendation Id
             * Format: uuid
             */
            recommendation_id: string;
        };
        /** Facets */
        Facets: {
            /** Cities */
            cities: string[];
            /** Dataset Version */
            dataset_version: string;
            /** Institutions */
            institutions: string[];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** LibraryStatus */
        LibraryStatus: {
            /** Counts */
            counts?: {
                [key: string]: number;
            };
            /** Dataset Version */
            dataset_version?: string | null;
            /**
             * Explanation Configured
             * @default false
             */
            explanation_configured: boolean;
            /** Ready */
            ready: boolean;
        };
        /** MentorDetail */
        MentorDetail: {
            /** City */
            city?: string | null;
            /** Classification */
            classification: {
                [key: string]: unknown;
            };
            /** Dataset Version */
            dataset_version: string;
            /** Department */
            department: string;
            /**
             * Directions
             * @default
             */
            directions: string;
            /** Id */
            id: string;
            /** Institution */
            institution: string;
            /**
             * Match Method
             * @default exact
             */
            match_method: string;
            /** Missing Fields */
            missing_fields: string[];
            /** Name */
            name: string;
            /** Profile */
            profile: {
                [key: string]: unknown;
            };
            /** Review Count */
            review_count: number;
            /** Scope */
            scope: string;
            /** Sources */
            sources: components["schemas"]["SourceRead"][];
            /**
             * Title
             * @default
             */
            title: string;
            /** Warnings */
            warnings: string[];
        };
        /** MentorSummary */
        MentorSummary: {
            /** City */
            city?: string | null;
            /** Department */
            department: string;
            /**
             * Directions
             * @default
             */
            directions: string;
            /** Id */
            id: string;
            /** Institution */
            institution: string;
            /**
             * Match Method
             * @default exact
             */
            match_method: string;
            /** Name */
            name: string;
            /** Scope */
            scope: string;
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** RecommendationRead */
        RecommendationRead: {
            /**
             * Can Resume
             * @default false
             */
            can_resume: boolean;
            /** Candidates */
            candidates: components["schemas"]["Candidate"][];
            /** Created At */
            created_at: string;
            /** Dataset Version */
            dataset_version: string;
            /** Dictionary Version */
            dictionary_version: string;
            /** Error */
            error?: string | null;
            /** Explanation Status */
            explanation_status: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Normalization Version */
            normalization_version: string;
            /** Pending Candidates */
            pending_candidates?: components["schemas"]["Candidate"][];
            /** Profile Revision */
            profile_revision: number;
            /** Retrieval Version */
            retrieval_version: string;
            /** Rule Version */
            rule_version: string;
            /** Stage */
            stage: string;
            /** Status */
            status: string;
            /** Usage */
            usage?: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: string[];
        };
        /** RecommendationStart */
        RecommendationStart: {
            /** Cities */
            cities?: string[];
            /**
             * Explain
             * @default false
             */
            explain: boolean;
            /** Institutions */
            institutions?: string[];
            /** Profile Revision */
            profile_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Top K
             * @default 5
             */
            top_k: number;
        };
        /** ReviewPage */
        ReviewPage: {
            /** Dataset Version */
            dataset_version: string;
            /** Items */
            items: components["schemas"]["SourceRead"][];
            /** Total */
            total: number;
        };
        /** SearchResult */
        SearchResult: {
            /** Dataset Version */
            dataset_version: string;
            /** Items */
            items: components["schemas"]["MentorSummary"][];
            /** Page */
            page: number;
            /** Total */
            total: number;
            /** Warnings */
            warnings?: string[];
        };
        /** SourceRead */
        SourceRead: {
            /** Data */
            data: {
                [key: string]: unknown;
            };
            /** Id */
            id: string;
            /** Kind */
            kind: string;
            /** Mentor Id */
            mentor_id?: string | null;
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
    attachment_web_api_mentor_library_attachments__attachment_id__get: {
        parameters: {
            query?: {
                dataset_version?: string | null;
            };
            header?: never;
            path: {
                attachment_id: string;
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
                    "application/json": unknown;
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
    facets_web_api_mentor_library_facets_get: {
        parameters: {
            query?: {
                dataset_version?: string | null;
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
                    "application/json": components["schemas"]["Facets"];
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
    search_web_api_mentor_library_mentors_get: {
        parameters: {
            query?: {
                dataset_version?: string | null;
                department?: string;
                institution?: string;
                name?: string;
                page?: number;
                page_size?: number;
                scope?: "domestic" | "foreign" | "unknown" | "all";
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
                    "application/json": components["schemas"]["SearchResult"];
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
    detail_web_api_mentor_library_mentors__mentor_id__get: {
        parameters: {
            query?: {
                dataset_version?: string | null;
            };
            header?: never;
            path: {
                mentor_id: string;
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
                    "application/json": components["schemas"]["MentorDetail"];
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
    reviews_web_api_mentor_library_mentors__mentor_id__reviews_get: {
        parameters: {
            query?: {
                dataset_version?: string | null;
                page?: number;
                page_size?: number;
            };
            header?: never;
            path: {
                mentor_id: string;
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
                    "application/json": components["schemas"]["ReviewPage"];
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
    history_web_api_mentor_library_recommendations_get: {
        parameters: {
            query?: {
                page?: number;
                page_size?: number;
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
                    "application/json": components["schemas"]["RecommendationRead"][];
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
    recommend_web_api_mentor_library_recommendations_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RecommendationStart"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecommendationRead"];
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
    recommendation_web_api_mentor_library_recommendations__identifier__get: {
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
                    "application/json": components["schemas"]["RecommendationRead"];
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
    cancel_web_api_mentor_library_recommendations__identifier__cancel_post: {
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
                    "application/json": components["schemas"]["RecommendationRead"];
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
    compare_web_api_mentor_library_recommendations__identifier__compare_post: {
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
                "application/json": components["schemas"]["Compare"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Comparison"];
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
    resume_web_api_mentor_library_recommendations__identifier__resume_post: {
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
                    "application/json": components["schemas"]["RecommendationRead"];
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
    source_web_api_mentor_library_sources__source_id__get: {
        parameters: {
            query?: {
                dataset_version?: string | null;
            };
            header?: never;
            path: {
                source_id: string;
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
                    "application/json": components["schemas"]["SourceRead"];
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
    status_web_api_mentor_library_status_get: {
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
                    "application/json": components["schemas"]["LibraryStatus"];
                };
            };
        };
    };
}
