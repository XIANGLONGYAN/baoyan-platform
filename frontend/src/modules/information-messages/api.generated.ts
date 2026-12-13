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
    "/web-api/information-messages/latest": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_information_messages_latest_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/latest/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Summary */
        post: operations["summary_web_api_information_messages_latest_summary_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/scheduled": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get */
        get: operations["get_web_api_information_messages_scheduled_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/scheduled/{channel}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Put */
        put: operations["put_web_api_information_messages_scheduled__channel__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-messages/scheduled/instruction": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** From Instruction */
        post: operations["from_instruction_web_api_information_messages_scheduled_instruction_post"];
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
            provenance: "user_text" | "article";
            /** Read At */
            read_at: string | null;
            /** Source */
            source: string;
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
        /** DigestItem */
        DigestItem: {
            /**
             * Platform
             * @default wechat
             * @enum {string}
             */
            platform: "official" | "wechat" | "diandian" | "zhihu" | "xiaohongshu" | "web";
            /** Received */
            received: string;
            /** Source */
            source: string;
            /** Title */
            title: string;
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
        /** Instruction */
        Instruction: {
            /** Instruction */
            instruction: string;
            /**
             * Selected Channel
             * @default web
             * @enum {string}
             */
            selected_channel: "web" | "zhihu" | "xiaohongshu" | "diandian";
        };
        /** Item */
        Item: {
            /**
             * Channel
             * @enum {string}
             */
            channel: "web" | "zhihu" | "xiaohongshu" | "diandian";
            /** Excerpt */
            excerpt: string;
            /** Received */
            received: number;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** Latest */
        Latest: {
            /** Day */
            day: string;
            /** Items */
            items: components["schemas"]["DigestItem"][];
            /** Version */
            version: string;
        };
        /** Rule */
        Rule: {
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /**
             * Interval Unit
             * @default day
             * @enum {string}
             */
            interval_unit: "minute" | "hour" | "day" | "week";
            /**
             * Interval Value
             * @default 1
             */
            interval_value: number;
            /** Keywords */
            keywords?: string[];
            /** Scopes */
            scopes?: components["schemas"]["Scope"][] | null;
            /** Time Of Day */
            time_of_day?: string | null;
        };
        /** Scope */
        Scope: {
            /**
             * Department
             * @default
             */
            department: string;
            /** School */
            school: string;
        };
        /** Sources */
        Sources: {
            /** Article Available */
            article_available: boolean;
            /** Available */
            available: string[];
            /** Subscriptions */
            subscriptions: components["schemas"]["SubscriptionStatus"][];
        };
        /** State */
        State: {
            /** Channels */
            channels: components["schemas"]["Status"][];
            /** Items */
            items: components["schemas"]["Item"][];
            /** Scopes */
            scopes: components["schemas"]["Scope"][];
        };
        /** Status */
        Status: {
            /**
             * Channel
             * @enum {string}
             */
            channel: "web" | "zhihu" | "xiaohongshu" | "diandian";
            /** Due */
            due?: number | null;
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /** Error */
            error?: string | null;
            /**
             * Interval Unit
             * @default day
             * @enum {string}
             */
            interval_unit: "minute" | "hour" | "day" | "week";
            /**
             * Interval Value
             * @default 1
             */
            interval_value: number;
            /** Keywords */
            keywords?: string[];
            /** Last Checked */
            last_checked?: number | null;
            /** Scopes */
            scopes?: components["schemas"]["Scope"][] | null;
            /** Time Of Day */
            time_of_day?: string | null;
        };
        /** Subscription */
        Subscription: {
            /** Keywords */
            keywords: string[];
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
        /** Summary */
        Summary: {
            /** Text */
            text: string;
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
    read_web_api_information_messages_latest_get: {
        parameters: {
            query: {
                channel: "official" | "wechat";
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
                    "application/json": components["schemas"]["Latest"];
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
    summary_web_api_information_messages_latest_summary_post: {
        parameters: {
            query: {
                channel: "official" | "wechat";
                version: string;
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
                    "application/json": components["schemas"]["Summary"];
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
    get_web_api_information_messages_scheduled_get: {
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
                    "application/json": components["schemas"]["State"];
                };
            };
        };
    };
    put_web_api_information_messages_scheduled__channel__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                channel: "web" | "zhihu" | "xiaohongshu" | "diandian";
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Rule"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["State"];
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
    from_instruction_web_api_information_messages_scheduled_instruction_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Instruction"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["State"];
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
                "application/json": components["schemas"]["Subscription"];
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
