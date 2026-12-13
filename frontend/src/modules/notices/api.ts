import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';
export type Notice = components['schemas']['Notice'];
export type Job = components['schemas']['Job'];
export type Criteria = components['schemas']['Criteria'];
export type Watch = components['schemas']['Watch'];
export type Adopt = components['schemas']['Adopt'];
export type WatchWrite = components['schemas']['WatchWrite'];
export type FollowState = components['schemas']['FollowState'];
export type FollowTarget = components['schemas']['FollowTarget'];
export type FollowWrite = components['schemas']['FollowWrite'];
export const following = () => request<FollowState>('/notices/following');
export const officialOptions = () => request<FollowTarget[]>('/notices/following/official-options');
export const saveFollowing = (body: FollowWrite) => request<FollowState>('/notices/following', { method: 'PUT', body: JSON.stringify(body) });
export const checkFollowing = () => request<FollowState>('/notices/following/check', { method: 'POST' });
export const followingFeed = () => request<components['schemas']['FollowFeed']>('/notices/following/feed');
export const phases = { summer_camp: '夏令营', pre_admission: '预推免', september: '九月推免', general: '推免招生', other: '其他通知' };
export const states: Record<Job['status'], string> = { queued: '排队中', running: '正在检查', succeeded: '已完成', partial: '本次未形成通知记录', failed: '未完成', interrupted: '已中断', cancelled: '已取消' };
export const stageNames: Record<string, string> = { queued: '等待后台', searching: '搜索官方来源', reading: '读取原文', extracting: '提取字段与核对引文', complete: '本次结果已保存', stopped: '任务已停止', interrupted: '任务已中断', cancelled: '任务已取消' };
export const active = (job?: Job) => job?.status === 'queued' || job?.status === 'running';
export const capabilities = () => request<components['schemas']['Capabilities']>('/notices/capabilities');
export const bulletins = (offset: number, unread: boolean) => request<components['schemas']['BulletinPage']>(`/notices/platform?offset=${offset}&unread_only=${unread}`);
export const publishBulletin = (body: components['schemas']['BulletinWrite']) => request<components['schemas']['Bulletin']>('/notices/platform', { method: 'POST', body: JSON.stringify(body) });
export const readBulletin = (id: string) => request<void>(`/notices/platform/${id}/read`, { method: 'POST' });
export const withdrawBulletin = (id: string) => request<void>(`/notices/platform/${id}`, { method: 'DELETE' });
export const start = (body: components['schemas']['Start']) => request<Job>('/notices/jobs', { method: 'POST', body: JSON.stringify(body) });
export const jobs = () => request<Job[]>('/notices/jobs');
export const job = (id: string) => request<Job>(`/notices/jobs/${id}`);
export const jobAction = (id: string, name: 'cancel' | 'resume') => request<Job>(`/notices/jobs/${id}/${name}`, { method: 'POST' });
export const jobSources = (id: string) => request<components['schemas']['Source'][]>(`/notices/jobs/${id}/sources`);
export const jobSource = (id: string, index: number) => request<components['schemas']['SourceSnapshot']>(`/notices/jobs/${id}/sources/${index}`);
export const records = (year: string, query: string, unknown: boolean, unread: boolean, offset: number, phase = '') => { const params = new URLSearchParams({ query, include_unknown: String(unknown), unread: String(unread), offset: String(offset), limit: '20' }); if (year) params.set('entry_year', year); if (phase) params.set('phase', phase); return request<components['schemas']['NoticePage']>(`/notices/records?${params}`); };
export const notice = (id: string) => request<Notice>(`/notices/records/${id}`);
export const versions = (id: string) => request<Notice[]>(`/notices/records/${id}/versions`);
export const source = (id: string, revision: number) => request<components['schemas']['SourceSnapshot']>(`/notices/records/${id}/source?revision=${revision}`);
export const markRead = (id: string) => request<void>(`/notices/records/${id}/read`, { method: 'POST' });
export const watches = () => request<Watch[]>('/notices/watches');
export const createWatch = (body: WatchWrite) => request<Watch>('/notices/watches', { method: 'POST', body: JSON.stringify(body) });
export const editWatch = (id: string, body: components['schemas']['WatchEdit']) => request<Watch>(`/notices/watches/${id}`, { method: 'PATCH', body: JSON.stringify(body) });
export const adopt = (id: string, body: Adopt) => request<components['schemas']['ProjectRead']>(`/notices/records/${id}/application`, { method: 'POST', body: JSON.stringify(body) });
export function message(error: unknown) {
 const code=error instanceof ApiError?error.code:typeof error==='string'?error:'';
 const followingMessages:Record<string,string>={FOLLOW_REVISION_CONFLICT:'关注设置已在其他页面修改，请刷新后重试。',FOLLOW_CHECK_ACTIVE:'关注院校正在检查，请等待本轮完成后修改设置。',FOLLOW_OWNER_INACTIVE:'账号当前无法执行后台检查。',FOLLOW_ACCOUNT_STATUS_UNAVAILABLE:'暂时无法验证账号状态。',FOLLOW_SOME_FAILED:'部分学院尚未完整读取，已保留上次成功检查时间，下次检查会重试。',FOLLOW_NO_SOURCES:'本次未读到官网正文，请补充学院官网通知栏目。',FOLLOW_CHECK_INCOMPLETE:'本次检查未完成，未推进成功检查时间。',TARGET_DEPARTMENT_MISMATCH:'页面中的学院与关注对象不符，已跳过，请核对学院全称及官网栏目。'};
 if (code === 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE') return '请重新选择可订阅的官网栏目。';
 if(followingMessages[code])return followingMessages[code];
 if(code==='MODEL_RATE_LIMITED')return '服务繁忙，请稍后再试。';
 const messages:Record<string,string>={MODEL_NOT_CONFIGURED:'搜索与模型服务尚未配置，请联系管理员。',MODEL_QUOTA_OR_AUTH:'搜索额度、认证或频率受限，请联系管理员。相关订阅会自动暂停。',MODEL_QUOTA:'模型额度受限，相关订阅会暂停，请联系管理员。',MODEL_UNAVAILABLE:'模型暂时未能完成整理，已读原文仍保留，可手动继续。',MODEL_INVALID_RESULT:'本次提取未通过格式检查，原文仍保留，可以手动继续。',NOTICE_NOT_RESUMABLE:'本任务已达尝试上限，请保留已有资料并重新查找。',NOTICE_LIMIT_REACHED:'正在检查的任务已达上限，请等待已有检查完成。',NOTICE_INTERRUPTED:'后台重启中断了本次检查，已读原文保留，可手动继续。',NOTICE_TIME_LIMIT:'本次检查达到时间上限，已读资料保留，可手动继续。',NOTICE_REVISION_CHANGED:'通知已有新版本，请关闭导入窗口、读取最新内容并重新核对。',NOTICE_REQUEST_CONFLICT:'请求编号已用于其他内容，请重新发起操作。',WATCH_REVISION_CONFLICT:'订阅已在其他地方更新，请刷新后再修改。',WATCH_LIMIT_REACHED:'最多保存5个订阅，请修改已有订阅的条件。',PROFILE_NOT_FOUND:'所选画像版本不存在，请重新选择。',QUEUE_UNAVAILABLE:'任务已保存，但后台暂时不可用，可稍后继续。',APPLICATION_IMPORT_FAILED:'本次未能转入申请，请先查看申请列表，避免重复创建。'};
 if(messages[code])return messages[code];
 if(warningNames[code])return warningNames[code];
 if(error instanceof ApiError){if(error.status===403)return'当前账号没有平台通知发布权限。';if(error.status===401)return'登录已过期，请重新登录。';if(error.status===404)return'未找到记录，请刷新列表。';if(error.status===422)return'请检查年份、学校数量、字段长度及确认选项。';}
 return '暂时无法完成请求，已有记录仍保留，请稍后再试。';
}
export const warningNames:Record<string,string>={SOURCE_TEXT_TRUNCATED:'原文较长，仅保存前段',ENTRY_YEAR_UNVERIFIED:'入学年份待核对',PUBLICATION_DATE_UNVERIFIED:'发布时间待核对',DEADLINE_QUOTE_UNVERIFIED:'截止原话未核实',DEADLINE_DATE_REQUIRES_REVIEW:'日期组合或截止含义待核对',DEADLINE_TIME_UNVERIFIED:'具体时分待核对',PAGE_BUDGET_LIMITED_COVERAGE:'本次只覆盖部分已发现页面',IDENTITY_EVIDENCE_INSUFFICIENT:'部分页面缺少通知身份依据',WEB_PAGE_UNAVAILABLE:'部分页面无法读取'};

export const changeNames:Record<string,string>={title:"标题",school:"院校或机构",department:"院系",phase:"招生阶段",entry_year:"入学年份",deadline_date:"截止日期",deadline_time:"截止时分",requirements:"申请要求"};

Object.assign(warningNames, {
 SEARCH_BUDGET_LIMITED_SCHOOLS:'搜索次数少于院校数量，部分院校尚未搜索', TARGET_SCHOOL_MISMATCH:'已排除与目标院校不符的通知',
 TARGET_DEPARTMENT_MISMATCH:'已排除学院不符或缺少学院原文依据的通知',
 OFFICIAL_DNS_FAILED:'官网域名解析失败', OFFICIAL_ADDRESS_BLOCKED:'官网地址解析到非公网，已停止读取',
 OFFICIAL_CONNECTION_FAILED:'官网连接超时或失败，备用通道也未取得正文', OFFICIAL_ACCESS_RESTRICTED:'官网限制访问或要求验证，请在浏览器核对',
 OFFICIAL_HTTP_ERROR:'官网返回错误状态，请检查链接是否失效', OFFICIAL_PAGE_TOO_LARGE:'网页或附件过大，请下载后分项读取',
 OFFICIAL_SCANNED_PDF:'附件是扫描版，请打开原文件核对', OFFICIAL_PDF_UNREADABLE:'PDF附件无法解析',
 OFFICIAL_CONTENT_UNAVAILABLE:'未取得有效正文，可能需要验证或网页渲染', OFFICIAL_REDIRECT_BLOCKED:'网页跳转到非允许的官方地址，已停止读取',
 OFFICIAL_REDIRECT_LIMIT:'网页跳转次数过多', OFFICIAL_FORMAT_UNSUPPORTED:'文件格式暂不支持'
});
