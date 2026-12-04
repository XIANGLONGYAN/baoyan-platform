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
        /** Edit File */
        patch: operations["edit_file_web_api_materials_files__identifier__patch"];
        trace?: never;
    };
    "/web-api/materials/files/{identifier}/confirm-recognition": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm Certificate */
        post: operations["confirm_certificate_web_api_materials_files__identifier__confirm_recognition_post"];
        delete?: never;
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
    "/web-api/materials/files/{identifier}/recognitions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Recognitions */
        get: operations["recognitions_web_api_materials_files__identifier__recognitions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/{identifier}/recognitions/{request_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Recognition */
        get: operations["recognition_web_api_materials_files__identifier__recognitions__request_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/{identifier}/recognize": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Extract Certificate */
        post: operations["extract_certificate_web_api_materials_files__identifier__recognize_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/{identifier}/thumbnail": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** File Thumbnail */
        get: operations["file_thumbnail_web_api_materials_files__identifier__thumbnail_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/folders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Folders */
        get: operations["folders_web_api_materials_files_folders_get"];
        put?: never;
        /** Create Folder */
        post: operations["create_folder_web_api_materials_files_folders_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/files/folders/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Folder */
        delete: operations["delete_folder_web_api_materials_files_folders__identifier__delete"];
        options?: never;
        head?: never;
        /** Rename Folder */
        patch: operations["rename_folder_web_api_materials_files_folders__identifier__patch"];
        trace?: never;
    };
    "/web-api/materials/folders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Folders */
        get: operations["folders_web_api_materials_folders_get"];
        put?: never;
        /** Create Folder */
        post: operations["create_folder_web_api_materials_folders_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/folders/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Folder */
        delete: operations["delete_folder_web_api_materials_folders__identifier__delete"];
        options?: never;
        head?: never;
        /** Rename Folder */
        patch: operations["rename_folder_web_api_materials_folders__identifier__patch"];
        trace?: never;
    };
    "/web-api/materials/folders/{identifier}/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Items */
        get: operations["items_web_api_materials_folders__identifier__items_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/forms/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Save Form */
        put: operations["save_form_web_api_materials_forms__identifier__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/forms/analyze": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Analyze Form */
        post: operations["analyze_form_web_api_materials_forms_analyze_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/forms/revise": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revise Form */
        post: operations["revise_form_web_api_materials_forms_revise_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/forms/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Application Templates */
        get: operations["application_templates_web_api_materials_forms_templates_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/forms/upload": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Upload Form */
        post: operations["upload_form_web_api_materials_forms_upload_post"];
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
    "/web-api/materials/ppt": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create */
        post: operations["create_web_api_materials_ppt_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/ppt/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Save */
        put: operations["save_web_api_materials_ppt__identifier__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/ppt/from-profile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** From Profile */
        post: operations["from_profile_web_api_materials_ppt_from_profile_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/ppt/render": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Render */
        post: operations["render_web_api_materials_ppt_render_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/ppt/revise": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revise */
        post: operations["revise_web_api_materials_ppt_revise_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/ppt/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Templates */
        get: operations["templates_web_api_materials_ppt_templates_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/ppt/templates/{template}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preview */
        get: operations["preview_web_api_materials_ppt_templates__template__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create */
        post: operations["create_web_api_materials_resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Save */
        put: operations["save_web_api_materials_resume__identifier__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume/extract": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Extract */
        post: operations["extract_web_api_materials_resume_extract_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume/from-profile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** From Profile */
        post: operations["from_profile_web_api_materials_resume_from_profile_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume/render": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Render */
        post: operations["render_web_api_materials_resume_render_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Review */
        post: operations["review_web_api_materials_resume_review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/resume/revise": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revise */
        post: operations["revise_web_api_materials_resume_revise_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/smart": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create */
        post: operations["create_web_api_materials_smart_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/smart/{identifier}/structure": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Structure */
        post: operations["structure_web_api_materials_smart__identifier__structure_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/smart/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Review */
        post: operations["review_web_api_materials_smart_review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/smart/revise": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revise */
        post: operations["revise_web_api_materials_smart_revise_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/applications/{identifier}/exports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Exports */
        get: operations["exports_web_api_materials_submission_applications__identifier__exports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/applications/{identifier}/plans": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Plan */
        post: operations["plan_web_api_materials_submission_applications__identifier__plans_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/applications/{identifier}/requirements": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Requirements */
        post: operations["requirements_web_api_materials_submission_applications__identifier__requirements_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/documents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Package */
        post: operations["create_package_web_api_materials_submission_documents_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/documents/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Edit Package */
        put: operations["edit_package_web_api_materials_submission_documents__identifier__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/documents/{identifier}/copies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Copy */
        post: operations["copy_web_api_materials_submission_documents__identifier__copies_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/exports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Export */
        post: operations["export_web_api_materials_submission_exports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/exports/{identifier}/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Download */
        get: operations["download_web_api_materials_submission_exports__identifier__download_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/links": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Link Material */
        post: operations["link_material_web_api_materials_submission_links_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/plans": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** General Plan */
        post: operations["general_plan_web_api_materials_submission_plans_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/submission/plans/{identifier}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Read Plan */
        get: operations["read_plan_web_api_materials_submission_plans__identifier__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/template-library": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Library */
        get: operations["library_web_api_materials_template_library_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/template-library/{identifier}/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Download */
        get: operations["download_web_api_materials_template_library__identifier__download_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/template-library/{identifier}/images/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Image */
        get: operations["image_web_api_materials_template_library__identifier__images__name__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Templates */
        get: operations["templates_web_api_materials_templates_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/materials/templates/{template}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preview Template */
        get: operations["preview_template_web_api_materials_templates__template__preview_get"];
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
        /** AnalyzeWrite */
        AnalyzeWrite: {
            /** Application Id */
            application_id?: string | null;
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /** Item Id */
            item_id?: string | null;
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
        /** AssistRead */
        AssistRead: {
            /** Changes */
            changes: components["schemas"]["Change"][];
            content: components["schemas"]["ResumeContent"];
            /** Dropped */
            dropped?: components["schemas"]["Dropped"][];
            /** Issues */
            issues?: components["schemas"]["Issue"][];
            /**
             * Summary
             * @default
             */
            summary: string;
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
        /** Evidence */
        baoyan__modules__profile_intake__context__Evidence: {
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
        /** Evidence */
        baoyan__modules__profile_intake__schemas__Evidence: {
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
        /** Basic */
        Basic: {
            /** Application Progress */
            application_progress?: string[];
            /**
             * Birth Date
             * @default
             */
            birth_date: string;
            /**
             * Email
             * @default
             */
            email: string;
            /** Entry Year */
            entry_year?: number | null;
            /**
             * Ethnicity
             * @default
             */
            ethnicity: string;
            /** Form Fields */
            form_fields?: {
                [key: string]: string;
            };
            /**
             * Gender
             * @default
             */
            gender: string;
            /**
             * Id Number
             * @default
             */
            id_number: string;
            /**
             * Name
             * @default
             */
            name: string;
            /**
             * Phone
             * @default
             */
            phone: string;
            /**
             * Political Status
             * @default
             */
            political_status: string;
            /**
             * Qualification
             * @default
             */
            qualification: string;
            /**
             * Undergraduate End
             * @default
             */
            undergraduate_end: string;
            /**
             * Undergraduate Start
             * @default
             */
            undergraduate_start: string;
        };
        /** Basics */
        Basics: {
            /**
             * Email
             * @default
             */
            email: string;
            /** Extra Lines */
            extra_lines?: string[];
            /**
             * Intent
             * @default
             */
            intent: string;
            /**
             * Name
             * @default
             */
            name: string;
            /**
             * Phone
             * @default
             */
            phone: string;
        };
        /** Body_upload_form_web_api_materials_forms_upload_post */
        Body_upload_form_web_api_materials_forms_upload_post: {
            /** File */
            file: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** Body_upload_web_api_materials_files_post */
        Body_upload_web_api_materials_files_post: {
            /** Category */
            category?: ("award_certificate" | "transcript" | "language_score" | "resume" | "other") | null;
            /**
             * Current Resume
             * @default false
             */
            current_resume: boolean;
            /** File */
            file: string;
            /** Folder Id */
            folder_id?: string | null;
            /** Request Id */
            request_id?: string | null;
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
        /** CertificateConfirm */
        CertificateConfirm: {
            /** Confirmed */
            confirmed: boolean;
            /** Expected Revision */
            expected_revision: number;
            /** Item Index */
            item_index: number;
            /**
             * Recognition Id
             * Format: uuid
             */
            recognition_id: string;
            record?: components["schemas"]["ResumeRecord"] | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /**
         * Change
         * @description One unit the user adopts or rejects. `id`: basics | order | section:<id> | entry:<id> | order:<section id>.
         */
        Change: {
            /** Entry Id */
            entry_id?: string | null;
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Lines */
            lines: components["schemas"]["DiffLine"][];
            /**
             * Op
             * @enum {string}
             */
            op: "update" | "add" | "remove" | "order";
            /** Section Id */
            section_id?: string | null;
            /**
             * Target
             * @enum {string}
             */
            target: "basics" | "section" | "entry";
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
        /** DiffLine */
        DiffLine: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "removed" | "added";
            /** Text */
            text: string;
        };
        /** DocumentRead */
        DocumentRead: {
            /** Application Id */
            application_id?: string | null;
            /** Body */
            body: string;
            content?: components["schemas"]["ResumeContent"] | null;
            copy_context?: components["schemas"]["CopyContext"] | null;
            /** Created At */
            created_at: string;
            /** Evidence */
            evidence?: components["schemas"]["baoyan__modules__profile_intake__context__Evidence"][];
            /** Evidence Ids */
            evidence_ids?: string[];
            file_origin?: components["schemas"]["FileOrigin"] | null;
            /** Folder Id */
            folder_id?: string | null;
            form?: components["schemas"]["FormContent"] | null;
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
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package";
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
            ppt_content?: components["schemas"]["PptContent"] | null;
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
            /** Submission Plan Id */
            submission_plan_id?: string | null;
            /** Template */
            template?: string | null;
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
            /** Application Id */
            application_id?: string | null;
            /** Folder Id */
            folder_id?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package";
            /** Profile Revision */
            profile_revision?: number | null;
            /** Reviewed */
            reviewed: boolean;
            /** Revision */
            revision: number;
            /** Template */
            template?: string | null;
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
            /** Folder Id */
            folder_id?: string | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package";
            /** Title */
            title: string;
        };
        /** Dropped */
        Dropped: {
            /** Label */
            label: string;
            /** Reason */
            reason: string;
        };
        /** EditWrite */
        EditWrite: {
            /** Body */
            body?: string | null;
            /** Expected Revision */
            expected_revision: number;
            /** Folder Id */
            folder_id?: string | null;
            /** Reviewed */
            reviewed?: boolean | null;
            /** Title */
            title?: string | null;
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
        /** Entry */
        Entry: {
            /** Bullets */
            bullets?: string[];
            /**
             * End
             * @default
             */
            end: string;
            /** Id */
            id: string;
            /**
             * Meta
             * @default
             */
            meta: string;
            /** Pairs */
            pairs?: components["schemas"]["Pair"][];
            /**
             * Start
             * @default
             */
            start: string;
            /**
             * Subtitle
             * @default
             */
            subtitle: string;
            /**
             * Title
             * @default
             */
            title: string;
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
        /** ExtractRead */
        ExtractRead: {
            content: components["schemas"]["ResumeContent"];
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /** Filename */
            filename: string;
            /** Missing Information */
            missing_information: string[];
            /** Model */
            model: string;
            /** Sha256 */
            sha256: string;
            /** Usage */
            usage?: {
                [key: string]: number;
            };
        };
        /** ExtractWrite */
        ExtractWrite: {
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** FieldValue */
        FieldValue: {
            /** Id */
            id: string;
            /** Value */
            value: string;
        };
        /** FileEdit */
        FileEdit: {
            /** Category */
            category?: ("award_certificate" | "transcript" | "language_score" | "resume" | "other") | null;
            /** Filename */
            filename?: string | null;
            /** Folder Id */
            folder_id?: string | null;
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
        /** FolderCreate */
        FolderCreate: {
            /** Name */
            name: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id?: string;
        };
        /** FolderItem */
        FolderItem: {
            /** Bytes */
            bytes?: number | null;
            /** Filename */
            filename?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "document" | "file";
            /** Material Kind */
            material_kind?: ("resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package") | null;
            /** Media Type */
            media_type?: string | null;
            /** Reviewed */
            reviewed?: boolean | null;
            /** Revision */
            revision?: number | null;
            /** Title */
            title: string;
            /** Updated At */
            updated_at: string;
        };
        /** FolderRead */
        FolderRead: {
            /** Created At */
            created_at: string;
            /**
             * File Count
             * @default 0
             */
            file_count: number;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Item Count
             * @default 0
             */
            item_count: number;
            /**
             * Kind
             * @enum {string}
             */
            kind: "system" | "custom";
            /** Name */
            name: string;
            /** Sort Order */
            sort_order: number;
            /** System Key */
            system_key?: ("documents" | "award_certificate" | "transcript" | "language_score" | "resume" | "other") | null;
        };
        /** FolderWrite */
        FolderWrite: {
            /** Name */
            name: string;
        };
        /** FormContent */
        FormContent: {
            /** Application Id */
            application_id?: string | null;
            /** Fields */
            fields: components["schemas"]["FormField"][];
            /**
             * Format
             * @enum {string}
             */
            format: "docx" | "pdf";
            /** Item Id */
            item_id?: string | null;
            /** Output File Id */
            output_file_id?: string | null;
            /** Photo File Id */
            photo_file_id?: string | null;
            /** Tables */
            tables?: components["schemas"]["PreviewTable"][];
            /**
             * Template File Id
             * Format: uuid
             */
            template_file_id: string;
        };
        /** FormField */
        FormField: {
            /** Id */
            id: string;
            /**
             * Kind
             * @default short
             * @enum {string}
             */
            kind: "short" | "long" | "photo";
            /** Label */
            label: string;
            /**
             * Limit Unit
             * @default characters
             * @enum {string}
             */
            limit_unit: "characters" | "words";
            /**
             * Manual
             * @default false
             */
            manual: boolean;
            /**
             * Max Length
             * @default 6000
             */
            max_length: number;
            /**
             * Min Length
             * @default 0
             */
            min_length: number;
            /** Options */
            options?: string[];
            /** Pdf States */
            pdf_states?: {
                [key: string]: string;
            };
            /** Placeholder */
            placeholder?: string | null;
            position: components["schemas"]["Position"];
            /** Profile Field */
            profile_field?: string | null;
            /**
             * Source
             * @default missing
             * @enum {string}
             */
            source: "profile" | "ai" | "missing";
            /**
             * Value
             * @default
             */
            value: string;
        };
        /** FormRevise */
        FormRevise: {
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /** Field Id */
            field_id: string;
            /** Instruction */
            instruction: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Value
             * @default
             */
            value: string;
        };
        /** FormRevised */
        FormRevised: {
            /** Dropped */
            dropped?: string[];
            /**
             * Summary
             * @default
             */
            summary: string;
            /** Value */
            value: string;
        };
        /** FormSave */
        FormSave: {
            /** Ai Field Ids */
            ai_field_ids?: string[];
            /** Expected Profile Revision */
            expected_profile_revision: number;
            /** Expected Revision */
            expected_revision: number;
            /** Photo File Id */
            photo_file_id?: string | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Title */
            title: string;
            /** Values */
            values: components["schemas"]["FieldValue"][];
        };
        /** GenerateWrite */
        GenerateWrite: {
            /** Attachment Ids */
            attachment_ids?: string[];
            /** Folder Id */
            folder_id?: string | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume" | "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "presentation" | "custom" | "application_form" | "submission_package";
            /**
             * Language
             * @default zh
             * @enum {string}
             */
            language: "zh" | "en";
            /** Profile Revision */
            profile_revision?: number | null;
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
            /** Bullet */
            bullet?: number | null;
            /** Change Id */
            change_id?: string | null;
            /** Entry Id */
            entry_id?: string | null;
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Problem */
            problem: string;
            /** Section Id */
            section_id?: string | null;
        };
        /** License */
        License: {
            /**
             * File
             * @default
             */
            file: string;
            /** Name */
            name: string;
            /**
             * Source
             * @default
             */
            source: string;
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
        /** MaterialLinkWrite */
        MaterialLinkWrite: {
            /**
             * Application Id
             * Format: uuid
             */
            application_id: string;
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /** Item Id */
            item_id?: string | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Revision */
            revision: number;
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
        /** MentorContext */
        MentorContext: {
            /** Candidate Index */
            candidate_index?: number | null;
            /** Discovery Id */
            discovery_id?: string | null;
            /** Intent Id */
            intent_id?: string | null;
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
        /** Pair */
        Pair: {
            /**
             * Label
             * @default
             */
            label: string;
            /**
             * Value
             * @default
             */
            value: string;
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
        /** Position */
        Position: {
            /** Column */
            column?: number | null;
            /** Page */
            page?: number | null;
            /** Paragraph */
            paragraph?: number | null;
            /** Pdf Field */
            pdf_field?: string | null;
            /** Row */
            row?: number | null;
            /** Table */
            table?: number | null;
        };
        /** PptAssisted */
        PptAssisted: {
            /** Missing Information */
            missing_information?: string[];
            slide: components["schemas"]["Slide"];
        };
        /** PptContent */
        PptContent: {
            /** Slides */
            slides: components["schemas"]["Slide"][];
        };
        /** PptCreate */
        PptCreate: {
            /** Application Id */
            application_id?: string | null;
            content?: components["schemas"]["PptContent"] | null;
            /** Item Id */
            item_id?: string | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Template
             * @default ppt-classic
             */
            template: string;
            /**
             * Title
             * @default PPT
             */
            title: string;
        };
        /** PptGenerate */
        PptGenerate: {
            /** Application Id */
            application_id?: string | null;
            content?: components["schemas"]["PptContent"] | null;
            /**
             * Duration
             * @default 5
             * @enum {integer}
             */
            duration: 3 | 5 | 8;
            /** Item Id */
            item_id?: string | null;
            /**
             * Purpose
             * @default 面试自我介绍
             * @enum {string}
             */
            purpose: "面试自我介绍" | "科研汇报" | "其他";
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
            /**
             * Template
             * @default ppt-classic
             */
            template: string;
            /**
             * Title
             * @default PPT
             */
            title: string;
        };
        /** PptRender */
        PptRender: {
            content: components["schemas"]["PptContent"];
            /**
             * Page
             * @default 1
             */
            page: number;
            /**
             * Template
             * @default ppt-classic
             */
            template: string;
            /**
             * Width
             * @default 1280
             */
            width: number;
        };
        /** PptRendered */
        PptRendered: {
            /** Height */
            height: number;
            /** Image */
            image: string;
            /** Missing Glyphs */
            missing_glyphs: string[];
            /** Page */
            page: number;
            /** Page Count */
            page_count: number;
            /** Template */
            template: string;
            /** Width */
            width: number;
        };
        /** PptRevise */
        PptRevise: {
            content: components["schemas"]["PptContent"];
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /** Instruction */
            instruction: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Slide Id */
            slide_id: string;
        };
        /** PptSave */
        PptSave: {
            content: components["schemas"]["PptContent"];
            /** Expected Revision */
            expected_revision: number;
            /** Template */
            template: string;
            /** Title */
            title: string;
        };
        /** PptTemplate */
        PptTemplate: {
            /** Id */
            id: string;
            /**
             * Kind
             * @default presentation
             * @constant
             */
            kind: "presentation";
            /** Name */
            name: string;
            /** Preview Url */
            preview_url: string;
        };
        /** PreviewCell */
        PreviewCell: {
            /**
             * Colspan
             * @default 1
             */
            colspan: number;
            /** Column */
            column: number;
            /** Field Id */
            field_id?: string | null;
            /** Row */
            row: number;
            /**
             * Rowspan
             * @default 1
             */
            rowspan: number;
            /** Text */
            text: string;
        };
        /** PreviewTable */
        PreviewTable: {
            /** Cells */
            cells: components["schemas"]["PreviewCell"][];
            /** Columns */
            columns: number;
            /** Rows */
            rows: number;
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
        /** ProfileDraftWrite */
        ProfileDraftWrite: {
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Template
             * @default classic
             */
            template: string;
            /** Title */
            title?: string | null;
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
            basic?: components["schemas"]["Basic"] | null;
            /**
             * Contract Version
             * @default profile-intake.v1
             * @constant
             */
            contract_version: "profile-intake.v1";
            /** Created At */
            created_at: string;
            /** Evidence */
            evidence: components["schemas"]["baoyan__modules__profile_intake__schemas__Evidence"][];
            /** Gaps */
            gaps: string[];
            /**
             * Model Requests
             * @default 0
             * @constant
             */
            model_requests: 0;
            /** Original Profile */
            original_profile?: {
                [key: string]: unknown;
            } | null;
            /** Profile Hash */
            profile_hash: string;
            /** Profile Revision */
            profile_revision: number;
            /** Questionnaire State */
            questionnaire_state?: {
                [key: string]: unknown;
            } | null;
            /** Resume Records */
            resume_records?: components["schemas"]["ResumeRecord"][] | null;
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
        /** RecognitionRead */
        RecognitionRead: {
            /** Consented At */
            consented_at?: string | null;
            /**
             * File Id
             * Format: uuid
             */
            file_id: string;
            /** Items */
            items: components["schemas"]["Suggestion"][];
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Requires Confirmation
             * @default true
             */
            requires_confirmation: boolean;
            /** Sha256 */
            sha256: string;
        };
        /** RecognitionWrite */
        RecognitionWrite: {
            /**
             * Image Consent
             * @default false
             */
            image_consent: boolean;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** RenderRead */
        RenderRead: {
            /** Height */
            height: number;
            /** Image */
            image: string;
            /** Missing Glyphs */
            missing_glyphs: string[];
            /** Page */
            page: number;
            /** Page Count */
            page_count: number;
            /** Template */
            template: string;
            /** Width */
            width: number;
        };
        /**
         * RenderWrite
         * @description Unsaved content, rendered as the editor types.
         */
        RenderWrite: {
            content: components["schemas"]["ResumeContent"];
            /**
             * Page
             * @default 1
             */
            page: number;
            /**
             * Template
             * @default classic
             */
            template: string;
            /**
             * Width
             * @default 1240
             */
            width: number;
        };
        /** RequirementsWrite */
        RequirementsWrite: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Text */
            text: string;
        };
        /** ResumeContent */
        ResumeContent: {
            basics?: components["schemas"]["Basics"];
            /** Sections */
            sections?: components["schemas"]["Section"][];
        };
        /** ResumeCreate */
        ResumeCreate: {
            content?: components["schemas"]["ResumeContent"] | null;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Source File Id */
            source_file_id?: string | null;
            /**
             * Template
             * @default classic
             */
            template: string;
            /**
             * Title
             * @default 简历
             */
            title: string;
        };
        /** ResumeRecord */
        ResumeRecord: {
            /**
             * Category
             * @enum {string}
             */
            category: "education" | "language" | "research" | "project" | "publication" | "competition" | "honor" | "skill" | "internship" | "student_work";
            /** Description */
            description?: string[];
            /** Details */
            details?: {
                [key: string]: unknown;
            };
            /**
             * End Month
             * @default
             */
            end_month: string;
            /**
             * Featured
             * @default false
             */
            featured: boolean;
            /**
             * Featured Order
             * @default 0
             */
            featured_order: number;
            /** File Ids */
            file_ids?: string[];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Level
             * @default
             */
            level: string;
            /** Name */
            name: string;
            /**
             * Organization
             * @default
             */
            organization: string;
            /**
             * Role
             * @default
             */
            role: string;
            /**
             * Source Key
             * @default
             */
            source_key: string;
            /** Source Section */
            source_section?: ("background" | "english" | "experience" | "skills") | null;
            /**
             * Start Month
             * @default
             */
            start_month: string;
        };
        /** ResumeSave */
        ResumeSave: {
            content: components["schemas"]["ResumeContent"];
            /** Expected Revision */
            expected_revision: number;
            /**
             * Reviewed
             * @default false
             */
            reviewed: boolean;
            /** Template */
            template: string;
            /** Title */
            title: string;
        };
        /** ReviewWrite */
        ReviewWrite: {
            /** Application Id */
            application_id?: string | null;
            content: components["schemas"]["ResumeContent"];
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** ReviseWrite */
        ReviseWrite: {
            content: components["schemas"]["ResumeContent"];
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /** Instruction */
            instruction: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Section Id */
            section_id?: string | null;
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
        /** Section */
        Section: {
            /** Entries */
            entries?: components["schemas"]["Entry"][];
            /** Id */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "education" | "research" | "projects" | "publications" | "awards" | "skills" | "custom";
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** Slide */
        Slide: {
            /** Bullets */
            bullets?: string[];
            /** Id */
            id?: string;
            /**
             * Layout
             * @default bullets
             * @enum {string}
             */
            layout: "cover" | "agenda" | "section" | "bullets" | "two_column" | "timeline" | "closing";
            /**
             * Notes
             * @default
             */
            notes: string;
            /**
             * Title
             * @default
             */
            title: string;
        };
        /** SmartAssistRead */
        SmartAssistRead: {
            /** Changes */
            changes: components["schemas"]["SmartChange"][];
            /** Dropped */
            dropped: string[];
            /** Issues */
            issues: string[];
            /** Summary */
            summary: string;
        };
        /** SmartAssistWrite */
        SmartAssistWrite: {
            /** Application Id */
            application_id?: string | null;
            /** Body */
            body: string;
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
            /**
             * Instruction
             * @default
             */
            instruction: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** SmartChange */
        SmartChange: {
            /** After */
            after: string;
            /** Before */
            before: string;
            /** End */
            end: number;
            /** Id */
            id: string;
            /** Start */
            start: number;
        };
        /** SmartCreateWrite */
        SmartCreateWrite: {
            /** Application Id */
            application_id?: string | null;
            /**
             * Blank
             * @default false
             */
            blank: boolean;
            /** Item Id */
            item_id?: string | null;
            /**
             * Kind
             * @default custom
             * @enum {string}
             */
            kind: "statement" | "introduction" | "research_plan" | "outreach" | "recommender_brief" | "custom";
            /**
             * Language
             * @default zh
             * @enum {string}
             */
            language: "zh" | "en";
            /** Profile Revision */
            profile_revision?: number | null;
            /** Prompt */
            prompt: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Use Profile
             * @default true
             */
            use_profile: boolean;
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
        /** SubmissionCopyWrite */
        SubmissionCopyWrite: {
            /**
             * Application Id
             * Format: uuid
             */
            application_id: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /** Source Revision */
            source_revision: number;
            /** Title */
            title: string;
        };
        /** SubmissionDocumentWrite */
        SubmissionDocumentWrite: {
            /** Entries */
            entries?: components["schemas"]["SubmissionSelection"][] | null;
            /** Expected Revision */
            expected_revision?: number | null;
            /** Format */
            format?: ("pdf" | "zip") | null;
            /**
             * Plan Id
             * Format: uuid
             */
            plan_id: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
            /**
             * Title
             * @default 提交文件包
             */
            title: string;
        };
        /** SubmissionExportRead */
        SubmissionExportRead: {
            /** Application Id */
            application_id?: string | null;
            /** Bytes */
            bytes: number;
            /** Created At */
            created_at: string;
            /** Filename */
            filename: string;
            /**
             * Format
             * @enum {string}
             */
            format: "pdf" | "zip";
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Included */
            included: string[];
            /** Missing */
            missing: string[];
            /**
             * Plan Id
             * Format: uuid
             */
            plan_id: string;
            /** Sha256 */
            sha256: string;
        };
        /** SubmissionExportWrite */
        SubmissionExportWrite: {
            /** Format */
            format?: ("pdf" | "zip") | null;
            /** Max Bytes */
            max_bytes?: number | null;
            /**
             * Plan Id
             * Format: uuid
             */
            plan_id: string;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
        };
        /** SubmissionPlanRead */
        SubmissionPlanRead: {
            /** Application Id */
            application_id?: string | null;
            /**
             * Application Revision
             * @default 0
             */
            application_revision: number;
            /** Created At */
            created_at: string;
            /** Entries */
            entries: components["schemas"]["SubmissionSelection"][];
            /** File Hashes */
            file_hashes?: {
                [key: string]: string;
            };
            /**
             * Format
             * @default zip
             * @enum {string}
             */
            format: "pdf" | "zip";
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Max Bytes
             * @default 20971520
             */
            max_bytes: number;
            /** Missing */
            missing?: string[];
            /** Profile Revision */
            profile_revision?: number | null;
            /** Requirements */
            requirements: string;
        };
        /** SubmissionPlanWrite */
        SubmissionPlanWrite: {
            /** Application Id */
            application_id?: string | null;
            /**
             * Instruction
             * @default
             */
            instruction: string;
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
        /** SubmissionSelection */
        SubmissionSelection: {
            /**
             * Format
             * @default pdf
             * @enum {string}
             */
            format: "pdf" | "docx" | "pptx" | "original";
            /** Id */
            id?: string | null;
            /** Name */
            name: string;
            /** Revision */
            revision?: number | null;
            /**
             * Source
             * @enum {string}
             */
            source: "document" | "file" | "awards_summary";
        };
        /** Suggestion */
        Suggestion: {
            /**
             * Confirmed
             * @default false
             */
            confirmed: boolean;
            /**
             * Level
             * @default
             */
            level: string;
            /** Name */
            name: string;
            /**
             * Organization
             * @default
             */
            organization: string;
            /**
             * Recipient
             * @default
             */
            recipient: string;
            /** Recipient Mismatch */
            recipient_mismatch: boolean;
            /**
             * Record Id
             * Format: uuid
             */
            record_id: string;
            /** Suggested Filename */
            suggested_filename: string;
            /**
             * Time
             * @default
             */
            time: string;
        };
        /** TemplateMeta */
        TemplateMeta: {
            /** Id */
            id: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "resume_docx" | "resume_latex" | "ppt";
            /**
             * Language
             * @enum {string}
             */
            language: "zh" | "en";
            license: components["schemas"]["License"];
            /** Name */
            name: string;
            /** Order */
            order: number;
            /** Pages */
            pages: number;
            /** Photo */
            photo: boolean;
            /** Tags */
            tags: string[];
        };
        /** TemplateRead */
        TemplateRead: {
            /** Id */
            id: string;
            /**
             * Kind
             * @default resume
             * @constant
             */
            kind: "resume";
            /** Name */
            name: string;
        };
        /** TextConvertWrite */
        TextConvertWrite: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Request Id
             * Format: uuid
             */
            request_id: string;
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
    edit_file_web_api_materials_files__identifier__patch: {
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
                "application/json": components["schemas"]["FileEdit"];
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
    confirm_certificate_web_api_materials_files__identifier__confirm_recognition_post: {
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
                "application/json": components["schemas"]["CertificateConfirm"];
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
    recognitions_web_api_materials_files__identifier__recognitions_get: {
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
                    "application/json": components["schemas"]["RecognitionRead"][];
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
    recognition_web_api_materials_files__identifier__recognitions__request_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                request_id: string;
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
                    "application/json": components["schemas"]["RecognitionRead"];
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
    extract_certificate_web_api_materials_files__identifier__recognize_post: {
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
                "application/json": components["schemas"]["RecognitionWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecognitionRead"];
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
    file_thumbnail_web_api_materials_files__identifier__thumbnail_get: {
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
    folders_web_api_materials_files_folders_get: {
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
                    "application/json": components["schemas"]["FolderRead"][];
                };
            };
        };
    };
    create_folder_web_api_materials_files_folders_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FolderCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FolderRead"];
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
    delete_folder_web_api_materials_files_folders__identifier__delete: {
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
    rename_folder_web_api_materials_files_folders__identifier__patch: {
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
                "application/json": components["schemas"]["FolderWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FolderRead"];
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
    folders_web_api_materials_folders_get: {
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
                    "application/json": components["schemas"]["FolderRead"][];
                };
            };
        };
    };
    create_folder_web_api_materials_folders_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FolderCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FolderRead"];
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
    delete_folder_web_api_materials_folders__identifier__delete: {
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
    rename_folder_web_api_materials_folders__identifier__patch: {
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
                "application/json": components["schemas"]["FolderWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FolderRead"];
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
    items_web_api_materials_folders__identifier__items_get: {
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
                    "application/json": components["schemas"]["FolderItem"][];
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
    save_form_web_api_materials_forms__identifier__put: {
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
                "application/json": components["schemas"]["FormSave"];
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
    analyze_form_web_api_materials_forms_analyze_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AnalyzeWrite"];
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
    revise_form_web_api_materials_forms_revise_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FormRevise"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FormRevised"];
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
    application_templates_web_api_materials_forms_templates_get: {
        parameters: {
            query?: {
                application_id?: string | null;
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
                    "application/json": components["schemas"]["FileRead"][];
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
    upload_form_web_api_materials_forms_upload_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_form_web_api_materials_forms_upload_post"];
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
    create_web_api_materials_ppt_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PptCreate"];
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
    save_web_api_materials_ppt__identifier__put: {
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
                "application/json": components["schemas"]["PptSave"];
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
    from_profile_web_api_materials_ppt_from_profile_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PptGenerate"];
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
    render_web_api_materials_ppt_render_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PptRender"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PptRendered"];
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
    revise_web_api_materials_ppt_revise_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PptRevise"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PptAssisted"];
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
    templates_web_api_materials_ppt_templates_get: {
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
                    "application/json": components["schemas"]["PptTemplate"][];
                };
            };
        };
    };
    preview_web_api_materials_ppt_templates__template__preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                template: string;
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
    create_web_api_materials_resume_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ResumeCreate"];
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
    save_web_api_materials_resume__identifier__put: {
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
                "application/json": components["schemas"]["ResumeSave"];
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
    extract_web_api_materials_resume_extract_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ExtractWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExtractRead"];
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
    from_profile_web_api_materials_resume_from_profile_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProfileDraftWrite"];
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
    render_web_api_materials_resume_render_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RenderWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RenderRead"];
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
    review_web_api_materials_resume_review_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReviewWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AssistRead"];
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
    revise_web_api_materials_resume_revise_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReviseWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AssistRead"];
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
    create_web_api_materials_smart_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SmartCreateWrite"];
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
    structure_web_api_materials_smart__identifier__structure_post: {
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
                "application/json": components["schemas"]["TextConvertWrite"];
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
    review_web_api_materials_smart_review_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SmartAssistWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SmartAssistRead"];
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
    revise_web_api_materials_smart_revise_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SmartAssistWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SmartAssistRead"];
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
    exports_web_api_materials_submission_applications__identifier__exports_get: {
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
                    "application/json": components["schemas"]["SubmissionExportRead"][];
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
    plan_web_api_materials_submission_applications__identifier__plans_post: {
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
                "application/json": components["schemas"]["SubmissionPlanWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SubmissionPlanRead"];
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
    requirements_web_api_materials_submission_applications__identifier__requirements_post: {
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
                "application/json": components["schemas"]["RequirementsWrite"];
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
    create_package_web_api_materials_submission_documents_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SubmissionDocumentWrite"];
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
    edit_package_web_api_materials_submission_documents__identifier__put: {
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
                "application/json": components["schemas"]["SubmissionDocumentWrite"];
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
    copy_web_api_materials_submission_documents__identifier__copies_post: {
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
                "application/json": components["schemas"]["SubmissionCopyWrite"];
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
    export_web_api_materials_submission_exports_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SubmissionExportWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SubmissionExportRead"];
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
    download_web_api_materials_submission_exports__identifier__download_get: {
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
    link_material_web_api_materials_submission_links_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MaterialLinkWrite"];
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
    general_plan_web_api_materials_submission_plans_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SubmissionPlanWrite"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SubmissionPlanRead"];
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
    read_plan_web_api_materials_submission_plans__identifier__get: {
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
                    "application/json": components["schemas"]["SubmissionPlanRead"];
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
    library_web_api_materials_template_library_get: {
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
                    "application/json": components["schemas"]["TemplateMeta"][];
                };
            };
        };
    };
    download_web_api_materials_template_library__identifier__download_get: {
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
    image_web_api_materials_template_library__identifier__images__name__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identifier: string;
                name: string;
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
    templates_web_api_materials_templates_get: {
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
                    "application/json": components["schemas"]["TemplateRead"][];
                };
            };
        };
    };
    preview_template_web_api_materials_templates__template__preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                template: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Page 1 of the fictional sample */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "image/png": unknown;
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
