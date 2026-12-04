// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/information-library/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_web_api_information_library_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/folders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Folders */
        get: operations["folders_web_api_information_library_folders_get"];
        put?: never;
        /** Create Folder */
        post: operations["create_folder_web_api_information_library_folders_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/folders/{folder}/notes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Notes */
        get: operations["notes_web_api_information_library_folders__folder__notes_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/folders/{folder}/notes/{record}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Save Note */
        post: operations["save_note_web_api_information_library_folders__folder__notes__record__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Items */
        get: operations["items_web_api_information_library_items_get"];
        put?: never;
        /** Capture */
        post: operations["capture_web_api_information_library_items_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/items/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Item */
        get: operations["item_web_api_information_library_items__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Edit */
        patch: operations["edit_web_api_information_library_items__identifier__patch"];
        trace?: never;
    };
    "/web-api/information-library/items/{identifier}/body": {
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
        /** Complete Body */
        patch: operations["complete_body_web_api_information_library_items__identifier__body_patch"];
        trace?: never;
    };
    "/web-api/information-library/links": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Save Link */
        post: operations["save_link_web_api_information_library_links_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/message-bookmarks/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Bookmark Message */
        post: operations["bookmark_message_web_api_information_library_message_bookmarks__identifier__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/move": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Move */
        post: operations["move_web_api_information_library_move_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/saved": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Saved */
        get: operations["saved_web_api_information_library_saved_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/saved-link": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Saved Link */
        get: operations["saved_link_web_api_information_library_saved_link_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Sources */
        get: operations["sources_web_api_information_library_sources_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/summaries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Summaries */
        get: operations["summaries_web_api_information_library_summaries_get"];
        put?: never;
        /** Summarize */
        post: operations["summarize_web_api_information_library_summaries_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/summaries/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Summary */
        get: operations["summary_web_api_information_library_summaries__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/information-library/summaries/{identifier}/material": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Material */
        post: operations["material_web_api_information_library_summaries__identifier__material_post"];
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
        /** Body */
        Body: {
            /** Browser Source */
            browser_source?: string | null;
            /** Expected Revision */
            expected_revision: number;
            /** Text */
            text: string;
            /**
             * Truncated
             * @default false
             */
            truncated: boolean;
        };
        /** Capture */
        Capture: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "xhs" | "notice";
            /** Note Id */
            note_id?: string | null;
            /** Notice Id */
            notice_id?: string | null;
            /** Source Revision */
            source_revision?: number | null;
            /** Task Id */
            task_id?: string | null;
        };
        /** CaptureWrite */
        CaptureWrite: {
            /** Folder Id */
            folder_id?: string | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "xhs" | "notice";
            /** Note Id */
            note_id?: string | null;
            /** Notice Id */
            notice_id?: string | null;
            /** Source Revision */
            source_revision?: number | null;
            /** Task Id */
            task_id?: string | null;
        };
        /** Edit */
        Edit: {
            /**
             * Active
             * @default true
             */
            active: boolean;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Note
             * @default
             */
            note: string;
            /** Tags */
            tags?: string[];
        };
        /** Entry */
        Entry: {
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
        /** FileRead */
        FileRead: {
            /** Bytes */
            bytes: number;
            /**
             * Category
             * @default other
             * @enum {string}
             */
            category: "award_certificate" | "transcript" | "language_score" | "resume" | "other";
            /** Created At */
            created_at: string;
            /**
             * Current Resume
             * @default false
             */
            current_resume: boolean;
            /** Filename */
            filename: string;
            /** Folder Id */
            folder_id?: string | null;
            /** Height */
            height?: number | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Media Type */
            media_type: string;
            /** Parse Warning */
            parse_warning?: string | null;
            /** Sha256 */
            sha256: string;
            /** Text */
            text: string;
            /** Updated At */
            updated_at?: string | null;
            /** Width */
            width?: number | null;
        };
        /** FolderName */
        FolderName: {
            /** Name */
            name: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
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
        /** LinkInput */
        LinkInput: {
            /**
             * Excerpt
             * @default
             */
            excerpt: string;
            /** Folder Id */
            folder_id?: string | null;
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
            /** Url */
            url: string;
        };
        /** Move */
        Move: {
            /** Folder Id */
            folder_id?: string | null;
            /** Ids */
            ids: string[];
        };
        /** Page */
        Page: {
            /** Items */
            items: components["schemas"]["Entry"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Tags */
            tags: string[];
            /** Total */
            total: number;
        };
        /** Paragraph */
        Paragraph: {
            /** Quote */
            quote: string;
            /** Source Id */
            source_id: string;
            /** Text */
            text: string;
        };
        /** Selection */
        Selection: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Snapshot Sha256 */
            snapshot_sha256: string;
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
        /** SourceHit */
        SourceHit: {
            capture: components["schemas"]["Capture"];
            /** Excerpt */
            excerpt: string;
            /** Fetched At */
            fetched_at: string;
            /** Origin Path */
            origin_path: string;
            /** Saved Id */
            saved_id?: string | null;
            /** Title */
            title: string;
        };
        /** SourcePage */
        SourcePage: {
            /** Items */
            items: components["schemas"]["SourceHit"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Summarize */
        Summarize: {
            /** Items */
            items: components["schemas"]["Selection"][];
            /** Question */
            question: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Title */
            title: string;
        };
        /** Summary */
        Summary: {
            /** Created At */
            created_at: string;
            /** Error */
            error?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Material File Id */
            material_file_id?: string | null;
            /**
             * Model Requests
             * @default 0
             */
            model_requests: number;
            /** Question */
            question: string;
            result?: components["schemas"]["SummaryResult"] | null;
            /** Source Ids */
            source_ids: string[];
            /** Sources */
            sources: components["schemas"]["Snapshot"][];
            /**
             * Status
             * @enum {string}
             */
            status: "running" | "succeeded" | "failed" | "interrupted";
            /** Title */
            title: string;
            /**
             * Total Tokens
             * @default 0
             */
            total_tokens: number;
        };
        /** SummaryResult */
        SummaryResult: {
            /** Caveats */
            caveats?: string[];
            /** Paragraphs */
            paragraphs: components["schemas"]["Paragraph"][];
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
    capabilities_web_api_information_library_capabilities_get: {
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
    folders_web_api_information_library_folders_get: {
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
                        [key: string]: string;
                    }[];
                };
            };
        };
    };
    create_folder_web_api_information_library_folders_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FolderName"];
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
    notes_web_api_information_library_folders__folder__notes_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                folder: string;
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
                    "application/json": components["schemas"]["Summary"][];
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
    save_note_web_api_information_library_folders__folder__notes__record__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                folder: string;
                record: string;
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
    items_web_api_information_library_items_get: {
        parameters: {
            query?: {
                active?: boolean;
                folder?: string;
                kind?: ("xhs" | "notice" | "wechat" | "zhihu" | "official" | "message") | null;
                limit?: number;
                offset?: number;
                query?: string;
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
                    "application/json": components["schemas"]["Page"];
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
    capture_web_api_information_library_items_post: {
        parameters: {
            query?: {
                folder?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CaptureWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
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
    item_web_api_information_library_items__identifier__get: {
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
    edit_web_api_information_library_items__identifier__patch: {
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
    complete_body_web_api_information_library_items__identifier__body_patch: {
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
                "application/json": components["schemas"]["Body"];
            };
        };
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
    save_link_web_api_information_library_links_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LinkInput"];
            };
        };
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
    bookmark_message_web_api_information_library_message_bookmarks__identifier__post: {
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
    move_web_api_information_library_move_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Move"];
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
    saved_web_api_information_library_saved_get: {
        parameters: {
            query: {
                key: string;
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
                    "application/json": components["schemas"]["Entry"] | null;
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
    saved_link_web_api_information_library_saved_link_get: {
        parameters: {
            query: {
                url: string;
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
                    "application/json": components["schemas"]["Entry"] | null;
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
    sources_web_api_information_library_sources_get: {
        parameters: {
            query?: {
                kind?: ("xhs" | "notice") | null;
                limit?: number;
                offset?: number;
                query?: string;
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
                    "application/json": components["schemas"]["SourcePage"];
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
    summaries_web_api_information_library_summaries_get: {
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
                    "application/json": components["schemas"]["Summary"][];
                };
            };
        };
    };
    summarize_web_api_information_library_summaries_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Summarize"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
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
    summary_web_api_information_library_summaries__identifier__get: {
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
    material_web_api_information_library_summaries__identifier__material_post: {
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
                    "application/json": components["schemas"]["FileRead"];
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
