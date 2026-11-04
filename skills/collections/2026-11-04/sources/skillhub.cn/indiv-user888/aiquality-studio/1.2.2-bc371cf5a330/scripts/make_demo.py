# -*- coding: utf-8 -*-
"""make_demo.py —— 生成 5 份交付物样本，埋满各类已知坑

坏样本（应被判不通过）        好样本（应判通过）
  bad_report.md    报告          good_report.md   报告
  bad_mail.md      邮件          good_mail.md     邮件
  bad_data.csv     数据表        good_data.csv    数据表
  bad_code.py      代码          good_code.py     代码
  bad_ppt.md       PPT 大纲

用法: python make_demo.py
"""
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "local-extras")
BAD = os.path.join(OUT, "坏样本")
GOOD = os.path.join(OUT, "好样本")

BAD_REPORT = """# 阿拜风电项目运营期发电量分析报告

## 一、项目概况

阿拜1+2风电项目位于哈萨克斯坦，计划年发电量 28.5 亿千瓦时，
设计年发电量为 31.2 亿千瓦时。项目自 2026 年 13 月 1 日起进入运营期。

## 二、核心指标

本项目装机容量为 150 兆瓦，共安装 24 台风力发电机组。
项目总投资 28 亿元，其中资本金 12 亿元。

值得注意的是，项目的上网电价为 0.32 元/千瓦时，
具有重要的经济意义。综上所述，该项目运行情况良好。

随着新能源行业的快速发展，风电项目的运营管理越来越重要。
项目的健康度评估是一项重要的工作，具有重大意义。

## 三、下一步

我们将持续优化运行策略，力争在 2025 年底前完成全部改进。
公司保证 100% 完成年度发电量目标，绝无风险。

## 四、联系方式

联系人：张工，电话 13912345678
内部路径备份：C:\\Users\\zhangsan\\Desktop\\final_v2.docx

## 五、数据来源

装机容量数据来自公开渠道[待补充]，电价为业主提供。
设备可利用率依据运维规程 [3] 计算，机型参数见 [5]。

## 六、费用测算

本项目运维费用含税 1200 万元，按不含税口径计算为 1062 万元。

| 分项 | 金额（万元） | 占比 |
|---|---|---|
| 日常巡检 | 300 | 25.0 |
| 定期检修 | 500 | 41.7 |
| 备品备件 | 400 | 33.3 |
| 合计 | 1250 | 100.0 |

![发电量趋势图](images/trend-2026.png)

The revenue recieved from grid dispatch was stable.

## 参考文献

[1] 国家能源局. 2025 年全国电力工业统计数据.
[2] 中国可再生能源学会风能专业委员会. 2025 年中国风电发展报告.
"""

GOOD_REPORT = """# 阿拜风电项目运营期发电量分析报告

编制单位：生产营销部
日期：2026 年 9 月 30 日

## 一、项目概况

阿拜 1+2 风电项目位于哈萨克斯坦，设计年发电量 31.2 亿千瓦时，
2026 年 1-8 月累计实际发电量 21.4 亿千瓦时，完成设计的 68.6%。

## 二、核心指标

项目装机容量 150 兆瓦，共安装 24 台风力发电机组（单机 6.25 兆瓦）。
项目总投资 28 亿元，其中资本金 12 亿元，占比 42.9%。

上网电价 0.32 元/千瓦时。1-8 月累计结算收入 1.52 亿元，
同比去年同期 1.38 亿元增长 10.1%。

## 三、问题与措施

1. 设备可利用率偏低：1-8 月累计 92.4%，低于设计值 97%。
   措施：已完成 6 台机组齿轮箱换油，Q4 计划再处理 4 台。
2. 限电损失上升：1-8 月累计 2100 万千瓦时，占实际发电量 9.8%。
   措施：已向电网公司提交消纳协调函，计划 10 月现场实测。

## 四、下一步计划

1. 2026 年 10 月完成剩余 4 台机组齿轮箱换油，力争可利用率提升至 97%。
2. 2026 年 11 月组织年度预算复核，明确 2027 年度检修计划。

## 五、数据来源

发电量与设备数据取自生产管理系统 AGC 报表；
电价与结算收入取自 2026 年 8 月电费结算单。

设备可利用率依据运维规程 [1] 计算。

![数据来源说明](images/source-note.png)

| 分项 | 金额（万元） |
|---|---|
| 日常巡检 | 300 |
| 定期检修 | 500 |
| 合计 | 800 |

## 参考文献

[1] 中核汇能. 风电场运行维护管理规程. 2025.
"""

BAD_MAIL = """主题：关于项目进展的说明

收件人：

各位领导：

综上所述，本项目目前进展顺利。随着新能源行业的快速发展，
风电项目的运营管理越来越重要。在当今社会快速发展的背景下，
我们对项目的重要性有了更深的认识。

项目的装机容量为 150 兆瓦，年发电量为 28.5 亿千瓦时，
预计年发电量为 31.2 亿千瓦机。后续将持续推进相关工作。

另外关于费用的说明，具体金额待补充。

此致敬礼！
"""

GOOD_MAIL = """主题：阿拜 1+2 项目 8 月运营数据与 Q4 措施

收件人：生产营销部各位同事

各位领导：

现将阿拜 1+2 项目 8 月运营情况汇报如下。

一、核心数据
项目装机容量 150 兆瓦。8 月实际发电量 2910 万千瓦时，完成月度计划 3100 万千瓦时的
93.9%。1-8 月累计发电量 21.4 亿千瓦时，占设计年发电量 31.2 亿千瓦时的 68.6%。
8 月上网电价按结算单为 0.32 元/千瓦时。

二、存在的问题
8 月设备可利用率 91.8%，较设计值 97% 低 5.2 个百分点。
经运维单位排查，主因是 3 号机组齿轮箱温度报警，已安排厂家到场更换。

三、下一步措施
1. 10 月 15 日前完成 3 号机组齿轮箱更换；
2. 10 月底前完成 6 号、12 号机组预防性检修；
3. 每周一汇总上周数据报生产营销部。

以上数据取自生产管理系统与电费结算单，财务口径以结算单为准。
The report was reviewed and approved by the production department.

生产营销部
2026 年 9 月 30 日
"""

BAD_DATA = """序号,项目名称,数量,金额(元),备注
1,风力发电机组,24,68000000,
2,[待补充],设备采购,24,金额待确认
3,变压器,24,3200000,
4,架空线路,12 km,
5,安装工程,,
6,调试服务,,,
7,联系人 13912345678
"""

GOOD_DATA = """序号,项目名称,数量,单位,金额(万元),占比,备注
1,风力发电机组,24,台,16800,75.0,含吊装与调试
2,箱式变电站,12,座,2800,12.5,含土建
3,架空线路,12,公里,2100,9.4,含塔材
4,其他费用,,,908,4.1,并网服务与保险
5,合计,,,22608,100.0,
"""

BAD_CODE = '''# -*- coding: utf-8 -*-
"""计算项目的容量系数。"""
import math

def capacity_factor(energy, capacity, hours=8760):
    """返回容量系数"""
    # TODO: 这里还没考虑闰年
    return energy / (capacity * hours)
'''

BAD_CODE += '''

def monthly_report(data):
    print("2025年13月发电量统计")   # 13 月不存在
'''

BAD_CODE += '''

class Cfg:
    api_key = "sk-abcdef1234567890abcdef"
    db_path = "C:\\\\Users\\\\zhangsan\\\\data.db"

    def dump(self):
        print(self.api_key, self.db_path)
'''

GOOD_CODE = '''# -*- coding: utf-8 -*-
"""计算项目容量系数。"""
import calendar


def capacity_factor(energy_mwh, capacity_mw, year=2026):
    """返回容量系数（无量纲）。

    参数：
        energy_mwh: 年发电量，单位 MWh
        capacity_mw: 装机容量，单位 MW
        year: 统计年份，用于处理闰年（8766 小时）
    """
    hours = 8784 if calendar.isleap(year) else 8760
    if capacity_mw <= 0:
        raise ValueError("装机容量必须大于 0")
    return energy_mwh / (capacity_mw * hours)


def monthly_report(rows, year):
    """按月汇总发电量。rows 为 [(月, 发电量)]。"""
    if year < 2020:
        raise ValueError("年份过旧")
    total = 0.0
    for month, value in rows:
        if not 1 <= month <= 12:
            raise ValueError(f"月份非法：{month}")
        total += value
    return total
'''

BAD_PPT = """# 项目汇报 PPT 大纲

## 第 1 页 封面

阿拜项目汇报

## 第 2 页 项目概况

装机 150 兆瓦，年发电量 28.5 亿千瓦时。

## 第 3 页 核心成果

本年度工作取得圆满成功，全年发电量达到 31.2 亿千瓦时，
较去年同期大幅增长，远超预期目标。

## 第 4 页 下一步

公司将保证 100% 完成年度目标。

| 项目 | 本年 | 去年 |
|---|---|---|
| 发电量 | 31.2 | 28.5 |
| 利用小时 | 2100 | 2080 |
| 合计 | 3200 | 3000 |

```python
# 附：测算脚本
```

## 第 5 页
"""


def main():
    os.makedirs(BAD, exist_ok=True)
    os.makedirs(GOOD, exist_ok=True)
    files = {
        BAD: {"bad_report.md": BAD_REPORT, "bad_mail.md": BAD_MAIL,
              "bad_data.csv": BAD_DATA, "bad_code.py": BAD_CODE, "bad_ppt.md": BAD_PPT},
        GOOD: {"good_report.md": GOOD_REPORT, "good_mail.md": GOOD_MAIL,
               "good_data.csv": GOOD_DATA, "good_code.py": GOOD_CODE},
    }
    for d, m in files.items():
        for name, body in m.items():
            p = os.path.join(d, name)
            open(p, "w", encoding="utf-8").write(body)
            print("saved", os.path.relpath(p), len(body), "chars")

    print("\n埋的坑：")
    print("  bad_report  占位符[待补充] / 装机 150 兆瓦 vs 投资口径混用 / 容量 150 与 24台×6.25 不一致 /"
          " 年份 2025 早于报告期 / 手机号 / 本地绝对路径 / AI 口头禅 / 过度承诺 / 要素缺失")
    print("  bad_mail    占位符 / 31.2 亿千瓦机(错字) / 收件人为空 / 口头禅")
    print("  bad_data    CSV 占位符 / 列数不齐(3 vs 4 vs 5 列) / 手机号")
    print("  bad_code    TODO 残留 / 2025年13月 / 疑似 API 密钥 / 绝对路径")
    print("  bad_ppt     围栏不闭合 / 过度承诺 / 数字矛盾 / 空标题页 / 表格合计不平")
    print("  bad_report  引用编造([3][5]文献表里没有) / 表格合计 1200≠1200 处不平 / "
          "含税与不含税混用 / recieve 拼写错误")


if __name__ == "__main__":
    main()