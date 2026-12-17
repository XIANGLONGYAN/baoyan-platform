"""Select complete, contiguous excerpts when model synthesis is unavailable."""

import re

from . import workflow_model
from .admission_segments import (admission_segments, asks_for_materials, charter_registration, checklist_only, degree_passage,
                                 doctoral_postal_list, registration_groups, special_registration)
from .official_materials import applied_to_materials
from .public_terms import public_terms


_COHORT = re.compile(r'(?<!\d)(20\d{2})\s*[年级届]')
_ADMISSION = re.compile(r'招生|推免|推荐免试|报名|报考|复试|免试攻读')
_ITEM = re.compile(r'^(?:[（(](\d{1,2})[）)]|(\d{1,2})[、．.](?!\d))\s*\S')
_LIST_END = re.compile(r'^[一二三四五六七八九十]+、|^附件[一二三四五六七八九十\d]|^【[^】]+】$')
_UNSAFE = re.compile(r'名单|成绩排名|学号|证件号|录取结果|电话|邮箱|地址|姓名\s*[:：]|(?:报考|报名|申请|考生)编号')
_SKIP = re.compile(r'@|https?://|www\.|电话|联系人|名单|公示|证件号|学号|1[3-9]\d{9}|\]\(|[<>]'
                   r'|姓名\s*[:：]|(?:考生|报名|申请)编号\s*[:：]?\s*[\da-z]{4,}', re.I)
_METHOD = r'(?<![a-z])(AI|人工智能|机器学习|深度学习)(?![a-z])'
_APPLICATION = (_METHOD + r'\s*(?:算法|模型|方法)?'
                r'(?:用于|应用于|研究(?!方向|领域|兴趣|方法|课题|导师|老师)|辅助|指导|驱动|进行|做|加(?!速|强|工)|[+＋]|'
                r'(?=[㐀-鿿]{2,8}设计))\s*')
FOCUSED = re.compile(
    r'(?:请问|请|帮我)?(?:有没有|有哪些|是否有|找找|还有|想找)?(?:用|做|利用|研究|从事)?\s*'
    + _APPLICATION + r'([\u3400-\u9fff]{2,12}?)(?:相关的?|方向的?|的)?(?:导师|老师|教授|教师)?(?:推荐)?[?？。]?', re.I)


def displayable_excerpt(text):
    # Neither half of a wrapped quotation is a self-contained excerpt.
    return not _SKIP.search(text) and text.count('“') == text.count('”') and public_terms(text) == text


def research_focus(topic):
    # Strip only a general teacher request, never a name, a cohort or another constraint.
    topic = re.sub(r'^(?:(?:AI\s*for\s*Science|AI4S|科学智能)\s*(?:相关的?|方向的?)?\s*)?'
                   r'(?:导师推荐|导师|教师|师资)[，,。？?]?\s*',
                   '', topic.strip(), flags=re.I)
    return FOCUSED.fullmatch(topic)


def unsupported_intersection(topic):
    return (re.search('导师|教授|老师|师资|教师', topic) and re.search(_APPLICATION, topic, re.I)
            and not research_focus(topic))


def joint_research(body, focus):
    "Require a direct method-to-application relation, not co-occurring topic words."
    method, subject = focus.groups()
    # A concrete learning method is evidence for an AI request, never the reverse.
    if method.lower() in ('ai', '人工智能'):
        method = r'(?:(?<![a-z])AI(?![a-z])|人工智能|机器学习|深度学习)'
    pattern = re.escape(subject)
    if subject.endswith('设计') and len(subject) >= 4:
        pattern = re.escape(subject[:-2]) + r'(?:结构|的|(?:和|与)[㐀-鿿]{2,6})?设计'
    connection = re.compile(
        method + r'(?:算法|模型|方法|势|特征算法)?(?:开发)?(?:辅助|用于|及其在|驱动|指导|进行|研究|设计|在|做)'
        r'(?:设计(?:合成|反应|工艺)(?:路线|路径|流程)[，、,](?:(?:工艺|条件|过程)优化[，、,])?)?' + pattern
        + '|' + method + r'(?:、[㐀-鿿]{2,10}){0,3}、' + pattern
        + r'(?:、[㐀-鿿]{2,10}){0,3}交叉研究', re.I)
    for passage in re.split(r'(?<=[。；;！？])|\n', body):
        if subject == '材料':
            if (10 <= len(passage.strip()) <= 260 and not _UNSAFE.search(passage)
                    and displayable_excerpt(passage) and applied_to_materials(passage.strip(), focus[1])):
                return passage.strip()
            continue
        if (10 <= len(passage.strip()) <= 260 and connection.search(passage)
                and not _UNSAFE.search(passage)
                and not re.search(r'未涉及|不涉及|不从事|未开展|不包括|尚未|暂不|不相关|并未|未用|不使用|没有|并非|未将|'
                                  r'不做|不再|尚无|无关|不用于|不能|未能|无直接|暂未|不采用', passage)):
            return passage.strip()
    return ''


def newest_intake(cards, query):
    """Do not answer an undated application question with a mixture of intakes."""
    if (len(cards) < 2 or not _ADMISSION.search(query)
            or re.search(r'20\d\d|历年|往年|对比|比较|近[一二三四五\d]+年|导师|老师|师资', query)):
        return cards
    cohorts = {}
    for card in cards:
        title = card['title']
        years = set(_COHORT.findall(title))
        if len(years) == 1 and _ADMISSION.search(title):
            cohorts[card['doc_id']] = years.pop()
    if len(set(cohorts.values())) < 2:
        return cards
    latest = max(cohorts.values())
    return [card for card in cards if cohorts.get(card['doc_id']) == latest]


_LATER_MATERIALS = re.compile(
    r'二次申请|改报|调剂|第[二三四2-4]批|复试|面试|补录|录取|入学报到|第二轮|二轮|考核|复审|资格审核')
_MATERIAL_HEADING = re.compile(
    r'(?m)^[ \t]*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)([^\n。；]{2,36})[ \t]*$')


def wrong_material_stage(card, query):
    """Skip a later-stage excerpt, not a condition within a primary checklist."""
    if _LATER_MATERIALS.search(re.sub('考核录取工作(?:通知|办法|细则)', '', query)):
        return False
    title, body, piece = card['title'], card['read_text'], card['summary']
    if not piece.strip() or not _ADMISSION.search(query + title):
        return False
    first = piece.strip().partition('\n…\n')[0].strip()
    if not first:
        return False
    # Do not search the entire notice or individual checklist items for keywords:
    # a shared checklist can contain qualifications for unsuccessful applicants.
    rows = first.splitlines()
    lead = rows[0].strip()
    if _ITEM.match(lead) and len(rows) > 1:
        lead = ''
    if re.search(r'二次申请|申请改报|改报志愿|调剂申请|第[二三四2-4]批(?:次)?(?:申请|报名)|'
                 r'收到(?:复试|面试)通知|(?:进入|参加|通过)(?:复试|面试)的考生|'
                 r'(?<!未)(?:拟录取考生|录取后)|(?:复试|面试)(?:阶段|时|前|报到|材料)', lead):
        return True
    if re.search(r'复试(?:安排|通知|材料)|二次申请|改报志愿|调剂公告|拟录取考生|录取后', title):
        return True
    pos = body.find(first)
    if pos < 0 or body.count(first) != 1:
        return False
    headings = [m[1].strip() for m in _MATERIAL_HEADING.finditer(body, 0, pos)]
    return bool(headings and re.fullmatch(
        r'(?:拟?录取|复试|面试|二次申请|改报志愿|调剂)(?:安排|程序|阶段|材料|申请材料|工作)?', headings[-1]))


def _list_after(body, heading):
    """Do not label the first few requirements of an incomplete list as the list."""
    rows = list(re.finditer(r'[^\r\n]+', body))
    for i, row in enumerate(rows):
        if not heading.search(row[0].strip()):
            continue
        start, end = row.start(), row.end()
        count = 0
        for part in rows[i + 1:]:
            line = part[0].strip()
            if not line or _LIST_END.match(line):
                break
            number = _ITEM.match(line)
            if number:
                if int(number[1] or number[2]) != count + 1:
                    return ''
                count += 1
            elif not (count and line.startswith(('*', '注：', '注:'))):
                # Prose, a wrapped line or a following section is not a numbered item.
                if count and re.match('欢迎|每年招收|课题组网站|学术兼职|代表性论文', line):
                    break
                return ''
            if part.end() - start > 560:
                return ''
            end = part.end()
        if count >= 2:
            return body[start:end].strip()
    return ''


def _research_details(body):
    sections = re.search(r'(?m)^[ \t]*(?:算法与方法学|研究方法)[：:][^\n]{8,200}\n'
                         r'\s*应用方向[^\n]{8,200}', body)
    if sections:
        return sections[0]
    details = _list_after(body, re.compile(r'具体(?:研究|研发)方向如下[：:]$'))
    if details:
        return details[details.index('具体'):]
    return ''


def _exam_details(body):
    match = re.search(r'(?m)^复试时间[：:][^\n]{5,60}\n复试具体要求[：:]\n'
                      r'(?:[（(]\d+[）)][^\n]{1,62}\n){0,3}[（(]\d+[）)]复试内容[：:][^\n]{4,115}。', body)
    return match[0] if match else ''


def _registration_batches(body):
    match = re.search(r'(?m)^[^\n]{0,35}分为两批次报名。[ \r\n]*第一批次[：:][^\n]{8,80}\s*'
                      r'第二批次[：:][^\n]{8,180}。[ \r]*$', body)
    return match[0].strip() if match else ''


def _same_deadline(body, primary):
    """Online registration and the subsequent document review may share a deadline."""
    if '网上报名' not in re.sub(r'\s+', '', primary):
        return ''
    step = re.search(r'(?m)^完成网上申请的学生于\s*(\d{1,2}\s*月\s*\d{1,2}\s*日)前提交资格审查材料'
                     r'(?=\s*至电子邮箱)', body)
    if step and re.sub(r'\s+', '', step[1]) + '前' in re.sub(r'\s+', '', primary):
        return step[0]
    return ''


def literal_summary(source, question, query, primary, displayable, *, selected_name=''):
    """Keep dates, conditions and lists in their own source. Never generate a missing fact."""
    title, body = source['title'], source['read_text']
    if source.get('text_truncated') and (
        '博士研究生' in title and asks_for_materials(question)
        or re.search(r'[博硕]士(?:研究)?生', title) and re.search('条件|要求|资格|报名时间|截止', question)
    ):
        return ''
    if doctoral_postal_list(title, body, question):
        # An isolated eligibility condition cannot stand in for an invalid or incomplete list.
        return '\n…\n'.join(admission_segments(title, body, question, query))
    from .admission_zju_mse import summary
    if result := summary(source, query, displayable):
        return result
    if re.search(r'导师|老师|师资|研究方向', query):
        if (primary and primary.endswith(('：', ':')) and not source.get('text_truncated')
                and (selected_name or '研究方向' in question) and '详细' not in question):
            from .official import query_scope, split_site_labels
            from .workflow_fallback import named_mentor

            name = selected_name or named_mentor({}, query_scope(query)[-1])
            if name and split_site_labels(title, None)[0] == name and body.count(primary) == 1:
                # Include a list only when it starts immediately after this teacher's introduction.
                tail = body.partition(primary)[2]
                text = _research_details(body)
                if text and tail.lstrip().startswith(text):
                    excerpt = primary + tail[:tail.index(text) + len(text)]
                    if len(excerpt) <= 600 and displayable(excerpt) and not _UNSAFE.search(excerpt):
                        return excerpt
        if primary and '详细' in question and '方向' in question:
            text = _research_details(body)
            if text and displayable(text) and not _UNSAFE.search(text):
                return text
        return primary
    if not _ADMISSION.search(title) or source.get('text_truncated'):
        return primary
    from .registration_notice import department_instruction, timing
    from .campus_admissions import registration_when
    # A general brochure request often lands on a pointer to a catalogue.
    # Prefer complete, validated application clauses from the same publication.
    overview = re.search(r'([博硕]士)(?:研究)?生招生(?:简章|章程)[？?。]?$', re.sub(r'\s+', '', question))
    if (overview and overview[1] in title and re.search('招生章程|招生简章', title)
            and not re.search('专项|推免|直博|定向|退役|少数民族|士兵|分校|补充|修订|更正|报考点|目录|学费|条件|要求|时间|费用|材料清单|考核',
                              query + title + question)):
        window = charter_registration(title, body, '报名时间', query)
        conditions = degree_passage(title, body, '报考条件', query)
        parts = []
        for part in (window, conditions):
            if (part and part in body and displayable(part) and not _UNSAFE.search(part)
                    and len('\n…\n'.join([*parts, part])) <= 800):
                parts.append(part)
        if parts:
            return '\n…\n'.join(parts)
    if registration_when(question):
        period = timing(title, body)
        if period is not None:
            return period if displayable(period) else ''
        instruction = department_instruction(title, body)
        if instruction is not None:
            return instruction if displayable(instruction) else ''
    for extract in (degree_passage, special_registration, charter_registration, registration_groups):
        passage = extract(title, body, question, query)
        if passage is not None:
            return passage if displayable(passage) else ''
    if title.endswith('招收推免生综合考核实施细则') and re.search('面试|复试|考核', query):
        from .admission_zju_assessment import excerpt as interview_excerpt
        if interview := interview_excerpt(source, query):
            return interview
    if source.get('url', '').startswith('http://www.cs.zju.edu.cn/csen/'):
        from .admission_zju_cs import excerpt
        literal = excerpt(source, question, query)
        if literal is not None:
            return literal
    only_materials = checklist_only(question)
    if '招生计划' in title and not only_materials:
        # A one-row excerpt would present a single major as the entire quota.
        # Keep the degree headers, the plan title (including 增量 when present)
        # and the notes together. Do not calculate totals from merged cells.
        plan = re.search(
            r'(?m)^[^\n]{5,82}招生计划(?:（增量计划）)?[ \t]*\n'
            r'学位类型\s+招生专业\s+学习方式\s+招生计划\s+备注\s+'
            r'[^。]{10,286}以上计划包含[^。]{1,60}。\s*我院将根据[^。]{1,80}调整上述招生计划。', body)
        if (plan and '全日制' in plan[0] and displayable(plan[0]) and not _UNSAFE.search(plan[0])
                and not workflow_model.conflicting_admission_track(plan[0], query, {})):
            return plan[0]
    fragments = []

    def add(part, *, conditional_list=False):
        if not part or part not in body or not displayable(part) or _UNSAFE.search(part):
            return
        if conditional_list:
            # A shared checklist may reserve one numbered item for direct
            # doctoral candidates. Keep its full condition, never just the item.
            check = re.sub(r'申请直博者须提交|申请直接攻读博士学位的申请人还须提供', '', part)
        else:
            check = part
        if workflow_model.conflicting_admission_track(check, query, {}):
            return
        if not any(part in existing for existing in fragments):
            fragments.append(part)

    if asks_for_materials(question):
        checklist = _list_after(body, re.compile(r'(?:申请|提交)材料清单[：:]?$|'
                                                  r'请申请人按顺序准备好如下材料[^。]{0,50}。$'))
        if checklist and not re.search('仅硕士|只看硕士|排除|不含', query):
            add(checklist, conditional_list=True)
    if not only_materials and (re.search('报名|申请时间|什么时候|截止', question) or (
            '招生' in question and not re.search('条件|材料清单|要求|考核', question))):
        add(_registration_batches(body))
    group = admission_segments(title, body, question, query)
    if group and '博士研究生招生简章' in title and '缴纳报名考试费' in group[0]:
        # A form printed from the registration site can also contain the word
        # 报名. Prefer the complete dated steps over a loosely matched line.
        return '\n…\n'.join(group)
    if only_materials and (fragments or group):
        return '\n…\n'.join(dict.fromkeys(fragments + group))
    if primary and primary not in ''.join(fragments):
        add(primary)
    if re.search('报名|申请时间|截止', question):
        add(_same_deadline(body, primary))
    if re.search('复试|面试|考核', question):
        add(_exam_details(body))
    # A later step often only applies to students meeting the previous step.
    # Add the validated group intact and drop shorter copies of its own lines.
    if group:
        fragments = [part for part in fragments if not any(part in full for full in group)]
        fragments.extend(group)
    return '\n…\n'.join(fragments) or (primary if not _UNSAFE.search(primary) else '')
