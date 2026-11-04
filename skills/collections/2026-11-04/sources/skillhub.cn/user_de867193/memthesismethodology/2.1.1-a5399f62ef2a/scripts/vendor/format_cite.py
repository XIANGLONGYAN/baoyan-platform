"""
format_cite.py — Citation formatter
Supports: GB/T 7714-2015, APA 7th edition, MLA 9th edition
"""


def _format_author_gbt(author: dict) -> str:
    """GB/T 7714: 姓名全称，外文姓在前，名缩写."""
    family = author.get("family", "")
    given = author.get("given", "")
    if not family:
        return ""
    # Chinese name (no given name stored separately)
    if not given:
        return family
    # Western name: FAMILY Given → family given (initials)
    given_initials = " ".join(p[0].upper() + "." for p in given.split() if p)
    return f"{family} {given_initials}"


def _format_author_apa(author: dict) -> str:
    """APA 7th: Family, G. I."""
    family = author.get("family", "")
    given = author.get("given", "")
    if not family:
        return ""
    if not given:
        return family
    given_initials = " ".join(p[0].upper() + "." for p in given.split() if p)
    return f"{family}, {given_initials}"


def _format_author_mla(author: dict) -> str:
    """MLA 9th: Family, Given (first author); Given Family (rest)."""
    family = author.get("family", "")
    given = author.get("given", "")
    if not family:
        return ""
    if not given:
        return family
    return f"{family}, {given}"


def format_gbt7714(paper: dict) -> str:
    """
    GB/T 7714-2015 citation format.
    Journal: 作者. 题名[J]. 刊名, 年, 卷(期): 页码. DOI.
    """
    authors = paper.get("authors", [])
    title = paper.get("title", "Unknown Title")
    journal = paper.get("journal", "")
    year = paper.get("year", "")
    volume = paper.get("volume", "")
    issue = paper.get("issue", "")
    pages = paper.get("pages", "")
    doi = paper.get("doi", "")

    # Authors: up to 3, then et al (等)
    author_parts = [_format_author_gbt(a) for a in authors if a.get("family")]
    if len(author_parts) > 3:
        author_str = ", ".join(author_parts[:3]) + ", 等"
    elif author_parts:
        author_str = ", ".join(author_parts)
    else:
        author_str = "佚名"

    doc_type = "[J]" if journal else "[M]"

    citation = f"{author_str}. {title}{doc_type}."
    if journal:
        citation += f" {journal}"
    if year:
        citation += f", {year}"
    if volume:
        citation += f", {volume}"
    if issue:
        citation += f"({issue})"
    if pages:
        citation += f": {pages}"
    citation += "."
    if doi:
        citation += f" DOI: {doi}."

    return citation


def format_apa7(paper: dict) -> str:
    """
    APA 7th edition citation format.
    Journal: Author, A. A., & Author, B. B. (Year). Title. Journal Name, Volume(Issue), Pages. DOI
    """
    authors = paper.get("authors", [])
    title = paper.get("title", "Unknown Title")
    journal = paper.get("journal", "")
    year = paper.get("year", "n.d.")
    volume = paper.get("volume", "")
    issue = paper.get("issue", "")
    pages = paper.get("pages", "")
    doi = paper.get("doi", "")
    url = paper.get("url", "")

    author_parts = [_format_author_apa(a) for a in authors if a.get("family")]
    if len(author_parts) == 0:
        author_str = "Unknown Author"
    elif len(author_parts) == 1:
        author_str = author_parts[0]
    elif len(author_parts) == 2:
        author_str = " & ".join(author_parts)
    elif len(author_parts) <= 20:
        author_str = ", ".join(author_parts[:-1]) + ", & " + author_parts[-1]
    else:
        author_str = ", ".join(author_parts[:19]) + ", . . . " + author_parts[-1]

    # Title: sentence case (only capitalize first word and proper nouns)
    title_sc = title[0].upper() + title[1:].lower() if title else title

    citation = f"{author_str} ({year}). {title_sc}."
    if journal:
        vol_issue = ""
        if volume and issue:
            vol_issue = f" {volume}({issue})"
        elif volume:
            vol_issue = f" {volume}"
        page_str = f", {pages}" if pages else ""
        citation += f" *{journal}*,{vol_issue}{page_str}."
    if doi:
        citation += f" https://doi.org/{doi}"
    elif url:
        citation += f" {url}"

    return citation


def format_mla9(paper: dict) -> str:
    """
    MLA 9th edition citation format.
    Journal: Author Last, First, and First Last. "Title." Journal, vol. V, no. N, Year, pp. Pages. DOI.
    """
    authors = paper.get("authors", [])
    title = paper.get("title", "Unknown Title")
    journal = paper.get("journal", "")
    year = paper.get("year", "")
    volume = paper.get("volume", "")
    issue = paper.get("issue", "")
    pages = paper.get("pages", "")
    doi = paper.get("doi", "")
    url = paper.get("url", "")

    author_parts = [_format_author_mla(a) for a in authors if a.get("family")]
    if len(author_parts) == 0:
        author_str = ""
    elif len(author_parts) == 1:
        author_str = author_parts[0] + "."
    elif len(author_parts) == 2:
        author_str = author_parts[0] + ", and " + " ".join(reversed(author_parts[1].split(", "))) + "."
    else:
        author_str = author_parts[0] + ", et al."

    citation = ""
    if author_str:
        citation += author_str + " "
    citation += f'"{title}."'
    if journal:
        citation += f" *{journal}*,"
    if volume:
        citation += f" vol. {volume},"
    if issue:
        citation += f" no. {issue},"
    if year:
        citation += f" {year},"
    if pages:
        citation += f" pp. {pages}."
    else:
        citation = citation.rstrip(",") + "."
    if doi:
        citation += f" doi:{doi}."
    elif url:
        citation += f" {url}."

    return citation


def format_all(paper: dict) -> dict:
    """Return all three citation formats for a paper."""
    return {
        "GB/T 7714": format_gbt7714(paper),
        "APA 7th":   format_apa7(paper),
        "MLA 9th":   format_mla9(paper),
    }


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="参考文献格式化（GB/T 7714 / APA 7 / MLA 9）",
        epilog="示例: python format_cite.py \"Attention Is All You Need\" --format gb7714 --authors \"Vaswani A; Shazeer N\" --year 2017 --journal \"NeurIPS\"",
    )
    parser.add_argument("title", help="论文标题")
    parser.add_argument("--format", choices=["gb7714", "apa7", "mla9", "all"], default="all",
                        help="输出格式（默认 all）")
    parser.add_argument("--authors", default="",
                        help="作者列表，分号分隔，如 'Vaswani A; Shazeer N'（不传则显示 [佚名]）")
    parser.add_argument("--year", default="", help="发表年份，如 2017")
    parser.add_argument("--journal", default="", help="期刊/来源")
    parser.add_argument("--volume", default="", help="卷号")
    parser.add_argument("--issue", default="", help="期号")
    parser.add_argument("--pages", default="", help="页码")
    parser.add_argument("--doi", default="", help="DOI")
    parser.add_argument("--url", default="", help="URL")
    args = parser.parse_args()

    # 把 CLI 参数组装成 format_all 需要的 paper dict
    authors = []
    for part in (a.strip() for a in args.authors.split(";") if a.strip()):
        # 支持 "Family Given" 或 "Given Family" 两种常见写法；简单按空格拆分
        tokens = part.split()
        if len(tokens) >= 2:
            authors.append({"given": " ".join(tokens[:-1]), "family": tokens[-1]})
        else:
            authors.append({"given": "", "family": tokens[0] if tokens else ""})

    paper = {
        "title": args.title,
        "authors": authors,
        "year": int(args.year) if args.year else None,
        "journal": args.journal,
        "volume": args.volume,
        "issue": args.issue,
        "pages": args.pages,
        "doi": args.doi,
        "url": args.url,
    }

    fmt_map = {"gb7714": "GB/T 7714", "apa7": "APA 7th", "mla9": "MLA 9th", "all": None}
    if args.format == "all":
        for fmt, cite in format_all(paper).items():
            print(f"\n【{fmt}】\n{cite}")
    else:
        key = fmt_map[args.format]
        print(format_all(paper)[key])
