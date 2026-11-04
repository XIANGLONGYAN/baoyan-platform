---
name: 广东外语外贸大学—社团实验室导师推荐Skill
version: 1.0.0
author: 广东广州 Student x AI
license: MIT
description: |
  按兴趣/校区/目标，为广外同学推荐社团、实验室/工作室和可指导大创/挑战杯的科研项目导师。

  Use when 用户提到广外社团推荐、加入什么社团、社团招新、百团大战、实验室推荐、
  进实验室怎么做、找导师做项目、广外有哪些导师可以指导大学生创新创业训练计划、
  挑战杯怎么组队、广外有哪些学生工作室、广外校园活动推荐、社团避坑、实验室入门等。
  覆盖两个校区（大学城校区 + 白云山校区），整合社团推荐、实验室/工作室推荐、
  **科研项目导师推荐**（可指导大创/挑战杯/互联网+/学术论文）。
tags:
  - 广外
  - GDUFS
  - 社团
  - 实验室
  - 学生工作室
  - 导师推荐
  - 大学生创新创业训练计划
  - 挑战杯
  - 互联网+
---

# 广东外语外贸大学—社团实验室导师推荐 Skill

## 一句话定位

根据兴趣、校区、年级、目标，**同时**推荐最匹配的广外社团/实验室/科研项目导师（含导师研究方向、可指导项目类型、联系方式），并给出招新指引和加入经验。

**与 Skill 1 的区别**：Skill 1 是"学时政策+综测规划"，Skill 2 是"找到合适的人/团队/项目去做事"。

---

## 工作流（4 步）

### Step 1：识别输入

读取用户输入，按以下结构解析：

```json
{
  "interests": {"编程": 5, "数据": 4, "AI": 5},
  "campus": "大学城",          // 大学城 / 白云山 / 不限
  "grade": "大二",              // 大一/大二/大三/大四/研究生
  "time_per_week": "6-10h",     // <3h / 3-6h / 6-10h / >10h
  "goal": "科研经历"             // 交朋友 / 学技能 / 评奖加分 / 科研经历 / 就业背书
}
```

如果用户没明确输入 → **先用 AskUserQuestion 确认关键 4 项**（兴趣/校区/目标/年级），再开始推荐。

### Step 2：算法计算（用 `scripts/recommend.py`）

```bash
python scripts/recommend.py \
  --interests "编程:5,数据:4,AI:5,科研:4" \
  --campus 大学城 \
  --goal 科研经历
```

**算法**（基于内容的加权标签匹配 + 规则过滤 + 多样性重排）：

1. 校区硬约束：campus 不匹配 → 排除
2. 余弦相似度：user_tags · obj_tags / (||user|| × ||obj||)
3. 目标加成：科研经历 → 实验室 +20%；评奖加分 → 比赛型 +15%；学技能 → 编程型 +15%；交朋友 → 社团 +10%
4. 输出 Top 5-8 社团 + Top 5 导师

### Step 3：双段式 HTML 输出（核心交付物）

1. 调用 `assets/html-template.html` 生成单文件 HTML，保存到 `output/club-recommendations.html`
2. HTML 包含：
   - **首页**：4 张卡片入口（社团推荐 / 实验室推荐 / **导师推荐** / 加入经验）
   - **社团页**：按校区 + 类型 + 匹配度筛选
   - **实验室页**：按学院 + 研究方向筛选
   - **导师页**：按学院 + 校区筛选，含研究方向、代表成果、联系方式
   - **经验页**：必问清单 + 实验室入门 + 套磁邮件模板

### Step 4：调用 present_files 打开预览

```python
present_files(["output/club-recommendations.html"])
```

---

## 数据来源（已在 references/ 沉淀）

| 文件 | 内容 | 来源 |
|---|---|---|
| references/mentors.md | **42+ 位**科研项目导师（按 15 学院分类） | 各学院师资页 + 大创项目展 + 挑战杯获奖名单 |
| references/clubs.md | 30+ 社团（校级 + 院级核心） | 校团委 + 各学院 + 经验贴 |
| references/labs.md | 28 个实验室 / 工作室 / 研究中心 | 各学院"科研机构"页 + 大创项目库 |
| references/tag-system.md | 6 大类 30 标签 + 权重定义 | 自整理 |
| references/recruitment-2025.md | 2024-2025 招新案例 + 时间节点 | 校团委 + 学院 |
| references/experiences.md | 加入经验 + 套磁邮件模板 + 避坑指南 | 小红书/知乎 + 校友经验 |

---

## HTML 设计规范

### 主页（双段式 - 4 卡片入口）

```html
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <title>广外社团实验室+导师推荐</title>
  <style>
    :root {
      --gdufs-blue: #003DA5;
      --accent-orange: #F5A623;
      --bg-light: #F5F7FA;
      --text-dark: #1A1A2E;
      --border-radius: 12px;
    }
    body {
      font-family: -apple-system, "PingFang SC", sans-serif;
      background: var(--bg-light);
      margin: 0; padding: 24px;
    }
    .container { max-width: 1200px; margin: 0 auto; }
    .header {
      background: linear-gradient(135deg, var(--gdufs-blue), #1a5dc8);
      color: white; padding: 32px; border-radius: var(--border-radius);
      box-shadow: 0 4px 16px rgba(0, 61, 165, 0.15);
      margin-bottom: 24px;
    }
    .header h1 { margin: 0 0 8px 0; font-size: 28px; }
    .header .subtitle { opacity: 0.9; font-size: 14px; }
    .quick-stats { display: flex; gap: 24px; margin-top: 16px; flex-wrap: wrap; }
    .quick-stats div { background: rgba(255,255,255,0.15); padding: 8px 16px; border-radius: 8px; font-size: 13px; }
    
    /* 卡片导航 */
    .nav-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 16px; margin-bottom: 24px;
    }
    .nav-card {
      background: white; padding: 24px; border-radius: var(--border-radius);
      box-shadow: 0 2px 8px rgba(0,0,0,0.08);
      cursor: pointer; transition: all 0.2s;
      border-left: 4px solid var(--gdufs-blue);
    }
    .nav-card:hover { transform: translateY(-4px); box-shadow: 0 6px 16px rgba(0,0,0,0.12); }
    .nav-card .icon { font-size: 32px; }
    .nav-card .label { font-size: 18px; font-weight: 600; margin: 12px 0 4px; }
    .nav-card .desc { font-size: 13px; color: #666; }
    .nav-card.highlight { border-left-color: var(--accent-orange); }
    
    /* 详情区 */
    .detail-section { background: white; padding: 32px; border-radius: var(--border-radius);
      box-shadow: 0 2px 8px rgba(0,0,0,0.08); display: none; }
    .detail-section.active { display: block; }
    .section-title { font-size: 22px; color: var(--gdufs-blue); margin: 0 0 20px 0; border-bottom: 2px solid var(--gdufs-blue); padding-bottom: 12px; }
    
    /* 推荐结果卡片 */
    .result-card {
      background: var(--bg-light); padding: 20px; border-radius: var(--border-radius);
      margin-bottom: 16px; border-left: 4px solid var(--accent-orange);
    }
    .result-card .name { font-size: 18px; font-weight: 600; color: var(--text-dark); }
    .result-card .meta { font-size: 13px; color: #888; margin: 6px 0; }
    .result-card .tags { margin: 8px 0; }
    .result-card .tag { display: inline-block; padding: 3px 10px; background: rgba(0, 61, 165, 0.1);
      color: var(--gdufs-blue); border-radius: 12px; font-size: 12px; margin-right: 6px; }
    .result-card .match-score {
      display: inline-block; padding: 4px 12px; background: var(--accent-orange);
      color: white; border-radius: 16px; font-size: 14px; font-weight: 600;
    }
    
    /* 导师卡片（特殊 - 突出联系方式）*/
    .mentor-card {
      background: linear-gradient(135deg, #fafbff, #ffffff);
      padding: 20px; border-radius: var(--border-radius);
      margin-bottom: 16px; border: 1px solid #e0e8f5;
    }
    .mentor-card .name { font-size: 18px; font-weight: 600; color: var(--gdufs-blue); }
    .mentor-card .title { font-size: 13px; color: #666; margin: 4px 0; }
    .mentor-card .college { display: inline-block; padding: 3px 10px; background: var(--gdufs-blue);
      color: white; border-radius: 12px; font-size: 12px; margin-right: 6px; }
    .mentor-card .contact {
      background: #fffbf0; padding: 8px 12px; border-radius: 8px;
      font-size: 13px; margin-top: 12px; border-left: 3px solid var(--accent-orange);
    }
    
    /* 筛选条 */
    .filter-bar {
      background: white; padding: 16px 20px; border-radius: var(--border-radius);
      margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.05);
      display: flex; gap: 12px; flex-wrap: wrap; align-items: center;
    }
    .filter-bar label { font-size: 13px; color: #666; }
    .filter-bar select, .filter-bar input {
      padding: 6px 12px; border: 1px solid #ddd; border-radius: 6px; font-size: 13px;
    }
    
    /* 表单 */
    .input-form {
      background: white; padding: 24px; border-radius: var(--border-radius);
      margin-bottom: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.08);
    }
    .input-form .form-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; }
    .input-form label { font-size: 13px; color: #666; display: block; margin-bottom: 6px; }
    .input-form input, .input-form select {
      width: 100%; padding: 8px 12px; border: 1px solid #ddd; border-radius: 6px;
      font-size: 14px; box-sizing: border-box;
    }
    .input-form button {
      background: var(--gdufs-blue); color: white; border: none;
      padding: 10px 24px; border-radius: 6px; cursor: pointer; font-size: 14px;
      margin-top: 16px;
    }
    .input-form button:hover { background: #1a5dc8; }
    
    /* 移动端 */
    @media (max-width: 480px) {
      body { padding: 12px; }
      .header { padding: 20px; }
      .header h1 { font-size: 22px; }
      .nav-grid { grid-template-columns: 1fr; }
    }
    
    .footer { text-align: center; color: #888; font-size: 12px; margin-top: 32px; }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>🎯 广外社团实验室 + 科研项目导师推荐</h1>
      <div class="subtitle">覆盖大学城校区 + 白云山校区 · 整合社团/实验室/导师三类资源 · 数据截至 2026-09</div>
      <div class="quick-stats">
        <div>📚 28+ 实验室 / 工作室</div>
        <div>🎪 30+ 社团</div>
        <div>👨‍🏫 42+ 科研项目导师</div>
        <div>🏛️ 15 学院覆盖</div>
      </div>
    </div>
    
    <!-- 导航卡片 -->
    <div class="nav-grid">
      <div class="nav-card highlight" onclick="showSection('clubs')">
        <div class="icon">🎪</div>
        <div class="label">社团推荐</div>
        <div class="desc">按兴趣/校区匹配 Top 5 社团，附招新方式</div>
      </div>
      <div class="nav-card highlight" onclick="showSection('labs')">
        <div class="icon">🔬</div>
        <div class="label">实验室推荐</div>
        <div class="desc">按学院/研究方向匹配实验室、工作室、研究中心</div>
      </div>
      <div class="nav-card highlight" onclick="showSection('mentors')">
        <div class="icon">👨‍🏫</div>
        <div class="label">科研项目导师（核心）</div>
        <div class="desc">可指导大创/挑战杯/互联网+/学术论文的导师，含联系方式</div>
      </div>
      <div class="nav-card" onclick="showSection('experiences')">
        <div class="icon">📋</div>
        <div class="label">加入经验 + 套磁邮件</div>
        <div class="desc">必问清单 + 实验室入门 + 套磁邮件模板</div>
      </div>
    </div>
    
    <!-- 表单 -->
    <div class="input-form">
      <h3>📝 输入你的偏好（重新计算推荐）</h3>
      <div class="form-row">
        <div>
          <label>兴趣标签（逗号分隔，权重可选）</label>
          <input type="text" id="interests" placeholder="如：编程:5,数据:4,AI:5">
        </div>
        <div>
          <label>校区</label>
          <select id="campus">
            <option>大学城</option>
            <option>白云山</option>
            <option>不限</option>
          </select>
        </div>
        <div>
          <label>目标</label>
          <select id="goal">
            <option value="科研经历">科研经历</option>
            <option value="评奖加分">评奖加分</option>
            <option value="学技能">学技能</option>
            <option value="交朋友">交朋友</option>
            <option value="就业背书">就业背书</option>
          </select>
        </div>
        <div>
          <label>年级</label>
          <select id="grade">
            <option>大一</option>
            <option>大二</option>
            <option>大三</option>
            <option>大四</option>
            <option>研究生</option>
          </select>
        </div>
      </div>
      <button onclick="recommend()">🎯 生成推荐</button>
    </div>
    
    <!-- 详情区 -->
    <div id="section-clubs" class="detail-section">
      <h2 class="section-title">🎪 社团推荐</h2>
      <div class="filter-bar">
        <label>筛选：</label>
        <select id="club-filter" onchange="filterResults('clubs')">
          <option value="all">全部</option>
          <option value="大学城">仅大学城</option>
          <option value="白云山">仅白云山</option>
          <option value="两校区">两校区都行</option>
        </select>
      </div>
      <div id="club-results"></div>
    </div>
    
    <div id="section-labs" class="detail-section">
      <h2 class="section-title">🔬 实验室 / 工作室 / 研究中心</h2>
      <div id="lab-results"></div>
    </div>
    
    <div id="section-mentors" class="detail-section">
      <h2 class="section-title">👨‍🏫 科研项目导师（42+ 位）</h2>
      <div class="filter-bar">
        <label>学院：</label>
        <select id="mentor-college-filter" onchange="filterResults('mentors')">
          <option value="all">全部学院</option>
          <option value="信息科学与技术学院">信息学院</option>
          <option value="经济贸易学院">经贸学院</option>
          <option value="商学院">商学院</option>
          <option value="会计学院">会计学院</option>
          <option value="金融学院">金融学院</option>
          <option value="法学院">法学院</option>
          <option value="新闻与传播学院">新闻学院</option>
          <option value="英语语言文化学院">英文学院</option>
          <option value="英语教育学院">英语教育学院</option>
          <option value="中国语言文化学院">中文学院</option>
          <option value="马克思主义学院">马克思主义学院</option>
          <option value="艺术学院">艺术学院</option>
          <option value="创新创业学院">创业学院</option>
        </select>
      </div>
      <div id="mentor-results"></div>
    </div>
    
    <div id="section-experiences" class="detail-section">
      <h2 class="section-title">📋 加入经验 + 套磁邮件</h2>
      <h3>加入社团前必问的 10 个问题</h3>
      <ol>
        <li>这个社团的核心活动是什么？</li>
        <li>每周/每月需要投入多少时间？</li>
        <li>社团有"老人带新人"的机制吗？</li>
        <li>一学期/一学年下来，普通成员能获得什么？</li>
        <li>社团是否有"评奖加分"渠道？</li>
        <li>是否需要交社费？交多少？</li>
        <li>社团的活跃度如何？</li>
        <li>社团里有没有"水群"但实际不活动的现象？</li>
        <li>加入后能否自由退出？退出机制是什么？</li>
        <li>是否需要购买社团周边/装备？</li>
      </ol>
      <h3>实验室入门指南</h3>
      <ol>
        <li><strong>选导师</strong>：研究方向匹配 + 在研项目 + 招本科生 + 在读硕博评价</li>
        <li><strong>套磁邮件</strong>：自我介绍 + 研究兴趣 + 可投入时间 + 附简历</li>
        <li><strong>准备什么</strong>：GPA 3.0+、编程基础、文献检索、英语阅读</li>
        <li><strong>常见回复</strong>：欢迎加入 / 建议先读文献 / 名额满了 / 考虑考虑 / 不回复</li>
      </ol>
      <h3>套磁邮件模板</h3>
      <pre style="background:#f5f5f5; padding:16px; border-radius:8px; font-size:13px;">
尊敬的 XX 老师：

您好！我是广东外语外贸大学 XX 学院 XX 专业 XX 级本科生 XXX。

我在贵院官网上了解到您在 XX 方向的研究工作（举 1-2 个具体方向/项目），对您的研究很感兴趣。我曾在 XX 课程/项目中接触过 XX（简述经验，1-2 句）。

我希望能加入您的课题组，承担一些力所能及的工作（如大创项目、文献调研、数据整理等）。我每周可以投入 X 小时，寒暑假也可以持续工作。

附件是我的简历（含 GPA、核心课程、已有项目/技能）。

非常感谢您抽空阅读，期待您的回复！

学生 XXX
学号 XXXX
邮箱 XXXX</pre>
    </div>
    
    <div class="footer">
      数据来源：广外各学院官网 + 广外研究生院导师风采 + 校团委挑战杯获奖名单 + 教务部大学生创新创业训练计划项目展<br>
      本 Skill 不收录任何个人隐私信息；联系方式均为公开邮箱。
    </div>
  </div>
  
  <script>
    // ============ 数据（精简 - 完整版见 references/*.md）============
    const CLUBS = /* 同 scripts/recommend.py 中的 CLUBS */;
    const LABS = /* 同 LABS */;
    const MENTORS = /* 同 MENTORS */;
    
    let currentUserTags = {};
    let currentCampus = '大学城';
    let currentGoal = '科研经历';
    
    function showSection(name) {
        document.querySelectorAll('.detail-section').forEach(s => s.classList.remove('active'));
        document.getElementById('section-' + name).classList.add('active');
        if (name === 'clubs') renderClubs(CLUBS);
        if (name === 'labs') renderLabs(LABS);
        if (name === 'mentors') renderMentors(MENTORS);
    }
    
    function parseInterests(s) {
        const result = {};
        s.split(',').forEach(item => {
            item = item.trim();
            if (!item) return;
            if (item.includes(':')) {
                const [k, v] = item.split(':');
                result[k.trim()] = parseInt(v.trim());
            } else {
                result[item] = 3;
            }
        });
        return result;
    }
    
    function cosineSim(a, b) {
        const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
        let dot = 0, na = 0, nb = 0;
        keys.forEach(k => {
            const av = a[k] || 0, bv = b[k] || 0;
            dot += av * bv;
            na += av * av;
            nb += bv * bv;
        });
        if (na === 0 || nb === 0) return 0;
        return dot / (Math.sqrt(na) * Math.sqrt(nb));
    }
    
    function recommend() {
        const interestsStr = document.getElementById('interests').value || '编程:5,数据:4,AI:5';
        currentUserTags = parseInterests(interestsStr);
        currentCampus = document.getElementById('campus').value;
        currentGoal = document.getElementById('goal').value;
        
        // 重新排序所有数据
        const clubs = CLUBS.map(c => ({...c, score: cosineSim(currentUserTags, c.tags)}));
        const labs = LABS.map(l => ({...l, score: cosineSim(currentUserTags, l.tags)}));
        const mentors = MENTORS.map(m => ({...m, score: cosineSim(currentUserTags, m.tags)}));
        
        // 目标加成
        if (currentGoal === '科研经历') {
            labs.forEach(l => l.score *= 1.2);
            mentors.forEach(m => m.score *= 1.1);
        } else if (currentGoal === '评奖加分') {
            [...clubs, ...labs].forEach(c => {
                if ((c.tags.比赛 || 0) >= 4) c.score *= 1.15;
            });
        }
        
        // 校区过滤
        const filterCampus = (items) => currentCampus === '不限' ? items : items.filter(i => i.campus === currentCampus || i.campus === '两校区');
        
        renderClubs(filterCampus(clubs).sort((a, b) => b.score - a.score).slice(0, 5));
        renderLabs(filterCampus(labs).sort((a, b) => b.score - a.score).slice(0, 5));
        renderMentors(filterCampus(mentors).sort((a, b) => b.score - a.score).slice(0, 8));
        
        showSection('clubs');  // 默认显示社团页
    }
    
    function renderClubs(clubs) {
        const html = clubs.map(c => `
            <div class="result-card">
                <div style="display:flex; justify-content:space-between; align-items:start;">
                    <div>
                        <div class="name">${c.name}</div>
                        <div class="meta">${c.type} · ${c.campus} · ${c.source}</div>
                        <div class="tags">${Object.entries(c.tags).slice(0, 4).map(([k, v]) => `<span class="tag">${k}(${v})</span>`).join('')}</div>
                    </div>
                    <div class="match-score">${(c.score * 100).toFixed(0)}%</div>
                </div>
            </div>
        `).join('');
        document.getElementById('club-results').innerHTML = html || '<p style="color:#888;">暂无匹配结果，请调整输入。</p>';
    }
    
    function renderLabs(labs) {
        const html = labs.map(l => `
            <div class="result-card">
                <div style="display:flex; justify-content:space-between; align-items:start;">
                    <div>
                        <div class="name">${l.name}</div>
                        <div class="meta">${l.type} · ${l.campus} · ${l.source}</div>
                        <div class="tags">${Object.entries(l.tags).slice(0, 4).map(([k, v]) => `<span class="tag">${k}(${v})</span>`).join('')}</div>
                    </div>
                    <div class="match-score">${(l.score * 100).toFixed(0)}%</div>
                </div>
            </div>
        `).join('');
        document.getElementById('lab-results').innerHTML = html || '<p style="color:#888;">暂无匹配结果，请调整输入。</p>';
    }
    
    function renderMentors(mentors) {
        const html = mentors.map(m => `
            <div class="mentor-card">
                <div style="display:flex; justify-content:space-between; align-items:start;">
                    <div>
                        <div class="name">${m.name}</div>
                        <div class="title">${m.title}</div>
                        <div style="margin:8px 0;">
                            <span class="college">${m.college}</span>
                            <span class="tag" style="background:rgba(245,166,35,0.15); color:#a06d00;">${m.campus}</span>
                        </div>
                        <div class="tags">${Object.entries(m.tags).slice(0, 4).map(([k, v]) => `<span class="tag">${k}(${v})</span>`).join('')}</div>
                    </div>
                    <div class="match-score">${(m.score * 100).toFixed(0)}%</div>
                </div>
                <div class="contact">📧 <strong>联系方式</strong>：${m.contact}</div>
            </div>
        `).join('');
        document.getElementById('mentor-results').innerHTML = html || '<p style="color:#888;">暂无匹配结果，请调整输入。</p>';
    }
    
    function filterResults(type) {
        if (type === 'clubs') {
            const filter = document.getElementById('club-filter').value;
            const items = filter === 'all' ? CLUBS : CLUBS.filter(c => c.campus === filter);
            renderClubs(items);
        } else if (type === 'mentors') {
            const filter = document.getElementById('mentor-college-filter').value;
            const items = filter === 'all' ? MENTORS : MENTORS.filter(m => m.college === filter);
            renderMentors(items);
        }
    }
    
    // 初始默认显示社团
    document.addEventListener('DOMContentLoaded', () => {
        renderClubs(CLUBS.slice(0, 5));
        renderLabs(LABS.slice(0, 5));
        renderMentors(MENTORS.slice(0, 8));
    });
  </script>
</body>
</html>
```

> 注：完整 HTML 见 `assets/html-template.html`（数据用真实数据，不重复）。

---

## 触发词（写进 description）

**精确触发**：
- "广外社团推荐""广外 社团 招新""百团大战"
- "广外实验室推荐""广外 实验室 怎么进""本科生怎么进实验室"
- "广外 导师 推荐""广外 导师 项目""挑战杯 怎么组队"
- "广外 大创 指导老师""互联网+ 团队"
- "广外学生工作室""QuantaCenter"

**模糊触发**（用户没说"广外"，但语境是）：
- "我想加一个 编程类的 社团" + 用户校区是广外 → 询问确认
- "我想做科研" + 用户在广外 → 推荐实验室/导师

---

## 输出规范（必须遵守）

### Markdown 主输出

```markdown
# 广外社团实验室 + 导师推荐报告

## 一、社团 / 实验室推荐（Top 5）
| # | 名称 | 类型 | 校区 | 匹配度 | 核心标签 | 来源 |

## 二、导师推荐（Top 5 - 可指导项目/竞赛）
| # | 姓名 | 职称 | 学院 | 校区 | 匹配度 | 联系方式 |

## 三、下一步建议
1. 社团：看招新推文（9 月），关注招新群
2. 实验室：直接联系导师
3. 导师：套磁邮件附简历 + 兴趣简述
```

### HTML 输出

保存到 `output/club-recommendations.html`，自包含、零依赖、广外蓝主题、卡片式 UI、4 段切换（社团/实验室/**导师**/经验）。

---

## 数据局限声明（必须在 HTML 底部 + Markdown 末尾显示）

1. **覆盖范围**：本 Skill 收录的导师/实验室/社团均为截至 2026-09 公开可见数据，未覆盖全部 28 学院师资。
2. **动态信息**：导师是否还在招本科生、是否近期有项目需求需通过直接咨询确认。
3. **未覆盖学院**：暂未收录的学院（西方语言文化学院、日语语言文化学院等）请通过学院官网师资页或教务部大创项目展查询。
4. **不收录**：私人微信/手机号码、实验室内部讨论、未公开的项目细节。
5. **使用方式**：作为初步匹配库，导师主页（学院官网或研究生院导师风采页）确认研究方向后，再发套磁邮件。

---

## 演示例子（README.md 用）

### 例子 1：想走 IT/AI 方向，本科科研
- 输入：`interests="编程:5,数据:4,AI:5,科研:4"`、`campus=大学城`、`goal=科研经历`
- 输出：导师 Top 5 → 刘景发、李霞、蒋盛益、彭三城、秦丽莉（外语+AI 跨界）；实验室 → 计算语言学实验室、非通用语种智能处理实验室；社团 → CCF 广外学生分会、QuantaCenter

### 例子 2：评奖加分，参加挑战杯
- 输入：`interests="比赛:5,创业:4,商赛:5"`、`campus=大学城`、`goal=评奖加分`
- 输出：导师 → 朱倩渝、刘海春（创新创业学院双导师）；社团 → 大学生创新创业实践中心、联合利华俱乐部

### 例子 3：文科 / 外语 / 跨文化
- 输入：`interests="外语:5,文学:4,教育:4"`、`campus=白云山`、`goal=科研经历`
- 输出：导师 → 欧阳护华、梁利娟、杨洋（英文学院）、周栋（高翻）；实验室 → 广外双语认知与发展实验室