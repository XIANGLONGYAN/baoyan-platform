"""Keep useful originals available when the configured synthesis service stops."""
from hashlib import sha256
import re

from baoyan.web_sources import WebError, official_url
from . import official, workflow_model
from .admission_documents import inactive_or_unrelated_notice
from .admission_segments import asks_for_materials
from .campus_admissions import office_followup, registration_when
from .campus_policy import (COLUMNS, OBSERVED_COLUMNS, expand_school, latest_requested, policy_excerpt,
                            prior_intake, receiving_query)
from .experience_sessions import experience_platforms
from .faculty_followup import FOLLOWUP, PREFERRED, resolve, visible_documents
from .faculty_intersection import method_request, method_unit, supports_method
from .official_passages import (FOCUSED, displayable_excerpt as _displayable, joint_research, literal_summary, newest_intake,
                                research_focus, unsupported_intersection, wrong_material_stage)
from .public_terms import public_terms
from .topic import identity
from .workflow_fallback import named_mentor, term
from .workflow_models import Card


def provider_problem(error):
    """Expose a coarse reason only. Never store an upstream exception or response."""
    if type(error).__module__.split('.')[0] != 'openai':
        return ''
    from openai import APIConnectionError, APIStatusError
    if isinstance(error, APIConnectionError):
        return 'upstream_unavailable'
    if not isinstance(error, APIStatusError):
        return ''
    if error.status_code == 402:
        return 'quota_unavailable'
    if error.status_code in (401, 403):
        return 'not_configured'
    if error.status_code in (408, 429, 500, 502, 503, 504, 529):
        return 'upstream_unavailable'
    return ''


_DETAIL = re.compile(
    r'(?:请|能否|帮我|给我|说说|介绍一下|具体|详细|的|看看|他们|这些导师|各自|分别|把|每位老师|每位导师)*'
    r'(?:研究方向|研究领域|研究兴趣)(?:是(?:什么|哪些)|有哪些|呢|再?展开(?:说说|介绍一下|讲讲)?)?[？?。！!]*')


_AI_FOCUS = re.compile(
    r'(?:希望是|想找|希望找|想看|再看看|有没有|有哪些)?\s*(?:AI\s*for\s*Science|AI4S)\s*'
    r'(?:相关的?)?(?:方向的?)?(?:导师|老师)?[？?。]?', re.I)


def _profile_name(title):
    name, _ = official.split_site_labels(title, None)
    return name if re.fullmatch('[㐀-鿿]{2,4}', name) and not re.search('研究|导师|教师|学院|教授|主页|简介', name) else ''


_POSTAL = re.compile(r'(?:请问|那)?纸质(?:版|材料|申请材料)?的?(?:什么时候|几号|哪天)(?:要|需要)?(?:寄出?|邮寄|寄送)[？?。]?')
_LETTER = re.compile(r'(?:请问|那)?还?需要(?:提交|提供)?(?:专家)?推荐信吗[？?。]?')
_ELIGIBILITY = re.compile(r'(?:请问|那)?(?:要|需要)?(?:满足|符合)(?:什么|哪些)条件才?(?:能|可以)?(?:报考|报名|申请|报)?[？?。]?')
_DEGREE_TIME = re.compile(r'[㐀-鿿]{2,15}大学(?:研究生院|招生网)?(?:20\d\d年?)?[硕博]士(?:研究)?生(?:招生)?((?:网上)?报名(?:截止)?时间[？?。]?)')


def _reading_question(question):
    """Use the same evidence rules for short follow-ups as for explicit questions."""
    text = question.strip()
    if _ELIGIBILITY.fullmatch(text):
        return '报考条件是什么？'
    if _POSTAL.fullmatch(text) or _LETTER.fullmatch(text):
        return '申请材料有哪些？'
    if _DETAIL.fullmatch(text) and '展开' in text:
        return '详细研究方向有哪些？'
    if dated := _DEGREE_TIME.fullmatch(re.sub(r'\s+', '', text)):
        return dated[1]
    # A first question can contain both the programme and the request for a date.
    prefix, *suffix = re.split('[，,]', text)
    if len(suffix) == 1 and '招生' in prefix and '报名' in suffix[0] and registration_when(suffix[0]):
        return suffix[0].strip()
    return question


def _postal_item(summary, body, question):
    """Only use the already validated mailing step and complete application list."""
    delivery, split, materials = summary.partition('\n…\n')
    if not split or '纸质申请材料寄送' not in re.sub(r'\s+', '', body) or '寄送' not in delivery:
        return ''
    if _POSTAL.fullmatch(question):
        return delivery
    checklist = re.split(r'(?m)^备注[：:][ \t]*$', materials, maxsplit=1)[0]
    items = re.split(r'(?m)(?=^[ \t]*（\d+）)', checklist)
    letters = [item.strip() for item in items if '推荐信' in re.sub(r'\s+', '', item)]
    return letters[0] if len(letters) == 1 else ''


def _admission_followup(initial, question):
    """Replace only a previous action, never an applicant group or another intake."""
    # For "2027推免报名时间 -> 考核流程" the two actions require different
    # notices. Keep the school and admission track while changing the action.
    from .api import question_without_platform_terms
    school, unit, _, topic = official.query_scope(question_without_platform_terms(initial))
    if not school or not unit:
        return
    if routed := office_followup(school, unit, topic, question):
        return routed
    match = re.fullmatch(
        r'\s*(20\d\d\s*[级年届]?\s*(?:外校)?(?:推免|推荐免试)(?:研究生)?)\s*'
        r'(?:报名|申请|考核|面试|复试|综合考核)(?:通知|截止时间|时间|流程|内容|形式|材料|材料清单|安排)[？?。]?\s*', topic)
    if not match:
        return
    # Accept only a standalone, explicit request for one new action.
    if re.fullmatch(r'(?:请问|那|还想问)?(?:综合考核|考核|复试|面试)(?:流程|形式|内容|怎么考|如何考|考什么)'
                    r'(?:是(?:什么|怎样的)|有哪些)?[？?。]?|'
                    r'(?:请问|那)?(?:报名|申请)(?:要|需要|需要准备|要准备)?(?:哪些|什么)?材料'
                    r'(?:有哪些|是什么)?[？?。]?', question.strip()):
        return ' '.join((school, unit, match[1], question.strip()))


_UNRESTRICTED = re.compile(
    r'(?<![^\s，,。；;、？！?!])(?:不限(?:学院|院系|年份)|(?:学院|院系|年份)不限)(?=$|[\s，,。；;、？！?!])')


def _lookup(runtime, owner, row, request, data):
    from .api import question_without_platform_terms, source_plan
    from .workflow_runtime import apply_patch, recover_first_official_scope
    question = request.question
    # No interpretation is available. Do not guess which account, subject,
    # school or user-selected restriction to apply to a complex query.
    if data.get('steering_context') or data.get('displayed_people_only'):
        return
    version, scope = runtime.store.scope(owner, row['task'])
    initial = runtime.store.initial_question(owner, row['task'])
    if ('official' not in experience_platforms(initial, (question,))
            or any(c.get('value') and not c.get('skipped') for c in data.get('confirmations', []))):
        return
    # A standalone "不限学院" is a scope qualifier, not another school unit.
    # Keep actual department names, explicit dates and exclusions intact.
    initial, question = (expand_school(_UNRESTRICTED.sub('', text).strip()) for text in (initial, question))
    if version == 0:
        school, unit, _, topic = official.query_scope(question_without_platform_terms(question))
        if (school and unit and unsupported_intersection(topic)
                and public_terms(question) == question and not official.URL_PATTERN.search(question)):
            if official.YEAR.search(topic):
                data['platform_reasons']['official'] = 'separate_intake_direction'
            elif re.match(r'[\u3400-\u9fff]{2,4}(?:老师|教授)', topic.strip()):
                data['platform_reasons']['official'] = 'separate_person_direction'
            return
        recovered = recover_first_official_scope(question, row['id'])
        if not recovered and re.search('老师|教授|教师', question) and research_focus(
                official.query_scope(question_without_platform_terms(question))[-1]):
            # Supply the title synonym only to the local scope parser. Keep the query verbatim.
            recovered = recover_first_official_scope(question + ' 导师', row['id'])
        if not recovered:
            return
        patch = recovered[0].scope_patch
        # Temporary inability to synthesize does not become a permanent
        # preference for a single source on the next turn.
        if not source_plan(question, defaults=()):
            patch.pop('goals.g1.platforms', None)
        scope = apply_patch(scope, patch, row['id'], [], {})
    if len(scope['goals']) != 1:
        return
    goal = scope['goals'][0]
    school, department = term(goal, 'school'), term(goal, 'department')
    if (not school or term(goal, 'exclusions') or goal['department']['status'] == 'needs_recheck'
            or 'official' not in (term(goal, 'platforms').split() or ['official'])):
        return
    direction = False
    selected = None
    if question != initial:
        if (re.search('改成|改为|换成|换到|换个|换所|换一所', question)
                and re.search('学校|大学|学院', question)):
            data['platform_reasons']['official'] = 'restart_school'
            return
        if workflow_model.changed_admission_track(question, initial, goal):
            return
        if re.search('前年|去年|上一年|今年|明年|本届|上届|下届|上一届|下一届|往年|历年', question):
            data['platform_reasons']['official'] = 'specify_intake'
            return
        admissions = (_ELIGIBILITY.fullmatch(question.strip())
                      or _POSTAL.fullmatch(question.strip()) or _LETTER.fullmatch(question.strip())
                      or registration_when(question)
                      or re.search('材料|清单|寄送|提交|截止|报名|考核|面试|(?:申请|报考)(?:条件|资格|要求)|哪些人|哪类同学',
                                   question))
        direction = re.search('导师|教师|老师|教授|师资', initial) and _DETAIL.fullmatch(question.strip())
        focused = re.search('导师|老师|师资', initial) and FOCUSED.fullmatch(question.strip())
        if person := FOLLOWUP.fullmatch(question.strip()):
            prior_turns = runtime.store.completed(owner, row['task'])
            if any(t.get('raw_question') != initial and not _DETAIL.fullmatch(t.get('raw_question') or '')
                   and not FOLLOWUP.fullmatch(t.get('raw_question') or '') for t in prior_turns):
                return
            initial_topic = official.query_scope(question_without_platform_terms(initial))[-1].strip()
            selected = resolve(person, initial_topic, goal, prior_turns, request.displayed_doc_ids, _profile_name)
            if not selected:
                return
            focused = True
        elif (not focused and '机器学习' in question and method_unit(school, department)
              and re.search('导师|老师|师资|教师', initial)):
            # Reopen the same unit's directory, never switch an existing specialism or a named profile.
            if (term(goal, 'direction') or not method_request(question_without_platform_terms(initial) + ' ' + question)
                    or any(p.get('raw_question') not in (initial, question)
                           and not _DETAIL.fullmatch(p.get('raw_question') or '')
                           for p in runtime.store.completed(owner, row['task']))):
                return
            focused = True
        elif re.search(r'AI\s*for\s*Science|AI4S', question, re.I):
            # A bare preference may narrow a general faculty list. A person, a cohort,
            # a prior specialism or a new admission requirement must not be stripped.
            initial_topic = official.query_scope(question_without_platform_terms(initial))[-1].strip()
            if (not _AI_FOCUS.fullmatch(question.strip())
                    or not re.fullmatch(r'(?:推荐)?(?:导师|老师|教师|师资)(?:推荐|有哪些)?[？?。]?', initial_topic)
                    or any(p.get('raw_question') != initial and not _DETAIL.fullmatch(p.get('raw_question') or '')
                           for p in runtime.store.completed(owner, row['task']))):
                return
            focused = True
        if admissions and not (direction or focused) and named_mentor({}, question):
            return
        if not (admissions or direction or focused or question.strip() == '再找一些'):
            return
    combined = initial if question == initial or selected else initial + ' ' + question
    if (question != initial and not selected and admissions and not (direction or focused)
            and public_terms(initial) == initial and not official.URL_PATTERN.search(initial)):
        combined = _admission_followup(initial, question) or combined
    if direction or question.strip() == '再找一些':
        combined = initial
        for previous in reversed(runtime.store.completed(owner, row['task'])):
            prior = (previous.get('raw_question') or '').strip()
            if prior == '再找一些' or _DETAIL.fullmatch(prior):
                continue
            person = FOLLOWUP.fullmatch(prior)
            if person and (direction or person['more']):
                # The next detail request is restricted to the visible profile URLs below.
                break
            if (FOCUSED.fullmatch(prior) or (prior != initial.strip() and _AI_FOCUS.fullmatch(prior))
                    or method_request(question_without_platform_terms(initial) + ' ' + prior)):
                combined += ' ' + prior
            elif prior != initial.strip() and (direction or re.search('导师|老师|教授|教师|师资', initial)):
                # Never revive the original teacher after a different person or topic.
                return
            break
    if unsupported_intersection(official.query_scope(question_without_platform_terms(combined))[-1]):
        return
    if (len(combined) > 128 or public_terms(combined) != combined or official.URL_PATTERN.search(combined)
            or re.search(r'排除|除外|不含|不要|不看|不查|不考虑|只找|只选|换成|改为|另找|再找|其他|对比|比较|第.{1,3}篇', combined)
            or len(set(official.YEAR.findall(combined))) > 1):
        return
    raw_school, raw_department, _, _ = official.query_scope(question_without_platform_terms(initial))
    if ((raw_school, raw_department) != (school, department)
            or official.INSTITUTION.search(combined.replace(school, ''))
            or official.DEPARTMENT.search(combined.replace(department, '') if department else combined)):
        return
    query = receiving_query(school, department, question_without_platform_terms(combined).strip(' ，,。'))
    # Interpretation already commits the current version before assessment.
    # Only a follow-up has an earlier intake to preserve.
    if request.expected_scope_version and not department and school in COLUMNS and latest_requested(query):
        history = runtime.store.completed(owner, row['task'])
        intake = prior_intake(history[-1].get('cards', []), school) if history else None
        if not intake:
            return
        query += ' ' + intake + '年'
    return version, scope, bool(direction), query, selected


_DATE = re.compile(r'\d{1,2}\s*月\s*\d{1,2}\s*日|20\d\d[-./]\d{1,2}[-./]\d{1,2}')


# Accept only a complete dated application step before the parenthesized
# system address. Never join text across the URL or infer a registration
# period from a link to a later admission confirmation or results page.
_APPLICATION_STEP = re.compile(
    r'(?:\d{1,2}[.．、])?\s*(?P<lead>\d{1,2}\s*月\s*\d{1,2}\s*日\s*(?:至|到|[-—])\s*'
    r'\d{1,2}\s*月\s*\d{1,2}\s*日[，,]\s*(?:申请人|考生)[可须应]?登录[㐀-鿿]{0,30}'
    r'(?:推免生管理|预?报名)系统)\s*[（(]\s*'
    r'(?:https?://[^\s()（）]+|\[(?P<url>https?://[^\s()\]]+)\]\((?P=url)\))[）)]'
    r'[，,](?P<instructions>[^。！？；\n]{0,24}提交预?报名申请[^。！？；\n]{0,44})[。.]?'
)


def _passages(body):
    """Keep short numbered conditions together and rejoin lines wrapped by a PDF."""
    rows = list(re.finditer(r'[^\r\n]+', body))
    for i, row in enumerate(rows):
        text = row[0].strip()
        if not text:
            continue
        if re.match(r'^(?:申请|预?报名)时间[：:]', text) and _DATE.search(text):
            # A PDF can wrap e.g. a registration system's name across lines
            # and insert a space between every pair of Chinese characters.
            snippet = body[row.start():rows[min(i + 3, len(rows) - 1)].end()][:260]
            step = re.match(r'[^。；！？]{1,180}。', snippet)
            if step:
                statement = step[0].strip()
                compact = re.sub(r'\s+', '', statement)
                if (re.search(r'(?:网上|在线|进行)报名。$', compact)
                        and not re.search(r'直博|统考|专项|更正|变更|延期|补报|仅限|暂停|取消|例外', compact)
                        and not re.search(r'\n\s*(?:\d+[.、．]|[一二三四五六七八九十]+、)', statement)):
                    yield statement, ''
            if '通过' in text and '。' not in text:
                continue
        if re.fullmatch(r'(?:[一二三四五六七八九十]+、)?(?:申请|报名|报考)(?:条件|资格|对象)', text):
            end = row.end()
            for extra in rows[i + 1:i + 10]:
                if not re.match(r'\d{1,2}[.、．]\D', extra[0].strip()) or extra.end() - row.start() > 240:
                    break
                end = extra.end()
            if end > row.end():
                yield body[row.start():end].strip(), ''
        previous = rows[i - 1][0].strip() if i else ''
        if (len(text) <= 48 and not re.search(r'[。，；：、！!?？）)】」”\d]$', text)
                and re.search(r'^(?:[（(]?\d{1,2}[）).．、](?!\d)|本细则|本办法|本通知|本次|本院)', text)):
            for extra in rows[i + 1:i + 5]:
                if (re.match(r'^(?:[（(]?\d+[）).．、]|[一二三四五六七八九十]+、)', extra[0].strip())
                        or extra.end() - row.start() > 220):
                    break
                text = body[row.start():extra.end()].strip()
                if re.search(r'[。；！?？》]$', text):
                    break
        yield text, previous if len(previous) < 25 else ''


def _excerpt(source, question, context=''):
    """Pick a literal passage, never append a generated claim to the original."""
    body = source['read_text']
    eligibility = re.search(r'哪[类种]|哪些(?:人|考生|学生|同学|应届生|申请人)|谁|条件|资格|要求|对象', question)
    registration = re.search(r'报名|申请|预选拔|(?:推免|保研)(?:通知|安排|细则|公告)?[。？?！!\s]*$', question)
    submission = re.search(r'材料(?![㐀-鿿]{0,10}学院)|提交|寄送|邮寄|清单', question)
    exam = re.search(r'面试|复试|考核', question)
    mentor = re.search(r'导师|师资|老师|教授|研究方向|研究领域', context or question)
    topic = official.joint_direction(context or question)
    focus = re.search(r'(?<![A-Za-z])AI(?:\s*for\s*Science|4S)?(?![A-Za-z])|人工智能|机器学习|深度学习',
                      context or question, re.I)
    direction = '+'.join(topic) if topic else (focus[0] if focus else '')
    candidates = []
    intent = context or question
    multiple = workflow_model.conflicting_admission_track(body, intent, {})
    in_scope = not multiple or workflow_model.names_requested_track(source.get('title', ''), intent, {})
    if (not (mentor or registration or submission or eligibility or exam or multiple)
            and re.search('招生(?:学科)?专业调整', source.get('title', ''))):
        # Keep the column headings and any preliminary-status qualification.
        # Do not present a single row from a larger table as a complete list.
        table = re.search(r'(?m)^表[：:]\s*20\d\d年[^\n]{1,40}招生专业[^\n]{0,30}\n'
                          r'专业代码\s+招生专业\s+学位类别\s+招生领域\s+学习方式\s+'
                          r'(?:\d{6}\s+[㐀-鿿]{2,24}\s+(?:专业|学术)学位\s+[㐀-鿿、]{2,32}\s+'
                          r'非?全日制\s+){1,4}最终以[^。\n]{1,66}为准。', body)
        if table and len(table[0]) <= 260 and _displayable(table[0]):
            return table[0]
    for line, previous in _passages(body):
        # A short heading such as “统考” can govern many following lines,
        # including dates that do not name the track themselves.
        if multiple:
            if workflow_model.conflicting_admission_track(line, intent, {}):
                in_scope = False
                continue
            if workflow_model.names_requested_track(line, intent, {}):
                in_scope = True
            if not in_scope:
                continue
        # Some schools embed the registration URL immediately after the date.
        # Retain the original lead-in only when the date range is complete.
        prefix = re.split(r'[，,。]\s*(?:网址|链接|地址)(?:为|是)?[：:]\s*https?://', line)[0]
        if prefix != line and _DATE.search(prefix):
            line = prefix
        step = registration and _APPLICATION_STEP.fullmatch(line)
        if step and re.search('不|仅|未|无|名单|确认|公示|录取|结果|更正|作废|推迟|取消|暂停|另行|截止|限|例外|[0-9]', step['instructions']):
            continue
        if step:
            line = step['lead']
        if not 12 <= len(line) <= 260 or not _displayable(line) or (not mentor and line.endswith(('：', ':'))):
            continue
        date = bool(_DATE.search(line))
        score = 0
        if mentor:
            if direction and not official.direction_matches(line, direction):
                continue
            if direction or re.search('研究方向|研究领域|研发方向|主要从事|研究兴趣|课题组', previous + line):
                score = 4 + 3 * bool(re.search('研究方向|研究领域|研发方向|课题组|主要从事|致力于', previous + line))
        else:
            if eligibility and re.search('应届|毕业生|申请者应|报名条件|申请条件|申请对象|报名对象|报考条件', previous + line):
                score = 12 + 2 * ('\n' in line and '应届' in line)
            if submission and re.search('邮戳|寄送|寄出|提交|邮寄|材料清单', line):
                relevant = bool(re.search(r'材料|邮戳|寄送|寄出|邮寄|提交截止', line))
                score = max(score, 5 + 4 * date + 2 * ('邮戳' in line)) if relevant else score
            window = re.sub(r'\s+', '', previous + line)
            if registration and (step or re.search('报名|预选拔|申请人于|网上申请', window)):
                in_window = bool(re.search('报名时间|申请时间|申请人于|网上报名|第一批次|报名日期', window))
                if not re.search(r'网上报名及缴费考生|完成网上报名.*提交|缴费.*提交|录取申请人|提交如下材料', window):
                    score = max(score, 3 + 4 * date + 2 * in_window)
            if registration and date and re.search(r'预?报名截止时间[：:]', line):
                score = max(score, 11)
            if exam and re.search('流程|内容|哪些', question) and re.search('考核内容包括', line):
                score = max(score, 10)
            if exam and re.search('(?:复试|面试|考核)(?:内容|科目|时间|形式|方式)', previous + line):
                score = max(score, 6 + 2 * date)
            if not (eligibility or submission or exam or registration) and re.search(r'本细则适用于|本办法适用于', line):
                score = max(score, 4)
        if score:
            start = body.find(line)
            if (previous and not _DATE.search(previous)
                    and not workflow_model.conflicting_admission_track(previous, intent, {})
                    and re.search(r'(?:报名时间|申请条件|报名条件|研究方向|研发方向|分为两批次报名)[。：:]?$', previous)):
                heading = body.rfind(previous, max(0, start - 28), start)
                if heading >= 0 and _displayable(body[heading:start]):
                    line = body[heading:start + len(line)]
            if len(line) <= 260:
                candidates.append((score, line))
    if candidates:
        return max(candidates, key=lambda x: x[0])[1]
    preview = (source.get('excerpt') or '').strip()
    if (multiple or (mentor and direction and not official.direction_matches(preview, direction))
            or (not mentor and preview.endswith(('：', ':')))
            or re.fullmatch(r'(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)?'
                            r'(?:申请|报名|报考|招生)(?:条件|材料|资格|要求|流程|对象|程序|办法)', preview)):
        return ''
    return preview if 0 < len(preview) <= 260 and preview in body and _displayable(preview) else ''


def _preserve_requested(data, question):
    """An explicitly requested, already read document remains an original only."""
    from .workflow_runtime import explicit_public_links

    goals = data.get('scope', {}).get('goals', [])
    if len(goals) != 1 or not data.get('read_documents_for_links'):
        return
    links = explicit_public_links(question, term(goals[0], 'platforms').split() or ('official', 'wechat'))
    requested = {identity(p, url) for p, urls in links.items() for url in urls}
    existing = {doc['doc_id'] for doc in data.get('cards', [])}
    for doc in data['read_documents_for_links']:
        if (doc['doc_id'] in existing or doc['goal_id'] != goals[0]['goal_id']
                or not doc.get('body', '').strip() or identity(doc['platform'], doc['url']) not in requested
                or doc.get('retrieval_method') == 'official_index'):
            continue
        card = Card(doc_id=doc['doc_id'], goal_id=doc['goal_id'], title=doc['title'], url=doc['url'],
                    platform=doc['platform'], publisher=doc.get('publisher', ''), summary='', read_text=doc['body'],
                    retrieval_method=doc.get('retrieval_method'), text_truncated=bool(doc.get('text_truncated')))
        data.setdefault('cards', []).append(card.model_dump())
        data.setdefault('documents', []).append(doc)
        data.setdefault('platform_status', {})[doc['platform']] = 'partial'
        existing.add(doc['doc_id'])


def _offer_column(data, columns, school, unit, version):
    # Leave the turn unsuccessful. A directory is a navigation aid, never evidence.
    root = COLUMNS.get(school)
    if (version or unit or not root or columns != {root} or data.get('school_plan_links')
            or data.get('prior_checked_links')):
        return
    data['school_plan_links'] = [dict(title=school + '招生栏目', url=root)]
    data['platform_reasons']['official'] = 'official_column_only'


async def retain(runtime, owner, row, request, data, budget, save):
    """No model retries. Keep approved evidence and separately attributed public links."""
    from .workflow_runtime import paragraphs
    _preserve_requested(data, request.question)
    cards = data.get('cards') or []
    if not cards:
        if (not runtime.fallback_search or budget.remaining() < 2
                or data['platform_reasons']['model'] == 'not_configured'):
            return False
        lookup = _lookup(runtime, owner, row, request, data)
        if not lookup:
            from . import zhihu_links
            return await zhihu_links.recover(runtime, owner, row, request, data, budget, save)
        version, scope, details, query, selected = lookup
        reading_question = _reading_question(request.question)
        goal = scope['goals'][0]
        school, unit = term(goal, 'school'), term(goal, 'department')
        save('searching')
        skipped, shown_people = set(), set()
        allowed_profiles = None
        if details:
            history = runtime.store.completed(owner, row['task'])
            latest = history[-1] if history else {}
            displayed = visible_documents(latest, request.displayed_doc_ids)
            allowed_profiles = {(identity('official', c['url']), c['title']) for c in latest.get('cards', [])
                                if c['platform'] == 'official' and c['doc_id'] in displayed}
            if not allowed_profiles:
                return False
        if request.question.strip() == '再找一些' or selected:
            previous = [c for turn in runtime.store.completed(owner, row['task'])
                        for c in turn.get('cards', []) if c['platform'] == 'official']
            skipped = {c['url'] for c in previous}
            if (unit or selected) and re.search('导师|教授|师资|老师|教师', query):
                shown_people = {_profile_name(c['title']) for c in previous} - {''}
            if selected:
                skipped.discard(selected.url)
                shown_people.discard(selected.name)
        from .official_direct import DIRECTORY_READS, admission_domain
        reads = []
        columns = set()
        observed = OBSERVED_COLUMNS.set(columns)
        collecting = DIRECTORY_READS.set(reads)
        direct = official.WORKFLOW_DIRECT_ONLY.set(True)
        all_pages = official.WORKFLOW_READ_ALL.set(True)
        exclude = official.WORKFLOW_SEEN_URLS.set(frozenset(skipped))
        priority = PREFERRED.set(selected)
        notice = None
        try:
            sources = await budget.wait(runtime._read_recovery(
                row, lambda: runtime.fallback_search(owner, query, original_query=True)), timeout=20)
            if sources and registration_when(reading_question) and budget.remaining() > 3:
                from .registration_notice import supplement

                try:
                    notice = await budget.wait(runtime._read_recovery(
                        row, lambda: supplement(sources, school, unit, reading_question, query)),
                        timeout=min(8, budget.remaining() - 1))
                except TimeoutError:
                    notice = None
                if notice:
                    sources = [notice, *sources]
        except (WebError, TimeoutError, OSError) as error:
            # Direct-only discovery uses WEB_UNAVAILABLE for an empty directory result too.
            # A timeout or unreadable page cannot prove a negative.
            if not (getattr(error, 'code', '') == 'WEB_UNAVAILABLE' and reads and all(reads)):
                if reads or isinstance(error, (TimeoutError, OSError)):
                    data['platform_reasons']['official'] = 'official_read_incomplete'
                _offer_column(data, columns, school, unit, request.expected_scope_version)
                return False
            sources = []
        finally:
            OBSERVED_COLUMNS.reset(observed)
            DIRECTORY_READS.reset(collecting)
            official.WORKFLOW_DIRECT_ONLY.reset(direct)
            official.WORKFLOW_READ_ALL.reset(all_pages)
            official.WORKFLOW_SEEN_URLS.reset(exclude)
            PREFERRED.reset(priority)
        docs, seen = [], {identity('official', url) for url in skipped}
        allowed = official.SCHOOL_DOMAINS.get(school)
        if unit and not allowed and not re.search('导师|教授|师资|老师|教师|研究方向', query):
            allowed = admission_domain(school)
        directories = official.FACULTY_DIRECTORIES.get((school, unit), ())
        topic = official.query_scope(query)[-1]
        focus = research_focus(topic)
        method = method_request(query)
        named = named_mentor({}, topic) if '研究方向' in topic else ''
        followup = request.question.strip()
        ai_followup = version and re.search(r'AI\s*for\s*Science|AI4S', topic, re.I) and (
            _AI_FOCUS.fullmatch(followup) or details or selected or followup == '再找一些')
        checked = False
        if selected:
            sources = sorted(sources, key=lambda item: item.get('url') != selected.url)
        for source in sources:
            url = official_url(source.get('url'), official.DOMAINS)
            body, title = source.get('read_text', ''), source.get('title', '')
            if (not url or not body.strip() or not title or source.get('platform') != 'official'
                    or source.get('read_status') != 'readable' or source.get('retrieval_method') != 'official_reader'
                    or not (official.institution_domain(url) == allowed if allowed else
                            any(official.institution_domain(url) == official.institution_domain(d) for d in directories))
                    or official.portal(url, title) or re.search('公示|名单|候补|拟录取|成绩排名', title)
                    or inactive_or_unrelated_notice(title, query)
                    or workflow_model.unrelated_nomination_notice(title, body, query, goal)
                    or workflow_model.conflicting_admission_track(title, query, goal)):
                continue
            checked = True
            if identity('official', url) in seen:
                continue
            if allowed_profiles is not None and (identity('official', url), title) not in allowed_profiles:
                continue
            if (named and _profile_name(title) != named) or _profile_name(title) in shown_people:
                continue
            if selected:
                person = _profile_name(title)
                if (not person or (url == selected.url) != (person == selected.name)
                        or (url != selected.url and not selected.more)):
                    continue
            seen.add(identity('official', url))
            gid = goal['goal_id']
            did = 'd' + sha256((gid + url).encode()).hexdigest()[:20]
            excerpt = joint_research(body, focus) if focus else _excerpt(source, reading_question, query)
            if method and not supports_method(source, excerpt):
                continue
            if ai_followup and (not excerpt or not official.direction_matches(excerpt, 'AI for Science')
                                or re.search('教改|课程|教学|招聘|讲座|尚未|不再|并非|不涉及', excerpt)):
                continue
            if focus and (not excerpt or not _displayable(excerpt)):
                continue
            if details and focus:
                from .faculty_energy import project_details
                excerpt = project_details(source, excerpt) or excerpt
            summary = policy_excerpt(source, school, query, reading_question) if not unit else None
            if summary is None:
                summary = literal_summary(source, reading_question, query, excerpt, _displayable,
                                          selected_name=selected.name if selected and url == selected.url else '')
            if _POSTAL.fullmatch(followup) or _LETTER.fullmatch(followup):
                summary = _postal_item(summary, body, followup)
                if not summary:
                    continue
            card = Card(doc_id=did, goal_id=gid, title=title, url=url, platform='official',
                        summary=summary,
                        read_text=body, retrieval_method='official_reader',
                        text_truncated=bool(source.get('text_truncated')), invitation=source.get('invitation'))
            if shown_people and _profile_name(title):
                shown_people.add(_profile_name(title))
            cards.append(card.model_dump())
            docs.append(dict(doc_id=did, goal_id=gid, title=title, url=url, platform='official', publisher='',
                             body=body, paragraphs=paragraphs(body), text_truncated=card.text_truncated,
                             retrieval_method=card.retrieval_method, created_at=source.get('created_at') or ''))
        if selected and not any(c['url'] == selected.url for c in cards):
            data['platform_reasons']['official'] = 'official_read_incomplete'
            return False
        if not cards:
            if reads and not all(reads):
                data['platform_reasons']['official'] = 'official_read_incomplete'
            elif checked or reads:
                if skipped:
                    data['platform_reasons']['official'] = 'no_additional_originals'
                elif focus or method:
                    data['platform_reasons']['official'] = 'no_matching_direction'
            _offer_column(data, columns, school, unit, request.expected_scope_version)
            return False
        cards = newest_intake(cards, query)
        if registration_when(reading_question):
            dated = [card for card in cards if _DATE.search(card['summary'])
                     and re.search('报名|申请人|预选拔|网上申请', card['summary'])
                     and not re.search('报名前须|离校证明|报名后，请将', re.sub(r'\s+', '', card['summary']))
                     and not re.search('招生计划|专业调整|学科调整', card['title'])]
            if dated:
                primary = [card for card in dated if notice and card['url'] == notice['url']]
                cards = primary or dated
            else:
                # Keep the original for follow-ups without presenting unrelated deadlines.
                for card in cards:
                    if _DATE.search(card['summary']):
                        card['summary'] = ''
        if asks_for_materials(request.question):
            cards = [card for card in cards if not wrong_material_stage(card, query) and not (
                re.search('专业调整|学科调整|专业目录|招生计划', card['title'])
                and not asks_for_materials(card['read_text']))]
            if not cards:
                data['platform_reasons']['official'] = 'no_application_checklist'
                return False
        kept = {card['doc_id'] for card in cards}
        docs = [doc for doc in docs if doc['doc_id'] in kept]
        if not version:
            version = runtime.store.commit_confirmed_scope(owner, row['task'], row['id'], row['claim'],
                                                           request.expected_scope_version, scope, [])
        data.update(scope_version=version, scope=scope, raw_question=request.question, questions=[],
                    cards=cards, documents=docs, answer_blocks=[])
        data.setdefault('platform_status', {})['official'] = 'partial'
        data['platform_reasons'].pop('official', None)
    shown = [card['doc_id'] for card in cards[:10]]
    data.update(can_continue=True, displayed_doc_ids=shown, exposed_doc_ids=shown)
    data.pop('owner_for_links', None)
    data.pop('read_documents_for_links', None)
    return True
