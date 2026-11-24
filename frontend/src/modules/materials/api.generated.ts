// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/materials/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Capabilities */
        get: operations["capabilities_web_api_materials_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/current-resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Current Resume */
        get: operations["current_resume_web_api_materials_current_resume_get"];
        /** Mark Current Resume */
        put: operations["mark_current_resume_web_api_materials_current_resume_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/documents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Documents */
        get: operations["documents_web_api_materials_documents_get"];
        put?: never;
        /** Create */
        post: operations["create_web_api_materials_documents_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/documents/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Document */
        get: operations["document_web_api_materials_documents__identifier__get"];
        put?: never;
        post?: never;
        /** Delete */
        delete: operations["delete_web_api_materials_documents__identifier__delete"];
        options?: never;
        head?: never;
        /** Edit */
        patch: operations["edit_web_api_materials_documents__identifier__patch"];
        trace?: never;
    };
    "/web-api/materials/documents/{identifier}/copies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Copy */
        post: operations["copy_web_api_materials_documents__identifier__copies_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/documents/{identifier}/export/{format}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Export */
        get: operations["export_web_api_materials_documents__identifier__export__format__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/documents/{identifier}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preview */
        get: operations["preview_web_api_materials_documents__identifier__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/documents/{identifier}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Versions */
        get: operations["versions_web_api_materials_documents__identifier__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/documents/{identifier}/versions/{revision}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Version */
        get: operations["version_web_api_materials_documents__identifier__versions__revision__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Files */
        get: operations["files_web_api_materials_files_get"];
        put?: never;
        /** Upload */
        post: operations["upload_web_api_materials_files_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete File */
        delete: operations["delete_file_web_api_materials_files__identifier__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/{identifier}/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Download File */
        get: operations["download_file_web_api_materials_files__identifier__download_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/generate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Generate */
        post: operations["generate_web_api_materials_generate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/packages": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Package List */
        get: operations["package_list_web_api_materials_packages_get"];
        put?: never;
        /** Package Create */
        post: operations["package_create_web_api_materials_packages_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/packages/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Package Read */
        get: operations["package_read_web_api_materials_packages__identifier__get"];
        put?: never;
        post?: never;
        /** Package Delete */
        delete: operations["package_delete_web_api_materials_packages__identifier__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/packages/{identifier}/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Package Download */
        get: operations["package_download_web_api_materials_packages__identifier__download_get"];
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
        /** Body_upload_web_api_materials_files_post */
        Body_upload_web_api_materials_files_post: {
            /**
             * Current Resume
             * @default false
             */
            current_resume: boolean;
            /** File */
            file: string;
        };
        /** Capabilities */
        Capabilities: {
            /** Export Formats */
            export_formats: string[];
            /** File Formats */
            file_formats: string[];
            /** Generation Ready */
            generation_ready: boolean;
            /** Kinds */
            kinds: {
                [key: string]: string;
            };
            /** Upload Limit Bytes */
            upload_limit_bytes: number;
        };
        /** CopyContext */
        CopyContext: {
            /**
             * Purpose
             * @enum {string}
             */
            purpose: "target" | "short" | "long" | "translation" | "general";
            /**
             * Source Document Id
             * Format: uuid
             */
            source_document_id: string;
            /** Source Revision */
            source_revision: number;
            /** Source Title */
            source_title: string;
            /** Target */
            target: string;
        };
        /** CopyWrite */
        CopyWrite: {
            /**
             * Purpose
             * @default target
             * @enum {string}
             */
            purpose: "target" | "short" | "long" | "translation" | "general";
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Source Revision */
            source_revision: number;
            /**
             * Target
             * @default
             */
            target: string;
            /** Title */
            title: string;
        };
        /** CurrentResumeWrite */
        CurrentResumeWrite: {
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
        };
        /** DocumentRead */
        DocumentRead: {
            /** Body */
            body: string;
            copy_context?: components["schemas"]["CopyContext"] | null;
            /** Created At */
            created_at: string;
            /** Evidence */
            evidence?: components["schemas"]["Evidence"][];
            /** Evidence Ids */
            evidence_ids?: string[];
            file_origin?: components["schemas"]["FileOrigin"] | null;
            /**
             * Generation Version
             * @default materials.v1
             */
            generation_version: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation";
            /**
             * Language
             * @default zh
             */
            language: string;
            mentor_context?: components["schemas"]["MentorContext"] | null;
            /** Missing Information */
            missing_information?: string[];
            /** Model */
            model?: string | null;
            /** Profile Hash */
            profile_hash?: string | null;
            /** Profile Revision */
            profile_revision?: number | null;
            /**
             * Requirements
             * @default
             */
            requirements: string;
            /** Reviewed */
            reviewed: boolean;
            /** Revision */
            revision: number;
            revision_context?: components["schemas"]["RevisionContext"] | null;
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
            /** Usage */
            usage?: {
                [key: string]: number;
            };
        };
        /** DocumentSummary */
        DocumentSummary: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation";
            /** Profile Revision */
            profile_revision?: number | null;
            /** Reviewed */
            reviewed: boolean;
            /** Revision */
            revision: number;
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
        };
        /** DocumentWrite */
        DocumentWrite: {
            /**
             * Body
             * @default
             */
            body: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation";
            /** Title */
            title: string;
        };
        /** EditWrite */
        EditWrite: {
            /** Body */
            body: string;
            /** Expected Revision */
            expected_revision: number;
            /**
             * Reviewed
             * @default false
             */
            reviewed: boolean;
            /** Title */
            title: string;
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
        /** FileOrigin */
        FileOrigin: {
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /** Filename */
            filename: string;
            /** Sha256 */
            sha256: string;
            /** Warning */
            warning?: string | null;
        };
        /** FileRead */
        FileRead: {
            /** Bytes */
            bytes: number;
            /** Created At */
            created_at: string;
            /**
             * Current Resume
             * @default false
             */
            current_resume: boolean;
            /** Filename */
            filename: string;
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
        };
        /** GenerateWrite */
        GenerateWrite: {
            /** Attachment Ids */
            attachment_ids?: string[];
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation";
            /**
             * Language
             * @default zh
             * @enum {string}
             */
            language: "zh" | "en";
            /** Profile Revision */
            profile_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Requirements
             * @default
             */
            requirements: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** MentorContext */
        MentorContext: {
            /** Candidate Index */
            candidate_index: number;
            /**
             * Discovery Id
             * Format: uuid
             */
            discovery_id: string;
            /** Mentor Name */
            mentor_name: string;
            /** Paper Ids */
            paper_ids: string[];
            /**
             * Preparation Id
             * Format: uuid
             */
            preparation_id: string;
            /** School */
            school: string;
            /** Source Refs */
            source_refs: string[];
            /**
             * Verification
             * @default user_attested
             * @constant
             */
            verification: "user_attested";
        };
        /** PackageEntry */
        PackageEntry: {
            /** Bytes */
            bytes: number;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Path */
            path: string;
            /** Profile Hash */
            profile_hash?: string | null;
            /** Profile Revision */
            profile_revision?: number | null;
            /** Reviewed */
            reviewed?: boolean | null;
            /** Revision */
            revision?: number | null;
            /** Sha256 */
            sha256: string;
            /** Snapshot Path */
            snapshot_path?: string | null;
            /** Snapshot Sha256 */
            snapshot_sha256?: string | null;
            /**
             * Source
             * @enum {string}
             */
            source: "document" | "file";
            /** Title */
            title: string;
        };
        /** PackageItem */
        PackageItem: {
            /**
             * Format
             * @default pdf
             * @enum {string}
             */
            format: "md" | "txt" | "docx" | "pdf" | "pptx";
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Revision */
            revision?: number | null;
            /** Sha256 */
            sha256?: string | null;
            /**
             * Source
             * @enum {string}
             */
            source: "document" | "file";
        };
        /** PackageRead */
        PackageRead: {
            /** Bytes */
            bytes: number;
            /** Created At */
            created_at: string;
            /** Entries */
            entries: components["schemas"]["PackageEntry"][];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Schema Version
             * @default materials.package.v1
             * @constant
             */
            schema_version: "materials.package.v1";
            /** Sha256 */
            sha256: string;
            /** Target */
            target: string;
            /** Title */
            title: string;
            /**
             * User Confirmed Selection
             * @default true
             * @constant
             */
            user_confirmed_selection: true;
            /** Warnings */
            warnings: string[];
        };
        /** PackageWrite */
        PackageWrite: {
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            /** Items */
            items: components["schemas"]["PackageItem"][];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Target
             * @default
             */
            target: string;
            /** Title */
            title: string;
        };
        /** PdfPreview */
        PdfPreview: {
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /** Image */
            image: string;
            /** Page */
            page: number;
            /** Page Count */
            page_count: number;
            /** Revision */
            revision: number;
        };
        /** RevisionContext */
        RevisionContext: {
            /** Accepted Ids */
            accepted_ids: string[];
            /** Choice Revision */
            choice_revision: number;
            /** Manual Ids */
            manual_ids: string[];
            /**
             * Mode
             * @enum {string}
             */
            mode: "new_version" | "copy";
            /**
             * Review Id
             * Format: uuid
             */
            review_id: string;
            /**
             * Source Document Id
             * Format: uuid
             */
            source_document_id: string;
            /** Source Revision */
            source_revision: number;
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
    capabilities_web_api_materials_capabilities_get: {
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
    current_resume_web_api_materials_current_resume_get: {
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
                    "application/json": components["schemas"]["FileRead"] | null;
                };
            };
        };
    };
    mark_current_resume_web_api_materials_current_resume_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CurrentResumeWrite"];
            };
        };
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
    documents_web_api_materials_documents_get: {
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
                    "application/json": components["schemas"]["DocumentSummary"][];
                };
            };
        };
    };
    create_web_api_materials_documents_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DocumentWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocumentRead"];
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
    document_web_api_materials_documents__identifier__get: {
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
                    "application/json": components["schemas"]["DocumentRead"];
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
    delete_web_api_materials_documents__identifier__delete: {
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
    edit_web_api_materials_documents__identifier__patch: {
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
                "application/json": components["schemas"]["EditWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocumentRead"];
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
    copy_web_api_materials_documents__identifier__copies_post: {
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
                "application/json": components["schemas"]["CopyWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocumentRead"];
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
    export_web_api_materials_documents__identifier__export__format__get: {
        parameters: {
            query?: {
                revision?: number | null;
            };
            header?: never;
            path: {
                format: "md" | "txt" | "docx" | "pdf" | "pptx";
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
    preview_web_api_materials_documents__identifier__preview_get: {
        parameters: {
            query: {
                page?: number;
                revision: number;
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
                    "application/json": components["schemas"]["PdfPreview"];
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
    versions_web_api_materials_documents__identifier__versions_get: {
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
                    "application/json": components["schemas"]["DocumentSummary"][];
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
    version_web_api_materials_documents__identifier__versions__revision__get: {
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
                    "application/json": components["schemas"]["DocumentRead"];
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
    files_web_api_materials_files_get: {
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
                    "application/json": components["schemas"]["FileRead"][];
                };
            };
        };
    };
    upload_web_api_materials_files_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_web_api_materials_files_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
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
    delete_file_web_api_materials_files__identifier__delete: {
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
    download_file_web_api_materials_files__identifier__download_get: {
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
    generate_web_api_materials_generate_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GenerateWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DocumentRead"];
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
    package_list_web_api_materials_packages_get: {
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
                    "application/json": components["schemas"]["PackageRead"][];
                };
            };
        };
    };
    package_create_web_api_materials_packages_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PackageWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PackageRead"];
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
    package_read_web_api_materials_packages__identifier__get: {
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
                    "application/json": components["schemas"]["PackageRead"];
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
    package_delete_web_api_materials_packages__identifier__delete: {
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
    package_download_web_api_materials_packages__identifier__download_get: {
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
}
