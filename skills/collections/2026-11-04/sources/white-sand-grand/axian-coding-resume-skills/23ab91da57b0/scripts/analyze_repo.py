#!/usr/bin/env python3
"""仓库分析器 — axian-coding-resume-skills

输入本地路径或 git 仓库 URL，输出结构化 JSON，作为简历里所有数字的唯一证据来源。

设计原则：
  1. 只用 Python 标准库，任何装了 Python 3.8+ 的机器都能跑。
  2. 只输出量出来的数字，量不到就不输出该字段（不猜、不补默认值）。
  3. 敏感信息（URL 里的 token）在输出前脱敏。

用法：
    python3 analyze_repo.py <路径或URL> [--out repo_analysis.json] [--me "你的名字或邮箱"]

示例：
    python3 analyze_repo.py ./my-project --out output/repo_analysis.json
    python3 analyze_repo.py https://github.com/user/repo --me alice@example.com
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict

# ---------------------------------------------------------------- 配置表

# 扩展名 → 语言。只收录能体现工程能力的源码类型。
EXT_LANG = {
    ".py": "Python", ".pyi": "Python",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript",
    ".vue": "Vue", ".svelte": "Svelte", ".astro": "Astro",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala", ".groovy": "Groovy",
    ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
    ".c": "C", ".h": "C/C++ Header", ".cc": "C++", ".cpp": "C++", ".cxx": "C++",
    ".hpp": "C/C++ Header", ".hh": "C/C++ Header",
    ".cs": "C#", ".fs": "F#", ".vb": "Visual Basic",
    ".swift": "Swift", ".m": "Objective-C", ".mm": "Objective-C++",
    ".dart": "Dart", ".lua": "Lua", ".pl": "Perl", ".r": "R", ".jl": "Julia",
    ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang", ".clj": "Clojure",
    ".hs": "Haskell", ".ml": "OCaml", ".zig": "Zig", ".nim": "Nim", ".v": "V",
    ".sol": "Solidity", ".move": "Move",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".fish": "Shell",
    ".ps1": "PowerShell", ".bat": "Batch",
    ".sql": "SQL",
    ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "SCSS", ".sass": "Sass", ".less": "Less",
    ".proto": "Protobuf", ".graphql": "GraphQL", ".gql": "GraphQL",
    ".tf": "Terraform", ".hcl": "HCL",
    ".ipynb": "Jupyter Notebook",
    ".cu": "CUDA", ".metal": "Metal", ".glsl": "GLSL", ".wgsl": "WGSL",
}

# 配置/数据类文件：统计存在性，但不计入代码量（避免 yaml/json 把 LOC 冲高）
EXT_CONFIG = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml", ".env", ".properties"}

# 不进入的目录：依赖、产物、缓存、虚拟环境
SKIP_DIRS = {
    ".git", ".hg", ".svn", ".idea", ".vscode", ".vs",
    "node_modules", "bower_components", "jspm_packages", ".pnpm-store", ".yarn",
    "vendor", "third_party", "thirdparty", "external", "deps",
    "dist", "build", "out", "output", "target", "bin", "obj", "release",
    ".next", ".nuxt", ".svelte-kit", ".output", ".turbo", ".parcel-cache",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    "venv", ".venv", "env", ".env.d", "virtualenv", "site-packages",
    "coverage", ".coverage", "htmlcov", ".nyc_output",
    ".gradle", ".mvn", ".dart_tool", "Pods", "DerivedData",
    ".terraform", ".serverless", ".cache", ".sass-cache", "tmp", "temp",
}

# 生成物/锁文件：即便在源码目录里也不计入代码量
SKIP_FILE_PATTERNS = (
    ".min.js", ".min.css", ".bundle.js", ".chunk.js", "-lock.json", ".lock",
    ".pb.go", ".pb.cc", ".pb.h", "_pb2.py", "_pb2_grpc.py", ".g.dart",
    ".freezed.dart", ".designer.cs", ".generated.ts", ".d.ts.map", ".map",
)
SKIP_FILE_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "poetry.lock", "Pipfile.lock", "Cargo.lock", "composer.lock",
    "Gemfile.lock", "go.sum", "pubspec.lock", "mix.lock", "flake.lock",
}

MAX_FILE_BYTES = 2 * 1024 * 1024   # 超过 2MB 视为数据文件，不统计
MAX_AVG_LINE_LEN = 300             # 平均行长超阈值 → 判定为压缩/生成文件

# 测试文件识别
TEST_PATH_HINTS = ("test", "tests", "spec", "specs", "__tests__", "e2e", "integration")
TEST_FILE_RE = re.compile(
    r"(^test_.*|.*_test\.[a-z]+$|.*\.test\.[a-z]+$|.*\.spec\.[a-z]+$|.*Test\.java$|.*Tests\.cs$)"
)

# 质量信号：文件/目录存在性 → 信号名
QUALITY_MARKERS = {
    "CI/CD": [".github/workflows", ".gitlab-ci.yml", "Jenkinsfile", ".travis.yml",
              "azure-pipelines.yml", ".circleci", "bitbucket-pipelines.yml", ".drone.yml"],
    "容器化": ["Dockerfile", "docker-compose.yml", "docker-compose.yaml", "Containerfile",
             ".dockerignore"],
    "编排部署": ["k8s", "kubernetes", "helm", "charts", "manifests", "skaffold.yaml"],
    "代码规范": [".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintrc.cjs",
             "eslint.config.js", ".prettierrc", ".prettierrc.json", "prettier.config.js",
             "ruff.toml", ".flake8", ".pylintrc", "pylintrc", "setup.cfg",
             ".rustfmt.toml", "rustfmt.toml", ".editorconfig", ".golangci.yml",
             ".golangci.yaml", "biome.json", ".checkstyle"],
    "静态类型": ["tsconfig.json", "mypy.ini", ".mypy.ini", "py.typed", "pyrightconfig.json"],
    "提交规范": [".husky", "commitlint.config.js", ".pre-commit-config.yaml",
             ".commitlintrc", "lefthook.yml"],
    "基础设施即代码": ["terraform", "main.tf", "ansible", "pulumi", "cdk.json", "serverless.yml"],
    "数据库迁移": ["migrations", "alembic", "prisma", "flyway", "liquibase", "db/migrate"],
    "接口文档": ["openapi.yaml", "openapi.json", "swagger.yaml", "swagger.json",
             "api-docs", "*.proto"],
    "监控可观测": ["prometheus.yml", "grafana", "otel", "opentelemetry", "sentry.properties"],
    "文档站": ["docs", "documentation", "mkdocs.yml", "docusaurus.config.js", "book.toml"],
    "开源治理": ["LICENSE", "LICENSE.md", "LICENSE.txt", "CONTRIBUTING.md",
             "CODE_OF_CONDUCT.md", "SECURITY.md", "CHANGELOG.md"],
    "配置外置": [".env.example", ".env.template", ".env.sample", "config.example.yaml"],
}

# 依赖清单 → 解析方式
MANIFEST_FILES = {
    "package.json", "requirements.txt", "requirements-dev.txt", "pyproject.toml",
    "Pipfile", "setup.py", "environment.yml",
    "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts",
    "composer.json", "Gemfile", "pubspec.yaml", "mix.exs", "Package.swift",
    "CMakeLists.txt", "Makefile",
}

MAX_DEPS_PER_MANIFEST = 60  # 超出则截断，避免 JSON 过大

TOKEN_RE = re.compile(r"(https?://)([^/@:\s]+(?::[^/@\s]*)?@)")


# ---------------------------------------------------------------- 工具函数

def redact(text):
    """抹掉 URL 里的 token / 用户名密码，避免写进 JSON 或日志。"""
    if not isinstance(text, str):
        return text
    return TOKEN_RE.sub(r"\1***@", text)


def run_git(repo, *args, timeout=120):
    """执行 git 命令，失败返回 None（而不是抛异常中断整个分析）。"""
    try:
        proc = subprocess.run(
            ["git", "-C", repo, *args],
            capture_output=True, text=True, timeout=timeout,
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def is_skipped_file(name):
    if name in SKIP_FILE_NAMES:
        return True
    lower = name.lower()
    return any(lower.endswith(p) or p in lower for p in SKIP_FILE_PATTERNS)


def read_lines(path):
    """返回 (总行数, 非空行数)；无法作为文本读取则返回 None。"""
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return None
        with open(path, "r", encoding="utf-8", errors="strict") as fh:
            content = fh.read()
    except (OSError, UnicodeDecodeError):
        return None
    if "\0" in content:
        return None
    lines = content.splitlines()
    if not lines:
        return (0, 0)
    if len(content) / max(len(lines), 1) > MAX_AVG_LINE_LEN:
        return None  # 压缩或生成文件
    non_blank = sum(1 for ln in lines if ln.strip())
    return (len(lines), non_blank)


# ---------------------------------------------------------------- 文件系统扫描

def scan_tree(root):
    """遍历仓库，统计语言、代码量、目录分布、测试与重点文件。"""
    languages = defaultdict(lambda: {"files": 0, "lines": 0})
    dir_lines = defaultdict(int)
    top_dirs = defaultdict(int)
    file_records = []
    found_paths = set()      # 相对路径集合，供质量信号判定
    counts = {
        "source_files": 0, "config_files": 0, "other_files": 0,
        "test_files": 0, "skipped_generated": 0,
    }
    total_lines = 0
    max_depth = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".egg-info")]
        rel_dir = os.path.relpath(dirpath, root)
        rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")

        if rel_dir:
            found_paths.add(rel_dir)
            depth = rel_dir.count("/") + 1
            max_depth = max(max_depth, depth)
            top_dirs[rel_dir.split("/")[0]] += 0  # 建键，计数在文件循环里累加

        for fname in filenames:
            rel_path = f"{rel_dir}/{fname}" if rel_dir else fname
            found_paths.add(rel_path)
            if rel_dir:
                top_dirs[rel_dir.split("/")[0]] += 1

            ext = os.path.splitext(fname)[1].lower()

            if is_skipped_file(fname):
                counts["skipped_generated"] += 1
                continue

            if ext not in EXT_LANG:
                counts["config_files" if ext in EXT_CONFIG else "other_files"] += 1
                continue

            measured = read_lines(os.path.join(dirpath, fname))
            if measured is None:
                counts["skipped_generated"] += 1
                continue

            _, non_blank = measured
            lang = EXT_LANG[ext]
            languages[lang]["files"] += 1
            languages[lang]["lines"] += non_blank
            total_lines += non_blank
            counts["source_files"] += 1
            file_records.append({"path": rel_path, "lines": non_blank, "language": lang})

            if rel_dir:
                dir_lines[rel_dir.split("/")[0]] += non_blank

            path_lower = rel_path.lower()
            in_test_dir = any(seg in TEST_PATH_HINTS for seg in path_lower.split("/")[:-1])
            if in_test_dir or TEST_FILE_RE.match(fname):
                counts["test_files"] += 1

    lang_list = sorted(
        ({"language": k, **v} for k, v in languages.items()),
        key=lambda x: x["lines"], reverse=True,
    )
    for item in lang_list:
        item["share"] = round(item["lines"] / total_lines * 100, 1) if total_lines else 0.0

    file_records.sort(key=lambda x: x["lines"], reverse=True)

    return {
        "total_code_lines": total_lines,
        "counts": counts,
        "languages": lang_list,
        "top_level_dirs": sorted(
            ({"dir": k, "files": v, "code_lines": dir_lines.get(k, 0)} for k, v in top_dirs.items()),
            key=lambda x: x["code_lines"], reverse=True,
        )[:20],
        "largest_files": file_records[:15],
        "max_dir_depth": max_depth,
    }, found_paths


# ---------------------------------------------------------------- 依赖解析

def _cap(items):
    items = [i for i in dict.fromkeys(items) if i]
    if len(items) > MAX_DEPS_PER_MANIFEST:
        return items[:MAX_DEPS_PER_MANIFEST] + [f"...(另有 {len(items) - MAX_DEPS_PER_MANIFEST} 项)"]
    return items


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def parse_manifest(path, name):
    """解析单个依赖清单，返回 {ecosystem, deps, extra}。解析失败返回 None。"""
    text = _read(path)
    if not text.strip():
        return None

    if name == "package.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        deps = list(data.get("dependencies", {}).keys())
        dev = list(data.get("devDependencies", {}).keys())
        extra = {}
        if data.get("scripts"):
            extra["scripts"] = sorted(data["scripts"].keys())[:20]
        if data.get("engines"):
            extra["engines"] = data["engines"]
        if data.get("workspaces"):
            extra["monorepo"] = True
        versions = {k: v for k, v in list(data.get("dependencies", {}).items())[:40]}
        return {"ecosystem": "npm", "deps": _cap(deps), "dev_deps": _cap(dev),
                "versions": versions, "extra": extra}

    if name in ("requirements.txt", "requirements-dev.txt"):
        deps = []
        for line in text.splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith("-"):
                continue
            deps.append(re.split(r"[=<>!~\[; ]", line)[0].strip())
        return {"ecosystem": "pip", "deps": _cap(deps)}

    if name == "pyproject.toml":
        deps, extra = [], {}
        try:
            import tomllib
            data = tomllib.loads(text)
            project = data.get("project", {})
            deps = [re.split(r"[=<>!~\[; ]", d)[0].strip() for d in project.get("dependencies", [])]
            poetry = data.get("tool", {}).get("poetry", {})
            deps += [k for k in poetry.get("dependencies", {}) if k != "python"]
            if project.get("name"):
                extra["package_name"] = project["name"]
            if project.get("requires-python"):
                extra["requires_python"] = project["requires-python"]
            # [tool.*] 段直接反映工具链配置，是"工程规范"的硬证据
            tools = [t for t in data.get("tool", {}) if t != "poetry"]
            if tools:
                extra["configured_tools"] = sorted(tools)
        except Exception:
            deps = re.findall(r'^\s*["\']?([A-Za-z0-9_.-]+)["\']?\s*[=><~]', text, re.M)
        return {"ecosystem": "python", "deps": _cap(deps), "extra": extra}

    if name == "go.mod":
        module = re.search(r"^module\s+(\S+)", text, re.M)
        gover = re.search(r"^go\s+([\d.]+)", text, re.M)
        deps = re.findall(r"^\s+([\w./\-]+)\s+v[\d]", text, re.M)
        deps += re.findall(r"^require\s+([\w./\-]+)\s+v[\d]", text, re.M)
        extra = {}
        if module:
            extra["module"] = module.group(1)
        if gover:
            extra["go_version"] = gover.group(1)
        return {"ecosystem": "go", "deps": _cap(deps), "extra": extra}

    if name == "Cargo.toml":
        section, deps = None, []
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("["):
                section = s.strip("[]")
                continue
            if section and "dependencies" in section:
                m = re.match(r'^([A-Za-z0-9_\-]+)\s*=', s)
                if m:
                    deps.append(m.group(1))
        edition = re.search(r'edition\s*=\s*"([^"]+)"', text)
        return {"ecosystem": "cargo", "deps": _cap(deps),
                "extra": {"edition": edition.group(1)} if edition else {}}

    if name == "pom.xml":
        deps = re.findall(r"<artifactId>([^<]+)</artifactId>", text)
        java_ver = re.search(r"<(?:maven\.compiler\.source|java\.version)>([^<]+)<", text)
        return {"ecosystem": "maven", "deps": _cap(deps),
                "extra": {"java_version": java_ver.group(1)} if java_ver else {}}

    if name in ("build.gradle", "build.gradle.kts"):
        deps = re.findall(
            r"""(?:implementation|api|compile|testImplementation|runtimeOnly)\s*\(?['"]([^'"]+)['"]""",
            text,
        )
        deps = [d.split(":")[1] if d.count(":") >= 1 else d for d in deps]
        return {"ecosystem": "gradle", "deps": _cap(deps)}

    if name == "composer.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        return {"ecosystem": "composer",
                "deps": _cap(list(data.get("require", {}).keys())),
                "dev_deps": _cap(list(data.get("require-dev", {}).keys()))}

    if name == "Gemfile":
        return {"ecosystem": "rubygems",
                "deps": _cap(re.findall(r"""^\s*gem\s+['"]([^'"]+)['"]""", text, re.M))}

    if name == "pubspec.yaml":
        deps = re.findall(r"^\s{2}([a-z0-9_]+):", text, re.M)
        return {"ecosystem": "pub", "deps": _cap(deps)}

    if name == "mix.exs":
        return {"ecosystem": "hex",
                "deps": _cap(re.findall(r"\{:([a-z0-9_]+)\s*,", text))}

    if name == "Package.swift":
        return {"ecosystem": "spm",
                "deps": _cap(re.findall(r'\.package\([^)]*url:\s*"[^"]*/([^/"]+?)(?:\.git)?"', text))}

    if name == "environment.yml":
        deps = [re.split(r"[=<> ]", d.strip("- ").strip())[0]
                for d in re.findall(r"^\s*-\s+(\S+)", text, re.M)]
        return {"ecosystem": "conda", "deps": _cap(deps)}

    if name == "setup.py":
        block = re.search(r"install_requires\s*=\s*\[(.*?)\]", text, re.S)
        if not block:
            return None
        deps = [re.split(r"[=<>!~\[; ]", d)[0] for d in re.findall(r'["\']([^"\']+)["\']', block.group(1))]
        return {"ecosystem": "pip", "deps": _cap(deps)}

    if name == "CMakeLists.txt":
        return {"ecosystem": "cmake",
                "deps": _cap(re.findall(r"find_package\(\s*(\w+)", text))}

    if name == "Pipfile":
        return {"ecosystem": "pipenv",
                "deps": _cap(re.findall(r'^([a-zA-Z0-9_.\-]+)\s*=', text, re.M))}

    return None


def collect_manifests(root, found_paths):
    """在仓库根与前两层目录里找依赖清单（覆盖 monorepo 的 packages/* 布局）。"""
    results = {}
    # 按层级排序，保证根目录的主清单排在 monorepo 子包/示例目录之前
    for rel in sorted(found_paths, key=lambda p: (p.count("/"), p)):
        name = rel.split("/")[-1]
        if name not in MANIFEST_FILES or rel.count("/") > 2:
            continue
        parsed = parse_manifest(os.path.join(root, rel.replace("/", os.sep)), name)
        if parsed:
            results[rel] = parsed
    return results


# ---------------------------------------------------------------- 质量信号

def detect_quality(found_paths, tree):
    lower_paths = {p.lower() for p in found_paths}
    basenames = {p.split("/")[-1].lower() for p in found_paths}

    signals = {}
    for signal, markers in QUALITY_MARKERS.items():
        hits = []
        for marker in markers:
            ml = marker.lower()
            if ml.startswith("*."):
                if any(p.endswith(ml[1:]) for p in lower_paths):
                    hits.append(marker)
            elif ml in lower_paths or ml in basenames or any(
                p.startswith(ml + "/") for p in lower_paths
            ):
                hits.append(marker)
        if hits:
            signals[signal] = hits[:5]

    src = tree["counts"]["source_files"]
    test = tree["counts"]["test_files"]
    quality = {
        "signals": signals,
        "test_files": test,
        "test_file_ratio": round(test / src * 100, 1) if src else 0.0,
        "has_readme": any(b.startswith("readme") for b in basenames),
    }

    # TypeScript 覆盖率：ts/(ts+js)，用来支撑"全量 TS 化"这类表述
    by_lang = {l["language"]: l["lines"] for l in tree["languages"]}
    ts, js = by_lang.get("TypeScript", 0), by_lang.get("JavaScript", 0)
    if ts + js > 0:
        quality["typescript_share"] = round(ts / (ts + js) * 100, 1)
    return quality


# ---------------------------------------------------------------- git 历史

def analyze_git(root, me=None):
    if not os.path.isdir(os.path.join(root, ".git")):
        return {"is_git_repo": False}

    info = {"is_git_repo": True}

    head = run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if head:
        info["current_branch"] = head.strip()

    remote = run_git(root, "config", "--get", "remote.origin.url")
    if remote:
        info["remote"] = redact(remote.strip())

    # 逐作者聚合提交数与增删行数
    log = run_git(
        root, "log", "--no-merges", "--date=short",
        "--pretty=tformat:\x01%an\x01%ae\x01%ad", "--numstat",
    )
    if log is None:
        return info

    authors = defaultdict(lambda: {"commits": 0, "insertions": 0, "deletions": 0,
                                   "files_touched": set(), "emails": set()})
    months, dates = set(), []
    current = None

    for line in log.splitlines():
        if line.startswith("\x01"):
            _, name, email, date = line.split("\x01")
            current = authors[name]
            current["commits"] += 1
            current["emails"].add(email)
            if date:
                dates.append(date)
                months.add(date[:7])
            continue
        if not current or not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        add, dele, fpath = parts
        if add.isdigit():
            current["insertions"] += int(add)
        if dele.isdigit():
            current["deletions"] += int(dele)
        current["files_touched"].add(fpath)

    total_commits = sum(a["commits"] for a in authors.values())
    author_list = sorted(
        (
            {
                "name": name,
                "commits": a["commits"],
                "commit_share": round(a["commits"] / total_commits * 100, 1) if total_commits else 0.0,
                "insertions": a["insertions"],
                "deletions": a["deletions"],
                "files_touched": len(a["files_touched"]),
            }
            for name, a in authors.items()
        ),
        key=lambda x: x["commits"], reverse=True,
    )

    info.update({
        "total_commits": total_commits,
        "contributors": len(authors),
        "authors": author_list[:20],
        "active_months": len(months),
        "first_commit": min(dates) if dates else None,
        "last_commit": max(dates) if dates else None,
    })

    merges = run_git(root, "log", "--merges", "--pretty=tformat:%H")
    if merges is not None:
        info["merge_commits"] = len([l for l in merges.splitlines() if l.strip()])

    tags = run_git(root, "tag")
    if tags is not None:
        tag_list = [t.strip() for t in tags.splitlines() if t.strip()]
        info["tags"] = len(tag_list)
        if tag_list:
            info["latest_tags"] = tag_list[-5:]

    # 定位"我"的贡献 —— 这是简历里写"主导/核心贡献"的唯一凭据
    if me:
        needle = me.lower()
        mine = [a for name, a in authors.items()
                if needle in name.lower() or any(needle in e.lower() for e in a["emails"])]
        if mine:
            commits = sum(a["commits"] for a in mine)
            info["my_contribution"] = {
                "matched_identity": me,
                "commits": commits,
                "commit_share": round(commits / total_commits * 100, 1) if total_commits else 0.0,
                "insertions": sum(a["insertions"] for a in mine),
                "deletions": sum(a["deletions"] for a in mine),
                "files_touched": len(set().union(*[a["files_touched"] for a in mine])),
                "rank": next(
                    (i + 1 for i, a in enumerate(author_list)
                     if needle in a["name"].lower()), None
                ),
            }
        else:
            info["my_contribution"] = {"matched_identity": me, "error": "未在提交历史中匹配到该身份"}

    return info


# ---------------------------------------------------------------- 入口点识别

def find_entrypoints(found_paths, manifests):
    candidates = [
        "main.py", "app.py", "manage.py", "wsgi.py", "asgi.py", "__main__.py",
        "index.js", "index.ts", "server.js", "server.ts", "app.js", "app.ts",
        "src/index.ts", "src/index.js", "src/main.ts", "src/main.tsx",
        "src/main.py", "src/App.tsx", "src/App.vue",
        "main.go", "cmd", "src/main.rs", "src/lib.rs",
        "Program.cs", "Application.java", "lib/main.dart",
    ]
    lower = {p.lower(): p for p in found_paths}
    found = [lower[c.lower()] for c in candidates if c.lower() in lower]
    for rel, m in manifests.items():
        for script in m.get("extra", {}).get("scripts", []):
            if script in ("start", "dev", "serve", "build"):
                found.append(f"{rel}:scripts.{script}")
    return found[:12]


# ---------------------------------------------------------------- 摘要输出

def summarize(result):
    """给人（和 agent）看的紧凑摘要，避免一上来就读整份 JSON。"""
    L = []
    repo, tree, git = result["repo"], result["code"], result["git"]
    L.append(f"仓库: {repo['name']}")
    if repo.get("source"):
        L.append(f"来源: {repo['source']}")
    L.append(f"代码量: {tree['total_code_lines']:,} 行（非空），源码文件 {tree['counts']['source_files']} 个")

    langs = [l for l in tree["languages"] if l["share"] >= 0.5][:6]
    if langs:
        L.append("语言: " + "、".join(f"{l['language']} {l['share']}%" for l in langs))

    dirs = [d for d in tree["top_level_dirs"] if d["code_lines"] > 0][:8]
    if dirs:
        L.append("主要模块: " + "、".join(f"{d['dir']}({d['code_lines']:,}行)" for d in dirs))

    deps = []
    for rel, m in result["dependencies"].items():
        deps.append(f"{rel}[{m['ecosystem']}] {len(m.get('deps', []))} 个直接依赖")
    if deps:
        L.append("依赖清单: " + "; ".join(deps[:5]))

    q = result["quality"]
    if q["signals"]:
        L.append("工程信号: " + "、".join(q["signals"].keys()))
    L.append(f"测试文件: {q['test_files']} 个（占源码文件 {q['test_file_ratio']}%）")
    if "typescript_share" in q:
        L.append(f"TypeScript 占比: {q['typescript_share']}%")

    if git.get("is_git_repo"):
        L.append(
            f"git: {git.get('total_commits', 0)} 次提交，{git.get('contributors', 0)} 位贡献者，"
            f"活跃 {git.get('active_months', 0)} 个月"
            f"（{git.get('first_commit')} → {git.get('last_commit')}）"
        )
        if git.get("merge_commits"):
            L.append(f"合并提交: {git['merge_commits']} 次（可作为 PR 数量的下限参考）")
        mine = git.get("my_contribution")
        if mine and "error" not in mine:
            L.append(
                f"你的贡献: {mine['commits']} 次提交（占 {mine['commit_share']}%，"
                f"排名第 {mine['rank']}），+{mine['insertions']}/-{mine['deletions']} 行，"
                f"改动 {mine['files_touched']} 个文件"
            )
        elif mine:
            L.append(f"你的贡献: {mine['error']}（请核对姓名/邮箱）")
    else:
        L.append("git: 非 git 仓库，无提交历史可用")

    L.append("")
    L.append("⚠ 简历中出现的任何数字，必须能在上述数据或本次 JSON 中找到出处。")
    return "\n".join(L)


# ---------------------------------------------------------------- 主流程

def clone(url, depth=None):
    tmp = tempfile.mkdtemp(prefix="asu-repo-")
    dest = os.path.join(tmp, "repo")
    cmd = ["git", "clone", "--single-branch"]
    if depth:
        cmd += ["--depth", str(depth)]
    cmd += [url, dest]
    print(f"正在克隆 {redact(url)} ...", file=sys.stderr)
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SystemExit(
            "克隆失败：\n" + redact(proc.stderr.strip()) +
            "\n\n私有仓库请用 https://<TOKEN>@github.com/用户/仓库.git 形式，"
            "或先配置好 git 凭据；SSH 地址需本机已配置密钥。"
        )
    return tmp, dest


def main():
    ap = argparse.ArgumentParser(
        description="分析代码仓库，输出简历所需的结构化事实数据（JSON）",
    )
    ap.add_argument("target", help="本地仓库路径，或 git 仓库 URL")
    ap.add_argument("--out", help="JSON 输出路径（默认只打印摘要到 stdout）")
    ap.add_argument("--me", help="你的 git 姓名或邮箱，用于计算个人贡献占比")
    ap.add_argument("--depth", type=int, help="克隆深度（会削弱 git 统计，一般不要用）")
    ap.add_argument("--json", action="store_true", help="把完整 JSON 打到 stdout 而非摘要")
    ap.add_argument("--keep-clone", action="store_true", help="保留临时克隆目录")
    args = ap.parse_args()

    tmp = None
    repo_name = None
    if re.match(r"^(https?://|git@|ssh://|git://)", args.target):
        tmp, root = clone(args.target, args.depth)
        source = redact(args.target)
        # 克隆目标是临时目录，仓库名要从 URL 还原
        repo_name = re.sub(r"\.git$", "", args.target.rstrip("/").split("/")[-1].split(":")[-1])
    else:
        root = os.path.abspath(os.path.expanduser(args.target))
        if not os.path.isdir(root):
            raise SystemExit(f"路径不存在或不是目录: {root}")
        source = root

    try:
        tree, found_paths = scan_tree(root)
        manifests = collect_manifests(root, found_paths)
        result = {
            "schema_version": 1,
            "repo": {
                "name": repo_name or os.path.basename(root.rstrip(os.sep)) or "repo",
                "source": source,
            },
            "code": tree,
            "dependencies": manifests,
            "quality": detect_quality(found_paths, tree),
            "git": analyze_git(root, args.me),
            "entrypoints": find_entrypoints(found_paths, manifests),
        }
    finally:
        if tmp and not args.keep_clone:
            shutil.rmtree(tmp, ignore_errors=True)

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(f"完整分析已写入 {args.out}", file=sys.stderr)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(summarize(result))


if __name__ == "__main__":
    main()
