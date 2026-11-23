// Generated from the actual Python API. Run npm run api:generate; do not edit.
export interface paths {
    "/web-api/daily-checkin": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Checkin */
        post: operations["checkin_web_api_daily_checkin_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/web-api/daily-checkin/today": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Today */
        get: operations["today_web_api_daily_checkin_today_get"];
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
        /** Activity */
        Activity: {
            /** Id */
            id: string;
            /** Reason */
            reason: string;
            /** Title */
            title: string;
        };
        /** Card */
        Card: {
            /** Bad */
            bad: components["schemas"]["Activity"][];
            /**
             * Checked At
             * Format: date-time
             */
            checked_at: string;
            /** Content Version */
            content_version: number;
            /** Fortune */
            fortune: string;
            /** Good */
            good: components["schemas"]["Activity"][];
            /** Message */
            message: string;
        };
        /** Today */
        Today: {
            card: components["schemas"]["Card"] | null;
            /**
             * Date
             * Format: date
             */
            date: string;
            /**
             * Next Reset At
             * Format: date-time
             */
            next_reset_at: string;
            /** Streak Days */
            streak_days: number;
            /** Total Days */
            total_days: number;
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
    checkin_web_api_daily_checkin_post: {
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
                    "application/json": components["schemas"]["Today"];
                };
            };
        };
    };
    today_web_api_daily_checkin_today_get: {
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
                    "application/json": components["schemas"]["Today"];
                };
            };
        };
    };
}
