// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/mentor-intents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Listing */
        get: operations["listing_web_api_mentor_intents_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_mentor_intents_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_mentor_intents__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Edit */
        patch: operations["edit_web_api_mentor_intents__identifier__patch"];
        trace?: never;
    };
    "/web-api/mentor-intents/{identifier}/homepage-draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Homepage Draft */
        post: operations["homepage_draft_web_api_mentor_intents__identifier__homepage_draft_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{identifier}/preparations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Prepare */
        post: operations["prepare_web_api_mentor_intents__identifier__preparations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{identifier}/related": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Related */
        get: operations["related_web_api_mentor_intents__identifier__related_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{identifier}/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Source */
        get: operations["source_web_api_mentor_intents__identifier__sources__source_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{identifier}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Versions */
        get: operations["versions_web_api_mentor_intents__identifier__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{intent_id}/collaboration-network": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Listing */
        get: operations["listing_web_api_mentor_intents__intent_id__collaboration_network_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_mentor_intents__intent_id__collaboration_network_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{intent_id}/collaboration-network/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_mentor_intents__intent_id__collaboration_network__job_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{intent_id}/collaboration-network/{job_id}/{action}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Action */
        post: operations["action_web_api_mentor_intents__intent_id__collaboration_network__job_id___action__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{intent_id}/collaboration-network/{job_id}/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_mentor_intents__intent_id__collaboration_network__job_id__confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/{intent_id}/collaboration-network/{job_id}/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Source */
        get: operations["source_web_api_mentor_intents__intent_id__collaboration_network__job_id__sources__source_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/compare": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Compare */
        get: operations["compare_web_api_mentor_intents_compare_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/coverage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Coverage */
        get: operations["coverage_web_api_mentor_intents_coverage_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export */
        post: operations["export_web_api_mentor_intents_export_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/mentor-intents/reorder": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reorder */
        post: operations["reorder_web_api_mentor_intents_reorder_post"];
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
        /** Quote */
        baoyan__modules__mentor_matching__discovery__Quote: {
            /** Quote */
            quote: string;
            /** Source Id */
            source_id: string;
        };
        /** Quote */
        baoyan__modules__mentor_matching__outreach__schemas__Quote: {
            /** Quote */
            quote: string;
            /** Source Id */
            source_id: string;
        };
        /** CandidateAuthorship */
        CandidateAuthorship: {
            /** Id */
            id?: string | null;
            /** Institutions */
            institutions?: string[];
            /** Name */
            name?: string | null;
        };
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
            identity_evidence: components["schemas"]["baoyan__modules__mentor_matching__discovery__Quote"][];
            /** Name */
            name: string;
            /** Official Profile */
            official_profile?: string | null;
            /** Preparation */
            preparation: string;
            /** Profile Fact Ids */
            profile_fact_ids: string[];
            /** Research Evidence */
            research_evidence: components["schemas"]["baoyan__modules__mentor_matching__discovery__Quote"][];
            /** School */
            school: string;
            /** Unknowns */
            unknowns?: string[];
        };
        /** CandidateWork */
        CandidateWork: {
            /** Authors */
            authors?: string[];
            /** Authorships */
            authorships?: components["schemas"]["CandidateAuthorship"][];
            /** Doi */
            doi?: string | null;
            /** Id */
            id: string;
            /** Institutions */
            institutions?: string[];
            /** Title */
            title: string;
            /** Url */
            url: string;
            /** Year */
            year?: number | null;
        };
        /** Collaborator */
        Collaborator: {
            /**
             * Affiliation Relation
             * @enum {string}
             */
            affiliation_relation: "same_institution" | "different_institution" | "mixed" | "unknown";
            /** Id */
            id: string;
            /** Institutions */
            institutions: string[];
            /** Name */
            name: string;
            /** Paper Ids */
            paper_ids: string[];
            /** Shared Papers */
            shared_papers: number;
            /** Url */
            url: string;
        };
        /** Coverage */
        Coverage: {
            /**
             * Note
             * @default 按院校整理已收藏导师和保存的官网资料。
             */
            note: string;
            /** Saved Targets */
            saved_targets: number;
            /** Schools */
            schools: components["schemas"]["CoverageSchool"][];
            /**
             * Scope
             * @default private_saved_evidence
             * @constant
             */
            scope: "private_saved_evidence";
            /** Source Pages */
            source_pages: number;
        };
        /** CoverageSchool */
        CoverageSchool: {
            /** Last Fetched At */
            last_fetched_at?: string | null;
            /** Manual Targets */
            manual_targets: number;
            /** Saved Targets */
            saved_targets: number;
            /** School */
            school: string;
            /** Source Pages */
            source_pages: number;
        };
        /** Create */
        Create: {
            /** Candidate Index */
            candidate_index?: number | null;
            /** Dataset Version */
            dataset_version?: string | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Library Id */
            library_id?: string | null;
            manual?: components["schemas"]["ManualTarget"] | null;
            preferences?: components["schemas"]["Preferences"];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Edit */
        Edit: {
            /** Expected Revision */
            expected_revision: number;
            preferences: components["schemas"]["Preferences"];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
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
        /** Export */
        Export: {
            /**
             * Format
             * @default json
             * @enum {string}
             */
            format: "json" | "csv";
            /** Ids */
            ids: string[];
        };
        /** HomepageDraft */
        HomepageDraft: {
            /**
             * From Snapshot
             * @default false
             */
            from_snapshot: boolean;
            info: components["schemas"]["PersonalInfo"];
            source: components["schemas"]["SourceSnapshot"];
        };
        /** HomepageRead */
        HomepageRead: {
            /** Custom Fields */
            custom_fields?: string[];
            /** Expected Revision */
            expected_revision: number;
            /**
             * Homepage
             * @default
             */
            homepage: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Intent */
        Intent: {
            /** Candidate Index */
            candidate_index?: number | null;
            /** Created At */
            created_at: string;
            /** Dataset Version */
            dataset_version?: string | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /**
             * Homepage
             * @default
             */
            homepage: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Library Id */
            library_id?: string | null;
            /**
             * Match Question
             * @default
             */
            match_question: string;
            /** Matches */
            matches?: components["schemas"]["SavedMatch"][];
            /**
             * Origin
             * @enum {string}
             */
            origin: "discovery" | "manual" | "library";
            preferences: components["schemas"]["Preferences"];
            /** Profile Facts */
            profile_facts?: components["schemas"]["Evidence"][];
            /** Profile Hash */
            profile_hash?: string | null;
            /** Profile Revision */
            profile_revision?: number | null;
            /** Revision */
            revision: number;
            /** Sources */
            sources?: components["schemas"]["Source"][];
            target: components["schemas"]["CandidateRead"];
            /** Updated At */
            updated_at: string;
        };
        /** IntentPage */
        IntentPage: {
            /** Active */
            active: number;
            /** Archived */
            archived: number;
            /** Items */
            items: components["schemas"]["Intent"][];
            /** Total */
            total: number;
        };
        /** IntentSnapshot */
        IntentSnapshot: {
            /** Contact Email */
            contact_email: string;
            /**
             * Identity Changed
             * @default false
             */
            identity_changed: boolean;
            /** Matches */
            matches?: components["schemas"]["SavedMatch"][];
            /**
             * My Reason
             * @default
             */
            my_reason: string;
            /** Notes */
            notes: components["schemas"]["ResearchNote"][];
            /** Research */
            research: string;
            /** Revision */
            revision: number;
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
            /** Gaps */
            gaps: string[];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            intent_snapshot?: components["schemas"]["IntentSnapshot"] | null;
            /** Lookback Start */
            lookback_start: string;
            /** Papers */
            papers: components["schemas"]["Paper"][];
            /** Profile Facts */
            profile_facts: components["schemas"]["Evidence"][];
            /** Profile Hash */
            profile_hash: string;
            /** Projects */
            projects?: components["schemas"]["ProjectLead"][];
            request: components["schemas"]["Start"];
            /** Sources */
            sources: components["schemas"]["Source"][];
            /** Stage */
            stage: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "interrupted" | "cancelled";
            target: components["schemas"]["CandidateRead"];
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: string[];
        };
        /** Link */
        Link: {
            /** Id */
            id: string;
            /** Revision */
            revision?: number | null;
            /**
             * Status
             * @default
             */
            status: string;
            /** Title */
            title: string;
        };
        /** ManualTarget */
        ManualTarget: {
            /**
             * Department
             * @default
             */
            department: string;
            /**
             * Homepage
             * @default
             */
            homepage: string;
            /** Name */
            name: string;
            /**
             * Orcid
             * @default
             */
            orcid: string;
            /**
             * Representative Doi
             * @default
             */
            representative_doi: string;
            /**
             * Research
             * @default
             */
            research: string;
            /** School */
            school: string;
        };
        /** NetworkCandidate */
        NetworkCandidate: {
            /** Concerns */
            concerns?: string[];
            /** Id */
            id: string;
            /** Institutions */
            institutions?: string[];
            /** Match Points */
            match_points?: string[];
            /** Name */
            name: string;
            /** Orcid */
            orcid?: string | null;
            /** Url */
            url: string;
            /** Works */
            works?: components["schemas"]["CandidateWork"][];
        };
        /** NetworkConfirm */
        NetworkConfirm: {
            /** Author Id */
            author_id?: string | null;
            /**
             * Decision
             * @enum {string}
             */
            decision: "confirm" | "reject" | "unsure";
        };
        /** NetworkIdentity */
        NetworkIdentity: {
            /** Author Id */
            author_id: string;
            /** Evidence */
            evidence: {
                [key: string]: string;
            }[];
            /** Name */
            name: string;
            /** Orcid */
            orcid?: string | null;
            /** Url */
            url: string;
        };
        /** NetworkJob */
        NetworkJob: {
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
            /**
             * Intent Id
             * Format: uuid
             */
            intent_id: string;
            /** Intent Revision */
            intent_revision: number;
            request: components["schemas"]["NetworkStart"];
            result: components["schemas"]["NetworkResult"];
            /** Sources */
            sources: components["schemas"]["Source"][];
            /** Stage */
            stage: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "succeeded" | "partial" | "failed" | "interrupted" | "cancelled";
            /** Target */
            target: {
                [key: string]: string;
            };
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage: {
                [key: string]: number;
            };
        };
        /** NetworkPaper */
        NetworkPaper: {
            /** Author Count */
            author_count: number;
            /**
             * Authors Truncated
             * @default false
             */
            authors_truncated: boolean;
            /** Doi */
            doi?: string | null;
            /** Id */
            id: string;
            /** Title */
            title: string;
            /** Url */
            url: string;
            /** Year */
            year?: number | null;
        };
        /** NetworkResult */
        NetworkResult: {
            /** Collaborators */
            collaborators?: components["schemas"]["Collaborator"][];
            /**
             * Collaborators Total
             * @default 0
             */
            collaborators_total: number;
            /**
             * Has More
             * @default false
             */
            has_more: boolean;
            identity?: components["schemas"]["NetworkIdentity"] | null;
            /** Identity Candidates */
            identity_candidates?: components["schemas"]["NetworkCandidate"][];
            /** Identity Reason */
            identity_reason?: string | null;
            /**
             * Indexed Works
             * @default 0
             */
            indexed_works: number;
            /** Outcome */
            outcome?: ("complete" | "partial" | "no_works" | "identity_unconfirmed" | "identity_conflict" | "source_incomplete" | "cancelled" | "failed" | "interrupted") | null;
            /** Papers */
            papers?: components["schemas"]["NetworkPaper"][];
            /**
             * Sampled Works
             * @default 0
             */
            sampled_works: number;
            /** User Author Id */
            user_author_id?: string | null;
            /** User Decision */
            user_decision?: ("confirmed" | "rejected" | "unsure") | null;
            /** Warnings */
            warnings?: string[];
        };
        /** NetworkStart */
        NetworkStart: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Max Works
             * @default 50
             */
            max_works: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Year End */
            year_end?: number;
            /** Year Start */
            year_start?: number;
        };
        /** Paper */
        Paper: {
            /**
             * Article Url
             * @default
             */
            article_url: string;
            author_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"] | null;
            /** Content Evidence */
            content_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"][];
            /**
             * Content Level
             * @enum {string}
             */
            content_level: "metadata" | "abstract" | "excerpt";
            date_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"] | null;
            /**
             * Download Url
             * @default
             */
            download_url: string;
            /** Fit Note */
            fit_note: string;
            /** Id */
            id: string;
            /** Profile Fact Ids */
            profile_fact_ids: string[];
            /** Published Year */
            published_year: number | null;
            /** Title */
            title: string;
            title_evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"];
            /** Unknowns */
            unknowns: string[];
        };
        /** PersonalInfo */
        PersonalInfo: {
            /**
             * Contact Status
             * @default
             */
            contact_status: string;
            /** Custom Fields */
            custom_fields?: {
                [key: string]: string;
            };
            /**
             * Department
             * @default
             */
            department: string;
            /**
             * Email
             * @default
             */
            email: string;
            /**
             * Homepage
             * @default
             */
            homepage: string;
            /**
             * Match Explanation
             * @default
             */
            match_explanation: string;
            /**
             * Mentor Role
             * @default
             * @enum {string}
             */
            mentor_role: "" | "大导" | "小导";
            /**
             * Name
             * @default
             */
            name: string;
            /**
             * Orcid
             * @default
             */
            orcid: string;
            /**
             * Phone
             * @default
             */
            phone: string;
            /** Related Junior Names */
            related_junior_names?: string[];
            /** Related Senior Names */
            related_senior_names?: string[];
            /**
             * Representative Doi
             * @default
             */
            representative_doi: string;
            /**
             * Research
             * @default
             */
            research: string;
            /** Research Notes */
            research_notes?: components["schemas"]["ResearchNote"][];
            /**
             * School
             * @default
             */
            school: string;
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** Preferences */
        Preferences: {
            /**
             * Archived
             * @default false
             */
            archived: boolean;
            /**
             * Note
             * @default
             */
            note: string;
            personal_info?: components["schemas"]["PersonalInfo"];
            /**
             * Position
             * @default 0
             */
            position: number;
            /**
             * Priority
             * @default 0
             */
            priority: number;
            /** Tags */
            tags?: string[];
        };
        /** Prepare */
        Prepare: {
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
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** ProjectLead */
        ProjectLead: {
            evidence: components["schemas"]["baoyan__modules__mentor_matching__outreach__schemas__Quote"];
            /**
             * Fit Note
             * @default
             */
            fit_note: string;
            /**
             * Period
             * @default
             */
            period: string;
            /** Title */
            title: string;
        };
        /** Related */
        Related: {
            /** Applications */
            applications: components["schemas"]["Link"][];
            /** Materials */
            materials: components["schemas"]["Link"][];
            /** Preparations */
            preparations: components["schemas"]["Link"][];
        };
        /** Reorder */
        Reorder: {
            /** Ids */
            ids: string[];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Revisions */
            revisions: {
                [key: string]: number;
            };
        };
        /** ResearchNote */
        ResearchNote: {
            /**
             * Id
             * @default
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "paper" | "project" | "training";
            /**
             * Period
             * @default
             */
            period: string;
            /** Source */
            source: string;
            /** Text */
            text: string;
        };
        /** SavedMatch */
        SavedMatch: {
            /** Candidate Index */
            candidate_index: number;
            /**
             * Discovery Id
             * Format: uuid
             */
            discovery_id: string;
            /**
             * Match Question
             * @default
             */
            match_question: string;
            /** Profile Facts */
            profile_facts?: components["schemas"]["Evidence"][];
            /** Profile Hash */
            profile_hash?: string | null;
            /** Profile Revision */
            profile_revision?: number | null;
            target: components["schemas"]["CandidateRead"];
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
        /** Start */
        Start: {
            /** Candidate Index */
            candidate_index?: number | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Intent Id */
            intent_id?: string | null;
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
            /** Paper Urls */
            paper_urls?: string[];
            /** Profile Revision */
            profile_revision?: number | null;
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
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    listing_web_api_mentor_intents_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
                query?: string;
                school?: string;
                sort?: string;
                state?: string;
                tag?: string;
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
                    "application/json": components["schemas"]["IntentPage"];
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
    create_web_api_mentor_intents_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Create"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Intent"];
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
    read_web_api_mentor_intents__identifier__get: {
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
                    "application/json": components["schemas"]["Intent"];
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
    edit_web_api_mentor_intents__identifier__patch: {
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
                "application/json": components["schemas"]["Edit"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Intent"];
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
    homepage_draft_web_api_mentor_intents__identifier__homepage_draft_post: {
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
                "application/json": components["schemas"]["HomepageRead"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HomepageDraft"];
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
    prepare_web_api_mentor_intents__identifier__preparations_post: {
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
                "application/json": components["schemas"]["Prepare"];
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
    related_web_api_mentor_intents__identifier__related_get: {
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
                    "application/json": components["schemas"]["Related"];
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
    source_web_api_mentor_intents__identifier__sources__source_id__get: {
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
    versions_web_api_mentor_intents__identifier__versions_get: {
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
                    "application/json": components["schemas"]["Intent"][];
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
    listing_web_api_mentor_intents__intent_id__collaboration_network_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                intent_id: string;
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
                    "application/json": components["schemas"]["NetworkJob"][];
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
    create_web_api_mentor_intents__intent_id__collaboration_network_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                intent_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["NetworkStart"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NetworkJob"];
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
    read_web_api_mentor_intents__intent_id__collaboration_network__job_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                intent_id: string;
                job_id: string;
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
                    "application/json": components["schemas"]["NetworkJob"];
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
    action_web_api_mentor_intents__intent_id__collaboration_network__job_id___action__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                action: string;
                intent_id: string;
                job_id: string;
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
                    "application/json": components["schemas"]["NetworkJob"];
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
    confirm_web_api_mentor_intents__intent_id__collaboration_network__job_id__confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                intent_id: string;
                job_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["NetworkConfirm"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NetworkJob"];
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
    source_web_api_mentor_intents__intent_id__collaboration_network__job_id__sources__source_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                intent_id: string;
                job_id: string;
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
    compare_web_api_mentor_intents_compare_get: {
        parameters: {
            query: {
                ids: string[];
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
                    "application/json": components["schemas"]["Intent"][];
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
    coverage_web_api_mentor_intents_coverage_get: {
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
                    "application/json": components["schemas"]["Coverage"];
                };
            };
        };
    };
    export_web_api_mentor_intents_export_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Export"];
            };
        };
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
    reorder_web_api_mentor_intents_reorder_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Reorder"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Intent"][];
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
