import { array, callModelWithUsage, object, readInput, requestConfiguration, response, string } from '../resume-api.js';
import { portraitInstructions } from '../portrait-analysis.js';
const section = object({ analysis: string, evidence: array(string) });
const schema = object(Object.fromEntries(['background', 'strengths', 'goals', 'application_range', 'contact_strategy', 'uncertainties'].map(k => [k, section])));
export async function POST(req) {
    try {
        const input = await readInput(req, 200000);
        if (!input.student_profile || typeof input.student_profile !== 'object' || Array.isArray(input.student_profile))
            return response(400, { error: '请先填写个人背景与偏好。' });
        // Whitelist data; credentials never enter the model's context or output.
        const context = { student_profile: input.student_profile, matching_policy: input.matching_policy, completion: input.completion, evidence_gaps: input.evidence_gaps };
        const { result: analysis, model_usage } = await callModelWithUsage(portraitInstructions, [{ type: 'input_text', text: JSON.stringify(context) }], schema, requestConfiguration(req));
        if (Object.values(analysis).some((s) => !s.analysis.trim() || s.analysis.length > 3500 || s.evidence.length > 12 || s.evidence.some((x) => x.length > 1000)))
            throw Error('画像内容不完整，请重新生成。');
        return response(200, { analysis, model_usage, framework_version: 'admissions-portrait.v1.1', generated_at: new Date().toISOString(), admissions_data_verified: false });
    }
    catch (e) {
        return response(503, { error: e instanceof Error ? e.message : '画像生成暂时不可用，请稍后重试。' });
    }
}
