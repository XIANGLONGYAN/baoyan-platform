import { callModelWithUsage, object, readInput, requestConfiguration, response } from '../resume-api.js';
export async function POST(req) { try {
    await readInput(req, 2000);
    const config = requestConfiguration(req);
    if (!config.key)
        return response(400, { error: '智能服务暂未启用，请由问卷发起人配置。' });
    const { result, model_usage } = await callModelWithUsage('Respond with JSON {"connected":true}.', [{ type: 'input_text', text: 'Test connection.' }], object({ connected: { type: 'boolean' } }), config);
    if (!result.connected)
        throw Error('连接测试未通过，请重试。');
    return response(200, { connected: true, model: config.model, model_usage });
}
catch (e) {
    return response(503, { error: e instanceof Error ? e.message : '连接测试失败，请稍后重试。' });
} }
