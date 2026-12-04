"""Pin both questionnaire catalogs for backend use; --check detects source drift."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'frontend/src/modules/profile-intake/original'
DESTINATION = ROOT / 'backend/src/baoyan/modules/mentor_matching/library/questionnaire-directions.json'

# Field membership, not an assertion that every topic is an official subdiscipline.
FIELD_CODES = [
    ['0101'], ['0201', '0202'], ['0202'], ['0301'], ['0302', '0303'], ['0303', '0304'],
    ['0305', '0307', '0308'], ['0306'], ['0401'], ['0402'], ['0403'], ['0501'],
    ['0502'], ['0503'], ['0601', '0602', '0603'], ['0701', '0714'], ['0702', '0704'],
    ['0703'], ['0705', '0706', '0707', '0708', '0709'], ['0710', '0713'], ['0712'],
    ['0817'], ['0805'], ['0801', '0802'], ['0803', '0804'], ['0807', '0808'],
    ['0809', '1401'], ['0810', '0811'], ['0812', '0835'], ['0839'],
    ['0813', '0814', '0815', '0833', '0862'], ['0816', '0823'], ['0824', '0825'],
    ['0830', '0837'], ['0831'], ['0821', '0822', '0832'], ['0806', '0818', '0819', '0820', '0827'],
    ['0826'], ['0901', '0902', '0904'], ['0903', '0828'], ['0905', '0906', '0908'],
    ['0907', '0909', '0910'], ['1001', '1002', '1012'], ['1003'], ['1004'],
    ['1005', '1006', '1007', '1008'], ['1011', '1058'],
    ['1101', '1102', '1103', '1104', '1105', '1106', '1107', '1108', '1109', '1110', '1111'],
    ['1201', '1202'], ['1202', '1253', '1257'], ['1203', '1204'], ['1205'],
    ['1301', '1403'], ['1301', '1352', '1353', '1354'], ['1301', '1356'],
    ['1401', '1402', '1403', '1404', '1405', '1406', '1407'],
]

# Only clear short-name variants. Combined fields and related concepts stay distinct.
MERGES = {
    '微观经济': '微观经济学', '宏观经济': '宏观经济学', '计量经济': '计量经济学',
    '劳动经济': '劳动经济学', '认知心理': '认知心理学', '发展心理': '发展心理学',
    '社会心理': '社会心理学', '时间序列': '时间序列分析',
    '船舶水动力': '船舶水动力学', '植物病理': '植物病理学',
    '农业昆虫': '农业昆虫学',
    '人力资源': '人力资源管理', '科学计量': '科学计量学',
    '数据库': '数据库系统',
}


def snapshot():
    catalog_text = (SOURCE / 'field-catalog.js').read_text(encoding='utf-8')
    fields = json.loads(catalog_text[catalog_text.index('['):catalog_text.rindex(']') + 1])
    supplemental = [line.split('|') for line in (SOURCE / 'fields.txt').read_text(encoding='utf-8').splitlines() if line.strip()]
    by_name = {(group, name): topics.split('、') for group, name, topics in supplemental}
    if len(fields) != len(FIELD_CODES) or len(by_name) != len(fields):
        raise ValueError('Questionnaire field mapping needs review')
    for index, (field, codes) in enumerate(zip(fields, FIELD_CODES), 1):
        if field['id'] != f'field_{index:02}':
            raise ValueError('Questionnaire field IDs changed; review discipline mapping')
        field['discipline_codes'] = codes
        field['supplementary_topics'] = by_name.pop((field['group'], field['name']))
    if by_name:
        raise ValueError('Unmapped supplementary fields')
    return dict(version='questionnaire-directions-20261204-v1',
                source_hashes={name: hashlib.sha256((SOURCE / name).read_text(encoding='utf-8').replace('\r\n', '\n').encode()).hexdigest()
                               for name in ('field-catalog.js', 'fields.txt')},
                discipline_mapping='project-curated field membership, not official topic classification',
                merges={key: value for key, value in MERGES.items() if key != value}, fields=fields)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = snapshot()
    if args.check:
        if json.loads(DESTINATION.read_text(encoding='utf-8')) != result:
            raise SystemExit('Questionnaire vocabulary snapshot is stale')
    else:
        DESTINATION.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
