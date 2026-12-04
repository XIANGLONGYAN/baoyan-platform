"""Grounded presentation generation; concrete contact values never enter model context."""
import re

from baoyan.model_api import ModelConfig, ModelError, private_completion as json_completion
from ...profile_intake.context import SEMANTICS, profile_facts
from ...profile_intake.store import canonical
from ..resume.assist import Facts
from ..resume.model import ResumeContent
from ..grounding import clean_generated_text, FORMAL_CONTENT, merge_usage, REWRITE
from .model import GeneratedSlides, PptContent, Slide, SlideText
from .render import validate_layout

MAX_CONTEXT = 80000
PRIVATE = re.compile(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
                     r'|(?<!\d)\d{17}[0-9Xx](?!\d)'
                     r'|(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)'
                     r'|(?<!\d)(?:0\d{2,3}[- ]?)\d{7,8}(?!\d)')
SENSITIVE_KEY = re.compile(r'phone|email|mobile|identity|id_?number|id_?card|身份证|电话|手机|邮箱', re.I)
PLACEHOLDER = '[已隐去]'
PHONE_RUN = re.compile(r'(?<![\w])\+?\d[\d() -]{7,28}\d(?![\w])')


def private_values(profile):
    values = []
    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if SENSITIVE_KEY.search(str(key)) and isinstance(child, (str, int)) and str(child).strip():
                    values.append(str(child).strip())
                else:
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    if profile:
        walk(profile.original_profile)
    return values


def sanitize(value, secrets=()):
    if isinstance(value, str):
        for secret in sorted(secrets, key=len, reverse=True):
            value = value.replace(secret, PLACEHOLDER)
        value = PRIVATE.sub(PLACEHOLDER, value)
        return PHONE_RUN.sub(lambda match: PLACEHOLDER if len(re.sub(r'\D', '', match[0])) >= 10 else match[0], value)
    if isinstance(value, dict):
        return {key: sanitize(child, secrets) for key, child in value.items() if not SENSITIVE_KEY.search(key)}
    if isinstance(value, list):
        return [sanitize(child, secrets) for child in value]
    return value


def evidence(profile):
    return [item.model_copy(update={'text': sanitize(item.text, private_values(profile))})
            for item in profile_facts(profile) if not SENSITIVE_KEY.search(item.field_path or '')] if profile else []


def context_limit(payload):
    if len(canonical(payload)) > MAX_CONTEXT:
        raise ModelError('MATERIAL_CONTEXT_TOO_LARGE', 422)


def check(slide, facts):
    text = '\n'.join([slide.title, *slide.bullets, slide.notes])
    reason = facts.problem(text)
    if PLACEHOLDER in text or sanitize(text) != text:
        reason = '不能新增联系信息'
    if reason:
        error = ModelError('PPT_UNSUPPORTED_FACT', 422)
        error.reason = reason
        error.sentence = next((line for line in text.splitlines() if facts.problem(line)), text)
        raise error


def clean_slide(slide, facts, notes=None):
    return slide.model_copy(update={
        'title': clean_generated_text(slide.title, facts, notes=notes).strip(),
        'bullets': [clean_generated_text(b, facts, notes=notes).strip() for b in slide.bullets],
        'notes': clean_generated_text(slide.notes, facts, notes=notes).strip(),
    })


async def generate(payload, profile, target=None, *, missing_information=None):
    facts = evidence(profile)
    context = sanitize({'purpose': payload.purpose, 'duration_minutes': payload.duration, 'requirements': payload.requirements,
                        'suggested_slide_count': {3: 6, 5: 8, 8: 11}[payload.duration],
                        'profile_facts': [e.model_dump() for e in facts], 'application': target}, private_values(profile))
    context_limit(context)
    guide = ('你为保研学生制作简体中文16:9演示稿。每页给出layout、title、bullets、notes（自然口语讲稿）。'
        '第一页用cover封面；总页数不少于8页时第二页可用agenda目录，页数少时不用目录；封面和结束页之外的页面都要讲具体内容；section用于章节过渡；bullets用于普通要点；two_column用于两组对照内容；timeline用于经历时间线，每条以资料里已有的年月开头，没有日期不写；最后一页用closing结束页。每页要点简洁，标题不超过30字，要点每条不超过70字。'
        '仅以profile_facts为事实来源，不编造学校、经历、成果、成绩、数字、能力或论文。'
        '没有的事实直接省略；申请是写作场景，不是学生经历。讲稿也必须核对事实。'
        '不要页码或时长数字进入正文，不输出联系方式或内部证据编号，不在页面或讲稿里解释写作规则。' + SEMANTICS + FORMAL_CONTENT)
    guard = Facts(ResumeContent(), facts, requirements=context['requirements'], allow_intent=True)
    usage = {}
    for attempt in range(2):
        result, more, model = await json_completion(ModelConfig.from_env(), guide if attempt == 0 else guide + REWRITE,
                                                    context, GeneratedSlides, max_tokens=11000)
        usage = merge_usage(usage, more)
        notes = []
        result.slides = [clean_slide(slide, facts, notes) for slide in result.slides]
        rejected = []
        for slide in result.slides:
            try:
                check(slide, guard)
            except ModelError as error:
                rejected.append({'reason': error.reason, 'sentence': error.sentence})
        if not rejected:
            break
        if attempt:
            raise ModelError('PPT_UNSUPPORTED_FACT', 422)
        context = sanitize({**context, 'rejected': rejected}, private_values(profile))
        context_limit(context)
    if missing_information is not None:
        missing_information.extend(list(dict.fromkeys([*notes, *result.missing_information]))[:25])
    content = PptContent(slides=[Slide(**slide.model_dump()) for slide in result.slides])
    validate_layout(content, payload.template)
    return content, facts, model, usage


async def revise(payload, profile, *, missing_information=None):
    base = next(slide for slide in payload.content.slides if slide.id == payload.slide_id)
    secrets = private_values(profile)
    facts = evidence(profile)
    local = sanitize({'title': base.title, 'bullets': base.bullets, 'notes': base.notes}, secrets)
    context = sanitize({'slide': base.model_dump(), 'instruction': payload.instruction,
                        'profile_facts': [e.model_dump() for e in facts]}, secrets)
    context_limit(context)
    result, _, _ = await json_completion(ModelConfig.from_env(),
        '只修改选中的这一页PPT，返回layout、title、bullets、notes。保留原意，语言简练。'
        '指令只控制表达，不授权补造事实；只能引用原页和profile_facts中的事实。'
        '版式可用cover封面、agenda目录、section章节、bullets要点、two_column双栏、timeline时间线、closing结束页。时间线只使用资料已有年月。'
        '不添加联系方式；保留否定和计划时态。' + SEMANTICS + FORMAL_CONTENT,
        context, SlideText, max_tokens=4500)
    # The instruction is never a factual source. Only this page and confirmed profile facts are.
    from ...profile_intake.context import Evidence
    guard = Facts(ResumeContent(), [*facts, Evidence(id='current-slide', source='当前页', confirmed=True,
                                                    role='self_report', text='\n'.join([local['title'], *local['bullets'], local['notes']]))], allow_intent=True)
    result = clean_slide(result, facts, missing_information)
    check(result, guard)
    return Slide(id=base.id, **result.model_dump())
