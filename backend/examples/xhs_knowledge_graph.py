"""Build a local research-direction graph and Obsidian notes from saved evidence."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from judge_cached_comments import atomic_json
from xhs_gpt_bulk import presentation_rows
from xhs_replay_dataset import digest, read_json, read_lines


def filename(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip(' .')


def plain_block(value):
    fence = '`' * max(3, 1 + max((len(match) for match in re.findall(r'`+', value)), default=0))
    return fence + 'text\n' + value + '\n' + fence


def wiki(path, label):
    return '[[' + path.removesuffix('.md') + '|' + label.replace('|', ' ') + ']]'


def collect(assets, project, classification):
    people, posts, snapshots = {}, {}, []
    roster = read_json(project / 'state.json')['mentors']
    cohorts = ['GPT批量检索', '混合模型批量检索']
    for cohort in ('GPT剩余导师批量检索', 'DeepSeek补充检索'):
        if (assets / cohort / '实验协议.json').exists():
            cohorts.append(cohort)
    for cohort in cohorts:
        folder = assets / cohort
        protocol, state = read_json(folder / '实验协议.json'), read_json(folder / '运行状态.json')
        snapshots.append({'cohort': cohort, 'state_sha256': digest(state), 'status': state['status']})
        completed_batches = {key for key, value in state['batches'].items() if value['status'] == 'complete'}
        cases = {case['case_id']: (case, batch) for batch in sorted(folder.glob('batch-*'))
            if batch.name in completed_batches and (batch / 'cases.jsonl').exists()
            for case in read_lines(batch / 'cases.jsonl')}
        for index, target in enumerate(protocol['targets']):
            batch_name = f'batch-{index // 3 + 1:02d}'
            person = dict(target)
            person.update(status=state['batches'].get(batch_name, {}).get('status', 'pending'),
                cohort=cohort, post_ids=people.get(target['id'], {}).get('post_ids', []),
                official_profile=roster.get(target['id'], {}).get('official_profile') or '')
            people[target['id']] = person
        for displayed in read_json(folder / '展示数据.json')['posts']:
            if displayed['key'] not in cases:
                continue
            case, batch = cases[displayed['key']]
            evidence_path = batch / 'evidence' / (case['note_id'] + '.json')
            evidence = read_json(evidence_path) if evidence_path.exists() else {}
            labels = {row['id']: row for row in displayed['rows']}
            restored = presentation_rows(case['input'], labels, evidence)
            by_id = {row['id']: row for row in restored}
            allowed = set(labels)
            post = posts.setdefault(case['note_id'], {'id': case['note_id'], 'title': displayed['title'],
                'body': displayed['body'], 'url': displayed['url'], 'mentor_ids': [], 'comments': {}})
            mentor_id = case['input']['target']['id']
            if mentor_id not in post['mentor_ids']:
                post['mentor_ids'].append(mentor_id)
            if post['id'] not in people[mentor_id]['post_ids']:
                people[mentor_id]['post_ids'].append(post['id'])
            for row in restored:
                if row['id'] not in allowed:
                    continue
                uid = row.get('source_comment_id') or case['case_id'] + ':' + str(row['id'])
                parent = by_id.get(row['parent_id'])
                parent_uid = (parent.get('source_comment_id') or case['case_id'] + ':' + str(parent['id'])) if parent else None
                comment = {'id': uid, 'parent_id': parent_uid, 'text': row['text'],
                    'nickname': row['nickname'], 'is_author': row['is_author'], 'categories': row['categories'],
                    'source_order': row['id'], 'mentor_ids': [mentor_id]}
                existing = post['comments'].setdefault(uid, comment)
                if mentor_id not in existing['mentor_ids']:
                    existing['mentor_ids'].append(mentor_id)
    assignments = {row['mentor_id']: row for row in classification['assignments']}
    taxonomy = {row['id']: row for row in classification['taxonomy']}
    if set(assignments) != set(people) or len(classification['assignments']) != len(people):
        raise ValueError('Classification must cover the cohort exactly once')
    for person in people.values():
        assignment = assignments[person['id']]
        categories = [assignment['primary']] + assignment['secondary']
        if len(categories) != len(set(categories)) or any(key not in taxonomy for key in categories):
            raise ValueError('Invalid direction membership')
        if assignment['basis'] and assignment['basis'] not in person['directions']:
            raise ValueError('Classification basis must be a verbatim direction excerpt')
        person.update(primary=assignment['primary'], secondary=assignment['secondary'],
            classification_basis=assignment['basis'], confidence=assignment['confidence'])
        person['note_path'] = '导师/' + filename(person['school'] + '-' + person['name']) + '.md'
    for category in taxonomy.values():
        category['note_path'] = '方向/' + filename(category['name']) + '.md'
    for post in posts.values():
        post['comments'] = sorted(post['comments'].values(), key=lambda row: row['source_order'])
        post['note_path'] = '来源/xhs-' + post['id'] + '.md'
    return {'generated_at': datetime.now(timezone.utc).isoformat(), 'scope': f'{len(people)} mentors across {len(cohorts)} cohorts',
        'classification_status': 'initial_from_existing_direction_metadata', 'snapshots': snapshots,
        'taxonomy': list(taxonomy.values()), 'mentors': list(people.values()), 'posts': list(posts.values())}


def write_notes(data, output):
    people = {person['id']: person for person in data['mentors']}
    categories = {category['id']: category for category in data['taxonomy']}
    posts = {post['id']: post for post in data['posts']}
    counts = Counter(person['primary'] for person in people.values())
    for name in ('导师', '方向', '来源'):
        (output / name).mkdir(exist_ok=True)
    overview = ['# 导师研究方向初步分类', '',
        f"范围为当前100位新导师及前轮30位导师，共{len(people)}位。研究方向取自已有导师名录。交叉方向允许多个关联，主类用于浏览归组。", '',
        '资料范围以本次生成时已完成批次的展示结果为准。未采集目标保留导师节点，来源随任务完成追加。', '',
        '| 主类 | 导师数 |', '| --- | ---: |']
    canvas_nodes, canvas_edges = [], []
    y_offsets = [0, 0, 0]
    for index, category in enumerate(categories.values()):
        members = [person for person in people.values() if person['primary'] == category['id']]
        related = [person for person in people.values() if category['id'] in person['secondary']]
        overview.append('| ' + wiki(category['note_path'], category['name']) + ' | ' + str(counts[category['id']]) + ' |')
        lines = ['# ' + category['name'], '', category['description'], '', '## 主方向导师', '']
        for person in members:
            lines.append('- ' + wiki(person['note_path'], person['name'] + ' · ' + person['school']))
        if related:
            lines.extend(['', '## 交叉方向导师', ''])
            lines.extend('- ' + wiki(person['note_path'], person['name'] + ' · ' + person['school']) for person in related)
        (output / category['note_path']).write_text('\n'.join(lines) + '\n', encoding='utf-8')
        column = index % 3
        x, y = column * 1000, y_offsets[column]
        height = 200 + ((len(members) + 1) // 2) * 145
        y_offsets[column] += height + 120
        canvas_nodes.append({'id': 'group-' + category['id'], 'type': 'group', 'x': x, 'y': y,
            'width': 920, 'height': height, 'label': category['name'], 'color': str(index % 6 + 1)})
        canvas_nodes.append({'id': 'direction-' + category['id'], 'type': 'file', 'file': category['note_path'],
            'x': x + 20, 'y': y + 35, 'width': 870, 'height': 95})
        for position, person in enumerate(members):
            canvas_nodes.append({'id': 'mentor-' + person['id'], 'type': 'file', 'file': person['note_path'],
                'x': x + 25 + (position % 2) * 445, 'y': y + 170 + (position // 2) * 145,
                'width': 420, 'height': 110})
            canvas_edges.append({'id': 'primary-' + person['id'], 'fromNode': 'direction-' + category['id'],
                'toNode': 'mentor-' + person['id'], 'toEnd': 'none'})
    for person in people.values():
        lines = ['# ' + person['name'], '', person['school'], '', person.get('department', ''), '',
            '## 研究方向原文', '', plain_block(person.get('directions', '')), '', '## 方向关联', '']
        lines.extend('- ' + wiki(categories[key]['note_path'], categories[key]['name'])
            for key in [person['primary']] + person['secondary'])
        if person.get('official_profile', '').startswith(('https://', 'http://')):
            lines.extend(['', '[导师主页](' + person['official_profile'] + ')'])
        lines.extend(['', '## 帖子与课题组讨论', ''])
        if not person['post_ids']:
            lines.append('暂无已收录帖子。')
        lines.extend('- ' + wiki(posts[key]['note_path'], posts[key]['title']) for key in person['post_ids'])
        (output / person['note_path']).write_text('\n'.join(lines) + '\n', encoding='utf-8')
        for category in person['secondary']:
            canvas_edges.append({'id': 'secondary-' + category + '-' + person['id'],
                'fromNode': 'direction-' + category, 'toNode': 'mentor-' + person['id'], 'toEnd': 'none', 'label': '交叉方向'})
    for post in posts.values():
        lines = ['# ' + post['title'], '', '[打开小红书原帖](' + post['url'] + ')', '', '## 关联导师', '']
        lines.extend('- ' + wiki(people[key]['note_path'], people[key]['name'] + ' · ' + people[key]['school']) for key in post['mentor_ids'])
        lines.extend(['', '## 帖子内容', '', plain_block(post['body']), '', '## 已采集讨论', ''])
        for mentor_id in post['mentor_ids']:
            person = people[mentor_id]
            lines.extend(['### ' + person['name'] + ' · ' + person['school'], ''])
            scoped = [row for row in post['comments'] if mentor_id in row['mentor_ids']]
            comments = {row['id']: row for row in scoped}
            for row in scoped:
                lines.extend(['#### ' + row['nickname'] + (' · 楼主' if row['is_author'] else ''), ''])
                if row['parent_id'] in comments:
                    lines.extend(['回复 ' + comments[row['parent_id']]['nickname'], ''])
                lines.extend([plain_block(row['text']), ''])
        (output / post['note_path']).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (output / '研究方向初步分类.md').write_text('\n'.join(overview) + '\n', encoding='utf-8')
    atomic_json(output / '导师方向图谱.canvas', {'nodes': canvas_nodes, 'edges': canvas_edges})


def build(assets, project):
    output = assets / '导师知识图谱'
    classification = read_json(output / '研究方向分类.json')
    data = collect(assets, project, classification)
    write_notes(data, output)
    atomic_json(output / '图谱数据.json', data)
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    encoded = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')
    (output / '导师知识图谱.html').write_text(template.replace('GRAPH_DATA', encoded), encoding='utf-8')
    (output / '使用说明.md').write_text('''# 导师知识图谱

直接打开导师知识图谱.html，按研究方向查看导师，点击导师后查看帖子和讨论。

也可在Obsidian中将本目录作为知识库打开，使用原生关系图或导师方向图谱.canvas。方向、导师、来源笔记通过双链连接。研究方向分类为依据现有名录的初步整理，原研究方向文字及导师主页链接保留在导师笔记中。缺少有效方向资料的导师列为待补全。

帖子和评论采用已完成批次的现有展示范围，只保留来源文字和回复结构。方向关联表示分类归组，导师与帖子关联表示本轮检索资料归集。该图谱未新增导师评价或联系建议。

本目录与原有C盘保研Agent知识库分别保存。采集完成后使用相同脚本覆盖更新本目录，将新增来源加入对应导师笔记。

[Canvas格式依据](https://jsoncanvas.org/spec/1.0/)
''', encoding='utf-8')
    metrics = {'mentors': len(data['mentors']), 'directions': len(data['taxonomy']), 'posts': len(data['posts']),
        'comments': sum(len(post['comments']) for post in data['posts']),
        'mentor_statuses': dict(Counter(person['status'] for person in data['mentors']))}
    atomic_json(output / '图谱构建状态.json', metrics)
    return metrics


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--project', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.assets, args.project), ensure_ascii=True))
