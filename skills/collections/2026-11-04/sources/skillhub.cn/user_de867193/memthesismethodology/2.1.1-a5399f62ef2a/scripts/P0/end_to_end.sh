#!/bin/bash
# end_to_end.sh - MEM 论文工程化流水线 v1.0
#
# 用途：把 4 个 P0 脚本串联，从原始材料一键生成分析报告 + 自检报告
#
# 用法：
#     bash end_to_end.sh <项目目录>
#     bash end_to_end.sh --demo
#
# 输入目录结构（项目目录）：
#     00_原始资料/
#         data.csv           (必选：原始数据)
#         paper.md           (可选：论文正文)
#         references.md      (可选：参考文献列表)
#     01_输出/                       (自动生成)
#         analysis_report.md
#         aigc_report.md
#         citation_report.md
#         heatmap.png
#
# 依赖：Python 3 + 同目录 3 个 Python 脚本

set -e

# ---- 跨平台路径处理（Windows Git Bash / MSYS 兼容）----
# Git Bash 的 pwd 返回 /c/Users/...，直接拼路径会变成 C:\c\Users（双重盘符）。
# 统一用原生 Windows 路径或纯相对路径，避免 MSYS 路径粘合。
if command -v cygpath >/dev/null 2>&1; then
    # 把 POSIX 风格路径 /c/xxx 转成 Windows 原生 C:\xxx（供 python.exe 使用）
    _win_path() { cygpath -w "$1"; }
elif [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* ]]; then
    # 无 cygpath 的兜底：用 pwd -W 取 Windows 盘符形式
    _win_path() { (cd "$1" && pwd -W) 2>/dev/null || echo "$1"; }
else
    _win_path() { echo "$1"; }
fi

# SCRIPT_DIR：脚本真实目录（POSIX 形式，供 bash 内部使用）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 供 python 调用时用此变量（Windows 下转成 C:\\xx 形式）
SCRIPT_DIR_PY="$(_win_path "$SCRIPT_DIR")"

# 颜色
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log() { echo -e "${BLUE}[$1]${NC} $2"; }
ok() { echo -e "${GREEN}✓${NC} $1"; }
warn() { echo -e "${YELLOW}⚠${NC} $1"; }
err() { echo -e "${RED}✗${NC} $1"; }

# ============ Demo 模式 ============

run_demo() {
    log "DEMO" "准备 demo 数据..."
    DEMO_DIR=$(mktemp -d)
    mkdir -p "$DEMO_DIR/00_原始资料"
    mkdir -p "$DEMO_DIR/01_输出"

    # 生成 demo CSV
    cat > "$DEMO_DIR/00_原始资料/data.csv" << 'EOF'
id,planned_months,actual_months,changes,meetings,team_size,doc_score,satisfaction,delay_days
P001,3,4,5,8,5,7,4.2,30
P002,4,5,8,12,6,6,4.0,45
P003,3,3,2,5,4,9,4.8,0
P004,5,7,15,20,8,4,3.5,80
P005,4,5,9,14,6,5,3.9,40
P006,6,9,19,26,10,2,3.0,110
P007,3,3,3,6,4,8,4.5,10
P008,4,6,12,17,7,4,3.7,70
P009,5,6,11,15,7,5,3.8,50
P010,3,4,4,9,5,7,4.3,20
EOF

    # 生成 demo 论文
    cat > "$DEMO_DIR/00_原始资料/paper.md" << 'EOF'
# SaaS 项目管理研究

本研究通过以上分析我们可以得出，需求变更具有重要意义。在一定程度上，业务调整是主要根因。值得注意的是，文档完整度也发挥了作用。

基于以上研究，本文构建了一套方案。PMI (2017) 认为范围管理重要[1]。

## 参考文献
[1] PMI. A Guide to the Project Management Body of Knowledge (PMBOK Guide). 6th ed. Newtown Square, PA: PMI, 2017.
[2] 张三. SaaS 项目管理研究综述. 2023.
# 故意设计：无作者/无年份/短文本 假引用，用于演示 ❌ 不可信识别（应输出 0 分 + 无年份标记）
[3] NoYearNoAuthor
EOF

    log "DEMO" "Demo 数据已生成在: $DEMO_DIR"
    export DEMO_MODE=1
    run_pipeline "$DEMO_DIR"
}

# ============ 主流水线 ============

run_pipeline() {
    local PROJECT_DIR="$1"

    if [ ! -d "$PROJECT_DIR" ]; then
        err "项目目录不存在: $PROJECT_DIR"
        exit 1
    fi

    local RAW_DIR="$PROJECT_DIR/00_原始资料"
    local OUT_DIR="$PROJECT_DIR/01_输出"

    if [ ! -d "$RAW_DIR" ]; then
        err "00_原始资料 目录不存在: $RAW_DIR"
        exit 1
    fi

    # Windows 下把传入的项目目录转为原生 Windows 路径（供 python 和 mkdir 使用）
    local PROJECT_DIR_PY
    PROJECT_DIR_PY="$(_win_path "$PROJECT_DIR")"
    local RAW_DIR_PY OUT_DIR_PY
    RAW_DIR_PY="$(_win_path "$RAW_DIR")"
    OUT_DIR_PY="$(_win_path "$OUT_DIR")"

    mkdir -p "$OUT_DIR"  # POSIX 路径（供 bash 自身使用）
    mkdir -p "$OUT_DIR_PY" 2>/dev/null || true  # Windows 原生路径（供 python 使用）

    echo ""
    echo "=========================================="
    echo "  MEM 论文工程化流水线 v1.0"
    echo "=========================================="
    echo " 项目: $PROJECT_DIR"
    echo " 开始: $(date '+%Y-%m-%d %H:%M:%S')"
    echo "=========================================="
    echo ""

    # Step 1: 数据分析
    if [ -f "$RAW_DIR/data.csv" ]; then
        log "STEP 1/4" "数据分析 (data_analysis.py)"
        python "$SCRIPT_DIR_PY/data_analysis.py" \
            --input "$RAW_DIR_PY/data.csv" \
            --output "$OUT_DIR_PY" || { err "data_analysis 执行失败"; exit 1; }
        ok "分析报告: $OUT_DIR/analysis_report.md"
        ok "热力图: $OUT_DIR/heatmap.png"
    else
        warn "未找到 data.csv，跳过数据分析"
    fi
    echo ""

    # Step 2: AIGC 检测
    if [ -f "$RAW_DIR/paper.md" ]; then
        log "STEP 2/4" "AIGC 痕迹检测 (aigc_check.py)"
        # 先写临时文件再用 cat 重定向，避免 set -e + tee 管道静默失败
        if ! python "$SCRIPT_DIR_PY/aigc_check.py" \
            --input "$RAW_DIR_PY/paper.md" \
            --json "$OUT_DIR_PY/aigc_report.json" > "$OUT_DIR_PY/aigc_report.md" 2>&1; then
            err "aigc_check 执行失败，请查看 $OUT_DIR/aigc_report.md"
        else
            ok "AIGC 报告: $OUT_DIR/aigc_report.md"
        fi
    else
        warn "未找到 paper.md，跳过 AIGC 检测"
    fi
    echo ""

    # Step 3: 引用验证
    if [ -f "$RAW_DIR/references.md" ] || [ -f "$RAW_DIR/paper.md" ]; then
        log "STEP 3/4" "引用验证 (verify_citations.py)"
        local REF_FILE="$RAW_DIR/references.md"
        if [ ! -f "$REF_FILE" ]; then
            REF_FILE="$RAW_DIR/paper.md"
        fi
        REF_FILE_PY="$(_win_path "$REF_FILE")"
        # 退出码语义（与 check_consistency.py / assumption_checks.py 统一）：
        #   0 = 未发现问题；1 = 检出可疑引用 / 重复条目（**正常检出，不是执行失败**）；2 = 运行错误
        # ⚠️ 不可把非 0 一律当失败：检出问题恰恰是本步骤的目的。早期写成
        #   `if ! python ...; then err "执行失败"`，加了退出码之后 demo 会被误报为失败。
        RC=0
        python "$SCRIPT_DIR_PY/verify_citations.py" \
            --input "$REF_FILE_PY" \
            --mode local \
            --output "$OUT_DIR_PY/citation_report.json" > "$OUT_DIR_PY/citation_report.md" 2>&1 || RC=$?
        if [ "$RC" -ge 2 ]; then
            err "verify_citations 执行失败（退出码 $RC），请查看 $OUT_DIR/citation_report.md"
            exit 1
        elif [ "$RC" -eq 1 ]; then
            warn "引用验证检出可疑项 / 重复条目（属正常检出），详见 $OUT_DIR/citation_report.md"
        else
            ok "引用报告: $OUT_DIR/citation_report.md"
        fi
        # Demo 模式断言：第 3 条「无作者/无年份」假引用必须被检出为 ❌ 不可信。
        # 若被误过滤（如注释/关键词过滤），引用报告会显示「不可信: 0」，此时给出警示。
        # 注意：这段断言必须在 RC 判定之外执行 —— demo 下退出码本就是 1，
        #       放进 else 分支等于永不执行（早期版本踩过）。
        if [ "$DEMO_MODE" = "1" ]; then
            if grep -q "❌ 不可信: 1" "$OUT_DIR_PY/citation_report.md"; then
                ok "引用验证检出假引用（第 3 条）✓"
            else
                err "引用验证未检出假引用（第 3 条 NoYearNoAuthor 被误过滤？），请检查 verify_citations 提取逻辑"
                exit 1
            fi
        fi
    else
        warn "未找到 references.md / paper.md，跳过引用验证"
    fi
    echo ""

    # Step 4: 终稿索引
    log "STEP 4/4" "生成终稿索引"
    cat > "$OUT_DIR/README.md" << EOF
# 项目工程化产物

**生成时间**: $(date '+%Y-%m-%d %H:%M:%S')

## 文件清单

| 文件 | 用途 | 工具 |
|------|------|------|
| analysis_report.md | 数据分析报告 | data_analysis.py |
| heatmap.png | 相关性热力图 | data_analysis.py |
| aigc_report.md | AIGC 检测报告 | aigc_check.py |
| citation_report.md | 引用验证报告 | verify_citations.py |

## 建议处理顺序

1. 先看 \`analysis_report.md\` 确认数据无异常
2. 看 \`aigc_report.md\` 的总评分
   - A/B 级（<40）：直接进入查重
   - C 级（40-60）：局部改写
   - D/E 级（>60）：全文重写
3. 看 \`citation_report.md\` 的 ❌ 标记
   - 立即核实：可能是 AI 编造
4. 综合修改后重跑流水线

## 重新跑

\`\`\`bash
bash $SCRIPT_DIR/end_to_end.sh $PROJECT_DIR
\`\`\`
EOF
    ok "终稿索引: $OUT_DIR/README.md"
    echo ""

    echo "=========================================="
    ok "流水线完成"
    echo " 结束: $(date '+%Y-%m-%d %H:%M:%S')"
    echo " 产物目录: $OUT_DIR"
    echo "=========================================="
}

# ============ 入口 ============

case "${1:-}" in
    --demo)
        run_demo
        ;;
    --help|-h)
        echo "用法: $0 <项目目录> | --demo | --help"
        echo ""
        echo "项目目录结构:"
        echo "  <项目目录>/"
        echo "  ├── 00_原始资料/"
        echo "  │   ├── data.csv         (必选)"
        echo "  │   ├── paper.md         (可选)"
        echo "  │   └── references.md    (可选)"
        echo "  └── 01_输出/              (自动生成)"
        ;;
    "")
        echo "用法: $0 <项目目录> | --demo | --help"
        exit 1
        ;;
    *)
        run_pipeline "$1"
        ;;
esac
