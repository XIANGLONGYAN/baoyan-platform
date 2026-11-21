from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
TOPICS = {
    "储能材料": r"储能|电池|超级电容|固态电解质",
    "水污染控制": r"水污染|水处理|废水|污水|水环境治理",
    "合成生物": r"合成生物|代谢工程|细胞工厂",
    "机器学习": r"机器学习|深度学习|强化学习|大语言模型",
    "催化": r"催化",
    "纳米材料": r"纳米材料|纳米结构",
}
GROUP_LABELS = {
    "个人页列出的课题组主页", "官网列出的课题组主页",
    "学院官网课题组页（含成员、论文）", "官网所列课题组网站",
    "学院列生物催化实验室主页", "院所官网标注的课题组网页",
}


def web_url(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    parsed = urlsplit(value)
    return value if parsed.scheme in {"https", "http"} and parsed.netloc else ""


def group_key(url):
    parts = urlsplit(url)
    return urlunsplit(("https", parts.netloc.lower(), parts.path.rstrip("/"), parts.query, ""))


def match_reviewed_member(person, mentors):
    profile = web_url(person.get("profile"))
    profile_key = group_key(profile) if profile else None
    identity = (person["name"], person["school"])
    candidates = []
    same_name = []
    for mentor in mentors:
        mentor_profile = next((source["url"] for source in mentor["sources"]
                               if source["label"] == "官网个人页"), "")
        same_identity = (mentor["name"], mentor["school"]) == identity
        same_id = bool(person.get("id")) and mentor["id"] == person["id"]
        same_profile = bool(profile_key and mentor_profile and group_key(mentor_profile) == profile_key)
        if same_identity:
            same_name.append(mentor)
        if same_id or same_profile:
            if not same_identity or (same_id and profile_key and mentor_profile and not same_profile):
                return None, "导师 ID 或官网主页与现有身份冲突"
            submitted_department = (person.get("department") or "").strip()
            stored_department = mentor["department"].strip()
            if (same_profile and person.get("id") and not same_id
                    and submitted_department not in {"", "院系待核"}
                    and stored_department not in {"", "院系待核"}
                    and submitted_department != stored_department):
                return None, "官网主页相同，但导师 ID 和院系均冲突"
            candidates.append(mentor)
    if len(candidates) == 1:
        return candidates[0], None
    if candidates or same_name:
        return None, "同校同名，缺少一致的导师 ID 或已核验主页"
    return None, None


def build(source, reviewed=None):
    mentors = []
    groups = {}
    seen = set()
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        ident = row["id"]
        if ident in seen:
            raise ValueError(f"Duplicate mentor ID: {ident}")
        seen.add(ident)
        direction = (row.get("directions") or "").strip()
        profile = web_url(row.get("official_profile"))
        sources = []
        membership = []
        if profile:
            sources.append({"label": "官网个人页", "url": profile})
        for link in row.get("additional_sources") or []:
            label = str(link.get("label") or "")
            url = web_url(link.get("url"))
            if not url:
                continue
            if label in GROUP_LABELS:
                key = group_key(url)
                group = groups.setdefault(key, {"url": url, "label": label, "mentors": []})
                if ident not in group["mentors"]:
                    group["mentors"].append(ident)
                    membership.append(key)
                    sources.append({"label": label, "url": url})
            elif label == "PI Review 导师条目":
                sources.append({"label": "PI Review 目录条目", "url": url})
        domains = list(dict.fromkeys(
            part.strip() for part in re.split(r"[/／、]", row.get("domain") or "")
            if part.strip()
        ))
        mentors.append({
            "id": ident,
            "name": row["name"],
            "school": row["institution"],
            "department": row.get("department") or "院系待核",
            "domains": domains or ["学科待核"],
            "direction": direction,
            "topics": [topic for topic, terms in TOPICS.items() if profile and re.search(terms, direction)],
            "groups": membership,
            "sources": sources,
            "status": "有官网方向记录" if direction and profile else (
                "方向待核" if direction else "仅目录分类"
            ),
        })
    # A single homepage reference is useful as a source, not as a group relationship.
    groups = {key: group for key, group in groups.items() if len(group["mentors"]) >= 2}
    for mentor in mentors:
        mentor["groups"] = [key for key in mentor["groups"] if key in groups]
    pending_groups = {}
    for record in reviewed or []:
        group_id = record["id"]
        if group_id in groups or group_id in pending_groups:
            raise ValueError(f"Duplicate group ID: {group_id}")
        matched_members = []
        supplemental = []
        pending_members = []
        evidence = record["evidence"]
        if not evidence or any(not web_url(item["url"]) for item in evidence):
            raise ValueError(f"Missing or invalid group evidence: {group_id}")
        for person in record["members"]:
            mentor, conflict = match_reviewed_member(person, mentors + supplemental)
            if conflict:
                pending_members.append({"member": person, "reason": conflict})
                continue
            if mentor is None:
                ident = person["id"]
                profile = web_url(person.get("profile"))
                if not profile:
                    pending_members.append({"member": person, "reason": "缺少已核验的个人主页"})
                    continue
                mentor = {
                    "id": ident, "name": person["name"], "school": person["school"],
                    "department": person["department"], "domains": [person["domain"]],
                    "direction": "", "topics": [], "groups": [], "status": "官网已核身份",
                    "sources": [{"label": "官网个人页", "url": profile}],
                }
                supplemental.append(mentor)
            matched_members.append(mentor)
        if pending_members:
            pending_groups[group_id] = {"name": record["name"], "status": "待核对",
                                        "members": pending_members, "evidence": evidence}
            continue
        member_ids = [mentor["id"] for mentor in matched_members]
        if len(set(member_ids)) < 2 or len(set(member_ids)) != len(member_ids):
            raise ValueError(f"Reviewed group requires distinct members: {group_id}")
        mentors.extend(supplemental)
        for mentor in matched_members:
            mentor["groups"].append(group_id)
        groups[group_id] = {
            "name": record["name"], "mentors": member_ids, "evidence": evidence,
            "status": "官网报道确认", "scope": record["scope"],
        }
    return {
        "source_hash": hashlib.sha256(source.read_bytes()).hexdigest(),
        "mentors": mentors,
        "groups": groups,
        "pending_groups": pending_groups,
        "topics": list(TOPICS),
    }


PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>研路 AI · 导师知识图谱</title>
<style>
:root{color-scheme:light;--ink:#1a2932;--muted:#52646b;--surface:#fff;--bg:#f4f7f5;--line:#dbe4df;--accent:#12634e;--soft:#e5f3ec}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 "Microsoft YaHei",system-ui,sans-serif}
main{max-width:1200px;margin:auto;padding:36px 24px 48px}
h1,h2,h3,p{margin:0} h1{font-size:clamp(28px,5vw,42px);letter-spacing:-.045em} h2{font-size:19px} h3{font-size:16px}
header p,.muted{color:var(--muted)}
nav,.chips,.filters,.paging,.nodes{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
nav{margin:26px 0 14px}
button,select,input{font:inherit;color:inherit;background:white;border:1px solid var(--line);border-radius:9px;padding:7px 11px;max-width:100%}
button{cursor:pointer} button:disabled{cursor:default;opacity:.55}
button[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:white}
a{color:var(--accent);overflow-wrap:anywhere}
:focus-visible{outline:3px solid #278b74;outline-offset:2px}
.filters{margin:14px 0}.filters label{display:grid;grid-template-columns:minmax(0,1fr);gap:3px;min-width:0;max-width:100%}
.filters input{width:min(300px,100%)} select{width:215px;min-width:0;max-width:100%}
.layout{display:grid;grid-template-columns:minmax(0,1.18fr) minmax(0,1fr);gap:18px;margin-top:18px}
section,.detail{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:16px;min-width:0}
.results{display:grid;gap:0;margin:8px 0}
.result{width:100%;text-align:left;display:grid;gap:3px;border:0;border-bottom:1px solid var(--line);border-radius:0;padding:10px 8px;background:white}
.result:hover,.result[aria-current=true]{background:var(--soft)}
.result strong{font-weight:650}.result span{font-size:13px;color:var(--muted)}
.detail{align-self:start;display:grid;gap:12px;overflow-wrap:anywhere}
.edge{display:grid;gap:9px;border-left:2px solid var(--line);padding-left:13px;margin:6px 0}
.edge small{color:var(--muted)}
.node{background:var(--soft);padding:3px 8px;border-radius:7px}
ul{padding-left:20px;margin:0}
[hidden]{display:none!important}
@media(max-width:760px){.layout{grid-template-columns:1fr}main{padding:22px 13px}.detail{order:-1}select{max-width:100%}}
</style>
</head>
<body>
<main>
<header>
<h1>导师知识图谱</h1>
<p id="scope"></p>
</header>
<nav aria-label="浏览方式">
<button type="button" id="by-field" aria-pressed="true">按研究领域</button>
<button type="button" id="by-group" aria-pressed="false">按课题组</button>
</nav>
<div class="chips" id="topics" aria-label="常用研究主题"></div>
<div class="filters">
<label>搜索<input id="query" type="search" placeholder="导师、学校、院系或方向"></label>
<label id="domain-filter">学科<select id="domain"></select></label>
<label>学校<select id="school"></select></label>
<label id="department-filter" hidden>院系<select id="department"></select></label>
</div>
<div class="layout">
<section aria-labelledby="results-title">
<h2 id="results-title">导师</h2>
<p id="count" class="muted" aria-live="polite"></p>
<div id="results" class="results"></div>
<div class="paging">
<button id="prev" type="button">上一页</button><span id="page"></span><button id="next" type="button">下一页</button>
</div>
</section>
<section class="detail" id="detail" aria-label="记录详情"><p class="muted">选择一条记录查看关系和来源。</p></section>
</div>
</main>
<script id="dataset" type="application/json">__DATA__</script>
<script>
"use strict";
const dataset = JSON.parse(document.getElementById("dataset").textContent);
const get = id => document.getElementById(id);
const mentors = new Map(dataset.mentors.map(mentor => [mentor.id, mentor]));
const toSort = values => [...new Set(values)].sort((a, b) => a.localeCompare(b, "zh-CN"));
const groups = Object.entries(dataset.groups).map(([id, group]) => {
  const members = group.mentors.map(ident => mentors.get(ident));
  return {
    id, group, members,
    name: group.name || members.map(mentor => mentor.name).join("、") + " · 共同主页线索",
    school: toSort(members.map(mentor => mentor.school)).join(" / "),
    department: toSort(members.map(mentor => mentor.department)).join(" / "),
  };
});
const options = (element, title, values) => {
  element.replaceChildren(new Option(title, ""), ...toSort(values).map(value => new Option(value, value)));
};
const node = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
};
const anchor = ({label, url}) => {
  const result = node("a", label);
  result.href = url;
  result.target = "_blank";
  result.rel = "noopener noreferrer";
  return result;
};
const listingSize = 14;
let mode = location.hash === "#groups" ? "group" : "field";
let topic = "";
let page = 0;
let selected = "";
get("scope").textContent = dataset.mentors.length + " 位导师 · " + groups.length + " 条多人课题组记录";
options(get("school"), "全部学校", dataset.mentors.map(mentor => mentor.school));
options(get("domain"), "全部学科", dataset.mentors.flatMap(mentor => mentor.domains));
const syncDepartments = () => {
  const school = get("school").value;
  options(get("department"), "全部院系",
    dataset.mentors.filter(mentor => !school || mentor.school === school).map(mentor => mentor.department));
};
syncDepartments();
const chips = [["", "全部主题"], ...dataset.topics.map(label => [label, label])];
for (const [value, label] of chips) {
  const button = node("button", label);
  button.type = "button";
  button.dataset.topic = value;
  button.addEventListener("click", () => {
    topic = value;
    reset();
  });
  get("topics").append(button);
}
const matches = (mentor, query) =>
  [mentor.name, mentor.school, mentor.department, mentor.direction, ...mentor.domains, ...mentor.topics]
    .join(" ").toLowerCase().includes(query);
function addEdge(detail, label, entries) {
  if (!entries.length) return;
  const section = node("div", "", "edge");
  section.append(node("small", label));
  const nodes = node("div", "", "nodes");
  for (const item of entries) nodes.append(typeof item === "string" ? node("span", item, "node") : item);
  section.append(nodes);
  detail.append(section);
}
function jump(label, record, nextMode) {
  const button = node("button", label);
  button.type = "button";
  button.addEventListener("click", () => {
    mode = nextMode;
    topic = "";
    get("domain").value = "";
    get("school").value = "";
    syncDepartments();
    get("query").value = record.members ? record.members[0].name : record.name;
    page = 0;
    selected = record.id;
    render();
    show(record);
  });
  return button;
}
function show(record) {
  const detail = get("detail");
  detail.replaceChildren(node("h2", record.name), node("p", record.school + " · " + record.department, "muted"));
  if (record.group) {
    const {group, members} = record;
    detail.append(node("p", group.status || "共同主页待核验", "muted"));
    if (group.scope) detail.append(node("p", group.scope));
    addEdge(detail, group.status ? "报道中的同团队导师" : "链接指向同一主页的导师", members.map(mentor => jump(mentor.name, mentor, "field")));
    addEdge(detail, "关联导师涉及的主题", toSort(members.flatMap(mentor => mentor.topics)));
    for (const mentor of members) {
      if (mentor.direction) detail.append(node("p", mentor.name + " · " + mentor.direction));
    }
    addEdge(detail, "课题组来源", (group.evidence || [group]).map(anchor));
    return;
  }
  detail.append(node("p", record.status, "muted"));
  addEdge(detail, "学科", record.domains);
  addEdge(detail, "研究主题", record.topics);
  if (record.direction) detail.append(node("p", record.direction));
  addEdge(detail, "多人课题组关系", record.groups.map(id => jump(dataset.groups[id].name || "查看共同主页线索", groups.find(group => group.id === id), "group")));
  if (!record.groups.length) detail.append(node("p", "多人课题组关系待核验。", "muted"));
  addEdge(detail, "信息来源", record.sources.map(anchor));
}
function reset() {
  page = 0;
  selected = "";
  get("detail").replaceChildren(node("p", "选择一条记录查看关系和来源。", "muted"));
  render();
}
function render() {
  const isField = mode === "field";
  const query = get("query").value.trim().toLowerCase();
  const school = get("school").value;
  const domain = get("domain").value;
  const department = get("department").value;
  const matchesSchool = mentor => !school || mentor.school === school;
  const rows = isField
    ? dataset.mentors.filter(mentor => matchesSchool(mentor) && (!domain || mentor.domains.includes(domain)) &&
        (!topic || mentor.topics.includes(topic)) && matches(mentor, query))
    : groups.filter(record => record.members.some(mentor => matchesSchool(mentor) &&
        (!department || mentor.department === department) && matches(mentor, query)));
  const pages = Math.max(1, Math.ceil(rows.length / listingSize));
  if (page >= pages) page = pages - 1;
  get("results-title").textContent = isField ? "导师" : "课题组";
  get("count").textContent = rows.length + (isField ? " 位导师" : " 条多人课题组记录");
  get("page").textContent = (page + 1) + " / " + pages;
  get("prev").disabled = page === 0;
  get("next").disabled = page + 1 >= pages;
  get("by-field").setAttribute("aria-pressed", String(isField));
  get("by-group").setAttribute("aria-pressed", String(!isField));
  get("domain-filter").hidden = !isField;
  get("department-filter").hidden = isField;
  get("topics").hidden = !isField;
  for (const button of get("topics").children) button.setAttribute("aria-pressed", String(button.dataset.topic === topic));
  const results = get("results");
  results.replaceChildren();
  for (const record of rows.slice(page * listingSize, (page + 1) * listingSize)) {
    const button = node("button", "", "result");
    button.type = "button";
    button.dataset.id = record.id;
    button.setAttribute("aria-current", String(record.id === selected));
    button.append(node("strong", record.name), node("span", record.school + " · " + record.department +
      " · " + (isField ? record.status : (record.group.status || "共同主页待核验"))));
    button.addEventListener("click", () => {
      selected = record.id;
      for (const item of results.children) item.setAttribute("aria-current", String(item === button));
      show(record);
    });
    results.append(button);
  }
  if (!rows.length) results.append(node("p", !isField && !groups.length
    ? "现有资料暂未确认多人课题组关系。导师主页线索可在领域浏览的详情中查看。"
    : "当前条件下没有记录。", "muted"));
}
get("by-field").addEventListener("click", () => { mode = "field"; reset(); });
get("by-group").addEventListener("click", () => { mode = "group"; reset(); });
get("query").addEventListener("input", reset);
get("school").addEventListener("change", () => { syncDepartments(); reset(); });
get("domain").addEventListener("change", reset);
get("department").addEventListener("change", reset);
get("prev").addEventListener("click", () => { page -= 1; render(); });
get("next").addEventListener("click", () => { page += 1; render(); });
render();
</script>
</body>
</html>
"""


def main():
    relationship_source = ROOT / "课题组核验样本.json"
    relationship_bytes = relationship_source.read_bytes()
    data = build(ROOT / "导师知识库.jsonl", json.loads(relationship_bytes))
    data["relationship_source_hash"] = hashlib.sha256(relationship_bytes).hexdigest()
    packed = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    output = ROOT / "导师知识图谱.html"
    temp = output.with_suffix(".html.tmp")
    temp.write_text(PAGE.replace("__DATA__", packed), encoding="utf-8")
    temp.replace(output)
    print(f"{len(data['mentors'])} mentors, {len(data['groups'])} groups: {output.name}")
    for group_id, group in data["pending_groups"].items():
        print(f"待核对课题组: {group_id} ({len(group['members'])} 位成员)")


if __name__ == "__main__":
    main()
