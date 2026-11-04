#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""技术路线图 / 流程图生成器（纯标准库，输出 SVG）。

为开题技术路线图（阶段卡 00）与论文流程图提供一条「不装任何软件」的出图路径：
输入一份 JSON 结构定义（阶段列 + 节点 + 连线），输出学位论文规范风格的黑白 SVG——
框线与箭头一律 0.5 磅、燕尾箭头，中文黑体标题 / 宋体节点，白底黑字可直接插入 Word
（Word 2016+ 支持 SVG 插入；也可用浏览器打开后截图或另存 EMF）。

用法：
    python flowchart_gen.py --json 路线图.json --out 路线图.svg
    python flowchart_gen.py --demo                 # 内置 MEM 三阶段示例，输出到 stdout
    python flowchart_gen.py --demo --out demo.svg  # 示例落盘

JSON 结构定义：
    {
      "title":  "技术路线图",                       # 可选，标题
      "phases": ["问题诊断", "评价建模", "实证与改进"],  # 阶段列（列头）
      "nodes": [
        {"id": "n1", "label": "现状诊断", "phase": 0, "row": 0},
        {"id": "n2", "label": "FAHP-熵权法\\n评价模型", "phase": 1, "row": 0}
      ],                                            # phase=列号(0起)，row=列内行号(0起)
      "edges": [
        {"from": "n1", "to": "n2", "label": "输出", "dashed": false}
      ]                                             # 同列走竖向折线，跨列走横向折线
    }

label 里可以用 \\n 手动换行（如「阶段名\\n(2026.3-5)」）。

退出码：0 正常／1 输入文件读取失败／2 结构定义或参数错误（均给出 [ERROR] 说明）。
"""

import argparse
import json
import sys

# ── 版式常量（南大《附件4》：流程图框线箭头 0.5 磅燕尾）──────────────────
# SVG 以 px 计，1 磅 = 96/72 px，0.5 磅 ≈ 0.667 px。
STROKE_PX = round(0.5 * 96 / 72, 3)
FONT_NODE = "SimSun, Songti SC, serif"        # 宋体：节点文字
FONT_HEAD = "SimHei, Heiti SC, sans-serif"    # 黑体：标题与阶段列头
FS_NODE = 14          # 节点字号 px
FS_HEAD = 15          # 阶段列头字号
FS_TITLE = 18         # 图题字号
FS_EDGE = 12          # 连线标注字号
BOX_H1 = 38           # 单行节点框高
LINE_H = 20           # 多行时每行高
PAD_X = 18            # 框内左右留白
COL_GAP = 56          # 列间距
ROW_GAP = 34          # 行间距
MARGIN = 30           # 画布边距
HEADER_H = 46         # 阶段列头高
TITLE_H = 52          # 图题区高

# 燕尾箭头（凹背）：marker 坐标系宽 11 高 12，refX 顶点。
MARKER = ('<marker id="tail" viewBox="0 0 11 12" refX="10" refY="6" '
          'markerWidth="11" markerHeight="12" orient="auto-start-reverse">'
          '<path d="M0,0 L11,6 L0,12 L3,6 Z" fill="#000"/></marker>')


def _text_w(label):
    """按字号估算文本宽度：全角 14px、半角 7.7px。"""
    return sum(FS_NODE if ord(c) > 0x2E80 else FS_NODE * 0.55 for c in label)


def _esc(s):
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


def _validate(spec):
    """校验结构定义。返回 (nodes_by_id, phases, title) 或抛 ValueError。"""
    if not isinstance(spec, dict):
        raise ValueError('结构定义必须是一个 JSON 对象（键：title/phases/nodes/edges）')
    nodes = spec.get('nodes')
    if not isinstance(nodes, list) or not nodes:
        raise ValueError('nodes 必须是非空数组（至少 1 个节点）')
    phases = spec.get('phases', [])
    if phases and not isinstance(phases, list):
        raise ValueError('phases 必须是字符串数组')
    title = spec.get('title', '')

    by_id = {}
    for n in nodes:
        if not isinstance(n, dict):
            raise ValueError('nodes 的每一项都必须是对象（含 id/label/phase/row）')
        nid = (n.get('id') or '').strip()
        label = (n.get('label') or '').strip()
        if not nid:
            raise ValueError('存在缺少 id 的节点：%r' % (n,))
        if not label:
            raise ValueError('节点 %s 缺少 label（不允许空标签）' % nid)
        if nid in by_id:
            raise ValueError('节点 id 重复：%s' % nid)
        phase = n.get('phase', 0)
        row = n.get('row', 0)
        if not isinstance(phase, int) or not isinstance(row, int):
            raise ValueError('节点 %s 的 phase/row 必须是整数' % nid)
        if phase < 0 or (phases and phase >= len(phases)):
            raise ValueError('节点 %s 的 phase=%s 超出范围（phases 共 %d 列，合法 0-%d）'
                             % (nid, phase, max(len(phases), 1), max(len(phases), 1) - 1))
        if row < 0:
            raise ValueError('节点 %s 的 row 不能为负' % nid)
        by_id[nid] = {'id': nid, 'label': label, 'phase': phase, 'row': row}

    if not phases:
        max_phase = max(n['phase'] for n in by_id.values())
        if max_phase > 0:
            raise ValueError('节点用到了 phase=%d，但结构定义里没有 phases 列头数组'
                             '——请补 phases，或把节点的 phase 改为 0' % max_phase)

    edges = spec.get('edges', [])
    if not isinstance(edges, list):
        raise ValueError('edges 必须是数组')
    for e in edges:
        if not isinstance(e, dict) or not e.get('from') or not e.get('to'):
            raise ValueError('edges 每项须为含 from/to 的对象：%r' % (e,))
        for k in ('from', 'to'):
            if e[k] not in by_id:
                raise ValueError('连线引用了不存在的节点 %s（现有节点：%s）'
                                 % (e[k], '、'.join(sorted(by_id))))
    return by_id, phases, title


def _layout(by_id, phases):
    """按 (phase, row) 网格布点。返回 (pos, col_w, col_x, width, height)。"""
    ncols = max([len(phases)] + [n['phase'] + 1 for n in by_id.values()])
    nrows = max(n['row'] for n in by_id.values()) + 1

    # 每个节点的尺寸（支持 \n 多行）
    for n in by_id.values():
        lines = n['label'].split('\\n')
        n['lines'] = lines
        n['w'] = max(100, max(_text_w(ln) for ln in lines) + PAD_X * 2)
        n['h'] = BOX_H1 if len(lines) == 1 else len(lines) * LINE_H + 18

    col_w = [0] * ncols
    for n in by_id.values():
        col_w[n['phase']] = max(col_w[n['phase']], n['w'])
    col_x, x = [], MARGIN
    for w in col_w:
        col_x.append(x)
        x += w + COL_GAP

    # 每列各行框高不同 → 行 y 取该行全部节点高的最大值累计
    row_h = [0] * nrows
    for n in by_id.values():
        row_h[n['row']] = max(row_h[n['row']], n['h'])
    row_y, y = [], TITLE_H + HEADER_H + 14
    for h in row_h:
        row_y.append(y)
        y += h + ROW_GAP

    for n in by_id.values():
        n['x'] = col_x[n['phase']] + (col_w[n['phase']] - n['w']) / 2
        n['cx'] = n['x'] + n['w'] / 2
        n['y'] = row_y[n['row']] + (row_h[n['row']] - n['h']) / 2
        n['cy'] = n['y'] + n['h'] / 2

    width = x - COL_GAP + MARGIN
    height = row_y[-1] + row_h[-1] + MARGIN
    return col_w, col_x, width, height


def _box(n):
    # 多行文字块以框中线为整体居中：首行偏移 -(行数-1)/2*行高，其后每行 +行高
    nlines = len(n['lines'])
    first_dy = -(nlines - 1) * LINE_H / 2
    lines = ''.join(
        '<tspan x="%.1f" dy="%s">%s</tspan>'
        % (n['cx'], ('%.1f' % first_dy) if i == 0 else str(LINE_H), _esc(ln))
        for i, ln in enumerate(n['lines']))
    return ('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" '
            'fill="#fff" stroke="#000" stroke-width="%s"/>\n'
            '<text x="%.1f" y="%.1f" font-family="%s" font-size="%d" '
            'text-anchor="middle" dominant-baseline="middle" fill="#000">%s</text>'
            % (n['x'], n['y'], n['w'], n['h'], STROKE_PX,
               n['cx'], n['cy'], FONT_NODE, FS_NODE, lines))


def _edge(e, by_id):
    """同列：源底→目标顶竖向折线；跨列：右向走右侧、反向走左侧并一律虚线。"""
    a, b = by_id[e['from']], by_id[e['to']]
    lbl = e.get('label', '')
    dashed = bool(e.get('dashed'))

    if a['phase'] == b['phase']:                       # 竖向：底 → 顶
        x = (a['cx'] + b['cx']) / 2
        my = (a['y'] + a['h'] + b['y']) / 2
        d = 'M%.1f,%.1f V%.1f H%.1f V%.1f' % (a['cx'], a['y'] + a['h'],
                                              my, x, b['y'] - 8)
        mx, text_y = x, (my + b['y']) / 2 - 4
    elif b['phase'] > a['phase']:                      # 横向前进：源右 → 目标左
        x0, x1 = a['x'] + a['w'], b['x'] - 8
        d = 'M%.1f,%.1f H%.1f V%.1f H%.1f' % (x0, a['cy'], (x0 + x1) / 2,
                                              b['cy'], x1)
        mx, text_y = (x0 + x1) / 2, b['cy'] - 10
    else:                                              # 反向：源左 → 目标右，虚线
        x0, x1 = a['x'], b['x'] + b['w'] + 8
        d = 'M%.1f,%.1f H%.1f V%.1f H%.1f' % (x0, a['cy'], (x0 + x1) / 2,
                                              b['cy'], x1)
        mx, text_y = (x0 + x1) / 2, b['cy'] - 10
        dashed = True
    out = ('<path d="%s" fill="none" stroke="#000" stroke-width="%s" '
           'marker-end="url(#tail)"%s/>' % (d, STROKE_PX,
                                            ' stroke-dasharray="6,4"' if dashed else ''))
    if lbl:
        out += ('\n<text x="%.1f" y="%.1f" font-family="%s" font-size="%d" '
                'text-anchor="middle" fill="#000" '
                'paint-order="stroke" stroke="#fff" stroke-width="4">%s</text>'
                % (mx, text_y, FONT_NODE, FS_EDGE, _esc(lbl)))
    return out


def render(spec):
    """spec(dict) → SVG 字符串。结构错误抛 ValueError。"""
    by_id, phases, title = _validate(spec)
    col_w, col_x, width, height = _layout(by_id, phases)

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" '
             'viewBox="0 0 %.0f %.0f">' % (width, height, width, height),
             '<rect width="100%" height="100%" fill="#fff"/>',
             '<defs>%s</defs>' % MARKER]
    if title:
        parts.append('<text x="%.0f" y="%d" font-family="%s" font-size="%d" '
                     'font-weight="bold" text-anchor="middle" fill="#000">%s</text>'
                     % (width / 2, 34, FONT_HEAD, FS_TITLE, _esc(title)))
    for i, ph in enumerate(phases):
        parts.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" rx="2" '
                     'fill="#fff" stroke="#000" stroke-width="%s"/>'
                     % (col_x[i], TITLE_H, col_w[i], HEADER_H - 12, STROKE_PX))
        parts.append('<text x="%.1f" y="%d" font-family="%s" font-size="%d" '
                     'font-weight="bold" text-anchor="middle" fill="#000">%s</text>'
                     % (col_x[i] + col_w[i] / 2, TITLE_H + 23, FONT_HEAD, FS_HEAD,
                        _esc(ph)))
    for e in spec.get('edges', []):
        parts.append(_edge(e, by_id))
    for n in sorted(by_id.values(), key=lambda k: (k['phase'], k['row'])):
        parts.append(_box(n))
    parts.append('</svg>')
    return '\n'.join(parts)


DEMO = {
    'title': '技术路线图（示例：MEM 三阶段）',
    'phases': ['问题诊断', '评价建模', '实证与改进'],
    'nodes': [
        {'id': 'bg',   'label': '研究背景与问题提出', 'phase': 0, 'row': 0},
        {'id': 'lit',  'label': '文献综述与理论基础', 'phase': 0, 'row': 1},
        {'id': 'diag', 'label': '现状诊断\\n（问卷 + 访谈）', 'phase': 0, 'row': 2},
        {'id': 'mdl',  'label': 'FAHP-熵权法\\n评价模型构建', 'phase': 1, 'row': 0},
        {'id': 'wgt',  'label': '组合赋权与一致性检验', 'phase': 1, 'row': 1},
        {'id': 'evl',  'label': '12 个项目综合评价', 'phase': 1, 'row': 2},
        {'id': 'imp',  'label': '改进对策设计', 'phase': 2, 'row': 0},
        {'id': 'kpi',  'label': 'KPI 验证与\\n效应量检验', 'phase': 2, 'row': 1},
        {'id': 'end',  'label': '结论与建议', 'phase': 2, 'row': 2},
    ],
    'edges': [
        {'from': 'bg',   'to': 'lit'},
        {'from': 'lit',  'to': 'diag'},
        {'from': 'diag', 'to': 'mdl', 'label': '诊断结果'},
        {'from': 'mdl',  'to': 'wgt'},
        {'from': 'wgt',  'to': 'evl'},
        {'from': 'evl',  'to': 'imp', 'label': '薄弱项'},
        {'from': 'imp',  'to': 'kpi'},
        {'from': 'kpi',  'to': 'end'},
        {'from': 'mdl',  'to': 'kpi', 'dashed': True, 'label': '对比基准'},
    ],
}


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='flowchart_gen.py',
        description='技术路线图/流程图生成器：JSON 结构定义 → 学位论文规范 SVG'
                    '（0.5 磅框线、燕尾箭头、黑白配色）。')
    ap.add_argument('--json', '-j', default=None, metavar='FILE',
                    help='结构定义 JSON 文件（与 --demo 二选一）')
    ap.add_argument('--demo', action='store_true',
                    help='输出内置 MEM 三阶段示例（用于快速试用与验证）')
    ap.add_argument('--out', '-o', default=None, metavar='FILE',
                    help='输出 SVG 文件路径（缺省打印到 stdout）')
    ap.add_argument('--title', default=None,
                    help='覆盖 JSON 里的 title')
    args = ap.parse_args(argv)

    if bool(args.json) == bool(args.demo):
        sys.stderr.write('[ERROR] --json 与 --demo 必须二选一（现在%s）。\n'
                         % ('两个都给了' if args.json else '一个都没给'))
        return 2
    if args.demo:
        spec = DEMO
        if args.title:
            spec = dict(DEMO, title=args.title)
    else:
        try:
            with open(args.json, encoding='utf-8-sig') as f:
                spec = json.load(f)
        except OSError as e:
            sys.stderr.write('[ERROR] 读不到结构定义文件：%s（%s）\n'
                             % (args.json, e.strerror or e))
            return 1
        except json.JSONDecodeError as e:
            sys.stderr.write('[ERROR] %s 不是合法 JSON（第 %d 行：%s）\n'
                             % (args.json, e.lineno, e.msg))
            return 2
        if args.title:
            spec = dict(spec, title=args.title)

    try:
        svg = render(spec)
    except ValueError as e:
        sys.stderr.write('[ERROR] 结构定义有误：%s\n' % e)
        return 2

    if args.out:
        try:
            with open(args.out, 'w', encoding='utf-8') as f:
                f.write(svg)
        except OSError as e:
            sys.stderr.write('[ERROR] 写不出 SVG 文件：%s（%s）\n'
                             % (args.out, e.strerror or e))
            return 1
        sys.stderr.write('[OK] 已生成 %s（%.1f KB）\n'
                         % (args.out, len(svg.encode('utf-8')) / 1024))
    else:
        sys.stdout.write(svg + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
