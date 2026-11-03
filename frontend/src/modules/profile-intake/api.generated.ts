// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/profile-intake": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_web_api_profile_intake_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_web_api_profile_intake_confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Draft */
        post: operations["draft_web_api_profile_intake_draft_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/revisions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Revision */
        get: operations["revision_web_api_profile_intake_revisions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/profile-intake/validate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Validate */
        post: operations["validate_web_api_profile_intake_validate_post"];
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
        /** Application */
        Application: {
            /**
             * Notes
             * @default
             */
            notes: string;
            /** Progress */
            progress?: string[];
        } & {
            [key: string]: unknown;
        };
        /** Background */
        Background: {
            /** Cohort */
            cohort?: number | null;
            /** Entry Year */
            entry_year?: number | null;
            /**
             * Grade Scale
             * @default
             */
            grade_scale: string;
            /** Grade Value */
            grade_value?: number | null;
            /**
             * Major
             * @default
             */
            major: string;
            /**
             * Qualification
             * @default
             */
            qualification: string;
            /** Rank */
            rank?: number | null;
            /**
             * Rank Basis
             * @default
             */
            rank_basis: string;
            /**
             * School
             * @default
             */
            school: string;
        } & {
            [key: string]: unknown;
        };
        /** Career */
        Career: {
            /**
             * Notes
             * @default
             */
            notes: string;
            /** Routes */
            routes?: string[];
        } & {
            [key: string]: unknown;
        };
        /** Constraints */
        Constraints: {
            /**
             * Description
             * @default
             */
            description: string;
            /** Hard Constraints */
            hard_constraints?: {
                [key: string]: unknown;
            };
            /**
             * Mode
             * @default
             */
            mode: string;
        } & {
            [key: string]: unknown;
        };
        /** DraftRead */
        DraftRead: {
            /** Revision */
            revision: number;
            student_profile: components["schemas"]["StudentProfile"];
            /** Updated At */
            updated_at: string;
        };
        /** DraftWrite */
        DraftWrite: {
            /** Expected Revision */
            expected_revision: number;
            student_profile: components["schemas"]["StudentProfile"];
        };
        /** English */
        English: {
            /** Languages */
            languages?: string[];
            /**
             * Notes
             * @default
             */
            notes: string;
        } & {
            [key: string]: unknown;
        };
        /** Evidence */
        Evidence: {
            /**
             * Independently Verified
             * @default false
             * @constant
             */
            independently_verified: false;
            /** Path */
            path: string;
            /**
             * Source
             * @default user_confirmed_self_report
             * @constant
             */
            source: "user_confirmed_self_report";
        };
        /** Experience */
        Experience: {
            /** Independent Outcomes */
            independent_outcomes?: {
                [key: string]: unknown;
            }[];
            /**
             * Manual Story
             * @default
             */
            manual_story: string;
            /** Projects */
            projects?: {
                [key: string]: unknown;
            }[];
            /**
             * Status
             * @default
             */
            status: string;
        } & {
            [key: string]: unknown;
        };
        /** Goal */
        Goal: {
            /** Goals */
            goals?: string[];
            /**
             * Primary
             * @default
             */
            primary: string;
        } & {
            [key: string]: unknown;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** Interests */
        Interests: {
            /** Accepted Topics */
            accepted_topics?: string[];
            /**
             * Clarity
             * @default
             */
            clarity: string;
            /**
             * Custom Topic
             * @default
             */
            custom_topic: string;
            /** Future Goal */
            future_goal?: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** Issue */
        Issue: {
            /** Field */
            field: string;
            /** Message */
            message: string;
        };
        /** Location */
        Location: {
            /**
             * Mode
             * @default
             */
            mode: string;
            /**
             * Notes
             * @default
             */
            notes: string;
            /** Preferred Regions */
            preferred_regions?: string[];
        } & {
            [key: string]: unknown;
        };
        /** Methods */
        Methods: {
            /** Accepted Methods */
            accepted_methods?: string[];
            /**
             * Primary
             * @default
             */
            primary: string;
        } & {
            [key: string]: unknown;
        };
        /** Notes */
        Notes: {
            /**
             * Notes
             * @default
             */
            notes: string;
        } & {
            [key: string]: unknown;
        };
        /** Path */
        Path: {
            /** Accepted Paths */
            accepted_paths?: string[];
            /**
             * Primary
             * @default
             */
            primary: string;
        } & {
            [key: string]: unknown;
        };
        /** Priorities */
        Priorities: {
            /**
             * Primary
             * @default
             */
            primary: string;
            /** Selected */
            selected?: string[];
        } & {
            [key: string]: unknown;
        };
        /** ProfileRead */
        ProfileRead: {
            /**
             * Agent
             * @default data-acquisition
             * @constant
             */
            agent: "data-acquisition";
            /**
             * Agent Version
             * @default 1.0.0
             * @constant
             */
            agent_version: "1.0.0";
            /**
             * Contract Version
             * @default profile-intake.v1
             * @constant
             */
            contract_version: "profile-intake.v1";
            /** Created At */
            created_at: string;
            /** Evidence */
            evidence: components["schemas"]["Evidence"][];
            /** Gaps */
            gaps: string[];
            /**
             * Model Requests
             * @default 0
             * @constant
             */
            model_requests: 0;
            /** Profile Hash */
            profile_hash: string;
            /** Profile Revision */
            profile_revision: number;
            /**
             * Schema Version
             * @default baoyan_student_profile.v1.0
             * @constant
             */
            schema_version: "baoyan_student_profile.v1.0";
            /**
             * Search Requests
             * @default 0
             * @constant
             */
            search_requests: 0;
            /**
             * Status
             * @default complete
             * @constant
             */
            status: "complete";
            student_profile: components["schemas"]["StudentProfile"];
            /**
             * Submission Id
             * Format: uuid
             */
            submission_id: string;
        };
        /** ProfileStatus */
        ProfileStatus: {
            draft: components["schemas"]["DraftRead"] | null;
            latest: components["schemas"]["ProfileRead"] | null;
            /** Revisions */
            revisions: components["schemas"]["RevisionSummary"][];
        };
        /** ProfileWrite */
        ProfileWrite: {
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            /**
             * Data Processing Consent
             * @constant
             */
            data_processing_consent: true;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            student_profile: components["schemas"]["StudentProfile"];
        };
        /** RevisionSummary */
        RevisionSummary: {
            /** Created At */
            created_at: string;
            /** Profile Hash */
            profile_hash: string;
            /** Profile Revision */
            profile_revision: number;
            /**
             * Submission Id
             * Format: uuid
             */
            submission_id: string;
        };
        /** Strategy */
        Strategy: {
            /**
             * Strategy
             * @default
             */
            strategy: string;
        } & {
            [key: string]: unknown;
        };
        /** StudentProfile */
        StudentProfile: {
            application?: components["schemas"]["Application"];
            background?: components["schemas"]["Background"];
            career?: components["schemas"]["Career"];
            constraints?: components["schemas"]["Constraints"];
            english?: components["schemas"]["English"];
            experience?: components["schemas"]["Experience"];
            goal?: components["schemas"]["Goal"];
            guidance?: components["schemas"]["Notes"];
            interests?: components["schemas"]["Interests"];
            location?: components["schemas"]["Location"];
            materials?: components["schemas"]["Notes"];
            methods?: components["schemas"]["Methods"];
            path?: components["schemas"]["Path"];
            priorities?: components["schemas"]["Priorities"];
            skills?: components["schemas"]["Notes"];
            strategy?: components["schemas"]["Strategy"];
            supplement?: components["schemas"]["Notes"];
            transition?: components["schemas"]["Transition"];
        };
        /** Transition */
        Transition: {
            /**
             * Cross Scope
             * @default
             */
            cross_scope: string;
            /** Target Discipline */
            target_discipline?: {
                [key: string]: unknown;
            };
            /**
             * Target Name
             * @default
             */
            target_name: string;
        } & {
            [key: string]: unknown;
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
        /** ValidationRead */
        ValidationRead: {
            /** Complete */
            complete: boolean;
            /** Issues */
            issues: components["schemas"]["Issue"][];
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
    status_web_api_profile_intake_get: {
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
                    "application/json": components["schemas"]["ProfileStatus"];
                };
            };
        };
    };
    confirm_web_api_profile_intake_confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProfileWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileRead"];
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
    draft_web_api_profile_intake_draft_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DraftWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DraftRead"];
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
    revision_web_api_profile_intake_revisions__revision__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                revision: number;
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
                    "application/json": components["schemas"]["ProfileRead"];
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
    validate_web_api_profile_intake_validate_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StudentProfile"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ValidationRead"];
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
