"""Conservative source attribution before any user-facing topic presentation."""

import re

SCHOOL_ALIASES = {
    "中国科学技术大学": ("中国科学技术大学", "中科大"),
    "北京大学": ("北京大学", "北大"),
    "南开大学": ("南开大学", "南开"),
    "浙江大学": ("浙江大学", "浙大"),
    "清华大学": ("清华大学", "清华"),
    "上海交通大学": ("上海交通大学", "上海交大", "上交"),
    "复旦大学": ("复旦大学", "复旦"),
    "南京大学": ("南京大学", "南大"),
}

GOSSIP_TERMS = ("八卦", "吃瓜", "私生活", "婚外情", "出轨", "有一腿", "包养", "小三", "给他生", "为他生", "桃色")


def excluded_gossip(text):
    return any(term in text for term in GOSSIP_TERMS)


def displayable_rows(post, strict=True):
    target = post["target"]
    name, school = target["name"], target["school"]
    context = post.get("title", "") + "\n" + post.get("body", "")
    if strict and excluded_gossip(context):
        return [], "excluded_private_life_gossip"
    school_aliases = SCHOOL_ALIASES.get(school, (school,))
    school_supported = any(alias in context for alias in school_aliases)
    if strict and (name not in context or not school_supported):
        return [], "post_missing_target_name_or_school_evidence"
    if not strict and not school_supported and any(alias in context for other, aliases in SCHOOL_ALIASES.items()
                                                  if other != school for alias in aliases):
        return [], "explicit_other_school_source"
    surname = name[0]
    # A short surname reference is usable only when the source names one person
    # with that surname. Other roster names in context are supplied by prepare.
    same_surname = {person for person in post.get("context_people", []) if person.startswith(surname)}
    short_allowed = same_surname == {name}
    short_anchor = re.compile(r"^" + re.escape(surname) + r"(?:老师|导|组|不建议|建议|不推荐|怎么样)")
    other_names = set(post.get("context_people", [])) - {name}

    def matches(text):
        return name in text or (short_allowed and bool(short_anchor.search(text.strip())))

    def conflicts(text):
        if any(other in text for other in other_names):
            return True
        if any(alias in text for other_school, aliases in SCHOOL_ALIASES.items()
               if other_school != school for alias in aliases):
            return True
        short_person = re.match(r"^([\u4e00-\u9fff])(?:老师|导|组|不建议|建议|不推荐|怎么样)", text.strip())
        if short_person and (short_person.group(1) != surname or (strict and not short_allowed)):
            return True
        # Requests/evaluations about another named or abbreviated teacher cannot
        # inherit the enclosing thread's target.
        if strict and not matches(text) and re.search(r"[\u4e00-\u9fffA-Za-z]{1,5}(?:老师|教授|导师)", text):
            return True
        return False

    rows = post["rows"]
    by_id = {row["id"]: row for row in rows}
    accepted = set()
    for row in rows:
        parent = by_id.get(row.get("parent_id"))
        if strict and (excluded_gossip(row["text"]) or (parent and excluded_gossip(parent["text"]))):
            continue
        if conflicts(row["text"]):
            continue
        if not strict:
            if not parent or not conflicts(parent["text"]):
                accepted.add(row["id"])
            continue
        if matches(row["text"]):
            accepted.add(row["id"])
            continue
        parent = by_id.get(row.get("parent_id"))
        # A bare reply under an explicitly attributed parent needs no additional
        # person reference. Ambiguous classification notes also reject it.
        if parent and matches(parent["text"]) and not conflicts(parent["text"]):
            if not any(term in row.get("note", "") for term in ("归属不明确", "可能针对", "针对其他", "无法确认")):
                accepted.add(row["id"])
    output = []
    for row in rows:
        if row["id"] not in accepted:
            continue
        copied = dict(row)
        if copied.get("parent_id") not in accepted:
            copied["parent_id"] = None
        output.append(copied)
    reason = "explicit_source_identity_and_comment_reference" if strict else "exploratory_source_known_conflicts_removed"
    return output, reason if output else "no_attributable_comments"
