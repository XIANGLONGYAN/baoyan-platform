import json
import random
from datetime import datetime
from pathlib import Path
from .schemas import Activity, Card

FORTUNES = ['大吉', '中吉', '小吉', '中', '小凶', '凶', '大凶']
WEIGHTS = [10, 20, 20, 25, 15, 7, 3]
CONFLICTS = [set(group) for group in (
    ('read_mentor_papers', 'read_paper'),
    ('read_interview_experiences', 'scroll_experience_posts'),
    ('organize_materials', 'check_file_names', 'clean_desktop'),
    ('contact_mentor', 'polish_email'),
    ('study_major', 'fill_knowledge_gap'),
)]
MESSAGES = ['状态不错，把准备好的事情往前推一步。', '顺着节奏，完成一件小事。',
            '一点点积累，也算进展。', '按自己的节奏来。', '放慢一点，先检查手头的事情。',
            '给自己留些余地，不必事事赶在今天。', '今天少给自己加戏，把手头一件事做完。']


def draw(now: datetime, rng=None) -> Card:
    rng = rng or random.SystemRandom()
    content = json.loads(Path(__file__).with_name('content.json').read_text(encoding='utf-8'))
    fortune = rng.choices(range(7), weights=WEIGHTS, k=1)[0]
    # Distinct categories also exclude related topics from opposite sides.
    used = set()
    selected_ids = set()
    result = {}
    for direction in ('good', 'bad'):
        items = []
        for _ in range(2):
            candidates = [a for a in content['activities']
                          if a['category'] not in used and a.get(f'{direction}_reasons')
                          and not any(a['id'] in group and group & selected_ids for group in CONFLICTS)]
            selected = rng.choices(candidates, weights=[a['weight'] for a in candidates], k=1)[0]
            used.add(selected['category'])
            selected_ids.add(selected['id'])
            items.append(Activity(id=selected['id'], title=selected['title'],
                                  reason=rng.choice(selected[f'{direction}_reasons'])))
        result[direction] = items
    return Card(fortune=FORTUNES[fortune], message=MESSAGES[fortune], **result,
                content_version=content['version'], checked_at=now)
