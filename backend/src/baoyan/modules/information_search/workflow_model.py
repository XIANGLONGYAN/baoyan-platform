"""One bounded JSON call per stage; external text never becomes instructions."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import re
import time

from fastapi import HTTPException
from pydantic import ValidationError

from . import admission_evidence, mentor_answer
from .workflow_prompts import ADMISSION_GUIDANCE, PROMPTS, STANDALONE_ANSWER_STYLE


INPUT_LIMITS = {'interpret':10000,'queries':10000,'assess':32000,'compose':16000}
TOTAL_INPUT_LIMIT = 160000


ANSWER_STYLE = (
    '直接回答问题。把个人体验用“有学生提到”等短语放在对应观点前，不强调平台名称。'
    '引用与原文入口由页面显示，正文不重复网址，除非提问明确要求给出网址文本。'
    '没有证据的招生名额、职称等内容省略，不在结尾追加“以上是个人转述、未经逐一核实、'
    '不宜直接采信、建议联系前以官网为准”等整段套话。保留用户明确问及的具体证据缺口。'
)
MULTI_SOURCE_STYLE = (
    '\n多来源回答的第一条 answer_blocks 用一到两句给出最有用的结论，引用支撑它的原文。'
    '其他条目每条只写一个来源独有的要点并附该来源的 citations，避免重复概括。'
    '同一目标尽量按院校官网、小红书、微信公众号、知乎的顺序整理。'
    '页面根据原文分组，正文不写来源标题、编号、检索过程或上游助手名称。'
    '没有可用内容的来源直接省略，链接和标题不能代替正文证据。'
    '多个学校或目标分别回答，推荐导师时仍按每位导师一条。'
)
_EXPERIENCE_TAIL = re.compile(
    r'(?<=[。！？\n])\s*(?:这些|以上|上述)(?:内容|信息|评价|说法)?(?:均|都)?(?:是|为|属于)'
    r'(?:个人|学生|同学|网友)(?:整理的|分享的)?(?:体验性转述|经验转述|个人体验|经验分享|主观评价)'
    r'[，,](?:未经|未获)[^。！？\n]{0,16}(?:核实|核验)'
    r'(?:，其中(?:招生名额|头衔|职称|招生指标)[^。！？\n]{0,24}不宜直接采信)?'
    r'(?:，(?:联系前)?建议(?:再)?以(?:学院|学校)?官网(?:导师页)?(?:确认|为准))?[。.]?\s*$'
)
_CITATION_TAIL = re.compile(
    r'(?<=[。！？\n])\s*(?:原文|引用|具体)?(?:依据|出处|来源|链接)?(?:详见|见|参见)\s*'
    r'citations?(?:\s*(?:中|里)(?:列出|提供|引用|对应)?的?)?'
    r'(?:个人主页|原文|链接|引文|段落|列表|字段|\s)*[。.]?\s*$', re.I
)


# Remove only the stock attribution, not a particular missing fact or the
# contributor's actual observation that can appear in its middle.
_REPORT_NOTE = re.compile(
    r'(?:^|(?<=[。！？\n]))\s*(?:需要说明的是[：:，,]\s*)?'
    r'(?:以上|上述|这些)(?:内容|信息|评价)?(?:均|都)?(?:为|是)'
    r'(?:小红书(?:\s*点\s*点)?|点\s*点|diandian)(?:回答|答复|回复)的转述(?:与|和|及)索引'
    r'[，,]并非(?:院系|学院|学校)官网原文(?:或(?:两位|各位)?(?:老师|导师)本人的正式介绍)?'
    r'(?:[，,]请不要据此当作官方事实)?(?:[，,]也?不宜视作已独立核验)?'
    r'(?:[；;]其中(?P<review>“[^“”\n]{1,160}”属于(?:站内)?同学评价)[，,]是个人经验[，,]不代表普遍情况)?'
    r'。(?:若要据此做出选择[，,]建议再查阅学院官方导师页确认研究方向与招生情况。)?', re.I
)


def _remove_report_note(match):
    before = match.string[:match.start()]
    if before.count('"') % 2 or any(before.count(left) > before.count(right) for left, right in ('“”', '「」', '『』')):
        return match[0]
    return match['review'] + '。' if match['review'] else ''


def clean_answer_text(text):
    """Trim stock closing copy, never a quoted passage or a specific factual gap."""
    text = _CITATION_TAIL.sub('', text)
    text = _REPORT_NOTE.sub(_remove_report_note, text)
    text = _EXPERIENCE_TAIL.sub('', text)
    return re.sub(r'(^|[。！？\n])小红书上(?=有(?:学生|同学)提到)', r'\1', text)


_TRACKS = (
    re.compile(r'推免|保研|推荐免试|免试攻读'),
    re.compile(r'考研|统考|全国硕士研究生招生考试|统一考试'),
    re.compile(r'博士(?:招生|层次|研究生复试|申请|考核)|申请考核制|考博|直博'),
)
_EXCLUDED_TRACK = re.compile(
    r'(?:不适用(?:于)?|不涉及|不包括|不含|排除|并非|不是|不看|不考虑|不再看|不要)\s*'
    r'(?:本次|本校)?(?:推免|保研|推荐免试|统考|考研|博士|直博)'
)
_INCLUSIVE_RECOMMENDATION = re.compile(
    r'((?:(?:推荐免试|推免)(?:攻读)?|免试攻读)(?:硕士(?:学位)?)?(?:研究生|生))\s*[（(]\s*(?:含|包括)\s*直博生?\s*[）)]'
)
_ATTRIBUTION = (
    r'(?:学校|学院|院系|官网|招生办|校方|官方)(?:级)?(?:发布的|公布的|的)?'
    r'(?:要求|规定|文件|通知|公告|写明|明确|指出|说明)|'
    r'(?:复试|招生)?通知(?:原文|要求|规定|写明|说明|明确|指出|中)|'
    r'(?:[\u3400-\u9fff]{1,8}部分)?原文(?:如下|写道|写明|为|是|[：:])'
)
_ATTRIBUTION_PREFIX = re.compile(
    r'^(?:根据|据|按)?(?:' + _ATTRIBUTION + r'|复试通知|通知原文|公告原文)'
    r'(?:中)?(?:明确|写明|指出|规定|要求|原文|为)?[：:，,\s]*'
)
_RULE = re.compile(
    _ATTRIBUTION + r'|'
    r'文件(?:中|所|只|要求|规定|明确)|复试通知|须(?:以|在|用|由|提交)|'
    r'成绩(?:构成|计算|占|权重|[=＝])|评分(?:标准|公式|比例)|满分|'
    r'(?:分数线|复试线|入围线|及格线|总分|单科|初试|复试|笔试|面试|英语|外语|政治|专业课|成绩|考核)'
    r'[^。！？]{0,18}\d+(?:\.\d+)?\s*(?:分(?!钟)|[%％])|'
    r'(?:分数线|复试线|入围线|及格线|总分|单科)(?:为|是|不低于|达到|要求|[：:])?\s*\d+|'
    r'\d+(?:\.\d+)?\s*分(?=[，,、。；;！!？?“”\s以上以下及格]|$)|'
    r'(?:综合|科研|占比|权重).{0,20}\d\s*[%％]|'
    r'(?:复试|面试|综合|专业课|英语|外语|科研|考核|成绩|占比|权重).{0,20}必须'
)
_ANECDOTE = re.compile(r'(?:考生|同学|学长|学姐|学生)(?:经验|提到|表示|回忆|分享|反馈)|有(?:同学|学生|考生)|个人经历|亲历')
_OUTCOME = re.compile(
    r'(?:签(?:了|字|署|订|完)|双选表|双向选择|过线|入围|通过(?:复试|面试))[^，,。；;！？]{0,18}(?:录取|淘汰)|'
    r'(?:需|须|必须)[^，,。；;！？]{0,15}签(?:署|订)?双选表|'
    r'(?:即|便|就|直接|自动|视为|等于|相当于|确保|保证|代表|意味着)(?:被|能|可|是|获得)?(?:正式|预|拟)?录取|'
    r'(?:组内|各组|分组|末位|按比例|差额|直接|自动|一票|实行|采取|进行)(?:单独|分别)?淘汰|淘汰(?:制|率|比例)'
)
_NUMERIC = re.compile(r'\d+(?:\.\d+)?\s*(?:[%％]|分钟|分)')
_GAP = re.compile(
    r'^(?:官网|校方|学校|学院|原文|通知|官方|招生简章|这份材料)?'
    r'(?:未见|未列出|未提及|没有说明|尚未公布)[^，,；;：:“”]*[。！？]?$'
)
_STOCK_END = re.compile(
    r'^\s*(?:以上|上述|这些)(?:内容|建议)?(?:均|都)?(?:是|为|属于).{0,24}'
    r'(?:个人经历|个人经验|通用方法|通用建议|通用做法).{0,24}(?:非|不是|不代表)'
)


def _sentences(text):
    """Keep punctuation inside quoted excerpts together with the attribution."""
    start = 0
    for match in re.finditer(r'“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*"|[。！？\n]', text):
        if len(match[0]) > 1:
            # A quotation inside a parenthesis or clause can end with its own
            # stop. Never detach the closing bracket and the rest of the claim.
            if match[0][-2] not in '。！？' or re.match(
                r'[ \t]*[）)】\]，,。！？、；;：:]', text[match.end():]
            ):
                continue
        yield text[start:match.end()]
        start = match.end()
    yield text[start:]


def _admission_tracks(data, goal):
    question = _EXCLUDED_TRACK.sub('', data.get('question') or '')
    # A follow-up can change tracks while the inherited stage still names the
    # previous turn. A comparison, however, should respect its per-goal stage.
    last_request = re.split(r'改(?:成|为|看|查|问)|换(?:成|到|为)|(?:现在|这次)(?:只)?(?:看|查|问)', question)[-1]
    current = [t for t in _TRACKS if t.search(last_request)]
    if len(current) == 1:
        return current
    for field in (goal.get('stage'), question, goal.get('content'), goal.get('focus')):
        if isinstance(field, dict):
            if field.get('status') in ('missing', 'unrestricted', 'skipped'):
                continue
            field = field.get('value')
        scope = _EXCLUDED_TRACK.sub('', str(field or ''))
        if tracks := [t for t in _TRACKS if t.search(scope)]:
            return tracks
    return []


def changed_admission_track(question, previous, goal):
    current = _admission_tracks({'question': question}, goal)
    prior = _admission_tracks({'question': previous}, {})
    return len(current) == 1 and bool(prior) and prior != current


def conflicting_admission_track(text, question, goal):
    """Exclude a different track from direct excerpts when the question is unambiguous."""
    tracks = _admission_tracks({'question': question}, goal)
    if len(tracks) != 1:
        return False
    value = _EXCLUDED_TRACK.sub('', text)
    if tracks[0] == _TRACKS[0]:
        if '夏令营' in value and not _camp_requested(question, goal):
            return True
        # A general call may also admit direct PhD applicants. Only remove
        # this parenthetical qualifier, never a distinct PhD requirement.
        if not re.search(r'(?:只|仅)(?:看|招|限|要|找)?硕士|(?:不含|不包括|排除|不看|不要|不考虑)直博', question):
            value = _INCLUSIVE_RECOMMENDATION.sub(r'\1', value)
    return any(t.search(value) for t in _TRACKS if t != tracks[0])


def names_requested_track(text, question, goal):
    tracks = _admission_tracks({'question': question}, goal)
    return len(tracks) == 1 and bool(tracks[0].search(_EXCLUDED_TRACK.sub('', text)))


def _camp_requested(question, goal):
    if '夏令营' in question:
        return not re.search(r'(?:不看|不包括|排除|不要|不含)夏令营', question)
    if _TRACKS[0].search(question):
        return False
    return any('夏令营' in str(goal.get(key) or '') for key in ('stage', 'content', 'focus'))


def admission_query(text, question, goal):
    """Retain the topic and year but do not send a superseded track to web search."""
    tracks = _admission_tracks({'question': question}, goal)
    if len(tracks) != 1:
        return text
    target = tracks[0]
    text = _EXCLUDED_TRACK.sub('', text)
    if target == _TRACKS[0] and not _camp_requested(question, goal):
        text = text.replace('夏令营', '')
    for track in _TRACKS:
        if track != target:
            text = track.sub('', text)
    if not target.search(text):
        match = target.search(_EXCLUDED_TRACK.sub('', question))
        keyword = match[0] if match else ('推免', '统考', '博士招生')[_TRACKS.index(target)]
        text = keyword + ' ' + text
    return text.strip()


def receiving_interview(question, goal):
    """Only infer a receiving application for a definite, single-track request."""
    if _admission_tracks({'question': question}, goal) != [_TRACKS[0]]:
        return False
    fields = [goal.get(key) or {} for key in ('content', 'focus')]
    intent = question + ' ' + ' '.join(str(f.get('value') or '') for f in fields if isinstance(f, dict))
    if re.search('推免资格|推荐资格|校内推免|推免加分|推免遴选|推荐阶段|本科院校|推免排名|'
                 '推免生推荐|本科(?:生)?推荐|(?:本校|本院|校内|院内)(?:本科生)?(?:推荐|遴选|推免|资格)', intent):
        return False
    return bool(re.search('复试|面试|面经|英语考核|项目追问|招生预选拔|接收推免', intent))


def _other_recommendation_year(title, question, goal):
    if not _TRACKS[0].search(title) or re.search('不限年份|历年|比较|对比|近[两二三五0-9]+年', question):
        return False
    period = goal.get('time_range') or {}
    years = set(re.findall(r'(?<!\d)(20\d{2})年', question))
    if not years and period.get('status') not in ('unrestricted', 'skipped', 'missing'):
        years = set(re.findall(r'(?<!\d)(20\d{2})(?!\d)', str(period.get('value') or '')))
    headings = set(re.findall(r'(?<!\d)(20\d{2})年', title))
    return len(years) == len(headings) == 1 and years != headings


def unrelated_nomination_notice(title, body, question, goal):
    """Exclude camp-only and home-school nomination notices from receiving interviews."""
    if not receiving_interview(question, goal):
        return False
    title, body = _compact(title), _compact(body)
    if '夏令营' in title and not _TRACKS[0].search(title) and not _camp_requested(question, goal):
        return True
    if _other_recommendation_year(title, question, goal):
        return True
    if re.search('接收|招收|面试|复试|招生', title):
        return False
    if (re.search(r'推荐免试(?:硕士)?研究生工作(?:实施)?细则', title)
            and re.search('推荐优秀(?:应届)?本科毕业生|推免生遴选', body)
            and re.search('推荐名额|拟推荐名单|推免排名', body)
            and not re.search('接收推免|接收推荐免试', body)):
        return True
    # Bare undergraduate directories can contain announcements for both sides.
    if re.fullmatch('本科(?:生|教育|教学)?', title):
        return bool(re.search('(?:本科)?推免(?:生)?拟推荐名单公示', body)
                    and not re.search('接收|招收|面试|复试|招生|预选拔', body))
    return bool(re.search('推荐优秀(?:应届)?本科毕业生免试|推免(?:生)?(?:工作)?遴选|推免资格|推荐资格|'
                          '推免生推荐工作|推免(?:生)?拟推荐名单', title)
                and re.search('推免生遴选|推免遴选|推荐资格|推免资格|推免排名|综合评价体系|科研成果赋分|'
                              '遴选总成绩|推荐名额|拟推荐名单|推免生推荐报名条件', body))


def unrelated_index_lead(title, preview, question, goal):
    """An unread lead needs only plausible relevance, unlike a direct quote."""
    if '夏令营' in title and re.search(r'(?:不看|不包括|排除|不要|不含|不考虑)\s*夏令营', question):
        return True
    # Preserve both sides of an explicit comparison even with a prior stage.
    tracks = _admission_tracks({'question': question}, {}) or _admission_tracks({'question': question}, goal)
    if len(tracks) != 1:
        return False
    named = _EXCLUDED_TRACK.sub('', title)
    if (any(track.search(named) for track in _TRACKS if track != tracks[0])
            and not tracks[0].search(named + ' ' + _EXCLUDED_TRACK.sub('', preview))):
        return True
    # Cohort year and interview year can differ. Check the requested content.
    if (re.search('招募令|招募公告|招收意向书', title) and receiving_interview(question, goal)
            and not re.search('招募|招收|招生|历年|比较|对比', question)
            and not re.search('面试|面经|复试|考核|机试', title + ' ' + preview)):
        return True
    # Previous years' experiences can be helpful. Only discard stale notices.
    return bool(re.search('简章|通知|公告|办法|细则|规定|公示|章程', title)
                and unrelated_nomination_notice(title, preview, question, goal))


def matching_notice_excerpt(text, title, question, goal):
    """A preview needs an explicit track in the passage itself. Scores need assessment."""
    tracks = _admission_tracks({'question': question}, goal)
    if len(tracks) != 1 or not tracks[0].search(_EXCLUDED_TRACK.sub('', text)):
        return False
    if tracks[0] == _TRACKS[0] and '夏令营' in text + title and not _camp_requested(question, goal):
        return False
    if conflicting_admission_track(title + '\n' + text, question, goal):
        return False
    return not (_NUMERIC.search(text) or _RULE.search(text) or _OUTCOME.search(text)
                or re.search(r'\d+\s*(?:人|名|个名额)', text))


_EXPERIENCE_VOICE = re.compile(
    r'有(?:考生|学生|同学)在[^。！？；，\n]{0,40}(?:面试|复试|口试)(?:中|时)被问及|'
    r'(?:考生|同学|学长|学姐|学生|面试者|参加者|过来人|往届生)(?:们)?(?:曾|也|还)?(?:提到|表示|回忆|分享|反馈|反映|描述|说|称|透露|遇到|被问)'
    r'|(?:据|根据)(?:往届)?(?:面经|考生经验|面试经验)|(?:被要求|(?:老师|面试官)(?:会|多|一般|通常)?(?:用英文)?(?:追问|提问|问))'
)
_FIRST_HAND = re.compile(
    r'我(?:在面试|被问|参加了?(?:推免|面试|复试)|抽到|的面试)|面试经历|面经分享|被(?:老师|面试官)?问到'
    r'|我(?:在[^。？！；\n]{1,24})?参加(?:了|过)?[^。？！；\n]{0,24}(?:面试|复试)'
    r'|(?:面试官|老师|考官|评委)(?:还|又|没有|没|未)?(?:要求|让|请)我'
    r'|(?:面试官|老师)(?:先|还|接着|又)?(?:提问|问(?:了|到)?)我'
    r'|(?:面试官|老师)(?:看|听|读)完我(?:的)?[^，,。？！；\n]{1,18}[，,]\s*(?:就|便|接着)?问我'
)
_INTERVIEW_DETAILS = tuple(re.compile(group) for group in (
    r'自我介绍|(?:进行|个人|考生|分钟|英文|中文|做)自述|自述环节|介绍自己', r'英语|口语|英文|外语',
    r'翻译|英译|汉译|口译', r'朗读|诵读',
    r'追问|现场问答|现场提问|(?:接着|随后|继续|又|还|紧接着|然后)(?:又)?'
    r'(?:问(?:我|了|到|起|如何|为什么|怎么|[“：])|(?:要求|让|请)我(?:说明|解释|分析|描述|回答|补充))',
    r'项目答辩', r'抽题|抽签', r'展示[^，,。！？；;]{0,22}(?:实验|项目|成果|样品|作品)',
    r'分工|个人贡献|本人贡献|负责哪|承担的任务',
))
_NO_DETAIL = re.compile(
    r'(?:没(?:有)?|未(?:曾)?|并不|不用|无需|不需要|不涉及|不考)(?:再|被|安排|考查|考察|问到|做|进行|涉及|考|问|用|(?:要求|让|请)(?:我们|我|考生|学生)?){0,4}$'
)


def _detail_polarities(group, text):
    return {bool(_NO_DETAIL.search(text[max(0, match.start() - 16):match.start()]))
            for match in group.finditer(text)}


_INTERVIEW_CONTEXT = re.compile('面试|复试|考核|追问|面经|问答|口试')


def _interview_context(question, goal):
    scope = ' '.join(str(value or '') for value in (question, goal.get('content'), goal.get('focus')))
    if _INTERVIEW_CONTEXT.search(scope):
        return True
    # An elliptical follow-up may carry only the previous admission stage.
    return bool(_admission_tracks({'question': question}, goal) and not re.search('导师|课题组|研究方向|师资', scope))


_OBSERVATION = re.compile(
    r'(?P<actor>面试老师|老师|考官|面试官|评委)?(?P<negative>没有|没|未)?(?P<mode>看|听|读)(?:完|过|了)(?:我|作者|考生|学生|他|她)?(?:的)?'
    r'(?P<object>[\u3400-\u9fff]{0,12}?(?:介绍|汇报|展示|陈述|报告|简历|计划|演示|讲解|答辩))(?:之后|后)?'
    r'(?P<next>[，,]?(?=(?:接着|继续|随后|又|还|就|便)?(?:提问|追问|问)))?'
)
_ACTION = (
    r'(?P<action>(?:结合|根据|基于|联系|通过|用|以|拿|介绍|说明|解释|分析|描述|回答|作答|补充|展示|演示|'
    r'阐述|讲|谈|做|说|举例|比较|证明|写|列出|阅读|朗读|翻译|复述|给出|展开|概括|设计|计算|推导|汇报|进行)'
    r'[^，,。？！；;“”\n—]{1,96})(?=[，,。？！；;“”\n—]|$)'
)
_DIRECTIVE = re.compile(
    # Require an actor or a clause boundary. Embedded 请/要求 can be
    # lexical parts of 申请说明 or 设计要求, not interview instructions.
    r'(?:面试老师|老师|面试官|考官|评委|导师|考生|学生|作者|我|^|(?<=[，,。！？；;：:\n]))'
    r'(?:接着|然后|随后|并|还|又)?'
    r'(?P<negative>没有|没|并未|未曾|未|不曾|并不|不)?(?:被(?:面试老师|老师|面试官|考官|评委)?)?(?:要求|让|请)'
    r'(?:考生|学生|作者|我|他|她)?' + _ACTION
)
_RESPONSE = re.compile(r'(?:^|[，,。？！；;\n])(?:我|作者|考生|学生|本人)(?:自己|主动|则|还)?' + _ACTION)


def _action_key(match):
    return re.sub(r'(?:自己|本人|我)(?:的)?|了|的', '', match['action']).replace('回答', '作答').replace('英语', '英文')


def _interview_agency(text, passages):
    """Align an action with its actor; a student answering does not imply a teacher's request."""
    if not (_OBSERVATION.search(text) or _DIRECTIVE.search(text)):
        return text
    personal = [p for p in passages if _EXPERIENCE_VOICE.search(p) or _FIRST_HAND.search(p)]
    if not personal:
        return text

    def observed(match):
        candidates = [m for p in personal for m in _OBSERVATION.finditer(p) if m['object'] == match['object']]
        modes = {m['mode'] for m in candidates if bool(m['negative']) == bool(match['negative'])}
        if match['mode'] not in modes and len(modes) != 1 and match['next'] is not None:
            return match['actor'] or ''
        if len(modes) == 1:
            return match[0].replace(match['mode'], next(iter(modes)), 1)
        return match[0]

    def directed(match):
        key = _action_key(match)
        negative = bool(match['negative'])
        if any(bool(m['negative']) == negative and _action_key(m) == key
               for p in personal for m in _DIRECTIVE.finditer(p)):
            return match[0]
        if not negative and any(_action_key(m) == key for p in personal for m in _RESPONSE.finditer(p)):
            return '考生' + match['action']
        return ''

    # Leave verbatim quotations for the literal check below. Never transfer
    # wording from the source passage into a public answer.
    parts = re.split(r'(“[^”]*”|「[^」]*」|"[^"]*"|[。！？\n])', text)
    for index in range(0, len(parts), 2):
        part = parts[index]
        if not re.search(_ATTRIBUTION, part) and not _GAP.fullmatch(part.strip()):
            parts[index] = _DIRECTIVE.sub(directed, _OBSERVATION.sub(observed, part))
    revised = ''.join(parts)
    if revised == text:
        return text
    revised = re.sub(r'[，,；;](?=[，,；;。！？]|$)', '', revised).lstrip('，,；;。')
    return re.sub(r'(^|[。！？\n])(?:有(?:位)?)?(?:同学|学生|考生)(?:提到|说|表示|回忆)[。！？]', r'\1', revised)


def _ground_interview(text, passages):
    revised = _interview_agency(text, passages)
    return revised if revised and _supported_interview_details(revised, passages) else ''


def _supports_interview(text, passages):
    return bool(text) and _ground_interview(text, passages) == text


def _supported_interview_details(text, passages):
    """Do not combine a policy with an unrelated anecdote to invent a firsthand account."""
    personal = [p for p in passages if _EXPERIENCE_VOICE.search(p) or _FIRST_HAND.search(p)]
    # Keep terminal punctuation inside quoted questions with the attribution.
    normalized = re.sub(r'[「"]([^」"]+)[」"]', r'“\1”', text)
    for sentence in _sentences(normalized):
        if _GAP.fullmatch(sentence.strip()):
            continue
        story = _EXPERIENCE_VOICE.search(sentence) or _FIRST_HAND.search(sentence)
        evidence = personal if story else passages
        if story and not evidence:
            return False
        details = [group for group in _INTERVIEW_DETAILS if group.search(sentence)]
        for group in details:
            supported = set().union(*(_detail_polarities(group, p) for p in evidence))
            if not _detail_polarities(group, sentence) <= supported:
                return False
        if story or details:
            for literal in re.findall(r'“([^”]+)”', sentence):
                if not any(_compact(literal) in _compact(p) for p in evidence):
                    return False
    return True


_ML = re.compile(r'机器学习|(?i:machine[ -]learning)|(?<![a-zA-Z0-9])ML(?![a-zA-Z])')
_ML_METHOD = re.compile(
    r'深度学习|神经网络|强化学习|监督学习|迁移学习|联邦学习|支持向量机|随机森林|梯度提升|'
    r'deep learning|neural network|reinforcement learning|random forest|support vector machine|XGBoost', re.I)
_AI = re.compile(r'人工智能|(?<![a-z])ai(?![a-z])|artificial intelligence', re.I)


def _asks_ml(question, goal):
    return _ML.search(question) or any(
        _ML.search(str(goal.get(k, {}).get('value') or '')) for k in ('direction','focus','content'))


def _direct_ml(passages):
    return any(_ML.search(p) or _ML_METHOD.search(p) for p in passages)


def _bound_ml(text, passages):
    """A broad AI mention alone does not establish the specific method requested."""
    if not text or _direct_ml(passages):
        return text
    general = next((p for p in passages if _AI.search(p)), '')
    if not general:
        return '' if _ML.search(text) else text
    if not _ML.search(text) and not re.search('^(?:有的?|是的|符合)[。！，]|直接匹配|完全符合', text):
        return text
    # Retain directly supported context when a model appends an inference.
    # Prefer an exact short quote over an isolated affirmative or attribution.
    prefix = re.split(r'[，。；,\n](?=[^，。；,\n]*(?:机器学习|machine[ -]learning))', text,
                      maxsplit=1, flags=re.I)[0]
    prefix = re.sub(r'^(?:有的?|是的|符合)[。！，]\s*', '', prefix.strip())
    if _ML.search(prefix) or not _AI.search(prefix) or prefix.count('“') != prefix.count('”'):
        if len(general) > 260:
            return ''
        prefix = '原文写道：“' + general + '”'
    return prefix.rstrip('，,。；;') + '。这段原文未说明是否采用机器学习。'


def _filter_assessment_claims(result, data):
    """After validating the whole batch, filter claims before cards and synthesis."""
    goal = data['goal']
    question = data.get('question', '')
    interview = _interview_context(question, goal)
    specific_method = _asks_ml(question, goal)
    if (len(_admission_tracks(data, goal)) != 1 and not interview and not specific_method
            and not any(mentor_answer.role_claim(c.text) for item in result.items for c in item.contributions)):
        return
    sources = {d['doc_id']: d for d in data['documents_with_paragraph_ids']}
    for item in result.items:
        if item.decision != 'keep':
            continue
        doc = sources[item.doc_id]
        evidence = {e.evidence_id: e.quote for e in item.evidence}
        kept = []
        for claim in item.contributions:
            quotes = [(doc.get('title', ''), evidence[eid]) for eid in claim.evidence_ids
                      if doc.get('platform') == 'official']
            text = filter_admission_text(claim.text, question, goal, quotes)
            text = mentor_answer.ground_roles(text, quotes)
            if interview or _INTERVIEW_CONTEXT.search(text):
                text = _ground_interview(text, [evidence[eid] for eid in claim.evidence_ids])
            if specific_method:
                text = _bound_ml(text, [evidence[eid] for eid in claim.evidence_ids])
            if text != claim.text.strip():
                item.satisfies_goal = False
            if text:
                kept.append(claim.model_copy(update={'text': text}))
        if specific_method and not _direct_ml([evidence[eid] for c in kept for eid in c.evidence_ids]):
            item.satisfies_goal = False
        if _admission_tracks(data, goal) == [_TRACKS[0]]:
            kept = admission_evidence.supplement(item, doc, question, kept)
        if kept != item.contributions:
            used = {eid for claim in kept for eid in claim.evidence_ids}
            item.evidence = [e for e in item.evidence if e.evidence_id in used]
            item.contributions = kept
            if not kept:
                item.decision = 'discard'


def _cohorts(text):
    # A selection date does not establish either the graduation or entry cohort.
    return {(year, '届' if marker in ('届', '年毕业') else '级')
            for year, marker in re.findall(r'(?<!\d)(20\d{2})(届|级|年毕业|年入学)', _compact(text))}


def _admission_answer(block, data):
    goal = next((g for g in data.get('goals', []) if g.get('goal_id') == block.goal_id), {})
    cited = {(c.doc_id, c.evidence_id) for c in block.citations}
    quotes = []
    passages = []
    for doc in data.get('approved_materials', []):
        if doc.get('goal_id') != block.goal_id:
            continue
        for evidence in doc.get('evidence', []):
            if (doc['doc_id'], evidence['evidence_id']) not in cited:
                continue
            quote = evidence.get('quote', '')
            if doc.get('platform') == 'official':
                quotes.append((doc.get('title', ''), quote))
            if quote:
                passages.append(quote)
        # A source report is a single paraphrase with numbered references.
        # A title or an uncited report cannot supply an interview experience.
        if doc.get('platform') == 'xiaohongshu' and doc.get('answer') and any(
            (doc['doc_id'], ref['evidence_id']) in cited for ref in doc.get('references', [])
        ):
            passages.append(doc['answer'])
    question = data.get('question', '')
    text = filter_admission_text(block.text, question, goal, quotes)
    if _cohorts(text) and _admission_tracks({'question': question}, goal):
        supported = set()
        for passage in passages:
            supported.update(_cohorts(passage))
        official = set()
        for title, quote in quotes:
            official.update(_cohorts(title or ''))
            official.update(_cohorts(quote))
        supported.update(official)

        def supported_cohort(sentence):
            labels = _cohorts(sentence)
            # A social paraphrase can describe a student's experience, but
            # cannot establish which graduating class a policy is open to.
            if re.search('面向|仅限|招收|接收|限于|适用|要求|须为|应为', sentence):
                return labels <= official
            return labels <= supported

        text = ''.join(s for s in _sentences(text) if supported_cohort(s)).strip()
    text = mentor_answer.ground_roles(text, quotes)
    check = _interview_context(question, goal) or _INTERVIEW_CONTEXT.search(text)
    if check:
        text = _ground_interview(text, passages)
    return _bound_ml(text, passages) if _asks_ml(question, goal) else text


def _compact(text):
    return re.sub(r'\s+', '', text).replace('％', '%')


def _policy_claim(text):
    # Do not loosen numbers or the subject the percentage belongs to.
    text = _compact(text).strip('“”"。！？')
    return re.sub(r'成绩(?=占)', '', text)


def filter_admission_text(text, question, goal, quotes=()):
    """Check rules against (official title, cited passage) pairs for this goal only."""
    tracks = _admission_tracks({'question': question}, goal)
    if len(tracks) != 1:
        return text
    target = tracks[0]
    other = [t for t in _TRACKS if t != target]
    content = goal.get('content')
    if isinstance(content, dict):
        content = content.get('value')
    submission_only = isinstance(content, str) and re.fullmatch(
        r'(?:20\d{2}年?)?(?:接收)?推免生?(?:申请|报名)?材料提交截止(?:时间|日期)', _compact(content))
    omit_camp = target == _TRACKS[0] and not _camp_requested(question, goal)
    eligible = []
    for title, quote in quotes:
        scope = _EXCLUDED_TRACK.sub('', (title or '') + '\n' + (quote or ''))
        if omit_camp and '夏令营' in scope:
            continue
        if quote and target.search(scope) and not any(t.search(scope) for t in other):
            eligible.append(_compact(quote))

    def supported(sentence):
        if _STOCK_END.search(sentence) or (omit_camp and '夏令营' in sentence):
            return False
        if any(target.search(match[0]) for match in _EXCLUDED_TRACK.finditer(sentence)):
            return False
        if _GAP.fullmatch(sentence.strip()) and not _NUMERIC.search(sentence):
            return True
        rule = _RULE.search(sentence) or _OUTCOME.search(sentence) or ('分钟' in sentence and not _ANECDOTE.search(sentence))
        if target == _TRACKS[0]:
            if submission_only and admission_evidence.other_step_date(sentence, quotes):
                return False
            if (not _NUMERIC.search(sentence) and not _OUTCOME.search(sentence) and not _TRACKS[1].search(sentence)
                    and admission_evidence.exact_condition(sentence, quotes)):
                return True
            if admission_evidence.delivery_date(sentence) and any(admission_evidence.receiving(t) for t, _ in quotes):
                return False
        if any(t.search(_EXCLUDED_TRACK.sub('', sentence)) for t in other) and (rule or '复试' in sentence):
            return False
        if not rule:
            return True
        if target == _TRACKS[0] and any(
                not any(name in q for q in eligible) for name in admission_evidence.FORM_NAME.findall(_compact(sentence))):
            return False
        if '截图' in sentence:
            return False
        # Match the entire attributed claim. A genuine short quote cannot
        # authorize an extra condition appended outside the quotation marks.
        claim = _policy_claim(_ATTRIBUTION_PREFIX.sub('', sentence.strip()).replace('“', '').replace('”', ''))
        literals = [_compact(s) for s in re.findall(r'“([^”]+)”', sentence)]
        return bool(claim) and any(claim in _policy_claim(quote)
                                   and all(literal in quote for literal in literals) for quote in eligible)

    def checked(sentence):
        if target == _TRACKS[0] and admission_evidence.unsupported_calendar_year(sentence, quotes):
            return ''
        if supported(sentence):
            return sentence
        # A first-hand report may end in an unsupported claim about selection.
        # Keep only independently readable experience before that claim. Never
        # detach an excerpt from a quote or an official attribution.
        if re.search(r'[“「『"]', sentence) or re.search(_ATTRIBUTION, sentence):
            return ''
        stops = [_OUTCOME.search(sentence), _RULE.search(sentence)]
        if omit_camp:
            stops.append(re.search('夏令营', sentence))
        stop = min((match.start() for match in stops if match), default=None)
        if stop is None:
            return ''
        prefix = sentence[:stop]
        boundary = max(prefix.rfind(c) for c in '，,；;')
        if boundary < 0:
            return ''
        prior = prefix[:boundary].rstrip() + '。'
        if _ANECDOTE.search(prior) and not re.search(r'(?:提到|回忆|反馈|描述|分享|表示)。$', prior) and supported(prior):
            return prior
        return ''

    kept = ''.join(checked(s) for s in _sentences(text)).strip()
    if submission_only and not re.search(r'\d{1,2}月\d{1,2}日', kept) and (
            re.fullmatch(r'(?:这一|该|上述|以上|这个)?截止时间适用于[^。]+[。]?', kept)
            or re.fullmatch(r'这(?:是|一时间是)[^。]+(?:不是|并非)[^。]+截止时间[。]?', kept)
            or ('预报名系统' in kept and '填写申请信息提交' in kept and '材料' not in kept)):
        return ''
    # If filtering removed the underlying claim, an unanchored qualifier
    # must not become a stand-alone answer. Keep scope on substantive text.
    if re.fullmatch(r'(?:以上|上述)(?:内容|要求|条件)?(?:仅|只)?(?:是|为|属于)(?:该|本|这个)(?:学院|院系|学部)的?'
                    r'(?:实施方案|工作方案|要求|规定|条件)[，,](?:并非|不是|不代表)全校(?:统一)?'
                    r'(?:规定|要求|标准|条件|方案)[。！]?', kept):
        return ''
    return re.sub(r'\n{3,}', '\n\n', kept)


def context_limit(stage, budget):
    return max(0,min(INPUT_LIMITS[stage],TOTAL_INPUT_LIMIT-budget.used_chars))


def is_budget_stop(error):
    return isinstance(error,HTTPException) and isinstance(error.detail,dict) and error.detail.get('code') in {'SEARCH_CONTEXT_BUDGET','SEARCH_ACTIVE_BUDGET'}


def is_response_invalid(error):
    return (isinstance(error, HTTPException) and isinstance(error.detail, dict)
            and error.detail.get('code') == 'SEARCH_MODEL_RESPONSE_INVALID')


class Budget:
    def __init__(self, data=None, active_seconds=90, *, before_call=None):
        self.before_call = before_call
        self.started = time.monotonic()
        self.active_seconds = active_seconds
        self.active_used = (data or {}).get('active_used', 0)
        self.retries = (data or {}).get('retries', 0)
        self.calls = (data or {}).get('calls', 0)
        self.used_chars = (data or {}).get('used_chars', 0)

    def remaining(self):
        return max(0, self.active_seconds-self.active_used-(time.monotonic()-self.started))

    async def wait(self, awaitable, timeout=25):
        remaining=self.remaining()
        pending=asyncio.ensure_future(awaitable)
        try:
            return await asyncio.wait_for(pending,min(timeout,remaining))
        except TimeoutError:
            # On coarse clocks wait_for can fire slightly before monotonic reaches
            # the deadline. Only its cancelled task proves our outer timeout;
            # a provider's own TimeoutError leaves the task completed, not cancelled.
            if pending.cancelled() and remaining<=timeout:
                self.active_used=self.active_seconds
            raise

    def record(self):
        return dict(calls=self.calls,retries=self.retries,used_chars=self.used_chars,
                    active_used=self.active_used+time.monotonic()-self.started)


async def model_json(stage, data, choice, schema, *, prompt_override=None):
    from ..xiaohongshu.connector.model import ModelSettings, create_model_client, run_model
    class NoTools:
        def tool_definitions(self): return []
        async def call_tool(self, name, arguments): return {'ok':False}
    settings = ModelSettings.for_choice(choice)
    instructions = (PROMPTS[stage] if prompt_override is None else prompt_override) + '\nverify_official只用于学校/院系名称归属核验，不用于读取文章或核实材料清单；用户给官网URL的问题直接ready由queries和正文读取处理。证据只选择提供的paragraph_id并赋予evidence_id；quote留空字符串，由服务端回填该段原文，禁止自行抄写或改写quote。贡献通过这些evidence_id引用。每goal/platform最多一个关键词query；已验证链接放follow_link_candidates，禁止编造链接。' + '\nscope_patch只能用goals.g1.school、goals.g1.department、goals.g1.content等路径键，目标编号从g1起，不输出嵌套goals对象。platforms.value为official/wechat/xiaohongshu/zhihu数组。confirmed状态只能引用confirmation_events中的真实确认id；原始问题与追问明确说出的条件均用explicit，source为本次source_turn_ref。字段source引用本次source_turn_ref或输入confirmation事件真实id，不得自行编造turn序号。' + '\n严格输出此JSON Schema，不要Markdown：' + json.dumps(schema.model_json_schema(),ensure_ascii=False)
    instructions += '\n正文按已取得的快照分层提供。unread_segments只列尚未评估段落的ID和短标题，不是已读证据；如高价值材料尚不足，next_read_segments仅选该清单的paragraph_id。已足够、已discard或没有可用段落时不申请补读。不得将未读段落标题作为事实引用。'
    instructions += '\ntext_truncated=true表示来源正文在保存前已截断，即使unread_segments为空也必须coverage=truncated，不能据未保存尾部不存在某条件作排除。satisfies_goal只判断已提供证据是否足够回答当前目标，不表示整篇正文已读全。'
    if stage in ('interpret', 'queries', 'assess'):
        today = datetime.now(timezone(timedelta(hours=8))).date()
        instructions += (f'\n今天是北京时间{today.isoformat()}。相对时间以今天为准，保留“近两年”等原话，'
                         '不要自行补写年份区间。发布日期和招生届别分别判断。')
    if stage == 'interpret' and 'https://' in data.get('question', ''):
        instructions += '\n用户要求核对原文中某人是否属于某学院时，将待核对的归属记入content，不把待核对的事实当成已经成立的筛选条件。保留本轮明确限定的搜索范围。'
    if stage == 'assess':
        instructions += (
            '\n逐篇核对输出格式。每项 hard_match 都要逐一给出 school、department、stage、time、content，'
            '没有此条件用 not_applicable，证据不足用 unknown。direction 不能代替 content。'
            '同一学校的不同学院名称不可自行视为等同。博士、硕士和推免等不同招生类型的要求分别核对。'
            '每个 contributions 元素都要有 text 和 evidence_ids，后者必须是本篇实际证据编号组成的非空数组，'
            '只有一个编号也写成 ["e1"]，不可写成字符串。只返回完整 JSON 对象，保证引号和数组闭合。'
        )
    if stage in ('assess', 'compose') and any(
        _asks_ml(data.get('question', ''), g) for g in (data.get('goals') or [data.get('goal') or {}])
    ):
        instructions += ('\n机器学习是比人工智能更具体的方法。原文只写 AI 或人工智能时，'
                         '可说明相关应用，不得认定采用机器学习，也不算已满足这一条件。')
    from .official import joint_direction
    if stage in ('assess', 'compose') and (re.search(r'[+＋]', data.get('question', ''))
                                          or joint_direction(data.get('question', ''))):
        instructions += ('\n交叉研究方向需核实同一人的研究实例如何结合两者。仅涉及其中一项、不同教师分别涉及一项，'
                         '或者仅从邻近方向推断的，不能标成满足目标或作为直接匹配来推荐。'
                         '逐个项目核对两项关联，不能因为一项符合就认定同一团队的其他项目都符合。')
    if stage in ('assess', 'compose') and any(
        _interview_context(data.get('question', ''), goal) for goal in (data.get('goals') or [data.get('goal') or {}])
    ):
        instructions += ('\n面试经历逐条核对谁提问、谁作答。考生自行说明的内容不能改成老师要求，'
                         '要求、没有要求和未提及要分清。看、听、读按原文保留，方式不明时直接写问题。'
                         '保留有依据的具体问题，不从相邻材料补入动作、条件或要求。涉及多个段落时，每个动作均须引用对应的证据编号。')
    if (stage in ('assess', 'compose') and mentor_answer.ROLE_GUIDANCE not in instructions
            and mentor_answer.ROLE_GUIDANCE not in str(data.get('coverage_summary') or '')
            and (mentor_answer.instructions(data.get('question')) or '导师' in str(data.get('goal') or ''))):
        instructions += '\n' + mentor_answer.ROLE_GUIDANCE
    if stage in ADMISSION_GUIDANCE and any(
        _admission_tracks(data, goal) for goal in (data.get('goals') or [data.get('goal') or {}])
    ):
        instructions += '\n' + ADMISSION_GUIDANCE[stage]
    if stage == 'compose':
        instructions += '\n' + ANSWER_STYLE
        if prompt_override is None:
            instructions += STANDALONE_ANSWER_STYLE
            if len({item['platform'] for item in data.get('approved_materials', []) if item.get('platform')}) > 1:
                instructions += MULTI_SOURCE_STYLE
            instructions += ('\n导师筛选只为每位匹配者生成一个 answer_blocks 元素，把同一人的依据合在一起。'
                             '每人通常 80 到 140 字。优先给出姓名、所问方向与具体研究实例。正文不提字段名或引用位置。'
                             '区分项目负责人和课题组负责人。只有课题组主页链接或主持项目的记录时，不写主持、领导该组。'
                             '不要自动追加招生专业、岗位、联系方式或网页地址。用户明确要求的字段和详细程度优先。')
        instructions += '\n原文引号中只放在所选证据quote内逐字出现的内容，概括不加引号。精确日期和原文措辞优先使用已读的官方证据。'
    async with create_model_client(settings,timeout=25) as client:
        result = await run_model(json.dumps(data,ensure_ascii=False),connector=NoTools(),model_client=client,
            model_name=settings.model,max_rounds=1,max_tool_calls=0,skill_instructions=instructions,
            thinking_mode=settings.thinking_mode,use_responses=settings.uses_responses)
    if result.status != 'completed' or not result.answer:
        raise ValueError('Incomplete workflow model result')
    return json.loads(result.answer)


def _provider_retry_delay(error):
    """Only an explicit transient provider failure may repeat the same request."""
    if type(error).__module__.split('.')[0] != 'openai':
        return None
    from openai import APIConnectionError, APIStatusError

    if isinstance(error, APIConnectionError):
        import ssl
        import httpx2
        cause = error.__cause__
        if cause and not isinstance(cause, (ConnectionError, TimeoutError, httpx2.TimeoutException,
                                            httpx2.ConnectError, httpx2.ReadError, httpx2.RemoteProtocolError)):
            return None
        for _ in range(5):
            if cause is None:
                return 0.4
            if isinstance(cause, ssl.SSLError):
                return None
            cause = cause.__cause__
        return None
    if not isinstance(error, APIStatusError) or error.status_code not in (408, 429, 500, 502, 503, 504, 529):
        return None
    headers = error.response.headers
    if headers.get('x-should-retry', '').strip().lower() == 'false':
        return None
    body = error.body if isinstance(error.body, dict) else {}
    detail = body['error'] if isinstance(body.get('error'), dict) else body
    kind = f"{detail.get('code', '')} {detail.get('type', '')}".lower()
    if re.search('auth|permission|invalid|insufficient|quota|billing|credit|balance|context_length|content_filter|content_policy', kind):
        return None
    if re.search(r'insufficient (?:funds|balance|credit)|exceeded your current quota|invalid api key|余额不足',
                 error.message, re.I):
        return None
    # Do not guess that an unspecified 429 represents a short rate limit.
    ms, seconds = headers.get('retry-after-ms'), headers.get('retry-after')
    if error.status_code == 429 and not (ms or seconds or re.search('rate_limit|too_many_requests', kind)):
        return None
    if ms is None and seconds is None:
        return 1.0 if error.status_code == 429 else 0.4
    try:
        waits = [float(value) / scale for value, scale in ((ms, 1000), (seconds, 1)) if value is not None]
    except ValueError:
        return None
    # Decline long or invalid waits rather than retrying before the server permits.
    return max(0.25, *waits) if all(0 <= wait <= 3 for wait in waits) else None


async def call(stage, data, choice, schema, budget, runner=None, validator=None):
    from ..xiaohongshu.connector.model import ModelConfigurationError

    runner = runner or model_json
    response_invalid=False
    for attempt in range(2):
        raw=json.dumps(data,ensure_ascii=False)
        stopped='SEARCH_ACTIVE_BUDGET' if budget.remaining()<=0 else 'SEARCH_CONTEXT_BUDGET' if len(raw)>context_limit(stage,budget) else None
        if stopped:
            # A failed response must not become a benign stop merely because its correction cannot fit.
            if response_invalid:raise HTTPException(502,detail={'code':'SEARCH_MODEL_RESPONSE_INVALID'})
            raise HTTPException(422,detail={'code':stopped})
        if budget.before_call:
            budget.before_call()
        try:
            if attempt:
                budget.retries += 1
            budget.calls += 1
            budget.used_chars += len(raw)
            try:
                answer = await budget.wait(runner(stage,data,choice,schema))
            except Exception as error:
                # Share the schema retry slot and the existing per-turn budget.
                # Preserve the original SDK traceback and never send provider errors to the model.
                delay = _provider_retry_delay(error)
                if (delay is None or attempt or budget.retries >= 2 or len(raw) > context_limit(stage, budget)
                        or budget.remaining() <= delay):
                    raise
                await asyncio.sleep(delay)
                if budget.retries >= 2 or budget.remaining() <= 0 or len(raw) > context_limit(stage, budget):
                    raise
                continue
            result=answer if isinstance(answer,schema) else schema.model_validate(answer)
            if stage == 'compose' and getattr(result, 'answer_blocks', []):
                for block in result.answer_blocks:
                    block.text = clean_answer_text(block.text)
                    approved = _admission_answer(block, data)
                    if ('existing_cited_answers' in data and approved and approved != block.text
                            and len({c.doc_id for c in block.citations}) > 1):
                        # The citations belong to the whole block. After a claim
                        # is removed we cannot assign them to the surviving text.
                        raise ValueError('Separate sources into individual answer blocks with their own citations. '
                                         'Keep only supported claims, distinguishing official rules and experiences.')
                    block.text = approved
                result.answer_blocks = [b for b in result.answer_blocks if b.text]
                if not result.answer_blocks:
                    raise ValueError('Omit unsupported admission rules and other tracks. Give cited personal examples only.')
            if validator:validator(result)
            if stage == 'assess' and validator:
                _filter_assessment_claims(result, data)
            return result
        except ModelConfigurationError:
            raise
        except (TimeoutError, ValueError, ValidationError) as error:
            if not isinstance(error,TimeoutError):response_invalid=True
            if isinstance(error,TimeoutError) and budget.remaining()<=0 and not response_invalid:
                raise HTTPException(422,detail={'code':'SEARCH_ACTIVE_BUDGET'}) from None
            if not isinstance(error, TimeoutError):
                data={**data,"previous_response_error":str(error)[:700],"correction":"Return corrected schema and exact verbatim source quotes; never paraphrase quotes."}
            if attempt or budget.retries >= 2 or budget.remaining() <= 0:
                raise HTTPException(502, detail={'code':'SEARCH_MODEL_RESPONSE_INVALID'}) from None
