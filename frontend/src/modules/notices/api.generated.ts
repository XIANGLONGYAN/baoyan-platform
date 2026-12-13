// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/notices/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_web_api_notices_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/following": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get */
        get: operations["get_web_api_notices_following_get"];
        /** Put */
        put: operations["put_web_api_notices_following_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/following/check": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Check */
        post: operations["check_web_api_notices_following_check_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/following/feed": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** News */
        get: operations["news_web_api_notices_following_feed_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/following/official-options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Official Options */
        get: operations["official_options_web_api_notices_following_official_options_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Jobs */
        get: operations["jobs_web_api_notices_jobs_get"];
        put?: never;
        /** Start */
        post: operations["start_web_api_notices_jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/jobs/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job */
        get: operations["job_web_api_notices_jobs__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/jobs/{identifier}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_web_api_notices_jobs__identifier__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/jobs/{identifier}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume */
        post: operations["resume_web_api_notices_jobs__identifier__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/jobs/{identifier}/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Sources */
        get: operations["job_sources_web_api_notices_jobs__identifier__sources_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/jobs/{identifier}/sources/{index}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Source */
        get: operations["job_source_web_api_notices_jobs__identifier__sources__index__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/platform": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Listing */
        get: operations["listing_web_api_notices_platform_get"];
        put?: never;
        /** Publish */
        post: operations["publish_web_api_notices_platform_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/platform/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Withdraw */
        delete: operations["withdraw_web_api_notices_platform__identifier__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/platform/{identifier}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Read */
        post: operations["read_web_api_notices_platform__identifier__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/records": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Records */
        get: operations["records_web_api_notices_records_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/records/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Record */
        get: operations["record_web_api_notices_records__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/records/{identifier}/application": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Adopt */
        post: operations["adopt_web_api_notices_records__identifier__application_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/records/{identifier}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Read */
        post: operations["read_web_api_notices_records__identifier__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/records/{identifier}/source": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Source */
        get: operations["source_web_api_notices_records__identifier__source_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/records/{identifier}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Versions */
        get: operations["versions_web_api_notices_records__identifier__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/watches": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Watches */
        get: operations["watches_web_api_notices_watches_get"];
        put?: never;
        /** Create Watch */
        post: operations["create_watch_web_api_notices_watches_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/notices/watches/{identifier}": {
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
        /** Edit Watch */
        patch: operations["edit_watch_web_api_notices_watches__identifier__patch"];
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** Adopt */
        Adopt: {
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            /** Deadline */
            deadline?: string | null;
            /**
             * Department
             * @default
             */
            department: string;
            /** Notice Revision */
            notice_revision: number;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Program
             * @default
             */
            program: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** School */
            school: string;
        };
        /** Bulletin */
        Bulletin: {
            /** Content */
            content: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Published At */
            published_at: string;
            /** Read At */
            read_at: string | null;
            /** Title */
            title: string;
        };
        /** BulletinPage */
        BulletinPage: {
            /** Can Publish */
            can_publish: boolean;
            /** Items */
            items: components["schemas"]["Bulletin"][];
            /** Total */
            total: number;
            /** Unread */
            unread: number;
        };
        /** BulletinWrite */
        BulletinWrite: {
            /** Content */
            content: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Title */
            title: string;
        };
        /** Capabilities */
        Capabilities: {
            /** Domains */
            domains: string[];
            /**
             * Note
             * @default 有限官方域名检索；日期与匹配为带原文依据的提取建议，转为申请前需本人核对。订阅默认关闭。
             */
            note: string;
            /** Ready */
            ready: boolean;
        };
        /** ChecklistItem */
        ChecklistItem: {
            /**
             * Done
             * @default false
             */
            done: boolean;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Material Id */
            material_id?: string | null;
            /** Material Revision */
            material_revision?: number | null;
            /** Title */
            title: string;
        };
        /** Contact */
        Contact: {
            /** Happened At */
            happened_at?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @default note
             * @enum {string}
             */
            kind: "draft" | "sent" | "reply" | "note";
            /** Note */
            note: string;
            /**
             * Person
             * @default
             */
            person: string;
        };
        /** Criteria */
        Criteria: {
            /** Entry Year */
            entry_year: number;
            /**
             * Max Pages
             * @default 4
             */
            max_pages: number;
            /**
             * Max Searches
             * @default 2
             */
            max_searches: number;
            /** Profile Revision */
            profile_revision?: number | null;
            /** Schools */
            schools?: string[];
            /** Source Urls */
            source_urls?: string[];
            /**
             * Topic
             * @default
             */
            topic: string;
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
        /** Extracted */
        Extracted: {
            /** Deadline Date */
            deadline_date: string | null;
            /** Deadline Quote */
            deadline_quote: string | null;
            /** Deadline Time */
            deadline_time: string | null;
            /** Department */
            department: string;
            /** Entry Year */
            entry_year: number | null;
            /** Fit Note */
            fit_note: string;
            /** Identity Evidence */
            identity_evidence: string[];
            /**
             * Phase
             * @enum {string}
             */
            phase: "summer_camp" | "pre_admission" | "september" | "general" | "other";
            /** Profile Fact Ids */
            profile_fact_ids: string[];
            /** Published On */
            published_on: string | null;
            /** Published Quote */
            published_quote: string | null;
            /** Requirements */
            requirements: string[];
            /** School */
            school: string;
            /** Summary */
            summary: string;
            /** Title */
            title: string;
            /** Year Quote */
            year_quote: string | null;
        };
        /** FollowFeed */
        FollowFeed: {
            /** Items */
            items: components["schemas"]["FollowNews"][];
            /** Total */
            total: number;
            /** Unread */
            unread: number;
        };
        /** FollowNews */
        FollowNews: {
            /** Department */
            department: string;
            /** Detected At */
            detected_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "initial" | "new" | "updated" | "discovered";
            notice: components["schemas"]["Notice"];
            /** School */
            school: string;
        };
        /** FollowState */
        FollowState: {
            /**
             * Checked
             * @default 0
             */
            checked: number;
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /** Entry Year */
            entry_year: number;
            /** Last Attempt At */
            last_attempt_at?: string | null;
            /** Last Error */
            last_error?: string | null;
            /** Next Check At */
            next_check_at?: string | null;
            /**
             * Official Only
             * @default false
             */
            official_only: boolean;
            /**
             * Periodic
             * @default false
             */
            periodic: boolean;
            /**
             * Revision
             * @default 0
             */
            revision: number;
            /**
             * Running
             * @default false
             */
            running: boolean;
            schedule?: components["schemas"]["NoticeSchedule"] | null;
            /** Targets */
            targets?: components["schemas"]["FollowTargetRead"][];
        };
        /** FollowTarget */
        FollowTarget: {
            /** Department */
            department: string;
            /** School */
            school: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
        };
        /** FollowTargetRead */
        FollowTargetRead: {
            /** Department */
            department: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Last Error */
            last_error?: string | null;
            /** Last Job Id */
            last_job_id?: string | null;
            /** Last Success At */
            last_success_at?: string | null;
            /** School */
            school: string;
            /**
             * Source Url
             * @default
             */
            source_url: string;
        };
        /** FollowWrite */
        FollowWrite: {
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Entry Year */
            entry_year: number;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Official Only
             * @default false
             */
            official_only: boolean;
            /**
             * Periodic
             * @default false
             */
            periodic: boolean;
            schedule?: components["schemas"]["NoticeSchedule"] | null;
            /** Targets */
            targets: components["schemas"]["FollowTarget"][];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Job */
        Job: {
            /** Can Resume */
            can_resume: boolean;
            /** Cancel Requested */
            cancel_requested: boolean;
            /** Created At */
            created_at: string;
            /** Error */
            error: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Notice Ids */
            notice_ids: string[];
            request: components["schemas"]["Start"];
            /** Source Count */
            source_count: number;
            /** Stage */
            stage: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "interrupted" | "cancelled";
            /** Trace */
            trace: {
                [key: string]: unknown;
            }[];
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: string[];
            /** Watch Id */
            watch_id: string | null;
        };
        /** MaterialReference */
        MaterialReference: {
            /**
             * Item Id
             * Format: uuid
             */
            item_id: string;
            /**
             * Material Id
             * Format: uuid
             */
            material_id: string;
            /** Revision */
            revision: number;
            /** Title */
            title: string;
        };
        /** Notice */
        Notice: {
            /** Changed Fields */
            changed_fields: string[];
            /** Created At */
            created_at: string;
            data: components["schemas"]["Extracted"];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Imported Project */
            imported_project?: string | null;
            /** Last Seen At */
            last_seen_at: string;
            /** Matched Facts */
            matched_facts: components["schemas"]["Evidence"][];
            /** Profile Revision */
            profile_revision: number | null;
            /** Revision */
            revision: number;
            source: components["schemas"]["Source"];
            /** Unread */
            unread: boolean;
            /** Warnings */
            warnings: string[];
        };
        /** NoticePage */
        NoticePage: {
            /** Items */
            items: components["schemas"]["Notice"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** NoticeSchedule */
        NoticeSchedule: {
            /**
             * Interval Minutes
             * @default 1440
             */
            interval_minutes: number;
            /**
             * Time Of Day
             * @default 12:00
             */
            time_of_day: string;
        };
        /** Offer */
        Offer: {
            /**
             * Conditions
             * @default
             */
            conditions: string;
            /** Confirm By */
            confirm_by?: string | null;
            /**
             * Decision
             * @default pending
             * @enum {string}
             */
            decision: "pending" | "accepted" | "declined";
            /**
             * Degree
             * @default
             */
            degree: string;
            /**
             * Funding
             * @default
             */
            funding: string;
            /**
             * Location
             * @default
             */
            location: string;
            /**
             * Mentor
             * @default
             */
            mentor: string;
            /**
             * Notes
             * @default
             */
            notes: string;
        };
        /** ProjectData */
        ProjectData: {
            /**
             * Archived
             * @default false
             */
            archived: boolean;
            /** Checklist */
            checklist?: components["schemas"]["ChecklistItem"][];
            /** Contacts */
            contacts?: components["schemas"]["Contact"][];
            /**
             * Cycle
             * @default 预推免
             */
            cycle: string;
            /** Deadline */
            deadline?: string | null;
            /**
             * Department
             * @default
             */
            department: string;
            /** Follow Up At */
            follow_up_at?: string | null;
            /** Interview At */
            interview_at?: string | null;
            /**
             * Material Requirements
             * @default
             */
            material_requirements: string;
            /**
             * Notes
             * @default
             */
            notes: string;
            offer?: components["schemas"]["Offer"] | null;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Program
             * @default
             */
            program: string;
            /** School */
            school: string;
            /** Source Url */
            source_url?: string | null;
            /**
             * Stage
             * @default planning
             * @enum {string}
             */
            stage: "planning" | "preparing" | "submitted" | "interview" | "waitlist" | "offer" | "rejected" | "withdrawn";
        };
        /** ProjectRead */
        ProjectRead: {
            /** Change */
            change: string;
            /** Created At */
            created_at: string;
            data: components["schemas"]["ProjectData"];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Material Refs */
            material_refs: components["schemas"]["MaterialReference"][];
            /** Profile Hash */
            profile_hash: string | null;
            /** Revision */
            revision: number;
            /** Updated At */
            updated_at: string;
        };
        /** Source */
        Source: {
            /** Fetched At */
            fetched_at: string;
            /** Sha256 */
            sha256: string;
            /** Text Truncated */
            text_truncated: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** SourceSnapshot */
        SourceSnapshot: {
            /** Fetched At */
            fetched_at: string;
            /** Sha256 */
            sha256: string;
            /** Text */
            text: string;
            /** Text Truncated */
            text_truncated: boolean;
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** Start */
        Start: {
            criteria: components["schemas"]["Criteria"];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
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
        /** Watch */
        Watch: {
            criteria: components["schemas"]["Criteria"];
            /** Enabled */
            enabled: boolean;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Interval Hours */
            interval_hours: number;
            /** Last Error */
            last_error: string | null;
            /** Last Job Id */
            last_job_id: string | null;
            /** Name */
            name: string;
            /** Next Run At */
            next_run_at: string;
            /** Revision */
            revision: number;
        };
        /** WatchEdit */
        WatchEdit: {
            criteria: components["schemas"]["Criteria"];
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Interval Hours
             * @default 24
             * @enum {integer}
             */
            interval_hours: 6 | 12 | 24 | 72 | 168;
            /** Name */
            name: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** WatchWrite */
        WatchWrite: {
            criteria: components["schemas"]["Criteria"];
            /**
             * Enabled
             * @default false
             */
            enabled: boolean;
            /**
             * Interval Hours
             * @default 24
             * @enum {integer}
             */
            interval_hours: 6 | 12 | 24 | 72 | 168;
            /** Name */
            name: string;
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
    capabilities_web_api_notices_capabilities_get: {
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
    get_web_api_notices_following_get: {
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
                    "application/json": components["schemas"]["FollowState"];
                };
            };
        };
    };
    put_web_api_notices_following_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FollowWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FollowState"];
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
    check_web_api_notices_following_check_post: {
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
                    "application/json": components["schemas"]["FollowState"];
                };
            };
        };
    };
    news_web_api_notices_following_feed_get: {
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
                    "application/json": components["schemas"]["FollowFeed"];
                };
            };
        };
    };
    official_options_web_api_notices_following_official_options_get: {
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
                    "application/json": components["schemas"]["FollowTarget"][];
                };
            };
        };
    };
    jobs_web_api_notices_jobs_get: {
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
                    "application/json": components["schemas"]["Job"][];
                };
            };
        };
    };
    start_web_api_notices_jobs_post: {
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
    job_web_api_notices_jobs__identifier__get: {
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
    cancel_web_api_notices_jobs__identifier__cancel_post: {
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
    resume_web_api_notices_jobs__identifier__resume_post: {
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
    job_sources_web_api_notices_jobs__identifier__sources_get: {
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
                    "application/json": components["schemas"]["Source"][];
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
    job_source_web_api_notices_jobs__identifier__sources__index__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                index: number;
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
                    "application/json": components["schemas"]["SourceSnapshot"];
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
    listing_web_api_notices_platform_get: {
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
                    "application/json": components["schemas"]["BulletinPage"];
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
    publish_web_api_notices_platform_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BulletinWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Bulletin"];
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
    withdraw_web_api_notices_platform__identifier__delete: {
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
    read_web_api_notices_platform__identifier__read_post: {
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
    records_web_api_notices_records_get: {
        parameters: {
            query?: {
                entry_year?: number | null;
                include_unknown?: boolean;
                limit?: number;
                offset?: number;
                phase?: ("summer_camp" | "pre_admission" | "september" | "general" | "other") | null;
                query?: string;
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
                    "application/json": components["schemas"]["NoticePage"];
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
    record_web_api_notices_records__identifier__get: {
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
                    "application/json": components["schemas"]["Notice"];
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
    adopt_web_api_notices_records__identifier__application_post: {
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
                "application/json": components["schemas"]["Adopt"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProjectRead"];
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
    read_web_api_notices_records__identifier__read_post: {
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
    source_web_api_notices_records__identifier__source_get: {
        parameters: {
            query?: {
                revision?: number | null;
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
                    "application/json": components["schemas"]["SourceSnapshot"];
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
    versions_web_api_notices_records__identifier__versions_get: {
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
                    "application/json": components["schemas"]["Notice"][];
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
    watches_web_api_notices_watches_get: {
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
                    "application/json": components["schemas"]["Watch"][];
                };
            };
        };
    };
    create_watch_web_api_notices_watches_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WatchWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Watch"];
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
    edit_watch_web_api_notices_watches__identifier__patch: {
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
                "application/json": components["schemas"]["WatchEdit"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Watch"];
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
