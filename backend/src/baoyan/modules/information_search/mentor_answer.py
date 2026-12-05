"""Editorial instructions for the workbench's final answer, after retrieval."""
import re

MENTOR_STYLE = (
    '导师推荐、比较或评价：首句直接以姓名和研究方向或具体比较开头，逐人简洁陈述。'
    '不用“根据材料/来自点点/以下信息”等导语，不写检索步骤、平台身份、成段免责声明或结尾套话。'
    '只写材料支持的内容，缺失的一般字段省略。用户点名询问却缺少依据时，最多一句说明具体缺口。'
    '个人体验用“有学生提到”等归因贴在对应评价前，保留材料原有的不确定性；'
    '仅有个人帖转述时，以“有学生提到”等方式呈现体验；没有官网或权威原文佐证的具体招生指标、硬性门槛、头衔与论文数字省略。不要引用绝对化的个人赞美。不把资料中没提到写成现实中不存在。'
    '保留支持结论的原文引用，不在正文反复介绍引用渠道。只有一人有依据就只写一人。'
)


def instructions(question):
    return MENTOR_STYLE if re.search(r'导师|老师|课题组', question or '') else ''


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
