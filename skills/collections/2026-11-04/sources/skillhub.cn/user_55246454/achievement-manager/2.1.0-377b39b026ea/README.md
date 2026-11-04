# Achievement Manager - 成果管理器

一个用于管理教师成果证明材料的AI技能，支持自动扫描、OCR识别、结构化存储、按需导出PDF和Excel。

## 功能特性

- **自动扫描**：扫描工作区，检测新增、修改、删除的文件
- **OCR识别**：识别扫描件PDF和图片中的文字
- **智能分类**：自动判断成果类型（论文、讲座、比赛等）
- **规范命名**：按规则重命名文件，便于管理
- **导出PDF**：生成带目录的成果合集
- **导出Excel**：生成成果汇总表

## 支持的成果类型

- 论文（校级、县级、市级、省级、CN论文）
- 课题
- 讲座
- 公开课/观摩课
- 送教送培
- 优质课
- 教学比赛
- 命题
- 指导教师
- 指导学生
- 荣誉表彰
- 聘书
- 继续教育
- 校本课程

## 安装

### 1. 安装依赖

```bash
pip install openpyxl PyMuPDF python-docx Pillow reportlab rapidocr-onnxruntime
```

### 2. 安装技能

将整个`achievement-manager`目录复制到技能目录：

```
C:\Users\{用户名}\AppData\Roaming\qianfan-desktop-app\qianfan_desk_xdg\{id}\data\skills\user\
```

### 3. 使用

在AI助手对话中提及"成果管理"、"导出成果"等关键词，或调用`/achievement-manager`。

## 文档

- [SKILL.md](SKILL.md) - 功能说明文档
- [TECHNICAL_NOTES.md](TECHNICAL_NOTES.md) - 技术实现经验

## 协作与贡献

欢迎贡献代码、报告问题、分享经验！

### 报告问题

创建Issue，描述：
- 遇到的问题
- 环境信息（操作系统、Python版本等）
- 复现步骤

### 贡献经验

在TECHNICAL_NOTES.md中添加新经验，提交Pull Request。

### 贡献代码

1. Fork本仓库
2. 创建特性分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 创建Pull Request

## 版本历史

| 版本 | 日期 | 更新内容 |
|------|------|----------|
| v1.0.0 | 2026-05-08 | 初始版本 |
| v2.1.0 | 2026-05-12 | 新增ID重复问题修复、PDF导出优化、完整类型识别（15种）、detect_level主办单位判定 |

## 许可证

本项目采用 MIT-0 许可证 - 详见 [LICENSE](LICENSE) 文件

## 致谢

感谢所有贡献者的支持和帮助！
