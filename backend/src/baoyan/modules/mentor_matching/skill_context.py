"""Pinned upstream Skills, preserved verbatim and loaded by real model calls."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).parent/'skills/upstream'
NAMES=('baoyan-program-research','deeptutor')
ADAPTER="""以下两个完整Skill是导师检索的方法参考，任务是现有网页的导师匹配。
必须遵守用户明确学校/院系和有无画像模式。两个Skill均参与规划、候选分析和最终复核。
技能中的完整调查/CSV/HTML/命令行步骤按本次问题相关性使用：当前工具没有发信、任意文件读写或系统命令权限。
不必在主题筛查中跑完所有导师的10阶段调查，不因缺乏生涯总量或匿名评价而阻塞有据短名单。
保留未知，不把固定权重、学生天花板、署名顺序或发表间隔作为已验证结论；培养质量/当年名额未核实就不评价。
公开检索只能发送研究目标与专业方法等公开关键词，不能含申请人姓名、成绩、学号、联系方式或私有材料原文。
无画像：只按问题和官网比较研究支线、方法、适合关注的路线，不编造用户背景。
有画像：规划时使用公开研究兴趣/方法/目标；匹配时使用所选确认画像，明确连接具体事实、未来兴趣、可迁移经验和缺口。
共同署名只能证明论文合作，不能推断同组、师生、日常指导或培养关系；没有明确原文不得写这些关系。
比较依据限已读的具体研究事实，不按年龄、资历推断强弱，不写缺乏对比证据的“最强”“更适合”。
研究主题出现不等于今年分配该课题，博导/硕导标记不等于当年名额；不给录取概率。
最终输出仍通过独立模型核对，包括身份、研究、画像关联和对比理由。"""

def snapshot():
    result={}
    for name in NAMES:
        text=(ROOT/name/'SKILL.md').read_text(encoding='utf-8')
        result[name]={'text':text,'sha256':hashlib.sha256((ROOT/name/'SKILL.md').read_bytes()).hexdigest()}
    return result

def prompt(bundle):
    return ADAPTER+'\n'+ '\n\n'.join('## '+name+'\n'+value['text'] for name,value in bundle.items())

def reference(bundle,name,path):
    if name not in bundle:raise ValueError('Unknown skill')
    root=(ROOT/name).resolve();target=(root/path).resolve()
    if not target.is_relative_to(root) or target.suffix!='.md' or not target.is_file() or target.is_symlink():raise ValueError('Invalid skill reference')
    return target.read_text(encoding='utf-8')
