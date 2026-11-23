// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/information-messages/alerts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Alerts */
        get: operations["alerts_web_api_information_messages_alerts_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/alerts/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Alert */
        get: operations["alert_web_api_information_messages_alerts__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/alerts/{identifier}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Mark Read */
        post: operations["mark_read_web_api_information_messages_alerts__identifier__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/imports/article": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Article */
        post: operations["import_article_web_api_information_messages_imports_article_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/imports/text": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Text */
        post: operations["import_text_web_api_information_messages_imports_text_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq-monitoring": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Qq Monitoring */
        put: operations["set_qq_monitoring_web_api_information_messages_qq_monitoring_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/connections": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Qq Connections */
        get: operations["qq_connections_web_api_information_messages_qq_connections_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/connections/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Qq State */
        put: operations["qq_state_web_api_information_messages_qq_connections__code__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/connections/{code}/challenge": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Qq Challenge */
        post: operations["qq_challenge_web_api_information_messages_qq_connections__code__challenge_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/connections/{code}/rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Save Qq Rules */
        put: operations["save_qq_rules_web_api_information_messages_qq_connections__code__rules_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/group-requests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Add Group */
        post: operations["add_group_web_api_information_messages_qq_group_requests_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/group-requests/{number}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Cancel Group */
        delete: operations["cancel_group_web_api_information_messages_qq_group_requests__number__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/qq/group-requests/{number}/challenge": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Group Handoff */
        post: operations["group_handoff_web_api_information_messages_qq_group_requests__number__challenge_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Sources */
        get: operations["sources_web_api_information_messages_sources_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/subscriptions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Save */
        put: operations["save_web_api_information_messages_subscriptions_put"];
        post?: never;
        /** Remove */
        delete: operations["remove_web_api_information_messages_subscriptions_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/wechat/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Search */
        post: operations["search_web_api_information_messages_wechat_search_post"];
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
        /** Alert */
        Alert: {
            /** Content */
            content: string;
            /** Created */
            created: string;
            /** Event */
            event: string;
            /** Id */
            id: number;
            /**
             * Provenance
             * @enum {string}
             */
            provenance: "user_text" | "article" | "qq_group";
            /** Read At */
            read_at: string | null;
            /** Source */
            source: string;
            /**
             * Target Match
             * @default
             */
            target_match: string;
            /**
             * Url
             * @default
             */
            url: string;
        };
        /** Alerts */
        Alerts: {
            /** Items */
            items: components["schemas"]["Alert"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
            /** Unread */
            unread: number;
        };
        /** ArticleImport */
        ArticleImport: {
            /** Url */
            url: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Imported */
        Imported: {
            /** Created */
            created: number;
            /** Deadline Excerpts */
            deadline_excerpts?: string[];
            /**
             * Provenance
             * @enum {string}
             */
            provenance: "user_text" | "article";
            /**
             * Text
             * @default
             */
            text: string;
            /**
             * Title
             * @default
             */
            title: string;
            /**
             * Url
             * @default
             */
            url: string;
        };
        /** QQChallenge */
        QQChallenge: {
            /** Command */
            command: string;
            /** Expires At */
            expires_at: number;
        };
        /** QQChallengeRequest */
        QQChallengeRequest: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "bind" | "test";
        };
        /** QQConnections */
        QQConnections: {
            /** Card Url */
            card_url: string;
            /** Enabled */
            enabled: boolean;
            /** Groups */
            groups: components["schemas"]["QQGroup"][];
            /** Requests */
            requests: components["schemas"]["QQRequested"][];
        };
        /** QQGroup */
        QQGroup: {
            /** Code */
            code: string;
            /**
             * Full State
             * @enum {string}
             */
            full_state: "mentions_only" | "awaiting_event" | "verified";
            /** Label */
            label: string;
            /** Last Test At */
            last_test_at: number | null;
            /** Monitoring */
            monitoring: boolean;
            pending: components["schemas"]["QQPending"] | null;
            rules: components["schemas"]["QQRules"] | null;
            /**
             * State
             * @enum {string}
             */
            state: "unbound" | "active" | "paused" | "departed";
        };
        /** QQMonitoring */
        QQMonitoring: {
            /** Enabled */
            enabled: boolean;
            /** Source */
            source: string;
        };
        /** QQNumber */
        QQNumber: {
            /** Number */
            number: string;
        };
        /** QQPending */
        QQPending: {
            /** Expires At */
            expires_at: number;
            /** Failure */
            failure: ("role_unavailable" | "administrator_required" | "different_administrator") | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "bind" | "test";
        };
        /** QQRequested */
        QQRequested: {
            /** Code */
            code: string | null;
            /** Failure */
            failure: ("role_unavailable" | "administrator_required") | null;
            /** Number */
            number: string;
        };
        /** QQRules */
        QQRules: {
            /** Excludes */
            excludes?: string[];
            /** Includes */
            includes?: string[];
            /**
             * Mode
             * @enum {string}
             */
            mode: "default" | "custom";
            /** Targets */
            targets?: string[];
        };
        /** QQState */
        QQState: {
            /**
             * State
             * @enum {string}
             */
            state: "active" | "paused" | "unbound";
        };
        /** Sources */
        Sources: {
            /** Article Available */
            article_available: boolean;
            /** Available */
            available: string[];
            /** Qq Callback Configured */
            qq_callback_configured: boolean;
            /** Subscriptions */
            subscriptions: components["schemas"]["SubscriptionStatus"][];
        };
        /** SubscriptionInput */
        SubscriptionInput: {
            /** Keywords */
            keywords: string[];
            /**
             * Pause New
             * @default false
             */
            pause_new: boolean;
            /** Source */
            source: string;
        };
        /** SubscriptionStatus */
        SubscriptionStatus: {
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Keywords */
            keywords: string[];
            /** Source */
            source: string;
        };
        /** TextImport */
        TextImport: {
            /** Text */
            text: string;
            /**
             * Url
             * @default
             */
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
        /** WeChatHit */
        WeChatHit: {
            /**
             * Bucket
             * @default unverified
             * @enum {string}
             */
            bucket: "university" | "selected" | "unverified";
            /** Evidence Url */
            evidence_url?: string | null;
            /** Excerpt */
            excerpt?: string | null;
            /** Follow Account */
            follow_account?: string | null;
            /**
             * Publisher
             * @default
             */
            publisher: string;
            /**
             * Read Status
             * @default unavailable
             * @enum {string}
             */
            read_status: "readable" | "verification_required" | "unavailable";
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** WeChatQuery */
        WeChatQuery: {
            /** Query */
            query: string;
        };
        /** WeChatResults */
        WeChatResults: {
            /** Items */
            items: components["schemas"]["WeChatHit"][];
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
    alerts_web_api_information_messages_alerts_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
                unread_only?: boolean;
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
                    "application/json": components["schemas"]["Alerts"];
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
    alert_web_api_information_messages_alerts__identifier__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: number;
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
                    "application/json": components["schemas"]["Alert"];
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
    mark_read_web_api_information_messages_alerts__identifier__read_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: number;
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
    import_article_web_api_information_messages_imports_article_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ArticleImport"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Imported"];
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
    import_text_web_api_information_messages_imports_text_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TextImport"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Imported"];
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
    set_qq_monitoring_web_api_information_messages_qq_monitoring_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QQMonitoring"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Sources"];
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
    qq_connections_web_api_information_messages_qq_connections_get: {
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
                    "application/json": components["schemas"]["QQConnections"];
                };
            };
        };
    };
    qq_state_web_api_information_messages_qq_connections__code__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                code: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QQState"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QQConnections"];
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
    qq_challenge_web_api_information_messages_qq_connections__code__challenge_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                code: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QQChallengeRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QQChallenge"];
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
    save_qq_rules_web_api_information_messages_qq_connections__code__rules_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                code: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QQRules"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QQConnections"];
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
    add_group_web_api_information_messages_qq_group_requests_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QQNumber"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QQConnections"];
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
    cancel_group_web_api_information_messages_qq_group_requests__number__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                number: string;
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
    group_handoff_web_api_information_messages_qq_group_requests__number__challenge_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                number: string;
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
                    "application/json": components["schemas"]["QQChallenge"];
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
    sources_web_api_information_messages_sources_get: {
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
                    "application/json": components["schemas"]["Sources"];
                };
            };
        };
    };
    save_web_api_information_messages_subscriptions_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SubscriptionInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Sources"];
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
    remove_web_api_information_messages_subscriptions_delete: {
        parameters: {
            query: {
                source: string;
            };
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
    search_web_api_information_messages_wechat_search_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WeChatQuery"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WeChatResults"];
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
