"""Apply verified source and review discoveries to a mentor JSONL snapshot."""
import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.parse import unquote, urlsplit


MISSING_REVIEW = "未找到对应导师评价信息，可联网搜索"
MASTER = "导师知识库.jsonl"
REVIEWS = "导师评价索引.jsonl"
SOURCES = "导师评价来源.jsonl"
CLASSIFICATION = "导师分类索引.jsonl"
SOURCE_FIELDS = ("mentor_id", "source", "source_teacher_id")
CAR_SOURCE = "github.com/lovely-car/CAR"
CAR_PATH = "/lovely-car/CAR/blob/738f8f9bc5ab8574b95ee3b10fe7c36205eebdc7/导师评价20240229更新.xlsx"
STEM = {"生化环材", "生物", "化学", "化工", "环境", "材料", "能源"}


def reject_constant(value):
    raise ValueError(f"JSON 不支持常量 {value}")


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as stream:
        rows = []
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line, parse_constant=reject_constant)
                if not isinstance(row, dict):
                    raise ValueError("每行必须是一个 JSON 对象")
            except ValueError as error:
                raise ValueError(f"{path.name}:{line_number}: {error}") from error
            rows.append(row)
        return rows


def key_of(row, fields):
    return tuple(row[field] for field in fields)


def indexed(rows, fields):
    result = {key_of(row, fields): row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"已有文件出现重复键 {fields}")
    return result


def required(row, field):
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} 需要非空字符串")
    return value.strip()


def render_jsonl(rows):
    content = "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows)
    return content.encode("utf-8")


def publish(path, content):
    temporary = path.with_suffix(path.suffix + ".update.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def homepage_key(url):
    parsed = urlsplit(url)
    return (parsed.hostname or "").lower(), unquote(parsed.path).rstrip("/"), parsed.query


def add_official_mentor(item, url, official_db, masters, classifications):
    if official_db is None or classifications is None:
        raise ValueError("官网建档需要 --official-db 和现有分类索引")
    school = required(item, "institution")
    name = required(item, "name")
    department = required(item, "department")
    identity = (school, name, department, url)
    with closing(sqlite3.connect(official_db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        matches = db.execute(
            """SELECT discipline, directory_url, checked_on FROM official_directory_teachers
               WHERE school=? AND teacher_name=? AND department=? AND official_url=?""",
            identity,
        ).fetchall()
    if len(matches) != 1:
        raise ValueError("官网师资快照需要唯一对应学校、姓名、院系及个人主页")
    domain, directory_url, checked_on = matches[0]
    tags = list(dict.fromkeys(part.strip() for part in re.split(r"[/／、]", domain) if part.strip()))
    if not tags or set(tags) - (STEM | {"计算机", "商科"}):
        raise ValueError("官网目录的学科标签需先按现有分类规则核对")
    if not directory_url or not checked_on:
        raise ValueError("官网目录缺少来源或核查日期")
    groups = list(dict.fromkeys("生化环材与能源" if tag in STEM else tag for tag in tags))
    ident = "N" + sha256(f"{school}|{name}|{url}".encode()).hexdigest()[:12]
    for (existing_id,), row in masters.items():
        existing_homepage = row.get("official_profile") or ""
        same_name = (normalized(row["institution"]), normalized(row["name"])) == (
            normalized(school), normalized(name)
        )
        same_url = homepage_key(existing_homepage) == homepage_key(url)
        if existing_id == ident:
            if (row["institution"], row["name"], row["department"], existing_homepage) != identity:
                raise ValueError("官网建档 ID 与已有导师身份冲突")
        elif same_name or same_url:
            raise ValueError("官网建档与已有同校同名导师或个人主页冲突")
    masters.setdefault((ident,), {
        "id": ident, "name": name, "institution": school, "institution_type": "",
        "department": department, "title": "", "domain": domain, "directions": "",
        "education": "", "career": "", "honors": "", "limitations": "",
        "schema_version": 2, "batch": "expansion", "official_profile": url,
        "additional_sources": [{"label": "院系官网师资目录", "url": directory_url, "checked_on": checked_on}],
        "admissions_status": "not_checked",
    })
    classifications.setdefault((ident,), {
        "mentor_id": ident, "name": name, "institution": school, "department": department,
        "discipline_groups": groups, "discipline_tags": tags,
        "official_profile_present": True, "research_direction_present": False,
        "review_index_count": 0, "admissions_status": "not_checked",
        "same_institution_name_needs_review": False,
    })


def car_locator(item, mentor, url, teacher_id, review_id):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "github.com" or unquote(parsed.path) != CAR_PATH or parsed.query or parsed.fragment:
        raise ValueError("CAR 评价必须引用现有固定版本工作簿")
    locator = item.get("source_locator")
    if not isinstance(locator, dict):
        raise ValueError("CAR 评价需要 source_locator")
    sheet, row = required(locator, "sheet"), locator.get("row")
    if sheet not in {"Sheet1", "Sheet2", "黑名单", "五星推荐"} or type(row) is not int or row < (2 if sheet == "Sheet1" else 1):
        raise ValueError("CAR 评价需要现有工作表和有效物理行号")
    if review_id != f"{sheet}:{row}":
        raise ValueError("CAR 评价 ID 与工作表及物理行号不一致")
    school, department, name = (required(item, field) for field in ("source_school", "source_department", "name"))
    if (normalized(school), normalized(department)) != (normalized(mentor["institution"]), normalized(mentor["department"])):
        raise ValueError("CAR 原表学校或院系与导师档案不一致")
    expected_id = sha256("|".join(map(normalized, (school, department, name))).encode()).hexdigest()[:24]
    if teacher_id != expected_id:
        raise ValueError("CAR 来源导师 ID 与原表身份不一致")
    return {"source": CAR_SOURCE, "url": url, "sheet": sheet, "row": row}


def apply_batch(folder, batch, check, official_db=None):
    original = {name: read_jsonl(folder / name) for name in (MASTER, REVIEWS, SOURCES)}
    masters = indexed(deepcopy(original[MASTER]), ("id",))
    reviews = indexed(deepcopy(original[REVIEWS]), ("source", "source_review_id"))
    sources = indexed(deepcopy(original[SOURCES]), SOURCE_FIELDS)
    owners = {}
    for mentor_id, source, teacher_id in sources:
        if owners.setdefault((source, teacher_id), mentor_id) != mentor_id:
            raise ValueError("已有来源导师 ID 对应多位导师")
    classification_path = folder / CLASSIFICATION
    classification = read_jsonl(classification_path) if classification_path.is_file() else None
    classifications = None if classification is None else indexed(classification, ("mentor_id",))
    car_rows = {}
    for existing in reviews.values():
        locations = [existing.get("source_locator", {}), *existing.get("source_locations", [])]
        for location in locations:
            if location and location.get("source") == CAR_SOURCE:
                car_rows[(location.get("sheet"), location.get("row"))] = existing

    for number, item in enumerate(read_jsonl(batch), 1):
        try:
            kind = required(item, "type")
            url = required(item, "source_url")
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
                raise ValueError("source_url 需要可回查的 HTTP(S) 链接")
            if kind == "mentor":
                add_official_mentor(item, url, official_db, masters, classifications)
                continue
            mentor_id = required(item, "mentor_id")
            mentor = masters.get((mentor_id,))
            if mentor is None or required(item, "name") != mentor["name"] or required(item, "institution") != mentor["institution"]:
                raise ValueError("导师 ID、姓名和机构需与主库一致")
            if kind == "source":
                link = {"label": required(item, "label"), "url": url}
                links = mentor.setdefault("additional_sources", [])
                if link not in links:
                    links.append(link)
            elif kind == "review":
                source = required(item, "source")
                teacher_id = required(item, "source_teacher_id")
                review_id = required(item, "source_review_id")
                source_key = mentor_id, source, teacher_id
                if owners.setdefault((source, teacher_id), mentor_id) != mentor_id:
                    raise ValueError("来源导师 ID 已对应另一位导师")
                review = {
                    "mentor_id": mentor_id, "source": source, "source_teacher_id": teacher_id,
                    "source_url": url, "source_review_id": review_id, "content_status": "metadata_only",
                }
                if source == CAR_SOURCE:
                    locator = car_locator(item, mentor, url, teacher_id, review_id)
                    physical_row = locator["sheet"], locator["row"]
                    existing = car_rows.get(physical_row)
                    if existing is not None:
                        if key_of(existing, SOURCE_FIELDS) != source_key:
                            raise ValueError("CAR 物理行号已关联到其他导师或来源身份")
                        continue
                    review.update(source_locator=locator, source_locations=[locator],
                                  source_school=item["source_school"], source_department=item["source_department"],
                                  identity_match_method="school_department_name_with_official_profile")
                    car_rows[physical_row] = review
                old = reviews.setdefault((source, review_id), review)
                if key_of(old, SOURCE_FIELDS) != source_key or old["source_url"] != url:
                    raise ValueError("来源评价 ID 的导师或链接发生冲突")
                sources.setdefault(source_key, {
                    "mentor_id": mentor_id, "source": source, "source_teacher_id": teacher_id,
                    "source_url": url, "indexed_review_count": 0,
                })
            else:
                raise ValueError("type 必须是 mentor、source 或 review")
        except (ValueError, TypeError, AttributeError, sqlite3.Error) as error:
            raise ValueError(f"投递批次第 {number} 条：{error}") from error

    counts = Counter(row["mentor_id"] for row in reviews.values())
    for key, row in reviews.items():
        if (row["mentor_id"],) not in masters or key_of(row, SOURCE_FIELDS) not in sources:
            raise ValueError(f"评价索引 {key} 缺少导师或来源")
    source_review_counts = Counter(key_of(row, SOURCE_FIELDS) for row in reviews.values())
    grouped = {}
    for key, row in sources.items():
        previous_count = row["indexed_review_count"]
        actual_count = source_review_counts[key]
        # Preserve observations from sources whose duplicate reviews were merged across platforms.
        row["indexed_review_count"] = max(previous_count, actual_count)
        grouped.setdefault(row["mentor_id"], []).append(row)

    for mentor in masters.values():
        ident = mentor["id"]
        count = counts[ident]
        current = mentor.get("review_evidence", {})
        sources_by_id = {
            (row["source"], row["source_teacher_id"]): row for row in current.get("sources", [])
        }
        for row in grouped.get(ident, []):
            key = row["source"], row["source_teacher_id"]
            summary = sources_by_id.setdefault(key, {field: row[field] for field in
                                                    ("source", "source_teacher_id", "source_url")})
            summary["indexed_review_count"] = row["indexed_review_count"]
        mentor["review_evidence"] = {
            "sources": list(sources_by_id.values()),
            "indexed_review_count": count,
            "status": "indexed" if count else "not_found_in_kb",
            "message": "已关联导师评价，可查看评价索引" if count else MISSING_REVIEW,
        }

    outputs = {SOURCES: list(sources.values()), REVIEWS: list(reviews.values()), MASTER: list(masters.values())}
    if classifications is not None:
        if classifications.keys() != masters.keys():
            raise ValueError("分类索引的导师 ID 与主库不一致")
        original[CLASSIFICATION] = classification
        classification_rows = classifications.values()
        if len(classifications) != len(classification):
            classification_rows = sorted(classification_rows, key=lambda row: (
                row["institution"], row["department"] or "", row["name"], row["mentor_id"]
            ))
        outputs[CLASSIFICATION] = [
            {**row, "review_index_count": counts[row["mentor_id"]]} for row in classification_rows
        ]
    changed = [name for name, rows in outputs.items() if rows != original[name]]
    rendered = {name: render_jsonl(outputs[name]) for name in changed}
    if not check:
        for name, content in rendered.items():
            publish(folder / name, content)
    return {"mode": "check" if check else "apply", "changed_files": changed,
            "mentor_count": len(masters), "classification_count": len(classifications) if classifications is not None else None,
            "mentors_with_reviews": len(counts), "review_count": len(reviews), "source_count": len(sources)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="UTF-8 JSONL discovery batch")
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--official-db", type=Path, help="Verified local official faculty directory (SQLite)")
    parser.add_argument("--check", action="store_true", help="Validate and preview without writing")
    args = parser.parse_args()
    lock = args.data_dir / ".mentor-kb-update.lock"
    try:
        if args.check:
            result = apply_batch(args.data_dir, args.batch, check=True, official_db=args.official_db)
        else:
            try:
                with lock.open("x", encoding="utf-8") as handle:
                    handle.write(f"{args.batch.resolve()}\n")
            except FileExistsError as error:
                raise ValueError("该目录有另一次增量更新或中断记录，请检查 .mentor-kb-update.lock") from error
            try:
                result = apply_batch(args.data_dir, args.batch, check=False, official_db=args.official_db)
            finally:
                lock.unlink()
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
