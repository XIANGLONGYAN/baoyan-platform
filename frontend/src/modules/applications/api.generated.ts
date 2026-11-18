// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/applications/calendar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Month */
        get: operations["month_web_api_applications_calendar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/calendar/marks": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create */
        post: operations["create_web_api_applications_calendar_marks_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/calendar/marks/{identifier}": {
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
        delete: operations["remove_web_api_applications_calendar_marks__identifier__delete"];
        options?: never;
        head?: never;
        /** Edit */
        patch: operations["edit_web_api_applications_calendar_marks__identifier__patch"];
        trace?: never;
    };
    "/web-api/applications/compare": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Compare */
        get: operations["compare_web_api_applications_compare_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Projects */
        get: operations["projects_web_api_applications_projects_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_applications_projects_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/projects/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read */
        get: operations["read_web_api_applications_projects__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Edit */
        patch: operations["edit_web_api_applications_projects__identifier__patch"];
        trace?: never;
    };
    "/web-api/applications/projects/{identifier}/readiness": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Report */
        get: operations["report_web_api_applications_projects__identifier__readiness_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/projects/{identifier}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Versions */
        get: operations["versions_web_api_applications_projects__identifier__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/projects/{identifier}/versions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Version */
        get: operations["version_web_api_applications_projects__identifier__versions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/reminders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Reminders */
        get: operations["reminders_web_api_applications_reminders_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/reminders/{identifier}/dismiss": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Dismiss */
        post: operations["dismiss_web_api_applications_reminders__identifier__dismiss_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/applications/reminders/{identifier}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Restore */
        post: operations["restore_web_api_applications_reminders__identifier__restore_post"];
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
        /** CalendarEvent */
        CalendarEvent: {
            /** At */
            at: string;
            /**
             * Day
             * Format: date
             */
            day: string;
            /** Id */
            id: string;
            /** Kind */
            kind: string;
            /**
             * Project Id
             * Format: uuid
             */
            project_id: string;
            /** Stage */
            stage: string;
            /** Title */
            title: string;
        };
        /** CalendarMark */
        CalendarMark: {
            /**
             * Color
             * @default sage
             * @enum {string}
             */
            color: "sage" | "amber" | "blue" | "rose";
            /**
             * Day
             * Format: date
             */
            day: string;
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
            /**
             * Note
             * @default
             */
            note: string;
            /** Revision */
            revision: number;
            /** Title */
            title: string;
        };
        /** CalendarMonth */
        CalendarMonth: {
            /** Events */
            events: components["schemas"]["CalendarEvent"][];
            /** Marks */
            marks: components["schemas"]["CalendarMark"][];
            /**
             * Timezone
             * @default Asia/Shanghai
             */
            timezone: string;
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
        /** Compare */
        Compare: {
            /**
             * Note
             * @default 并列展示本人填写的Offer信息；空白代表未提供，不推断录取、资助或培养条件。
             */
            note: string;
            /** Projects */
            projects: components["schemas"]["ProjectRead"][];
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
        /** Create */
        Create: {
            data: components["schemas"]["ProjectData"];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Edit */
        Edit: {
            data: components["schemas"]["ProjectData"];
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** MarkCreate */
        MarkCreate: {
            /**
             * Color
             * @default sage
             * @enum {string}
             */
            color: "sage" | "amber" | "blue" | "rose";
            /**
             * Day
             * Format: date
             */
            day: string;
            /**
             * Done
             * @default false
             */
            done: boolean;
            /**
             * Note
             * @default
             */
            note: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Title */
            title: string;
        };
        /** MarkEdit */
        MarkEdit: {
            /**
             * Color
             * @default sage
             * @enum {string}
             */
            color: "sage" | "amber" | "blue" | "rose";
            /**
             * Day
             * Format: date
             */
            day: string;
            /**
             * Done
             * @default false
             */
            done: boolean;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Note
             * @default
             */
            note: string;
            /** Title */
            title: string;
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
        /** ProjectPage */
        ProjectPage: {
            /** Items */
            items: components["schemas"]["ProjectRead"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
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
        /** ReadinessItem */
        ReadinessItem: {
            /**
             * Availability
             * @enum {string}
             */
            availability: "available" | "unlinked" | "unavailable" | "unversioned";
            /** Done */
            done: boolean;
            /**
             * Item Id
             * Format: uuid
             */
            item_id: string;
            /** Material Id */
            material_id: string | null;
            /** Material Revision */
            material_revision: number | null;
            /** Material Title */
            material_title: string | null;
            /** Notes */
            notes: string[];
            /** Title */
            title: string;
        };
        /** ReadinessReport */
        ReadinessReport: {
            /** Checked At */
            checked_at: string;
            /** Items */
            items: components["schemas"]["ReadinessItem"][];
            /** Markdown */
            markdown: string;
            /** Notes */
            notes: string[];
            project: components["schemas"]["ProjectRead"];
            /** Times */
            times: components["schemas"]["ReadinessTime"][];
            /**
             * Timezone
             * @default Asia/Shanghai
             * @constant
             */
            timezone: "Asia/Shanghai";
        };
        /** ReadinessTime */
        ReadinessTime: {
            /** At */
            at: string | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "application" | "interview" | "follow_up" | "offer";
            /** Label */
            label: string;
            /** Note */
            note: string;
            /**
             * State
             * @enum {string}
             */
            state: "unknown" | "past" | "upcoming";
        };
        /** Reminder */
        Reminder: {
            /** Dismissed */
            dismissed: boolean;
            /**
             * Due At
             * Format: date-time
             */
            due_at: string;
            /** Id */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "application" | "interview" | "offer" | "follow_up";
            /**
             * Level
             * @enum {string}
             */
            level: "overdue" | "today" | "upcoming";
            /**
             * Project Id
             * Format: uuid
             */
            project_id: string;
            /** Source Url */
            source_url: string | null;
            /** Title */
            title: string;
        };
        /** ReminderPage */
        ReminderPage: {
            /** Generated At */
            generated_at: string;
            /** Items */
            items: components["schemas"]["Reminder"][];
            /**
             * Timezone
             * @default Asia/Shanghai
             * @constant
             */
            timezone: "Asia/Shanghai";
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
        /** Version */
        Version: {
            /** Change */
            change: string;
            /** Revision */
            revision: number;
            /** School */
            school: string;
            /**
             * Stage
             * @enum {string}
             */
            stage: "planning" | "preparing" | "submitted" | "interview" | "waitlist" | "offer" | "rejected" | "withdrawn";
            /** Updated At */
            updated_at: string;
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
    month_web_api_applications_calendar_get: {
        parameters: {
            query: {
                month: number;
                year: number;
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
                    "application/json": components["schemas"]["CalendarMonth"];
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
    create_web_api_applications_calendar_marks_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MarkCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CalendarMark"];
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
    remove_web_api_applications_calendar_marks__identifier__delete: {
        parameters: {
            query: {
                expected_revision: number;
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
    edit_web_api_applications_calendar_marks__identifier__patch: {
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
                "application/json": components["schemas"]["MarkEdit"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CalendarMark"];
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
    compare_web_api_applications_compare_get: {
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
                    "application/json": components["schemas"]["Compare"];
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
    projects_web_api_applications_projects_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
                query?: string;
                scope?: "active" | "archived" | "all";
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
                    "application/json": components["schemas"]["ProjectPage"];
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
    create_web_api_applications_projects_post: {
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
    read_web_api_applications_projects__identifier__get: {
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
    edit_web_api_applications_projects__identifier__patch: {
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
    report_web_api_applications_projects__identifier__readiness_get: {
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
                    "application/json": components["schemas"]["ReadinessReport"];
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
    versions_web_api_applications_projects__identifier__versions_get: {
        parameters: {
            query?: {
                before?: number | null;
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
                    "application/json": components["schemas"]["Version"][];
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
    version_web_api_applications_projects__identifier__versions__revision__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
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
    reminders_web_api_applications_reminders_get: {
        parameters: {
            query?: {
                horizon_days?: number;
                include_dismissed?: boolean;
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
                    "application/json": components["schemas"]["ReminderPage"];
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
    dismiss_web_api_applications_reminders__identifier__dismiss_post: {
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
    restore_web_api_applications_reminders__identifier__restore_post: {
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
