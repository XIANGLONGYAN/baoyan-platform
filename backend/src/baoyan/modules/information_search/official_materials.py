"""Evidence for a method applied to materials, excluding unrelated uses of 材料."""
import re

STUDY = re.compile(r'主要从事|主要研究|研究主要围绕|研究方向包括|研究领域[：:]')
METHOD = r'(?:机器学习|深度学习|人工智能)'
PROJECT = re.compile(r'^\[\d+\]\s*.{1,36}(?:课题|项目)[:：]')
# Require an actual method applied to materials in a single research or PI statement.
# Enumerated methods can share an application. Separate keyword lists cannot.
_LINKED = re.compile(
    r'(?P<based>基于)?(?P<methods>' + METHOD + r'(?:[/／]' + METHOD + r'){0,2})(?:算法|方法|模型)?'
    r'(?(based)的|(?:用于|应用于|驱动的?|辅助的?|指导的?))'
    r'(?:[高低]?(?:效|温|电压|容量|镍|熵|性能|强度|能量)|电池|电极|正极|负极|电解质|金属|合金|复合|储能|'
    r'碳|硅|功能|纳米|高分子|无机|有机|半导体|新型|先进){0,4}材料的?'
    r'(?:结构|功能|成分|组成|性能|一体化|[/／]){0,4}'
    r'(?:设计|优化|计算|预测|研发|开发|制备|筛选|研究)')
_UNRELATED = re.compile(
    r'不|未|无关|没有|并非|非本|尚无|暂无|否认|停止|终止|计划开展|将开展|(?<!模)拟|曾|过去|要求|申请|应聘|报名|报考|招收|资格|'
    r'教学|课程|教改|讲座|招生|招聘|学生|访问|他人|合作|隶属|(?<![，,])主持|负责人|导师|教授|老师|研究员|课题组|其他|成员|指导学生|学院|大学|研究院|(?:19|20)\d{2}年')


def applied_to_materials(sentence, method):
    project = PROJECT.match(sentence)
    prefix = project or STUDY.match(sentence)
    if not prefix or _UNRELATED.search(sentence) or (project and not sentence.endswith(('，主持', ',主持'))):
        return False
    fragment = sentence[prefix.end():].lstrip('：: ')
    for part in re.split('[，,]', fragment):
        match = _LINKED.match(part.strip())
        if match and (method.lower() in ('ai', '人工智能') or method in re.split('[/／]', match['methods'])):
            return True
    return False
