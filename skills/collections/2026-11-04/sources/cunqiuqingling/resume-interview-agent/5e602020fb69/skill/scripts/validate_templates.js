#!/usr/bin/env node

const fs = require('fs');
const path = require('path');

const expectedTemplates = [
  'academic',
  'classic',
  'compact',
  'editorial',
  'elegant',
  'executive',
  'minimal',
  'modern',
  'technical',
  'timeline',
];

const requiredTokens = [
  '{{language}}',
  '{{profile.name}}',
  '{{{sections}}}',
  '{{colors.primary}}',
  '{{fontBody}}',
  '{{contentDensity}}',
];

const sampleData = {
  language: 'zh-CN',
  contentDensity: 'sparse',
  profile: {
    name: '李明',
    headline: '数据分析实习生',
    photo: '',
  },
  colors: {
    primary: '#1F4E79',
    accent: '#4F8CC9',
    background: '#F7FAFC',
    panel: '#EEF4F8',
  },
  labels: {
    contact: '联系方式',
    education: '教育背景',
    skills: '技能',
    languages_certs: '语言与证书',
  },
  fontBody: '13px',
  fontH1: '30px',
  fontHeadline: '13px',
  fontH3: '15px',
  fontLi: '12.5px',
  fontLeftH2: '11px',
  fontLeftBody: '10.5px',
  contact_line: '上海<br>liming@example.com',
  education_summary: '<strong>某大学</strong><br>统计学 · 本科 · 2022-2026',
  skills_tags: '<span>SQL</span><span>Python</span><span>Tableau</span>',
  languages_certs: '英语六级',
  sections: `
    <section>
      <h2 class="section-title">项目经历</h2>
      <article class="item">
        <div class="item-header"><h3 class="ih">电商用户留存分析</h3><time class="ih-date">2025.03 - 2025.06</time></div>
        <div class="item-sub">课程项目 · SQL / Python / Tableau</div>
        <ul>
          <li>清洗并分析 20 万条订单数据，构建用户留存分析数据集。</li>
          <li>识别新用户第二周留存下降问题，提出优惠券触达建议。</li>
        </ul>
      </article>
    </section>`,
};

const standardSections = `${sampleData.sections}
  <section>
    <h2 class="section-title">实习经历</h2>
    <article class="item">
      <div class="item-header"><h3 class="ih">某科技公司 · 数据分析实习生</h3><time class="ih-date">2024.07 - 2024.10</time></div>
      <div class="item-sub">增长分析组 · 上海</div>
      <ul>
        <li>使用 SQL 整理渠道数据并维护周报，减少重复数据处理时间。</li>
        <li>协助搭建 Tableau 看板，支持团队追踪新增、转化与留存指标。</li>
      </ul>
    </article>
  </section>
  <section>
    <h2 class="section-title">成果与荣誉</h2>
    <article class="item"><ul><li>课程项目获评优秀项目；2024 年获校级二等奖学金。</li></ul></article>
  </section>`;

const denseSections = `${standardSections}
  <section>
    <h2 class="section-title">校园经历</h2>
    <article class="item">
      <div class="item-header"><h3 class="ih">数据科学社 · 项目组成员</h3><time class="ih-date">2023.09 - 2024.06</time></div>
      <ul><li>组织 4 次数据工具分享，整理示例数据与练习材料供社员复用。</li></ul>
    </article>
  </section>
  <section>
    <h2 class="section-title">补充项目</h2>
    <article class="item">
      <div class="item-header"><h3 class="ih">销售预测练习</h3><time class="ih-date">2024.11</time></div>
      <ul><li>使用 Python 完成特征处理、模型比较与误差分析，并输出复现实验说明。</li></ul>
    </article>
  </section>`;

const intendedDensity = {
  academic: 'standard',
  classic: 'standard',
  compact: 'dense',
  editorial: 'sparse',
  elegant: 'sparse',
  executive: 'dense',
  minimal: 'sparse',
  modern: 'standard',
  technical: 'dense',
  timeline: 'standard',
};

function getValue(data, dottedPath) {
  return dottedPath.split('.').reduce((value, key) => value == null ? undefined : value[key], data);
}

function render(template, data) {
  let output = template;
  let previous;

  do {
    previous = output;
    output = output.replace(/{{#([\w.]+)}}([\s\S]*?){{\/\1}}/g, (_, key, content) => {
      return getValue(data, key) ? render(content, data) : '';
    });
    output = output.replace(/{{\^([\w.]+)}}([\s\S]*?){{\/\1}}/g, (_, key, content) => {
      return getValue(data, key) ? '' : render(content, data);
    });
  } while (output !== previous);

  output = output.replace(/{{{([\w.]+)}}}/g, (_, key) => String(getValue(data, key) ?? ''));
  output = output.replace(/{{([\w.]+)}}/g, (_, key) => String(getValue(data, key) ?? ''));
  return output;
}

function main() {
  const templatesRoot = path.resolve(__dirname, '..', 'assets', 'templates');
  const actualTemplates = fs.readdirSync(templatesRoot)
    .filter((name) => fs.existsSync(path.join(templatesRoot, name, 'template.html')))
    .sort();
  const failures = [];

  if (JSON.stringify(actualTemplates) !== JSON.stringify(expectedTemplates)) {
    failures.push(`Expected templates ${expectedTemplates.join(', ')}, found ${actualTemplates.join(', ')}`);
  }

  const renderFlagIndex = process.argv.indexOf('--render-dir');
  const renderDir = renderFlagIndex >= 0 ? path.resolve(process.argv[renderFlagIndex + 1] || '') : null;
  if (renderDir) fs.mkdirSync(renderDir, { recursive: true });

  for (const name of actualTemplates) {
    const templatePath = path.join(templatesRoot, name, 'template.html');
    const source = fs.readFileSync(templatePath, 'utf8');

    for (const token of requiredTokens) {
      if (!source.includes(token)) failures.push(`${name}: missing ${token}`);
    }
    if (!source.includes('@page') || !source.includes('A4')) failures.push(`${name}: missing A4 print rule`);
    if (/>\s*(联系方式|教育背景|技能|语言 · 证书)\s*</.test(source)) failures.push(`${name}: hard-coded Chinese label`);

    for (const match of source.matchAll(/letter-spacing:\s*([^;]+);/g)) {
      if (match[1].trim() !== '0') failures.push(`${name}: letter-spacing must be 0, found ${match[1].trim()}`);
    }

    const density = intendedDensity[name];
    const sections = density === 'dense' ? denseSections : density === 'standard' ? standardSections : sampleData.sections;
    const rendered = render(source, { ...sampleData, contentDensity: density, sections });
    if (/{{{?[\s\S]*?}?}}/.test(rendered)) failures.push(`${name}: unresolved placeholder after sample render`);
    if (renderDir) fs.writeFileSync(path.join(renderDir, `${name}.html`), rendered, 'utf8');
  }

  if (failures.length > 0) {
    console.error(failures.join('\n'));
    process.exit(1);
  }

  console.log(`Validated ${actualTemplates.length} templates${renderDir ? `; previews: ${renderDir}` : ''}.`);
}

main();
