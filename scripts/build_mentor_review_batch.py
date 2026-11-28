"""Build a private human-review batch; never manufacture human relevance labels."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import sys
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend/src'))
from baoyan.modules.mentor_matching.library.importer import canonical, normalize
from baoyan.modules.mentor_matching.library.repository import Library
from baoyan.modules.mentor_matching.library.recommendations import rank, RULE_VERSION
from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
from baoyan.modules.mentor_matching.library.evaluation import evaluate
from baoyan.modules.profile_intake.schemas import StudentProfile
from baoyan.modules.profile_intake.store import record_profile

TOPICS = [
    ('机器学习', 'Machine Learning'), ('自然语言处理', 'Natural Language Processing'),
    ('计算机视觉', 'Computer Vision'), ('金属有机框架', 'MOF'), ('催化', 'Catalysis'),
    ('电催化', 'Electrocatalysis'), ('药物递送', 'Drug Delivery'),
    ('贝叶斯优化', 'Bayesian Optimization'), ('社会学', 'Sociology'), ('历史学', 'History'),
]


def build(root, output):
    if output.exists():
        raise ValueError('Use a new output directory to preserve review labels')
    output.mkdir(parents=True)
    library = Library(root)
    meta = library.metadata()
    version = meta['dataset_version']
    all_rows = library.query(version, 'SELECT * FROM mentors ORDER BY id')
    mentors = {r['id']: r for r in all_rows}
    rng = random.Random(20261122)
    cases, labels, records, errors = [], [], [], []
    for index, (topic, english) in enumerate(TOPICS):
        for variant in range(3):
            cid = f'Q{index*3+variant+1:02}'
            interest = topic if variant != 1 else english
            student = {'interests': {'custom_topic': interest}, 'location': {'mode': '地区不限'}}
            if variant == 2:
                student['constraints'] = {'description': '只接受上海且已确认当年有招生名额的导师'}
            profile = record_profile(StudentProfile.model_validate(student), str(uuid5(NAMESPACE_URL, cid)), 1)
            payload = RecommendationStart(request_id=uuid5(NAMESPACE_URL, 'review:'+cid), profile_revision=1, top_k=5)
            returned, pending, warnings, _ = rank(library, version, profile, payload)
            top = [c['mentor']['id'] for c in returned]
            # Independent literal pool includes domain and department, unlike the recommendation path.
            independent = [r['id'] for r in all_rows if any(normalize(t) in normalize(str(json.loads(r['body']).get('directions',''))+' '+str(json.loads(r['body']).get('domain',''))+' '+r['department']) for t in (topic, english))]
            pool = set(top + [c['mentor']['id'] for c in pending] + independent[:5] + rng.sample(sorted(mentors), 2))
            pool_order = sorted(pool)
            rng.shuffle(pool_order)  # Reviewer sheet does not expose rank or how a candidate was selected.
            case = {'case_id': cid, 'synthetic': True, 'student_profile': student,
                    'profile_hash': profile.profile_hash, 'dataset_version': version,
                    'dictionary_version': meta['dictionary_version'], 'rule_version': RULE_VERSION,
                    'returned': top, 'pending': [c['mentor']['id'] for c in pending],
                    'independent_literal_pool': independent, 'review_pool': pool_order,
                    'warnings': warnings, 'split': 'holdout' if index in (1,6,9) else 'development'}
            cases.append(case)
            labels.append({'case_id':cid,'dataset_version':version,'relevant':None,'returned':top,
                           'reviewer':None,'review_status':'pending_human','judgment_scope':'pooled_candidates_only'})
            for mid in pool_order:
                row = mentors[mid]
                body = json.loads(row['body'])
                records.append({'case_id':cid,'mentor_id':mid,'name':row['name'],'institution':row['institution'],
                    'department':row['department'],'directions':str(body.get('directions') or ''),
                    'domain':str(body.get('domain') or ''),'official_profile':str(body.get('official_profile') or ''),
                    'scope':row['scope'],'city':row['city'] or '',
                    'source_reference':f'{version}:mentors/{mid}:body',
                    'relevance_grade':'','hard_condition_status':'','evidence_support':'','reviewer':'','rationale':''})
            for c in returned + pending:
                mid=c['mentor']['id']
                if mid not in mentors:
                    errors.append({'case_id':cid,'type':'invalid_id','mentor_id':mid})
                for evidence in c['evidence']:
                    body=json.loads(mentors[mid]['body'])
                    if evidence['mentor_id'] != mid or str(body.get(evidence['field_path']) or '') != evidence['text']:
                        errors.append({'case_id':cid,'type':'evidence_mismatch','mentor_id':mid})
            if variant == 2 and returned:
                errors.append({'case_id':cid,'type':'unknown_constraint_as_satisfied'})
            # A spelling variant is a concrete false negative only for a phrase explicitly present in the record.
            for mid in independent:
                direction=str(json.loads(mentors[mid]['body']).get('directions') or '')
                if variant != 2 and topic in direction and len(top)<5 and mid not in top:
                    errors.append({'case_id':cid,'type':'literal_source_not_recalled_for_equivalent_query',
                        'mentor_id':mid,'query':interest,'source_term':topic,'source_excerpt':direction,
                        'review_status':'assistant_source_review_not_human'})
                    break
    (output/'cases.json').write_text(canonical(cases),encoding='utf-8')
    (output/'human-labels.json').write_text(json.dumps(labels,ensure_ascii=False,indent=2),encoding='utf-8')
    with (output/'候选名单.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(records[0]));writer.writeheader();writer.writerows(records)
    basis = ['# 标注依据与操作表', '', '30份画像均为合成数据，无真实学生信息。候选原文来自私有导师库；不联网核实，不新增事实。',
        '当前没有独立人工标注，CSV中的标签有意留空；助手来源检查不能冒充人工金标准。', '',
        '每行标注：relevance_grade=0/1/2/3或unknown；hard_condition_status=pass/fail/unknown；evidence_support=supported/unsupported/unknown；填写reviewer和rationale。',
        '相关性与条件分开：3直接相关、2合理交叉、1宽泛弱关联、0不相关；研究兴趣不等于已有能力，招生未知不等于无招生。',
        'CSV隐藏原排名与召回来源。先按cases.json读取画像，后核对原文；研究方向本身不能证明招生名额。',
        '人工完成后经复核生成human-labels.json的relevant映射，仅为候选池内评测；未审条目不能填0。完整召回和供给指标需扩大独立检索审计范围。',
        '开发集21份、保留集9份；词典/权重调整只看开发集。当前构建者已看到所有系统输出，不宣称保留集已完成盲测。', '']
    for case in cases:
        basis += [f"## {case['case_id']}（{case['split']}）",canonical(case['student_profile']),
                  f"画像哈希：{case['profile_hash']}；导师版本：{version}；规则：{RULE_VERSION}。",'']
    (output/'标注依据.md').write_text('\n'.join(basis),encoding='utf-8')
    metrics=evaluate(labels,5)
    metrics['diagnostics']={'requests':len(cases),'review_pairs':len(records),
        'returned_candidates':sum(len(c['returned']) for c in cases),'pending_candidates':sum(len(c['pending']) for c in cases),
        'empty_confirmed_result_requests':sum(not c['returned'] for c in cases),
        'fully_filled_top5_requests':sum(len(c['returned'])==5 for c in cases),
        'invalid_identity_or_evidence_count':sum(e['type'] in {'invalid_id','evidence_mismatch'} for e in errors),
        'unknown_as_satisfied_count':sum(e['type']=='unknown_constraint_as_satisfied' for e in errors)}
    metrics['explanation_quality']='not_evaluated_no_model_calls'
    metrics['data_diagnostics'] = {'mentor_count':len(all_rows),
        'mentors_with_directions':sum(bool(json.loads(r['body']).get('directions')) for r in all_rows)}
    (output/'指标.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
    report=['# 错误与待复核案例','','以下为程序检查和助手原文复核，非独立人工评测。',
            '空结果不自动算错误；没有完整相关导师集合时不能判定数据库确实无合理候选。','']
    for error in errors:
        report += ['```json',json.dumps(error,ensure_ascii=False,indent=2),'```','']
    if not errors:report.append('未发现本批次确定性ID/引用/未知条件错误；不代表推荐质量已通过。')
    report += ['', '## 已确认的数据与链路缺口',
        f"主库{len(all_rows)}份档案中仅{metrics['data_diagnostics']['mentors_with_directions']}份有directions字段内容。评价来源导师存在不等于研究方向资料充足。",
        'Q01—Q09及Q22—Q30在本次独立字面检索中没有候选；这是当前检索字段的供给诊断，不能证明全库或现实中不存在合适导师。',
        '官网师资目录虽已保存为证据记录，当前rank主要读取主库directions和术语关联，未将目录研究正文作为完整召回通道。需要逐条身份/来源核对后将可用研究证据接入，而非让模型补齐。',
        'Q12/Q15/Q18/Q21等明确地区与招生限制的请求只产生待核实候选；不得把这类空的已符合列表计作普通漏检。']
    report += ['', '## 待人工重点检查',
        '- 中英文同义表达的候选是否一致，学科术语是否导致漏检。',
        '- 只有关键词联系是否足以推荐，是否遗漏更合适导师。',
        '- 地区与招生未知是否应归入待核实，原文是否存在否定或历史方向。',
        '- 目前仅方向线索排序，没有全面评估经历与方法；没有模型解释内容，不能计算解释准确率。']
    (output/'错误案例.md').write_text('\n'.join(report),encoding='utf-8')
    md=['# 首轮指标报告','','状态：候选与标注材料已生成，独立人工相关性标注尚未完成。',
        '下表只描述系统输出，不代表准确率或真实推荐覆盖率。','','| 项目 | 数值 |','| --- | --- |']
    md += [f'| {key} | {value} |' for key,value in metrics['diagnostics'].items()]
    md += ['', '| 质量指标 | 当前结果 |','| --- | --- |',
        '| Precision@5 / Recall@5 / NDCG@5 | 不可计算：独立人工标签尚缺 |',
        '| 数据供给充足率 / 推荐覆盖率 | 不可计算：未建立可信合理导师集合 |',
        '| 解释事实准确率 / 引用语义准确率 | 未评测：本批不调用模型 |',
        '| 硬限制未知冒充符合 | 本批确定性检查0例，不能替代完整条件语义评估 |',
        '', '逐请求返回与独立字面候选量：','','| 请求 | 查询 | 已符合候选 | 待核实 | 字面候选池 |','| --- | --- | --- | --- | --- |']
    md += [f"| {c['case_id']} | {c['student_profile']['interests']['custom_topic']} | {len(c['returned'])} | {len(c['pending'])} | {len(c['independent_literal_pool'])} |" for c in cases]
    (output/'指标.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    manifest={'created_at':datetime.now(timezone.utc).isoformat(),'metadata':meta,'rule_version':RULE_VERSION,
              'human_annotation_complete':False,'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file()}}
    (output/'manifest.json').write_text(canonical(manifest),encoding='utf-8')
    print(canonical({'output':str(output),'diagnostics':metrics['diagnostics'],'errors':len(errors)}))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--library',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();build(args.library,args.output)
