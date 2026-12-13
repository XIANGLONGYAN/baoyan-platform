"""Editorial instructions for the workbench's final answer, after retrieval."""
import re

ROLE_GUIDANCE = (
    '青年人才计划、青年基金只说明项目或荣誉，不能推断年龄或年轻PI身份。'
    '主持项目、招聘博士后、课题组主页链接都不能证明独立带组。'
    'PI、课题组负责人等身份需有同一位教师的明确原文依据；保留具体项目、入选计划、博士后单位等独立事实。'
)
_AGE = r'(?:(?:比较|相对|偏|较|很)?年轻|青年|新锐|新生代)(?:的)?'
_ROLE = re.compile(
    r'(?P<intro>属于|可视为|算是|作为|担任|现任|是一名|是一位|是|为)?'
    r'(?P<age>' + _AGE + r')?[ \t]{0,3}(?P<role>(?:独立)?(?<![a-z])(?<!聚酰亚胺（)(?<!聚酰亚胺\()'
    r'PI(?![a-z0-9]|薄膜|材料|树脂|纤维|基|膜|复合|层)|'
    r'(?:研究团队|团队|实验室|课题组|研究组|课题)(?:负责人|组长|带头人)|'
    r'(?:独立|自行)?(?:领导|带领|负责|主持|组建)(?:该|本|自己的|一个)?(?:研究团队|团队|课题组|研究组|实验室)|'
    r'(?:独立|自行)?带组)(?!项目|任务|课程|管理|建设)(?:人选|候选人)?', re.I)
_UNCERTAIN = re.compile(r'未(?:能|见|说明|提及|明确)|不(?:能|确定|清楚|足以)|无法|是否|缺乏|没有(?:说明|依据|证据)|并非|不是|不再|不担任|未担任|未带组|未曾')
_OTHER = re.compile(r'招募|招聘|寻求|欢迎|诚邀|师从|合作导师|其导师|博士后导师|有望|拟任|计划(?!项目|并)|希望|要求|不担任|不是|不再|曾任|曾是')


def role_claim(text):
    return bool(_ROLE.search(text))


def ground_roles(text, quotes):
    """Keep verified clauses. Age and lab leadership need direct, same-person official evidence."""
    if not role_claim(text):
        return text
    names = {title for title, _ in quotes if re.fullmatch(r'[㐀-鿿]{2,4}', title)}
    subject = None

    def supported(role, age):
        for title, quote in quotes:
            if (subject and subject != {title}) or (not subject and len(names) > 1):
                continue
            for part in re.split(r'[，。；！？\n]', quote):
                if not part or _UNCERTAIN.search(part) or _OTHER.search(part):
                    continue
                if title in names and re.search(r'(?:负责人|组长|PI)[：:]?([㐀-鿿]{2,4})$', part, re.I) and title not in part:
                    continue
                for found in _ROLE.finditer(part):
                    if (found['role'].upper() == role.upper() and (not age or found['age'])):
                        return True
        return False

    def replace(match):
        if supported(match['role'], match['age']):
            return match[0]
        if match['age'] and supported(match['role'], False):
            return (match['intro'] or '') + match['role']
        return ''

    output = []
    changed = False
    carry = ''
    for part in re.finditer(r'([^，,。；;！？\n]+)([，,。；;！？\n]*)', text):
        clause, stop = part.groups()
        mentioned = {name for name in names if name in clause}
        if mentioned:
            subject = mentioned
        claim = _ROLE.search(clause)
        if claim and not _UNCERTAIN.search(clause):
            cleaned = _ROLE.sub(replace, clause)
            if cleaned != clause:
                changed = True
                cleaned = re.sub(r'^(?:并且|并|且|的)(?=主持|入选|获得|研究|曾|在|从事)', '', cleaned)
                if mentioned:
                    for name in mentioned:
                        cleaned = re.sub(r'^' + re.escape(name) + r'(?:是|为)?(?:并|且|兼|的)(?=主持|入选|获得|研究|曾|在|从事)', name, cleaned)
                        if re.fullmatch(re.escape(name) + r'(?:是|为)[㐀-鿿]{2,30}(?:大学|学院|研究所)的?', cleaned):
                            cleaned = name
                cleaned = re.sub(r'(?:[、：:]|并且|也是|并|兼|且|同时|可见|因此|可认为|被视|被认定|被称)+$', '', cleaned.strip())
                if cleaned in names or (claim['intro'] and cleaned == clause[:claim.start()]
                                        and re.fullmatch('[㐀-鿿]{2,4}', cleaned) and cleaned not in {'该老师', '该导师'}):
                    carry, cleaned = cleaned, ''
                if cleaned in {'', '其', '他', '她', '该导师', '该老师'}:
                    if output and stop and stop[0] in '。；;！？\n':
                        output[-1] = output[-1].rstrip('，,') + stop
                    continue
                clause = cleaned
        if carry:
            if not mentioned:
                clause = carry + '：' + clause.lstrip()
            carry = ''
        output.append(clause + stop)
    return ''.join(output).strip().rstrip('，,') if changed else text


MENTOR_STYLE = ROLE_GUIDANCE + (
    '教师姓名以所引个人主页的姓名标题为准。只有履历或论文而没有姓名时不猜人名，不以论文合作者替代主页主人。'
    '导师推荐、比较或评价：首句直接以姓名和研究方向或具体比较开头，逐人简洁陈述。'
    '不用“根据材料/来自点点/以下信息”等导语，不写检索步骤、平台身份、成段免责声明或结尾套话。'
    '只写材料支持的内容，缺失的一般字段省略。用户点名询问却缺少依据时，最多一句说明具体缺口。'
    '个人体验用“有学生提到”等归因贴在对应评价前，保留材料原有的不确定性；'
    '仅有个人帖转述时，以“有学生提到”等方式呈现体验；没有官网或权威原文佐证的具体招生指标、硬性门槛、头衔与论文数字省略。不要引用绝对化的个人赞美。不把资料中没提到写成现实中不存在。'
    '当本轮要求原文明示某个主题时，用原文措辞核对。若只有相关研究方向，标明原文所用的词和与该主题的关系。'
    '导师一览表逐行对应导师、学院、方向与课题，不能把不同行的信息合成一个人的经历。'
    '只有催化研究的材料时不添加机器学习。只有拟研究课题时不能说课题已开展或已发表。'
    '保留支持结论的原文引用，不在正文反复介绍引用渠道。只有一人有依据就只写一人。'
)


def instructions(question):
    return MENTOR_STYLE if re.search(r'导师|老师|课题组|(?<![a-z])PI(?![a-z])', question or '', re.I) else ''


def check_profile_names(text, sources):
    """Reject a named recommendation contradicted by its cited profile headings."""
    if not sources or any(doc.get('platform') != 'official' for doc in sources):
        return
    names = set()
    for doc in sources:
        title = doc.get('title', '').strip()
        if not re.fullmatch(r'[㐀-鿿]{2,4}', title):
            return
        body = doc.get('body', '').lstrip()
        if not (re.match(re.escape(title) + r'\s*[-—|｜].*(?:大学|学院|研究所)', body)
                or re.fullmatch(r'[㐀-鿿]{2,30}(?:大学|学院|研究所)[ \t\-—|｜]+' + re.escape(title),
                                body.split('\n', 1)[0].strip())):
            return
        names.add(title)
    for name in re.findall(r'(?m)^\s*([㐀-鿿]{2,4}?)(?=是[㐀-鿿]{2,28}(?:大学|学院|研究所)[㐀-鿿]{0,18}(?:教授|博导|研究员))', text):
        if name not in names and name not in {'这位', '该导师', '该老师', '该教师', '其身份', '这位老师', '这位教师', '该教授', '他曾', '她曾'}:
            raise ValueError('Use the exact faculty name of the cited profile: ' + ', '.join(sorted(names)))
    for match in re.finditer(
            r'(?m)^\s*(?:[-*•\d.、]+\s*)?(?:推荐|首推|推荐关注|优先推荐)?\s*\**'
            r'([㐀-鿿]{2,4}?)(?:老师|教授|研究员)?\**[：:]', text):
        name = match[1]
        if name in names or name in {'方向', '推荐', '研究方向', '学术背景', '推荐理由', '研究领域', '评价',
                                      '招生', '招生专业', '个人主页', '背景', '官网', '建议', '课题组'}:
            continue
        if '推荐' in match[0] or '首推' in match[0] or '教授' in match[0] or '老师' in match[0]:
            raise ValueError('Use the exact faculty name of the cited profile: ' + ', '.join(sorted(names)))


async def revise_saved(store, owner, task, turn):
    """Re-edit a selected completed turn; preserve its sources, input and raw retrieval."""
    import json
    from copy import deepcopy
    from pydantic import BaseModel, Field
    from .workflow_model import model_json

    class Revision(BaseModel):
        texts: list[str] = Field(min_length=1)

    row = store.turn(owner, task, turn)
    data = json.loads(row['data'])
    question = json.loads(row['request'])['question']
    original = data.get('answer_blocks', [])
    if row['state'] != 'completed' or not original or not instructions(question):
        return 'not_applicable'
    if data.get('mentor_answer_revision') == 1:
        return 'already_revised'
    payload = {'question': question, 'answers': [
        {'text': block['text'], 'references': [c.get('label', '') for c in block['citations']]}
        for block in original]}
    prompt = MENTOR_STYLE + '这是对已有回答的编辑，仅修改措辞，不能补写事实、推断姓名、评价或方向。按原顺序逐条输出texts，条数不变，每条引用留在原处。'
    result = Revision.model_validate(await model_json('compose', payload, 'deepseek-flash', Revision, prompt_override=prompt))
    if len(result.texts) != len(original) or any(not text.strip() or len(text)>4000 for text in result.texts):
        raise ValueError('Invalid revised answer count or length')
    data['mentor_answer_before_revision'] = deepcopy(original)
    data['answer_blocks'] = [{**block, 'text': text.strip()} for block, text in zip(original, result.texts)]
    data['mentor_answer_revision'] = 1
    with store.db() as db:
        changed = db.execute("UPDATE search_turns SET data=? WHERE owner=? AND task=? AND id=? AND state='completed' AND data=?",
                             (json.dumps(data, ensure_ascii=False), owner, str(task), str(turn), row['data']))
        return 'revised' if changed.rowcount else 'changed_during_edit'
