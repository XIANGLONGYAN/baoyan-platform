// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/mentor-discovery/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_web_api_mentor_discovery_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-discovery/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Jobs */
        get: operations["jobs_web_api_mentor_discovery_jobs_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_mentor_discovery_jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-discovery/jobs/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_mentor_discovery_jobs__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-discovery/jobs/{identifier}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancel_web_api_mentor_discovery_jobs__identifier__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-discovery/jobs/{identifier}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resume */
        post: operations["resume_web_api_mentor_discovery_jobs__identifier__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-discovery/jobs/{identifier}/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Source */
        get: operations["source_web_api_mentor_discovery_jobs__identifier__sources__source_id__get"];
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
        /** CandidateRead */
        CandidateRead: {
            /**
             * Annual Admissions Verified
             * @default false
             */
            annual_admissions_verified: boolean;
            /**
             * Citation Check
             * @default excerpt_presence_only
             */
            citation_check: string;
            /** Department */
            department: string;
            /** Email */
            email?: string | null;
            /** Fit Reason */
            fit_reason: string;
            /** Identity Evidence */
            identity_evidence: components["schemas"]["Quote"][];
            /** Name */
            name: string;
            /** Official Profile */
            official_profile?: string | null;
            /** Preparation */
            preparation: string;
            /** Profile Fact Ids */
            profile_fact_ids: string[];
            /** Research Evidence */
            research_evidence: components["schemas"]["Quote"][];
            /** School */
            school: string;
            /** Unknowns */
            unknowns?: string[];
        };
        /** CollegeProgress */
        CollegeProgress: {
            /** Department */
            department: string;
            /** Directory Incomplete */
            directory_incomplete: boolean;
            /** Directory Source Ids */
            directory_source_ids: string[];
            /** Discovered Profiles */
            discovered_profiles: number;
            /** Faculty */
            faculty?: components["schemas"]["OfficialFacultyLink"][];
            /**
             * Faculty Pending Review
             * @default 0
             */
            faculty_pending_review: number;
            /**
             * Faculty Rejected
             * @default 0
             */
            faculty_rejected: number;
            /** History Job Id */
            history_job_id?: string | null;
            /** Minimum Page Limit */
            minimum_page_limit: number;
            /** Profiles Checked */
            profiles_checked: number;
            /** Profiles Read */
            profiles_read: number;
            /** Read Limit Reached */
            read_limit_reached: boolean;
            /** Remaining Pages */
            remaining_pages?: number | null;
            /** School */
            school: string;
            /** Topic */
            topic: string;
            /** Unreadable Profiles */
            unreadable_profiles: number;
        };
        /** DiscoveryCapabilities */
        DiscoveryCapabilities: {
            /**
             * Can View Snapshots
             * @default false
             */
            can_view_snapshots: boolean;
            /**
             * Description
             * @default 使用现有DeepSeek接口搜索并读取国内高校、科研院所官网。配置就绪不代表外部服务实时可用。
             */
            description: string;
            /**
             * Max Pages
             * @default 300
             */
            max_pages: number;
            /**
             * Max Searches
             * @default 50
             */
            max_searches: number;
            /** Ready */
            ready: boolean;
        };
        /** DiscoveryJob */
        DiscoveryJob: {
            /**
             * Can Resume
             * @default false
             */
            can_resume: boolean;
            /**
             * Cancel Requested
             * @default false
             */
            cancel_requested: boolean;
            /** Created At */
            created_at: string;
            /** Error */
            error?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Official College Homepage */
            official_college_homepage?: string | null;
            request: components["schemas"]["DiscoveryRequest"];
            result?: components["schemas"]["DiscoveryResult"];
            /**
             * Resume Requires Increase
             * @default false
             */
            resume_requires_increase: boolean;
            /** Stage */
            stage: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "interrupted" | "cancelled";
            /** Updated At */
            updated_at: string;
        };
        /** DiscoveryRequest */
        DiscoveryRequest: {
            /**
             * Max Pages
             * @default 30
             */
            max_pages: number;
            /**
             * Max Searches
             * @default 15
             */
            max_searches: number;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Question
             * @default
             */
            question: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** DiscoveryResult */
        DiscoveryResult: {
            /** Candidate Groups */
            candidate_groups?: number[][];
            /** Candidates */
            candidates?: components["schemas"]["CandidateRead"][];
            /** Clarifications */
            clarifications?: string[];
            college?: components["schemas"]["CollegeProgress"] | null;
            /** Notes */
            notes?: components["schemas"]["FindingNote"][];
            /** Profile Facts */
            profile_facts?: components["schemas"]["Evidence"][];
            /** Recommended Order */
            recommended_order?: number[];
            /**
             * Scope
             * @default 有限官网检索；研究契合为模型分析，当年招生情况待核实。
             */
            scope: string;
            /** Sources */
            sources?: components["schemas"]["Source"][];
            /**
             * Summary
             * @default
             */
            summary: string;
            /** Trace */
            trace?: components["schemas"]["Trace"][];
            /** Uncovered Directions */
            uncovered_directions?: string[];
            usage?: components["schemas"]["Usage"];
            /** Warnings */
            warnings?: string[];
        };
        /** DiscoveryResume */
        DiscoveryResume: {
            /** Max Pages */
            max_pages?: number | null;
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
        /** FindingNote */
        FindingNote: {
            /** Quote */
            quote: string;
            /**
             * Relevance
             * @default
             */
            relevance: string;
            /** Source Id */
            source_id: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** OfficialFacultyLink */
        OfficialFacultyLink: {
            /** Name */
            name: string;
            /** Url */
            url: string;
        };
        /** Quote */
        Quote: {
            /** Quote */
            quote: string;
            /** Source Id */
            source_id: string;
        };
        /** Source */
        Source: {
            /** Fetched At */
            fetched_at: string;
            /** Id */
            id: string;
            /** Sha256 */
            sha256: string;
            /**
             * Text Truncated
             * @default false
             */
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
            /** Id */
            id: string;
            /** Sha256 */
            sha256: string;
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
        };
        /** Trace */
        Trace: {
            /** At */
            at: string;
            /** Query */
            query?: string | null;
            /** Results */
            results?: number | null;
            /** Source Id */
            source_id?: string | null;
            /** Step */
            step: string;
            /** Title */
            title?: string | null;
        };
        /** Usage */
        Usage: {
            /**
             * Audit Requests
             * @default 0
             */
            audit_requests: number;
            /**
             * Fetch Requests
             * @default 0
             */
            fetch_requests: number;
            /**
             * Model Requests
             * @default 0
             */
            model_requests: number;
            /**
             * Search Requests
             * @default 0
             */
            search_requests: number;
            /**
             * Total Tokens
             * @default 0
             */
            total_tokens: number;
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
    capabilities_web_api_mentor_discovery_capabilities_get: {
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
                    "application/json": components["schemas"]["DiscoveryCapabilities"];
                };
            };
        };
    };
    jobs_web_api_mentor_discovery_jobs_get: {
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
                    "application/json": components["schemas"]["DiscoveryJob"][];
                };
            };
        };
    };
    create_web_api_mentor_discovery_jobs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DiscoveryRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DiscoveryJob"];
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
    read_web_api_mentor_discovery_jobs__identifier__get: {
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
                    "application/json": components["schemas"]["DiscoveryJob"];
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
    cancel_web_api_mentor_discovery_jobs__identifier__cancel_post: {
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
                    "application/json": components["schemas"]["DiscoveryJob"];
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
    resume_web_api_mentor_discovery_jobs__identifier__resume_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["DiscoveryResume"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DiscoveryJob"];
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
    source_web_api_mentor_discovery_jobs__identifier__sources__source_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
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
}
