/* Editable DOCX resume draft from the user's confirmed questionnaire answers. */
'use strict';
window.makeResumeDocx = async function(profile, contact) {
  if (!window.JSZip) throw Error('文档模块未加载。');
  const zip = new JSZip();
  const xml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const parts = [];
  const p = (text, style = '') => parts.push(`<w:p>${style ? `<w:pPr><w:pStyle w:val="${style}"/></w:pPr>` : ''}<w:r><w:t xml:space="preserve">${xml(text)}</w:t></w:r></w:p>`);
  const section = title => p(title, 'Heading1');
  const b = profile.background || {}, e = profile.english || {}, exp = profile.experience || {}, sk = profile.skills || {}, interests = profile.interests || {};
  p(contact.name || '姓名（待填写）', 'Title');
  p([contact.phone, contact.email].filter(Boolean).join('  |  ') || '联系方式（待填写）');
  section('教育背景');
  p(`${b.school || '本科院校（待填写）'}  ${b.major || '专业（待填写）'}`);
  if (b.rank_status === '已知排名' && b.rank && b.cohort) p(`${b.rank_basis || '排名'}：${b.rank}/${b.cohort}`);
  if (b.grade_value) p(`成绩：${b.grade_value}${b.grade_scale ? `（${b.grade_scale}）` : ''}`);
  const exams = Object.entries(e.exams || {}).filter(([, x]) => x.status === '已出成绩' && (x.score || x.verbal)).map(([t, x]) => `${t} ${x.score || `V${x.verbal} Q${x.quantitative} W${x.writing}`}${x.scale ? `（${x.scale}）` : ''}`);
  if (exams.length) p(`语言成绩：${exams.join('；')}`);
  section('代表性经历与成果');
  if (exp.status === '有相关经历或成果' && exp.projects?.length) for (const r of exp.projects) {
    p(`${r.name || '经历名称待填写'}${r.period ? `  |  ${r.period}` : ''}`, 'Heading2');
    if (r.organization || r.role) p([r.organization, r.role].filter(Boolean).join('  ·  '));
    if (r.topic) p(`研究或工作内容：${r.topic}`);
    if (r.tasks?.length) p(`承担工作：${r.tasks.join('、')}`);
    if (r.contribution) p(`本人贡献：${r.contribution}`);
    if (r.outcomes?.length) for (const o of r.outcomes) p(`${o.type || '成果'}：${o.name || '名称待填写'}${o.status ? `（${o.status}）` : ''}${o.contribution ? `；本人贡献：${o.contribution}` : ''}`);
  } else if(exp.manual_story) p(exp.manual_story); else p('相关经历：待补充。');
  const independent = exp.independent_outcomes || [];
  if (independent.length) { section('其他成果与奖励'); for (const o of independent) p(`${o.type || '成果'}：${o.name || '名称待填写'}${o.status ? `（${o.status}）` : ''}${o.contribution ? `；本人贡献：${o.contribution}` : ''}`); }
  if (sk.additional_skills?.length || sk.details) { section('技能与方法'); p([...(sk.additional_skills || []).filter(x => x !== '暂无其他补充'), sk.details].filter(Boolean).join('；')); }
  if (interests.accepted_topics?.length || interests.custom_topic) { section('研究兴趣'); p([...(interests.accepted_topics || []), interests.custom_topic].filter(Boolean).join('；')); }
  p('提示：这是基于已填写事实自动排版的初稿。提交前请补齐联系方式、核对成果状态与个人贡献，并按申请方向修改。');
  zip.file('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>');
  zip.file('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>');
  zip.file('word/_rels/document.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>');
  zip.file('word/styles.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:rPr><w:rFonts w:eastAsia="Microsoft YaHei" w:ascii="Times New Roman"/><w:sz w:val="21"/></w:rPr><w:pPr><w:spacing w:after="120"/></w:pPr></w:style><w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:rPr><w:sz w:val="36"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="Heading 1"/><w:rPr><w:sz w:val="26"/></w:rPr><w:pPr><w:spacing w:before="220" w:after="110"/></w:pPr></w:style><w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="Heading 2"/><w:rPr><w:sz w:val="22"/></w:rPr></w:style></w:styles>');
  zip.file('word/document.xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${parts.join('')}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000"/></w:sectPr></w:body></w:document>`);
  return zip.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
};
