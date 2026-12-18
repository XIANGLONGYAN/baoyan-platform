// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/information-search/experience-feedback/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Feedback */
        put: operations["feedback_web_api_information_search_experience_feedback__identifier__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-preferences": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preferences */
        get: operations["preferences_web_api_information_search_experience_preferences_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Preferences */
        patch: operations["update_preferences_web_api_information_search_experience_preferences_patch"];
        trace?: never;
    };
    "/web-api/information-search/experience-prepare": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Prepare */
        post: operations["prepare_web_api_information_search_experience_prepare_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-progress/{session_id}/{round_index}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Progress */
        get: operations["progress_web_api_information_search_experience_progress__session_id___round_index__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-recommendations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Recommendations */
        post: operations["recommendations_web_api_information_search_experience_recommendations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-recover": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Recover */
        post: operations["recover_web_api_information_search_experience_recover_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-round": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Run */
        post: operations["run_web_api_information_search_experience_round_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-search-memory": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_information_search_experience_search_memory_get"];
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_information_search_experience_search_memory_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/experience-sessions/{session_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_information_search_experience_sessions__session_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/follows": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Follows */
        get: operations["follows_web_api_information_search_follows_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_information_search_follows_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/follows/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Remove */
        delete: operations["remove_web_api_information_search_follows__identifier__delete"];
        options?: never;
        head?: never;
        /** Toggle */
        patch: operations["toggle_web_api_information_search_follows__identifier__patch"];
        trace?: never;
    };
    "/web-api/information-search/follows/{identifier}/resume-verification": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume Verification */
        post: operations["resume_verification_web_api_information_search_follows__identifier__resume_verification_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/follows/{identifier}/schedule": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Change Schedule */
        put: operations["change_schedule_web_api_information_search_follows__identifier__schedule_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/follows/{identifier}/topics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Change Topics */
        put: operations["change_topics_web_api_information_search_follows__identifier__topics_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/platform-capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Platform Capabilities */
        get: operations["platform_capabilities_web_api_information_search_platform_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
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
    "/web-api/information-search/source-invitations/{identifier}/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_information_search_source_invitations__identifier__confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/topic-plan": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Topic Plan */
        post: operations["topic_plan_web_api_information_search_topic_plan_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/topic-recover": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Topic Recover */
        post: operations["topic_recover_web_api_information_search_topic_recover_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/topic-source": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Topic Source */
        post: operations["topic_source_web_api_information_search_topic_source_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-account-lookup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Lookup Accounts */
        post: operations["lookup_accounts_web_api_information_search_wechat_account_lookup_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-account-search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Search Accounts */
        get: operations["search_accounts_web_api_information_search_wechat_account_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-accounts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Accounts */
        get: operations["accounts_web_api_information_search_wechat_accounts_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-article-follows": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Follow Article */
        post: operations["follow_article_web_api_information_search_wechat_article_follows_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-articles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Articles */
        get: operations["articles_web_api_information_search_wechat_articles_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-articles/{identifier}/rating": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Rate */
        put: operations["rate_web_api_information_search_wechat_articles__identifier__rating_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-articles/{identifier}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Read */
        post: operations["read_web_api_information_search_wechat_articles__identifier__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-discoveries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Discover */
        post: operations["discover_web_api_information_search_wechat_discoveries_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-inbox": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Inbox */
        get: operations["inbox_web_api_information_search_wechat_inbox_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-inbox/{identifier}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Read */
        post: operations["read_web_api_information_search_wechat_inbox__identifier__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-source-invitations/{identifier}/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_information_search_wechat_source_invitations__identifier__confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-suggestions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Recommend */
        get: operations["recommend_web_api_information_search_wechat_suggestions_get"];
        put?: never;
        post?: never;
        /** Dismiss */
        delete: operations["dismiss_web_api_information_search_wechat_suggestions_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/wechat-suggestions/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm Account */
        post: operations["confirm_account_web_api_information_search_wechat_suggestions_confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_information_search_workflow_tasks__task__turns__turn__get"];
        put?: never;
        post?: never;
        /** Cancel */
        delete: operations["cancel_web_api_information_search_workflow_tasks__task__turns__turn__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/cards/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Save Card */
        post: operations["save_card_web_api_information_search_workflow_tasks__task__turns__turn__cards__identifier__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_information_search_workflow_tasks__task__turns__turn__confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/diandian": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Inspect */
        get: operations["inspect_web_api_information_search_workflow_tasks__task__turns__turn__diandian_get"];
        put?: never;
        /** Search */
        post: operations["search_web_api_information_search_workflow_tasks__task__turns__turn__diandian_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/diandian/retry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Retry Main */
        post: operations["retry_main_web_api_information_search_workflow_tasks__task__turns__turn__diandian_retry_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/reading": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reading */
        post: operations["reading_web_api_information_search_workflow_tasks__task__turns__turn__reading_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/recover": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Recover */
        post: operations["recover_web_api_information_search_workflow_tasks__task__turns__turn__recover_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/steer": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Steer */
        post: operations["steer_web_api_information_search_workflow_tasks__task__turns__turn__steer_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/tasks/{task}/turns/{turn}/wechat/retry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Retry Wechat */
        post: operations["retry_wechat_web_api_information_search_workflow_tasks__task__turns__turn__wechat_retry_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/workflow/turns": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Turn */
        post: operations["turn_web_api_information_search_workflow_turns_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/zhihu-inbox": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Zhihu Inbox */
        get: operations["zhihu_inbox_web_api_information_search_zhihu_inbox_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-search/zhihu-inbox/{identifier}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Read Zhihu */
        post: operations["read_zhihu_web_api_information_search_zhihu_inbox__identifier__read_post"];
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
        /** Account */
        Account: {
            /** Id */
            id: string;
            /** Label */
            label: string;
        };
        /** AccountSelection */
        AccountSelection: {
            /** Target */
            target: string;
        };
        /** AnswerBlock */
        AnswerBlock: {
            /** Citations */
            citations: components["schemas"]["Citation"][];
            /** Goal Id */
            goal_id: string;
            /** Text */
            text: string;
        };
        /** Article */
        Article: {
            /** Excerpt */
            excerpt: string;
            /** Found */
            found: number;
            /** Id */
            id: number;
            /** Is Read */
            is_read: boolean;
            /** Label */
            label: string;
            /** Rating */
            rating: ("helpful" | "neutral" | "less") | null;
            /** Target */
            target: string;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** ArticleInput */
        ArticleInput: {
            /**
             * Enable On Create
             * @default true
             */
            enable_on_create: boolean;
            /** Expected Publisher Id */
            expected_publisher_id?: string | null;
            /**
             * Recurring On Create
             * @default false
             */
            recurring_on_create: boolean;
            /** Url */
            url: string;
        };
        /** CachedSource */
        CachedSource: {
            /** Fetched At */
            fetched_at: number;
            /** Saved Item Id */
            saved_item_id?: string | null;
            source: components["schemas"]["Source"];
            /** User Supplied Text */
            user_supplied_text?: boolean | null;
        };
        /** Card */
        Card: {
            /** Doc Id */
            doc_id: string;
            /** Goal Id */
            goal_id: string;
            invitation?: components["schemas"]["Invitation"] | null;
            /**
             * Platform
             * @enum {string}
             */
            platform: "official" | "wechat" | "xiaohongshu" | "zhihu";
            /**
             * Publisher
             * @default
             */
            publisher: string;
            /**
             * Read Text
             * @default
             */
            read_text: string;
            /** Retrieval Method */
            retrieval_method?: ("browser" | "official_reader" | "official_index") | null;
            /**
             * Summary
             * @default
             */
            summary: string;
            /**
             * Text Truncated
             * @default false
             */
            text_truncated: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
            wechat_invitation?: components["schemas"]["WechatInvitation"] | null;
        };
        /** CheckedSourceLink */
        CheckedSourceLink: {
            /** Retrieval Method */
            retrieval_method?: ("browser" | "official_reader" | "official_index") | null;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** Citation */
        Citation: {
            /** Doc Id */
            doc_id: string;
            /** Evidence Id */
            evidence_id: string;
            /**
             * Label
             * @default
             */
            label: string;
            /**
             * Url
             * @default
             */
            url: string;
        };
        /** Confirmation */
        Confirmation: {
            /**
             * Context
             * @default admission
             */
            context: string;
            /** Field */
            field: string;
            /**
             * Remember Term
             * @default
             */
            remember_term: string;
            /**
             * Skipped
             * @default false
             */
            skipped: boolean;
            /**
             * Value
             * @default
             */
            value: string;
        };
        /** ConfirmRequest */
        ConfirmRequest: {
            /** Confirmations */
            confirmations: components["schemas"]["Confirmation"][];
        };
        /** Created */
        Created: {
            /** Id */
            id: string;
        };
        /** DiandianReport */
        DiandianReport: {
            /**
             * Answer
             * @default
             */
            answer: string;
            /** Authorization Url */
            authorization_url?: string | null;
            /** Goal Id */
            goal_id: string;
            /** Question */
            question: string;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** References */
            references?: components["schemas"]["DiandianSourceReference"][];
            /**
             * Status
             * @enum {string}
             */
            status: "ready" | "unavailable" | "running";
        };
        /** DiandianSourceReference */
        DiandianSourceReference: {
            /** Index */
            index?: number | null;
            /**
             * Read Status
             * @default source_link
             * @enum {string}
             */
            read_status: "readable" | "source_link";
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** DiscoveryInput */
        DiscoveryInput: {
            /** Topic */
            topic: string;
        };
        /** Evidence */
        Evidence: {
            /** Excerpt */
            excerpt: string;
            /** Found */
            found: number;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** EvidencePoint */
        EvidencePoint: {
            /** Excerpt */
            excerpt: string;
            /** Source Url */
            source_url: string;
            /** Topic */
            topic: string;
        };
        /** ExperienceFeedback */
        ExperienceFeedback: {
            /**
             * Preference
             * @enum {string}
             */
            preference: "more" | "less" | "neutral";
        };
        /** ExperienceItem */
        ExperienceItem: {
            /**
             * Category
             * @enum {string}
             */
            category: "experience" | "official_notice";
            /**
             * Evidence Level
             * @enum {string}
             */
            evidence_level: "full_text" | "search_excerpt";
            /** Excerpt */
            excerpt: string;
            /** Id */
            id: string;
            /**
             * Platform
             * @enum {string}
             */
            platform: "official" | "wechat" | "xiaohongshu" | "zhihu";
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** ExperiencePreferences */
        ExperiencePreferences: {
            /** Interests */
            interests?: string[];
            /** Majors */
            majors?: string[];
            /** Schools */
            schools?: string[];
            /** Stages */
            stages?: string[];
        };
        /** ExperienceRecommendationQuery */
        ExperienceRecommendationQuery: {
            /** Folder Id */
            folder_id?: string | null;
            /**
             * Limit
             * @default 12
             */
            limit: number;
            /**
             * Query
             * @default
             */
            query: string;
        };
        /** ExperienceRecommendations */
        ExperienceRecommendations: {
            /** Blocked Sources */
            blocked_sources?: ("official" | "wechat" | "xiaohongshu" | "zhihu")[];
            /** Busy Sources */
            busy_sources?: ("official" | "wechat" | "xiaohongshu" | "zhihu")[];
            /** Items */
            items: components["schemas"]["ExperienceItem"][];
            /**
             * Needs Preferences
             * @default false
             */
            needs_preferences: boolean;
        };
        /** ExperienceRound */
        ExperienceRound: {
            /** Blocked Sources */
            blocked_sources: string[];
            /**
             * Exhausted
             * @default false
             */
            exhausted: boolean;
            /**
             * Followup
             * @default
             */
            followup: string;
            /**
             * Leads
             * @default []
             */
            leads: components["schemas"]["Source"][];
            /** Model Choice */
            model_choice: string;
            /**
             * Pending Count
             * @default 0
             */
            pending_count: number;
            /**
             * Preference Key
             * @default
             */
            preference_key: string;
            /** Query */
            query: string;
            /**
             * Recovery Tasks
             * @default []
             */
            recovery_tasks: string[];
            /** Round */
            round: number;
            /**
             * School Scope
             * @default []
             */
            school_scope: string[];
            /** Search Query */
            search_query: string;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
            /** Sources */
            sources: components["schemas"]["Source"][];
        };
        /** ExperienceSession */
        ExperienceSession: {
            /** Rounds */
            rounds: components["schemas"]["ExperienceRound"][];
        };
        /** Follow */
        Follow: {
            /** Baseline Only */
            baseline_only: boolean;
            /** Baseline Ready */
            baseline_ready: boolean;
            /** Due */
            due: number | null;
            /** Enabled */
            enabled: boolean;
            /** Error */
            error: string | null;
            /** Evidence */
            evidence: components["schemas"]["Evidence"][];
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Last Checked */
            last_checked: number | null;
            /**
             * Platform
             * @enum {string}
             */
            platform: "wechat" | "xiaohongshu" | "zhihu";
            /**
             * Public Column Available
             * @default false
             */
            public_column_available: boolean;
            /**
             * Public Column Only
             * @default false
             */
            public_column_only: boolean;
            /** Publisher Topics */
            publisher_topics?: string[];
            /** Recurring Available */
            recurring_available: boolean;
            /** Recurring Enabled */
            recurring_enabled: boolean;
            schedule?: components["schemas"]["PublisherSchedule"] | null;
            /** Updates Available */
            updates_available: boolean;
            verification?: components["schemas"]["Verification"] | null;
        };
        /** FollowedAccount */
        FollowedAccount: {
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Target */
            target: string;
        };
        /** FollowInput */
        FollowInput: {
            /** Account */
            account?: string | null;
            /** Candidate Index */
            candidate_index?: number | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Enable On Create */
            enable_on_create?: boolean | null;
            /**
             * Platform
             * @enum {string}
             */
            platform: "wechat" | "xiaohongshu" | "zhihu";
            /** Query */
            query?: string | null;
        };
        /** FollowList */
        FollowList: {
            /** Accounts */
            accounts: components["schemas"]["Account"][];
            /** Follows */
            follows: components["schemas"]["Follow"][];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** InboxItem */
        InboxItem: {
            /** Excerpt */
            excerpt: string;
            /** Found */
            found: number;
            /** Id */
            id: string;
            /** Read */
            read: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** InformationQuery */
        InformationQuery: {
            /** Candidate Indices */
            candidate_indices?: number[] | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Exclude Saved */
            exclude_saved?: boolean | null;
            /** Official Notices Only */
            official_notices_only?: boolean | null;
            /** Query */
            query: string;
            /** Sources */
            sources?: ("official" | "wechat" | "xiaohongshu" | "zhihu")[] | null;
        };
        /** InstitutionCandidate */
        InstitutionCandidate: {
            /** Department */
            department: string;
            /** Evidence */
            evidence: string;
            /** Key */
            key: string;
            /** Read Method */
            read_method: string;
            /** School */
            school: string;
            /** Source Url */
            source_url: string;
        };
        /** Invitation */
        Invitation: {
            /**
             * Department
             * @default
             */
            department: string;
            /**
             * Id
             * @default
             */
            id: string;
            /**
             * Kind
             * @constant
             */
            kind: "notice";
            /** Label */
            label: string;
            /**
             * School
             * @default
             */
            school: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
            /**
             * Subscribed
             * @default false
             */
            subscribed: boolean;
        };
        /** Item */
        Item: {
            /** Active */
            active: boolean;
            /** Created At */
            created_at: string;
            /** Excerpt */
            excerpt: string;
            /** Fetched At */
            fetched_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "xhs" | "notice" | "wechat" | "zhihu" | "official" | "message";
            /** Note */
            note: string;
            /** Origin Path */
            origin_path: string;
            /** Revision */
            revision: number;
            snapshot: components["schemas"]["Snapshot"];
            /** Snapshot Sha256 */
            snapshot_sha256: string;
            /** Source Key */
            source_key: string;
            /** Tags */
            tags: string[];
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
            /** Url */
            url: string;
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
        /** PublisherSchedule */
        PublisherSchedule: {
            /** Interval Minutes */
            interval_minutes: number;
            /** Time Of Day */
            time_of_day: string;
        };
        /** PublisherTopics */
        PublisherTopics: {
            /** Topics */
            topics: string[];
        };
        /** Question */
        Question: {
            /**
             * Can Skip
             * @default true
             */
            can_skip: boolean;
            /** Field */
            field: string;
            /** Options */
            options?: string[];
            /** Question */
            question: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
        };
        /** RatingInput */
        RatingInput: {
            /**
             * Rating
             * @enum {string}
             */
            rating: "helpful" | "neutral" | "less";
        };
        /** ReadingSelection */
        ReadingSelection: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Item Id
             * Format: uuid
             */
            item_id: string;
            /** Snapshot Sha256 */
            snapshot_sha256: string;
        };
        /** ReadingSupplement */
        ReadingSupplement: {
            /** Quotes */
            quotes?: string[];
            /**
             * Text
             * @default
             */
            text: string;
        };
        /** RecoveryRequest */
        RecoveryRequest: {
            /** Round */
            round: number;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
            /** Task Id */
            task_id: string;
        };
        /** Reference */
        Reference: {
            /** Index */
            index?: number | null;
            /**
             * Read Status
             * @default source_link
             * @enum {string}
             */
            read_status: "source_link" | "readable";
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** Result */
        Result: {
            /**
             * Answer
             * @default
             */
            answer: string;
            /** Authorization Url */
            authorization_url?: string | null;
            /**
             * Auto Search
             * @default false
             */
            auto_search: boolean;
            /** Question */
            question: string;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** References */
            references?: components["schemas"]["Reference"][];
            /**
             * Status
             * @enum {string}
             */
            status: "not_started" | "running" | "ready" | "unavailable";
        };
        /** ResumeVerification */
        ResumeVerification: {
            /**
             * Public Column
             * @default false
             */
            public_column: boolean;
            /** Token */
            token: string;
        };
        /** RoundRequest */
        RoundRequest: {
            /**
             * Followup
             * @default
             */
            followup: string;
            /**
             * Model Choice
             * @default configured
             */
            model_choice: string;
            /** Query */
            query: string;
            /**
             * Round
             * @default 0
             */
            round: number;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
        };
        /** SearchBlock */
        SearchBlock: {
            /** Blocked Sources */
            blocked_sources: ("official" | "wechat" | "xiaohongshu" | "zhihu")[];
            /** Busy Sources */
            busy_sources?: ("official" | "wechat" | "xiaohongshu" | "zhihu")[];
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
                [key: string]: "not_configured" | "quota_unavailable" | "login_required" | "verification_required" | "rate_limited" | "timeout" | "connection_failed" | "busy" | "upstream_unavailable";
            };
            /** Xhs Recovery Task Id */
            xhs_recovery_task_id?: string | null;
        };
        /** SearchMemory */
        SearchMemory: {
            /** Institutions */
            institutions?: {
                [key: string]: string;
            };
            /** Term Meanings */
            term_meanings?: {
                [key: string]: string;
            };
            /** Time Ranges */
            time_ranges?: {
                [key: string]: string;
            };
        };
        /** SearchMemoryConfirmation */
        SearchMemoryConfirmation: {
            /** Key */
            key: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "term" | "time_range" | "institution";
            /** Value */
            value: string;
        };
        /** SearchPreparation */
        SearchPreparation: {
            /** Clarification */
            clarification?: string | null;
            institution?: components["schemas"]["InstitutionCandidate"] | null;
            /**
             * Institution Needed
             * @default false
             */
            institution_needed: boolean;
            /** Lookup Error */
            lookup_error?: string | null;
            memory: components["schemas"]["SearchMemory"];
        };
        /** SearchPreparationRequest */
        SearchPreparationRequest: {
            /**
             * Model Choice
             * @default configured
             * @enum {string}
             */
            model_choice: "configured" | "deepseek-flash" | "gpt-6.2-sol";
            /** Question */
            question: string;
        };
        /** SearchResponse */
        SearchResponse: {
            /** Blocks */
            blocks: components["schemas"]["SearchBlock"][];
        };
        /** Snapshot */
        Snapshot: {
            /** Fetched At */
            fetched_at: string;
            /**
             * Image Count
             * @default 0
             */
            image_count: number;
            /** Key */
            key: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "xhs" | "notice" | "wechat" | "zhihu" | "official" | "message";
            /** Origin Path */
            origin_path: string;
            /**
             * Preview
             * @default
             */
            preview: string;
            /** Queries */
            queries?: string[];
            /** Sha256 */
            sha256: string;
            /** Source Revision */
            source_revision?: number | null;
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
            /** Warnings */
            warnings?: string[];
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
            invitation?: components["schemas"]["Invitation"] | null;
            /**
             * Platform
             * @enum {string}
             */
            platform: "official" | "wechat" | "xiaohongshu" | "zhihu";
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
            /**
             * Read Text
             * @default
             */
            read_text: string;
            /** Retrieval Method */
            retrieval_method?: ("browser" | "official_reader" | "official_index") | null;
            /**
             * Text Truncated
             * @default false
             */
            text_truncated: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
            wechat_invitation?: components["schemas"]["WechatInvitation"] | null;
        };
        /** SteerRequest */
        SteerRequest: {
            /**
             * Model Choice
             * @default configured
             * @enum {string}
             */
            model_choice: "configured" | "deepseek-flash" | "gpt-6.2-sol";
            /** Question */
            question: string;
            /**
             * Turn Id
             * Format: uuid
             */
            turn_id: string;
        };
        /** Suggestion */
        Suggestion: {
            /** Label */
            label: string;
            /** Reason */
            reason: string;
            /** Target */
            target: string;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** Toggle */
        Toggle: {
            /** Enabled */
            enabled: boolean;
            /**
             * Recurring
             * @default false
             */
            recurring: boolean;
        };
        /** TopicPlan */
        TopicPlan: {
            /** Cached */
            cached: components["schemas"]["CachedSource"][];
            /** Covered */
            covered: ("official" | "wechat" | "xiaohongshu" | "zhihu")[];
            /** Estimates */
            estimates: {
                [key: string]: number;
            };
            /** Online */
            online: ("official" | "wechat" | "xiaohongshu" | "zhihu")[];
        };
        /** TopicRecoveryQuery */
        TopicRecoveryQuery: {
            /** Candidate Indices */
            candidate_indices?: number[] | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Exclude Saved */
            exclude_saved?: boolean | null;
            /** Official Notices Only */
            official_notices_only?: boolean | null;
            /** Query */
            query: string;
            /** Recovery Task Id */
            recovery_task_id: string;
            /** Sources */
            sources?: ("official" | "wechat" | "xiaohongshu" | "zhihu")[] | null;
        };
        /** TurnRequest */
        TurnRequest: {
            /** Displayed Doc Ids */
            displayed_doc_ids?: string[];
            /** Displayed Turn Id */
            displayed_turn_id?: string | null;
            /** Expected Scope Version */
            expected_scope_version: number;
            /**
             * Model Choice
             * @default configured
             * @enum {string}
             */
            model_choice: "configured" | "deepseek-flash" | "gpt-6.2-sol";
            /** Question */
            question: string;
            /**
             * Task Id
             * Format: uuid
             */
            task_id: string;
            /**
             * Turn Id
             * Format: uuid
             */
            turn_id: string;
        };
        /** TurnView */
        TurnView: {
            /** Answer Blocks */
            answer_blocks?: components["schemas"]["AnswerBlock"][];
            /**
             * Can Continue
             * @default false
             */
            can_continue: boolean;
            /** Cards */
            cards?: components["schemas"]["Card"][];
            /** Checked Source Links */
            checked_source_links?: components["schemas"]["CheckedSourceLink"][];
            /**
             * Diandian Available
             * @default false
             */
            diandian_available: boolean;
            /** Diandian Reports */
            diandian_reports?: components["schemas"]["DiandianReport"][];
            /**
             * Has More
             * @default false
             */
            has_more: boolean;
            /**
             * Initial Question
             * @default
             */
            initial_question: string;
            /** Platform Reasons */
            platform_reasons?: {
                [key: string]: string;
            };
            /** Platform Status */
            platform_status?: {
                [key: string]: string;
            };
            /** Questions */
            questions?: components["schemas"]["Question"][];
            /** Recovery Tasks */
            recovery_tasks?: string[];
            /** Scope Version */
            scope_version: number;
            /** State */
            state: string;
            /** Task Id */
            task_id: string;
            /** Turn Id */
            turn_id: string;
            /** Wechat Candidates */
            wechat_candidates?: components["schemas"]["UnreadCandidate"][];
            wechat_verification?: components["schemas"]["WechatVerification"] | null;
            /**
             * Xhs Search Mode
             * @default notes
             * @enum {string}
             */
            xhs_search_mode: "notes" | "diandian";
            /** Xiaohongshu Candidates */
            xiaohongshu_candidates?: components["schemas"]["UnreadCandidate"][];
            /** Zhihu Candidates */
            zhihu_candidates?: components["schemas"]["UnreadCandidate"][];
        };
        /** UnreadCandidate */
        UnreadCandidate: {
            /** Index Excerpt */
            index_excerpt?: string | null;
            /**
             * Read Status
             * @default excerpt_only
             * @constant
             */
            read_status: "excerpt_only";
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
        /** Verification */
        Verification: {
            /** Rechecking */
            rechecking: boolean;
            /** Token */
            token: string;
            /** Url */
            url?: string | null;
        };
        /** WechatAccountLookup */
        WechatAccountLookup: {
            /**
             * Mode
             * @default account
             * @enum {string}
             */
            mode: "account" | "article" | "topic";
            /** Original Name */
            original_name?: string | null;
            /** Query */
            query: string;
        };
        /** WechatAccountMatch */
        WechatAccountMatch: {
            /** Discovery Url */
            discovery_url?: string | null;
            /** Label */
            label: string;
            /** Official Evidence Url */
            official_evidence_url: string | null;
            /** Publisher Id */
            publisher_id: string;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** WechatInboxItem */
        WechatInboxItem: {
            /** Excerpt */
            excerpt: string;
            /** Found */
            found: number;
            /** Id */
            id: number;
            /** Is Read */
            is_read: boolean;
            /** Label */
            label: string;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** WechatInvitation */
        WechatInvitation: {
            /** Account */
            account: string;
            /**
             * Destination
             * @enum {string}
             */
            destination: "notices" | "messages";
            /**
             * Id
             * @default
             */
            id: string;
            /** Label */
            label: string;
            /**
             * Subscribed
             * @default false
             */
            subscribed: boolean;
        };
        /** WechatRetry */
        WechatRetry: {
            /** Token */
            token: string;
        };
        /** WechatVerification */
        WechatVerification: {
            /** Token */
            token: string;
            /** Url */
            url: string;
        };
        /** WorkflowRecovery */
        WorkflowRecovery: {
            /** Task Id */
            task_id: string;
        };
        /** ZhihuInbox */
        ZhihuInbox: {
            /** Items */
            items: components["schemas"]["InboxItem"][];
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
    feedback_web_api_information_search_experience_feedback__identifier__put: {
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
                "application/json": components["schemas"]["ExperienceFeedback"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExperienceFeedback"];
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
    preferences_web_api_information_search_experience_preferences_get: {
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
                    "application/json": components["schemas"]["ExperiencePreferences"];
                };
            };
        };
    };
    update_preferences_web_api_information_search_experience_preferences_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ExperiencePreferences"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExperiencePreferences"];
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
    prepare_web_api_information_search_experience_prepare_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SearchPreparationRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SearchPreparation"];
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
    progress_web_api_information_search_experience_progress__session_id___round_index__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                round_index: number;
                session_id: string;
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
    recommendations_web_api_information_search_experience_recommendations_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["ExperienceRecommendationQuery"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExperienceRecommendations"];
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
    recover_web_api_information_search_experience_recover_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RecoveryRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExperienceRound"];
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
    run_web_api_information_search_experience_round_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RoundRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExperienceRound"];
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
    read_web_api_information_search_experience_search_memory_get: {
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
                    "application/json": components["schemas"]["SearchMemory"];
                };
            };
        };
    };
    confirm_web_api_information_search_experience_search_memory_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SearchMemoryConfirmation"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SearchMemory"];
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
    read_web_api_information_search_experience_sessions__session_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                session_id: string;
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
                    "application/json": components["schemas"]["ExperienceSession"];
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
    follows_web_api_information_search_follows_get: {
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
                    "application/json": components["schemas"]["FollowList"];
                };
            };
        };
    };
    create_web_api_information_search_follows_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FollowInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Created"];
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
    remove_web_api_information_search_follows__identifier__delete: {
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
    toggle_web_api_information_search_follows__identifier__patch: {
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
                "application/json": components["schemas"]["Toggle"];
            };
        };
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
    resume_verification_web_api_information_search_follows__identifier__resume_verification_post: {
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
                "application/json": components["schemas"]["ResumeVerification"];
            };
        };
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
    change_schedule_web_api_information_search_follows__identifier__schedule_put: {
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
                "application/json": components["schemas"]["PublisherSchedule"];
            };
        };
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
    change_topics_web_api_information_search_follows__identifier__topics_put: {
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
                "application/json": components["schemas"]["PublisherTopics"];
            };
        };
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
    platform_capabilities_web_api_information_search_platform_capabilities_get: {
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
                    "application/json": {
                        [key: string]: boolean;
                    };
                };
            };
        };
    };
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
    confirm_web_api_information_search_source_invitations__identifier__confirm_post: {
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
    topic_plan_web_api_information_search_topic_plan_post: {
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
                    "application/json": components["schemas"]["TopicPlan"];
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
    topic_recover_web_api_information_search_topic_recover_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TopicRecoveryQuery"];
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
    topic_source_web_api_information_search_topic_source_post: {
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
    lookup_accounts_web_api_information_search_wechat_account_lookup_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WechatAccountLookup"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WechatAccountMatch"][];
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
    search_accounts_web_api_information_search_wechat_account_search_get: {
        parameters: {
            query: {
                q: string;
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
                    "application/json": components["schemas"]["Suggestion"][];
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
    accounts_web_api_information_search_wechat_accounts_get: {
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
                    "application/json": components["schemas"]["FollowedAccount"][];
                };
            };
        };
    };
    follow_article_web_api_information_search_wechat_article_follows_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ArticleInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Created"];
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
    articles_web_api_information_search_wechat_articles_get: {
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
                    "application/json": components["schemas"]["Article"][];
                };
            };
        };
    };
    rate_web_api_information_search_wechat_articles__identifier__rating_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RatingInput"];
            };
        };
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
    read_web_api_information_search_wechat_articles__identifier__read_post: {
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
    discover_web_api_information_search_wechat_discoveries_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DiscoveryInput"];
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
                        [key: string]: string;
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
    inbox_web_api_information_search_wechat_inbox_get: {
        parameters: {
            query?: {
                unread?: boolean;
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
                    "application/json": components["schemas"]["WechatInboxItem"][];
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
    read_web_api_information_search_wechat_inbox__identifier__read_post: {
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
    confirm_web_api_information_search_wechat_source_invitations__identifier__confirm_post: {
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
    recommend_web_api_information_search_wechat_suggestions_get: {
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
                    "application/json": components["schemas"]["Suggestion"][];
                };
            };
        };
    };
    dismiss_web_api_information_search_wechat_suggestions_delete: {
        parameters: {
            query: {
                target: string;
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
    confirm_account_web_api_information_search_wechat_suggestions_confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AccountSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Created"];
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
    read_web_api_information_search_workflow_tasks__task__turns__turn__get: {
        parameters: {
            query?: {
                offset?: number;
            };
            header?: never;
            path: {
                task: string;
                turn: string;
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
                    "application/json": components["schemas"]["TurnView"];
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
    cancel_web_api_information_search_workflow_tasks__task__turns__turn__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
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
    save_card_web_api_information_search_workflow_tasks__task__turns__turn__cards__identifier__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                task: string;
                turn: string;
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
                    "application/json": components["schemas"]["Item"];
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
    confirm_web_api_information_search_workflow_tasks__task__turns__turn__confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConfirmRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TurnView"];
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
    inspect_web_api_information_search_workflow_tasks__task__turns__turn__diandian_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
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
                    "application/json": components["schemas"]["Result"];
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
    search_web_api_information_search_workflow_tasks__task__turns__turn__diandian_post: {
        parameters: {
            query?: {
                retry?: boolean;
            };
            header?: never;
            path: {
                task: string;
                turn: string;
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
                    "application/json": components["schemas"]["Result"];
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
    retry_main_web_api_information_search_workflow_tasks__task__turns__turn__diandian_retry_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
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
                    "application/json": components["schemas"]["TurnView"];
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
    reading_web_api_information_search_workflow_tasks__task__turns__turn__reading_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReadingSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReadingSupplement"];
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
    recover_web_api_information_search_workflow_tasks__task__turns__turn__recover_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkflowRecovery"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TurnView"];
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
    steer_web_api_information_search_workflow_tasks__task__turns__turn__steer_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SteerRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TurnView"];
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
    retry_wechat_web_api_information_search_workflow_tasks__task__turns__turn__wechat_retry_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task: string;
                turn: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WechatRetry"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TurnView"];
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
    turn_web_api_information_search_workflow_turns_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TurnRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TurnView"];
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
    zhihu_inbox_web_api_information_search_zhihu_inbox_get: {
        parameters: {
            query?: {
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
                    "application/json": components["schemas"]["ZhihuInbox"];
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
    read_zhihu_web_api_information_search_zhihu_inbox__identifier__read_post: {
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
}
