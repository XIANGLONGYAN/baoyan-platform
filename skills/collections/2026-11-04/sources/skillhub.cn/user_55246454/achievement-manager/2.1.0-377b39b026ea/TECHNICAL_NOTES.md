# Technical Notes - 技术实现经验

本文档记录成果管理器开发过程中的技术经验，包括尝试过的方案、遇到的问题、最终的解决方案。

## 协作与更新

欢迎社区贡献经验和修正错误。

### 如何贡献

**1. 报告问题**
- 创建Issue
- 描述遇到的问题、环境信息、复现步骤

**2. 贡献新经验**
- 在TECHNICAL_NOTES.md中添加新经验
- 提交Pull Request
- 格式：
  

**3. 修正错误经验**
- 修正TECHNICAL_NOTES.md中的错误
- 提交Pull Request
- 在PR中说明修正原因

### 版本历史

| 版本 | 日期 | 更新内容 |
|------|------|----------|
| v1.0.0 | 2026-05-08 | 初始版本，记录10个技术经验 |
| v2.1.0 | 2026-05-12 | 新增ID重复问题、PDF导出优化经验 |

---

## 一、OCR识别

### 问题
PDF扫描件无法直接提取文本，需要OCR识别。

### 尝试方案

**方案1：pytesseract**
```python
import pytesseract
from PIL import Image

text = pytesseract.image_to_string(img, lang='chi_sim+eng')
```
- 结果：失败
- 原因：Tesseract未安装，需要额外安装
- 错误：`TesseractNotFoundError: tesseract is not installed or it's not in your PATH`

**方案2：RapidOCR**
```python
from rapidocr_onnxruntime import RapidOCR

ocr = RapidOCR()
result, elapse = ocr(img_path)
```
- 结果：成功
- 优点：
  - 无需额外安装
  - 中文识别效果好
  - 支持多种图片格式
  - 返回文字位置和置信度

### 最终方案
使用RapidOCR进行OCR识别。

### 经验
- Windows环境下，优先选择无需额外安装的库
- RapidOCR比pytesseract更适合中文识别
- OCR结果需要后处理（去除换行、合并短句）

---

## 二、PDF拆分

### 问题
一个PDF包含多项成果，需要拆分为独立文件。

### 方案选择

**方案A：手动拆分**
- 用PDF工具手动拆分，然后手动重命名
- 优点：完全可控
- 缺点：工作量大

**方案B：保持原样**
- 不拆分文件，用集合名称重命名
- 优点：简单快速
- 缺点：文件名不精确

**方案C：自动拆分**
- 用PyMuPDF自动拆分，根据页码范围提取
- 优点：一劳永逸
- 缺点：需要编写脚本

### 最终方案
用户选择方案C，使用PyMuPDF自动拆分。

### 实现代码
```python
import fitz  # PyMuPDF

def split_pdf(source_path, output_path, start_page, end_page):
    """提取PDF的指定页面范围并保存为新文件"""
    doc = fitz.open(source_path)
    
    # PyMuPDF页码从0开始
    start_idx = start_page - 1
    end_idx = end_page
    
    # 创建新文档
    new_doc = fitz.open()
    
    # 插入指定页面
    for page_num in range(start_idx, end_idx):
        new_doc.insert_pdf(doc, from_page=page_num, to_page=page_num)
    
    # 保存
    new_doc.save(output_path)
    new_doc.close()
    doc.close()
```

### 经验
- PyMuPDF页码从0开始，需要转换
- `insert_pdf`的`to_page`参数是包含的，不需要-1
- 复杂任务应该提供多种方案让用户选择

---

## 三、文件重命名

### 问题
Windows环境下文件重命名可能失败。

### 尝试过程

**第一次尝试：直接重命名**
```python
Path(old_name).rename(new_name)
```
- 结果：失败
- 错误：`PermissionError: [WinError 32] 另一个程序正在使用此文件，进程无法访问`
- 原因：PDF文件被阅读器占用

**第二次尝试：等待后重试**
```python
import time
time.sleep(3)
Path(old_name).rename(new_name)
```
- 结果：成功
- 原因：等待后文件可能被释放

### 最终方案
提示用户关闭所有PDF阅读器，然后重命名。

### 经验
- Windows文件操作可能被占用
- 需要提示用户关闭相关程序
- 可以添加重试机制

---

## 四、SKILL.md更新

### 问题
用edit工具更新SKILL.md失败。

### 尝试过程

**第一次尝试：用edit工具**
```python
edit(filePath='SKILL.md', oldString='...', newString='...')
```
- 结果：失败
- 错误：`File /c/Users/.../SKILL.md not found`
- 原因：路径格式问题（Windows vs Unix）

**第二次尝试：用write工具创建临时脚本**
```python
write(filePath='update_skill.py', content='...')
bash('python update_skill.py')
```
- 结果：成功
- 原因：绕过了路径问题

### 最终方案
创建临时Python脚本，用标准库操作文件。

### 经验
- 工具调用失败时，可以创建临时脚本绕过
- Windows路径问题需要注意（反斜杠转义）
- 临时脚本用完后要删除

---

## 五、UnicodeEncodeError

### 问题
Windows控制台GBK编码无法显示emoji。

### 错误
```
UnicodeEncodeError: 'gbk' codec can't encode character '\u2713' in position 3: illegal multibyte sequence
```

### 解决方案
替换为ASCII字符：
- `✓` → `[OK]`
- `✗` → `[ERROR]`
- `⚠️` → `[WARNING]`

### 经验
- Windows环境要注意编码问题
- 控制台输出避免使用emoji
- 可以在脚本中设置编码：`sys.stdout.reconfigure(encoding='utf-8')`

---

## 六、文件命名规范

### 问题
如何确定统一的文件命名规则？

### 讨论
与用户讨论了以下问题：
1. 日期格式：保持原样（2024-02-05 或 2022-12）
2. 分隔符：用"_"分隔日期和类型，用"-"分隔其他部分
3. 类型命名：论文、讲座、公开课、优质课、教学比赛、命题、指导教师、指导学生、荣誉表彰
4. 级别处理：有则保留，无则省略
5. 标题长度：完整保留
6. 重名处理：标题后加序号

### 最终规则
**格式：** `日期_类型-级别-标题.扩展名`

**论文特殊规则：** 标题后备注期刊名
- 格式：`2024-02-05_论文-CN论文-标题（期刊名）.pdf`

### 经验
- 命名规则要与用户充分讨论
- 规则要清晰明确，避免歧义
- 特殊类型（如论文）可以有特殊规则
- 规则确定后要记录在SKILL.md中

---

## 七、成果归属判断

### 问题
素材中可能包含其他人的信息，如何判断成果归属？

### 规则
- 成果管理只针对用户本人
- 素材中如果有其他人的信息，不需要管理
- 例如：指导教师证书中，只记录用户作为指导教师的成果，不记录被指导教师的成果

### 实现
在OCR识别后，检查成果是否属于用户本人：
- 检查姓名字段
- 检查角色字段（指导教师、主讲等）

### 经验
- 需要明确成果归属规则
- 在SKILL.md中记录规则
- 遇到不确定的情况要询问用户

---

## 八、多份证明材料合并

### 问题
同一个项目可能有多个证明材料，如何处理？

### 示例
- 讲座证明一份文件
- 同一个讲座的签到表一份文件

### 规则
遇到这种情况，经用户确认后合并为同一个文件。

### 实现
1. OCR识别每份材料
2. 判断是否属于同一成果（标题、日期、主办单位相同）
3. 询问用户是否合并
4. 合并PDF文件

### 经验
- 需要判断材料是否属于同一成果
- 要询问用户确认
- 合并后更新source_pages字段

---

## 九、临时文件管理

### 问题
运行过程中产生的临时文件如何管理？

### 方案
1. **.scripts/目录**：存放.py脚本文件
2. **.achievements/temp/目录**：存放临时PDF、图片等
3. **temp_pdf_images/目录**：存放PDF转图片的临时文件

### 排除规则
扫描工作区时排除这些目录：
- `.achievements`
- `temp_pdf_images`
- `__pycache__`
- `.dumate`
- `.scripts`

### 经验
- 临时文件要统一管理
- 扫描时要排除临时目录
- 任务完成后可以删除临时文件

---

## 十、数据一致性

### 问题
如何保证数据一致性？

### 方案
1. **JSON为唯一数据源**
   - achievements.json是唯一数据源
   - Excel由JSON生成
   - 不可直接编辑Excel

2. **文件哈希校验**
   - 使用MD5检测文件变化
   - 避免重复处理

3. **source_pages字段**
   - 记录成果在源PDF中的页码范围
   - 同一个PDF被多个成果引用时，各自记录页码

### 经验
- 明确唯一数据源
- 使用哈希校验避免重复处理
- 关键字段要清晰定义

---

## 十一、ID重复问题

### 问题
数据库中存在重复的成果ID，导致导出PDF时页码错乱、内容与目录不对应。

### 错误表现
1. 目录中显示的页码与实际内容不对应
2. 同一个ID对应多个不同的成果
3. PDF合并时后面的成果覆盖了前面的页码信息

### 根本原因
ID生成逻辑错误：使用`len(data["achievements"]) + 1`生成ID
- 当删除成果后，新成果可能获得已存在的ID
- 例如：数据库有ach_001-ach_010，删除ach_005后，新成果会获得ach_011，但如果直接用`len() + 1`，可能获得ach_010（如果之前有重复）

### 解决方案

**1. 修复数据库中的重复ID**
```python
import json
from collections import Counter

# 加载数据
data = json.load(open('achievements.json', encoding='utf-8'))

# 统计ID出现次数
id_counts = Counter(a['id'] for a in data['achievements'])

# 找出当前最大ID编号
max_id = max(int(re.match(r'ach_(\d+)', a['id']).group(1)) for a in data['achievements'])

# 修复重复ID
next_id = max_id + 1
for achievement in data['achievements']:
    old_id = achievement['id']
    if id_counts[old_id] > 1:
        # 后续出现，分配新ID
        new_id = f'ach_{next_id:03d}'
        achievement['id'] = new_id
        next_id += 1
```

**2. 修复ID生成逻辑**
```python
def generate_achievement_id(existing_ids: List[str]) -> str:
    """生成唯一的成果ID"""
    # 找出当前最大编号
    max_num = 0
    for id_str in existing_ids:
        match = re.match(r'ach_(\d+)', id_str)
        if match:
            num = int(match.group(1))
            if num > max_num:
                max_num = num
    
    # 生成新ID
    return f'ach_{max_num + 1:03d}'
```

**3. 修复文件查找逻辑**
```python
# 导出PDF时优先使用new_filename
source_file = achievement.get('new_filename', '') or achievement.get('source_file', '')
```

### 经验
- ID必须保证唯一性
- 不能用`len()`生成ID，因为可能有删除操作
- 要定期检查数据库中的重复ID
- 关键字段要有唯一性约束

---

## 十二、PDF导出优化

### 问题
导出的PDF目录页码与内容页不对应。

### 错误表现
1. 目录显示"页码：91"，但实际内容在第12页
2. 内容页码不是从1开始
3. 目录页和内容页的页码不连续

### 根本原因
1. **ID重复**：同一个ID对应多个成果，页码统计错误
2. **文件查找错误**：使用`source_file`字段查找文件，但文件已重命名
3. **PDF合并逻辑错误**：目录PDF和内容PDF页码不对应

### 解决方案

**1. 修复ID重复**（见上文）

**2. 修复文件查找逻辑**
```python
# 优先使用new_filename
source_file = achievement.get('new_filename', '') or achievement.get('source_file', '')
```

**3. 优化PDF合并逻辑**
```python
# 新逻辑：目录PDF和内容PDF独立生成，最后合并
# 1. 收集素材PDF并统计页数（从1开始）
# 2. 生成内容PDF（带页码，从1开始）
# 3. 生成目录PDF（包含正确的页码）
# 4. 合并目录PDF和内容PDF
```

**4. 目录格式优化**
```python
# 成果详情格式：序号 + 年月 + 等级 + 标题 + 页码
# 页码格式：单页显示（页码：起始页），多页显示（页码：起始页-结束页）
detail_line = f"   {i}. {year_month} {level} {title}（页码：{start_page}）"
# 或
detail_line = f"   {i}. {year_month} {level} {title}（页码：{start_page}-{end_page}）"
```

### 验证方法
```python
# 检查PDF页码是否正确
for page_num in range(3, len(doc)):
    page = doc[page_num]
    text = page.get_text()
    
    if text.strip().isdigit():
        content_page = int(text.strip())
        expected_content_page = page_num - 3 + 1
        
        if content_page == expected_content_page:
            print(f'OK PDF第{page_num + 1}页: 内容页码{content_page}')
        else:
            print(f'ERROR PDF第{page_num + 1}页: 内容页码{content_page} (期望{expected_content_page})')
```

### 经验
- PDF导出要分步验证：素材收集 → 内容生成 → 目录生成 → 合并
- 页码统计要从1开始，与目录对应
- 目录格式要清晰明确，便于用户阅读
- 要提供验证方法，确保导出正确

---

## 总结

### 开发过程中的关键经验

1. **多方案尝试**
   - 复杂问题提供多种方案
   - 让用户选择最适合的方案

2. **错误处理**
   - Windows环境注意文件占用、编码问题
   - 添加重试机制
   - 提示用户操作

3. **用户交互**
   - 不确定的情况要询问用户
   - 规则要与用户充分讨论
   - 记录用户的偏好和决策

4. **文档完善**
   - SKILL.md要清晰完整
   - 记录规则、流程、注意事项
   - 技术经验要单独记录

5. **数据管理**
   - 明确唯一数据源
   - 临时文件统一管理
   - 扫描时排除临时目录

### 后续改进方向

1. **自动监控**
   - 添加定时任务或文件系统监控
   - 自动检测新文件

2. **批量导入**
   - 支持批量导入新素材
   - 自动识别和分类

3. **统计分析**
   - 成果统计图表
   - 年度成果报告

4. **系统集成**
   - 与学校系统对接
   - 自动同步成果数据
