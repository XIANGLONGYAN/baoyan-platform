"""Deterministic coverage of a structured practice, independent of model wording."""
STAGES = (
    ('自我介绍与动机', 'motivation'),
    ('科研与项目贡献', 'research'),
    ('专业基础与方法', 'foundations'),
    ('研究设计与反例', 'research'),
    ('综合反思与边界', 'motivation'),
    ('反问与交流', 'motivation'),
)


def stage_for(session, number):
    if (session.get('preparation') or {}).get('mode') != 'structured':
        return None
    index = min((number - 1) * len(STAGES) // session['request']['max_questions'], len(STAGES) - 1)
    return STAGES[index]
