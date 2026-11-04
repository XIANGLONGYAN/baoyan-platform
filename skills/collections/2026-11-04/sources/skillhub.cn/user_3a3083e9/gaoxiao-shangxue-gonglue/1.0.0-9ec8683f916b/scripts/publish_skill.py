#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Skill 发布前校验 + 打包一体化脚本。

用法:
    python publish_skill.py <技能目录> [输出目录]

功能:
    1. 校验 YAML frontmatter（字段完整性、重复字段、slug/version 规范、description 长度）
    2. 校验正文体积与 references 引用完整性（双向：引用的存在、存在的是否被引用）
    3. 校验中文语境下的半角标点
    4. 校验通过后打包为 zip（保留顶层目录名，排除 __pycache__ 等）

退出码: 0 = 通过并打包, 1 = 校验失败未打包
"""
import os
import re
import sys
import zipfile

EXCLUDE_DIRS = {'__pycache__', '.git', '.idea', '.vscode', 'node_modules'}
EXCLUDE_FILES = {'.DS_Store', 'Thumbs.db'}


def check_frontmatter(text):
    errors, warnings, info = [], [], []
    if not text.startswith('---\n'):
        errors.append('SKILL.md 未以 YAML frontmatter 开头')
        return errors, warnings, info, {}

    end = text.find('\n---\n', 3)
    if end == -1:
        errors.append('frontmatter 缺少结束分隔线 ---')
        return errors, warnings, info, {}

    fm = text[3:end]
    body_after = text[end + 5:]
    if '\n---\n' in body_after:
        errors.append('正文中出现额外 --- 分隔线，可能造成 frontmatter 解析失败')

    try:
        import yaml
        data = yaml.safe_load(fm) or {}
        keys = list(data.keys())
    except ImportError:
        data, keys = {}, []
        for line in fm.split('\n'):
            m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*):', line)
            if m:
                keys.append(m.group(1))
        warnings.append('未安装 pyyaml，改用正则提取字段（建议 pip install pyyaml）')
    except Exception as exc:
        errors.append(f'YAML 解析失败: {exc}')
        return errors, warnings, info, {}

    info.append(('frontmatter 字段', ', '.join(keys)))
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        errors.append(f'frontmatter 字段重复: {dup}')

    for req in ('name', 'description'):
        if req not in keys:
            errors.append(f'缺少必填字段: {req}')
    for rec in ('slug', 'displayName', 'version', 'license', 'summary', 'agent_created'):
        if rec not in keys:
            warnings.append(f'缺少推荐字段: {rec}')

    desc = str(data.get('description', '') or '')
    info.append(('description 长度', f'{len(desc)} 字'))
    if len(desc) < 40:
        errors.append('description 过短，无法有效触发（建议 80-250 字）')
    elif len(desc) < 80:
        warnings.append('description 偏短，建议补充触发场景')
    if len(desc) > 600:
        warnings.append(f'description 偏长（{len(desc)} 字），可能被截断')

    slug = str(data.get('slug', '') or '')
    if slug and not re.match(r'^[a-z0-9]+(-[a-z0-9]+)*$', slug):
        errors.append('slug 不符合小写连字符规范')

    ver = str(data.get('version', '') or '')
    if ver and not re.match(r'^\d+\.\d+\.\d+$', ver):
        errors.append('version 未使用 x.y.z 语义化版本')

    return errors, warnings, info, data


def check_body(text):
    errors, warnings, info = [], [], []
    body = text[text.find('\n---\n', 3) + 5:] if text.startswith('---\n') else text
    cn = len(re.findall(r'[\u4e00-\u9fff]', body))
    info.append(('正文中文字数', cn))
    if cn > 5000:
        warnings.append(f'正文中文字数 {cn}，超出 5k 词建议上限，考虑再拆 references')
    return errors, warnings, info


def check_refs(text, skill_dir):
    errors, warnings = [], []
    refs = sorted(set(re.findall(r'`(references/[A-Za-z0-9_\-]+\.md)`', text)))
    for rel in refs:
        if not os.path.exists(os.path.join(skill_dir, rel.replace('/', os.sep))):
            errors.append(f'引用的文件不存在: {rel}')

    ref_dir = os.path.join(skill_dir, 'references')
    if os.path.isdir(ref_dir):
        for fn in sorted(os.listdir(ref_dir)):
            if fn.endswith('.md') and f'references/{fn}' not in text:
                warnings.append(f'references/{fn} 存在但 SKILL.md 未引用')
    return errors, warnings, refs


def check_punct(text):
    hits = []
    for i, line in enumerate(text.split('\n'), 1):
        if line.strip().startswith('|') or line.strip().startswith('```'):
            continue
        for m in re.finditer(r'[\u4e00-\u9fff][,;:?!]', line):
            hits.append((i, m.group(), line.strip()[:60]))
        for m in re.finditer(r'[,;:?!][\u4e00-\u9fff]', line):
            hits.append((i, m.group(), line.strip()[:60]))
    return hits


def package(skill_dir, out_dir):
    slug = os.path.basename(os.path.normpath(skill_dir))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f'{slug}.zip')
    count = 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(skill_dir):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for fn in files:
                if fn in EXCLUDE_FILES or fn.endswith('.pyc'):
                    continue
                p = os.path.join(root, fn)
                arc = os.path.join(slug, os.path.relpath(p, skill_dir)).replace('\\', '/')
                z.write(p, arc)
                count += 1
    with zipfile.ZipFile(out) as z:
        bad = z.testzip()
    return out, count, bad


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2

    skill_dir = os.path.abspath(sys.argv[1])
    out_dir = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.dirname(skill_dir)
    skill_md = os.path.join(skill_dir, 'SKILL.md')

    if not os.path.isfile(skill_md):
        print(f'错误: 未找到 {skill_md}')
        return 1

    with open(skill_md, 'r', encoding='utf-8') as f:
        text = f.read()

    errors, warnings, info = [], [], []
    for fn in (check_frontmatter, check_body):
        e, w, i = fn(text)[0], fn(text)[1], fn(text)[2]
        errors += e
        warnings += w
        info += i

    e, w, refs = check_refs(text, skill_dir)
    errors += e
    warnings += w
    info.append(('正文引用的 references', ', '.join(refs) or '无'))

    hits = check_punct(text)
    info.append(('中文旁半角标点疑似', len(hits)))
    for ln, ch, ctx in hits[:15]:
        warnings.append(f'L{ln} 疑似半角标点 "{ch}" → {ctx}')

    print('=' * 60)
    print(f'Skill 校验报告: {os.path.basename(skill_dir)}')
    print('=' * 60)
    print('\n【信息】')
    for k, v in info:
        print(f'  {k}: {v}')

    print(f'\n【错误】{len(errors)} 项')
    for e in errors:
        print(f'  x {e}')
    if not errors:
        print('  无')

    print(f'\n【警告】{len(warnings)} 项')
    for w in warnings:
        print(f'  ! {w}')
    if not warnings:
        print('  无')

    if errors:
        print('\n结论: 存在错误，未打包')
        return 1

    out, count, bad = package(skill_dir, out_dir)
    print(f'\n结论: 校验通过，已打包 {count} 个文件')
    print(f'输出: {out} ({os.path.getsize(out)} bytes)')
    print(f'完整性: {"通过" if bad is None else "损坏 " + str(bad)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
