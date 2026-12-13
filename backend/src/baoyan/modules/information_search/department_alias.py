"""Resolve a faculty-search alias from this lookup's verified university pages only."""
import re
from urllib.parse import urljoin, urlsplit

from baoyan.web_sources import official_url

from .official import (DEPARTMENT, INSTITUTION, PUBLISHER_PREFIX, REPOST, SCHOOL_DOMAINS, competing_school,
                       institution_domain, school_owns_page, split_site_labels)


_DIRECTORY = re.compile(r'院系设置|院系一览|院系导航|院系机构|机构设置|组织架构|教学单位|学院设置|学院一览|组织机构')
_HISTORICAL = re.compile(r'曾用名|曾简称|原简称|原名|原称|旧称|曾称|更名|改称|已撤|撤销|撤并|并入|前身|不再使用')
_DISAVOWAL = re.compile(r'冒充|假冒|冒用|伪造|假称|误称|错误示例|虚假|谣言|辟谣|非官方|并非简称|非正式简称')
_UNIT = r'[㐀-鿿]{2,22}?(?:学院|学部|学系)'


def _abbreviates(alias, full):
    """Character alignment can reject a false pair, never establish one on its own."""
    if len(full) <= len(alias) or alias[:1] != full[:1] or alias[-2:] != full[-2:]:
        return False
    remaining = iter(full[:-2])
    return all(char in remaining for char in alias[:-2])


def _current_declaration(text, match):
    before = re.split(r'[。！？\n]', text[max(0, match.start()-48):match.start()])[-1]
    after = text[match.end():match.end()+40]
    if _DISAVOWAL.search(before + after) or _HISTORICAL.search(before):
        return False
    # "A（简称 B）的前身是 C" establishes A as the current name. In
    # "A（简称 B）是 C 的前身", A is the former entity and must be excluded.
    return bool(re.match(r'\s*的前身', after)) or not _HISTORICAL.search(after)


def _page(raw, school):
    if not isinstance(raw, dict) or raw.get('platform', 'official') != 'official':
        return None
    url = official_url(raw.get('url') or '')
    title = raw.get('title') or ''
    text = (raw.get('read_text') or raw.get('text') or '').strip()
    if (not url or not text or raw.get('read_status', 'readable') != 'readable'
            or 'official_index' in (raw.get('method'), raw.get('retrieval_method'))
            or _DISAVOWAL.search(title) or competing_school(title, school) or REPOST.search(text.splitlines()[0][:100])):
        return None
    domain = institution_domain(url)
    if SCHOOL_DOMAINS.get(school, domain) != domain or any(
            root == domain and name != school for name, root in SCHOOL_DOMAINS.items()):
        return None
    publisher = raw.get('publisher_text') or ''
    if marker := re.search(PUBLISHER_PREFIX, publisher, re.I):
        owner = INSTITUTION.match(publisher[marker.end():])
        if owner and owner[0] != school:
            return None
    head, labels = split_site_labels(title, raw.get('site_name'))
    labels += list(raw.get('site_labels') or [])
    if any((issuer := INSTITUTION.match(label)) and issuer[0] != school
           for label in [raw.get('site_name') or '', *labels]):
        return None
    page = dict(raw, url=url, title=title, site_labels=labels, text=text)
    identity = [head, raw.get('site_name') or '', raw.get('article_heading') or '', *labels]
    page['identity'] = {re.sub(r'\s+', '', s) for s in identity if s}
    # A school name copied into a title is not independent publisher evidence.
    issuer = dict(page, site_labels=[s for s in labels if s.strip() != school])
    metadata = page.get('site_name') or publisher or issuer['site_labels']
    registered_intro = (
        SCHOOL_DOMAINS.get(school) == domain
        and head in {'学院概况', '学院简介', '学院介绍', '院系概况'}
        and text.removeprefix(title).lstrip().startswith(school)
    )
    page['verified_school'] = registered_intro or bool(metadata and school_owns_page(issuer, school)) or any(
        s.startswith(school) and (
            DEPARTMENT.fullmatch(s[len(school):]) or _DIRECTORY.fullmatch(s[len(school):]))
        for s in page['identity'])
    return page


def _homepage(url):
    parts = urlsplit(url)
    if not parts.query and re.fullmatch(r'/(?:index\.(?:html?|aspx?|php))?', parts.path, re.I):
        return parts.hostname
    return None


def _directory_links(pages, school):
    """A directory link and a read department homepage must identify the same site."""
    links = {}
    for page in pages:
        if not page['verified_school'] or not any(_DIRECTORY.search(s) for s in page['identity']):
            continue
        for link in page.get('links') or (page.get('_discovery') or {}).get('links', []):
            if not isinstance(link, dict):
                continue
            name = (link.get('label') or link.get('title') or '').strip().removeprefix(school)
            href = official_url(urljoin(page['url'], link.get('url') or link.get('href') or ''))
            if (not href or not DEPARTMENT.fullmatch(name)
                    or institution_domain(href) != institution_domain(page['url'])):
                continue
            host = _homepage(href)
            if host and host != urlsplit(page['url']).hostname:
                links.setdefault(host, []).append((name, page))
    return links


def resolve_department_alias(school: str, department: str, pages: list[dict]) -> dict | None:
    """Return one school-scoped full name, its literal evidence and source, or abstain."""
    if not school or not INSTITUTION.fullmatch(school) or not DEPARTMENT.fullmatch(department or ''):
        return None
    pages = [p for raw in pages if (p := _page(raw, school))]
    links = _directory_links(pages, school)
    results = {}
    direct_sites = set()
    declared = re.compile(
        r'(?:(?<![㐀-鿿])|(?<=年))' + re.escape(school) + r'[ \t·]*(?P<full>' + _UNIT + r')'
        r'(?:[（(]|(?:正式)?(?:成立|设立|组建)?[，,])\s*(?:以下)?简称(?:为)?[：:]?\s*'
        r'[“「"]?' + re.escape(department) + r'[”」"]?(?:[）)]|(?=[，,。；;\n]|$))'
    )

    def record(full, url, quote):
        if (not _abbreviates(department, full) or re.search(r'大学|学院|学系|学部', full[:-2])
                or not DEPARTMENT.fullmatch(full)):
            return
        results.setdefault((full, institution_domain(url)), dict(
            school=school, department=full, alias=department, source_url=url, quote=quote))

    for page in pages:
        url, identity = page['url'], page['identity']
        home = _homepage(url)
        if home and page['verified_school'] and identity.intersection({department, school + department}):
            direct_sites.add(home)
        for match in declared.finditer(page['text']):
            full = match['full']
            # A separate, verified school directory can establish provenance
            # when the department page has no site metadata in the reader.
            directory_match = full in identity and any(
                name == full and institution_domain(directory['url']) == institution_domain(url)
                for entries in links.values() for name, directory in entries)
            if not (page['verified_school'] or (home in links and full in identity) or directory_match):
                continue
            if _current_declaration(page['text'], match):
                record(full, url, match[0])
        if home not in links:
            continue
        for name, directory in links[home]:
            for label in identity:
                unit = label.removeprefix(school)
                if not DEPARTMENT.fullmatch(unit):
                    continue
                if name == department and unit != department:
                    record(unit, url, label)
                elif unit == department and name != department:
                    record(name, directory['url'], name)
    if len(results) != 1:
        return None
    result = next(iter(results.values()))
    direct_sites.update(host for host, rows in links.items() if any(n == department for n, _ in rows))
    for host in direct_sites:
        if not any(n == result['department'] for n, _ in links.get(host, [])) and not any(
                _homepage(p['url']) == host and result['department'] in
                {label.removeprefix(school) for label in p['identity']} for p in pages):
            return None
    return result
