# 冲突待确认清单（CONFLICTS.md）
#
# 规则：任何记忆冲突都必须在此登记，禁止静默覆盖。
# 取舍顺序：① 用户显式确认优先；② 时间就近其次（新值默认生效，旧值标记 superseded 留痕）；
#         ③ 涉及安全/隐私/合规/金额承诺的冲突一律不自动取舍，摆给用户拍板。
# 闭环：用户明确后执行 resolve <CONF-ID> --keep old|new。

<!-- 示例条目格式（正式条目由 register_conflict 自动生成）：
### [CONF-YYYYMMDD-NNN] 2026-10-15T22:30:00 | 状态字段
- 冲突点：钢筋算量口径
- 旧值：[MEM-YYYYMMDD-NNN] 默认走GTJ（logged …，文件 …）
- 新值：[MEM-YYYYMMDD-NNN] 按业主指定值（logged …）
- 采用值：待定——两版均保留，未静默取代
- 待确认：请用户明确「以哪条为准」
-->
