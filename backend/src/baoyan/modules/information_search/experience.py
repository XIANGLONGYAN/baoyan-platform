"""Discover public material using the authenticated information search adapters."""
import asyncio
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import re
import sqlite3
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..zhihu.connector import canonical_content_url
from .api import Platform, build_block, compact, explicit_schools, normalize, retired_qq_only, source_url
from .topic import identity

Label = Annotated[str, StringConstraints(min_length=1, max_length=40, strip_whitespace=True)]
Labels = Annotated[list[Label], Field(max_length=8)]
TOPICS = {'面试经验': ('面经', '面试', '复试', '笔试'), '申请背景': ('背景', '绩点', '排名'),
          '准备经验': ('备考', '经验', '攻略', '复盘', '心得'), '导师讨论': ('导师评价', '组会', '讨论')}
OFFICIAL_QUERY = re.compile(r'官网|通知|公告|简章|官方|要求|条件|报名时间|截止')


class ExperiencePreferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schools: Labels = Field(default_factory=list)
    majors: Labels = Field(default_factory=list)
    stages: Labels = Field(default_factory=list)
    interests: Labels = Field(default_factory=list)


class ExperienceRecommendationQuery(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    query: str = Field(default='', max_length=500)
    folder_id: UUID | None = None
    limit: int = Field(default=12, ge=1, le=20)


class ExperienceItem(BaseModel):
    id: str
    title: str
    url: str
    platform: Platform
    excerpt: str
    evidence_level: Literal['full_text', 'search_excerpt']
    category: Literal['experience', 'official_notice']


class ExperienceRecommendations(BaseModel):
    items: list[ExperienceItem]
    blocked_sources: list[Platform] = Field(default_factory=list)
    busy_sources: list[Platform] = Field(default_factory=list)
    needs_preferences: bool = False


class ExperienceFeedback(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preference: Literal['more', 'less', 'neutral']


@contextmanager
def database(path):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS preferences(owner TEXT PRIMARY KEY, body TEXT NOT NULL)')
        db.execute("""CREATE TABLE IF NOT EXISTS recommendations(
            owner TEXT NOT NULL, id TEXT NOT NULL, topics TEXT NOT NULL,
            preference TEXT NOT NULL DEFAULT 'neutral', PRIMARY KEY(owner,id))""")
        yield db


def preferences_for(db, owner):
    row = db.execute('SELECT body FROM preferences WHERE owner=?', (owner,)).fetchone()
    return ExperiencePreferences.model_validate_json(row[0]) if row else ExperiencePreferences()


def topics_in(text, interests=()):
    text = text.casefold()
    return ({topic for topic, terms in TOPICS.items() if any(term in text for term in terms)}
            | {interest for interest in interests if interest.casefold() in text})


def canonical(platform, url):
    if platform == 'xiaohongshu':
        parsed = urlsplit(url)
        note = re.fullmatch(r'/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?', parsed.path)
        if note and parsed.hostname in {'xiaohongshu.com', 'www.xiaohongshu.com', 'rednote.com', 'www.rednote.com'}:
            return platform, note[1].lower()
    if platform == 'zhihu':
        address = canonical_content_url(url)
        return (platform, address) if address else None
    if platform == 'xiaohongshu':
        url = urlsplit(url)._replace(query='', fragment='').geturl()
    return identity(platform, url)


def unsaved_filter(saved):
    def include(platform, url):
        key = canonical(platform, url)
        return key is not None and key not in saved
    return include


def library_context(library, owner, folder_id, interests):
    folder = None
    rows = []
    if library:
        with library.db() as db:
            if folder_id:
                folder = db.execute('SELECT name FROM library_folders WHERE owner=? AND id=?',
                                    (owner, str(folder_id))).fetchone()
            rows = db.execute("""SELECT i.kind, json_extract(i.snapshot,'$.url') url,
                json_extract(i.snapshot,'$.title') title, i.active, p.folder_id
                FROM information_items i LEFT JOIN library_placements p ON i.id=p.item_id
                WHERE i.owner=?""", (owner,)).fetchall()
    if folder_id and folder is None:
        raise HTTPException(404, detail={'code': 'EXPERIENCE_FOLDER_NOT_FOUND'})
    kinds = {'xhs':'xiaohongshu','zhihu':'zhihu','wechat':'wechat','official':'official','notice':'official'}
    excluded, weights = set(), Counter()
    for row in rows:
        platform = kinds.get(row['kind'])
        if platform and row['url'] and (
            platform == 'zhihu' or source_url(platform, row['url']) or (platform == 'xiaohongshu' and row['url'].startswith(
                ('https://www.rednote.com/', 'https://rednote.com/')
            ))
        ):
            key = canonical(platform, row['url'])
            if key is None:
                continue
            excluded.add(key)
            if row['active'] and (not folder_id or row['folder_id'] == str(folder_id)):
                weights.update(topics_in(row['title'] or '', interests))
    return excluded, weights, folder['name'] if folder else ''


def preference_context(path, owner):
    with database(path) as db:
        return preferences_for(db, owner), db.execute(
            "SELECT id,topics,preference FROM recommendations WHERE owner=? AND preference!='neutral'",
            (owner,),
        ).fetchall()


def recommendation_query(preferences, folder, weights):
    target = folder or '、'.join(dict.fromkeys(preferences.schools))
    labels = [value for value in (target, *preferences.majors[:2], *preferences.stages[:2]) if value]
    choices = [*preferences.interests, *(topic for topic in TOPICS if weights[topic] > 0)]
    topic = max((item for item in choices if weights[item] >= 0), key=lambda item: weights[item], default='')
    if not (labels or folder or topic or preferences.interests):
        return ''
    return normalize(' '.join(dict.fromkeys([*labels, topic or '保研经验'])).strip())


def conflicting_excerpt(source, targets):
    if not targets or source.read_status != 'excerpt_only':
        return False
    text = compact(f'{source.title} {source.excerpt}')
    if any(target in text for target in targets):
        return False
    # Only an explicit school attribution can disqualify an otherwise unverified excerpt.
    title = source.title.lstrip()
    while tag := re.match(r'^(?:【([^】]+)】|\[([^\]]+)\])\s*', title):
        label = (tag[1] or tag[2]).strip()
        if compact(label) in explicit_schools(label):
            return True
        title = title[tag.end():]
    return bool(explicit_schools(title) or explicit_schools(source.excerpt.lstrip()))


def create_experience_router(path, owner_dependency, library, xhs_search, zhihu_searcher):
    router = APIRouter()

    @router.get('/experience-preferences', response_model=ExperiencePreferences)
    def preferences(owner: str = Depends(owner_dependency)):
        with database(path) as db:
            return preferences_for(db, owner)

    @router.patch('/experience-preferences', response_model=ExperiencePreferences)
    def update_preferences(payload: ExperiencePreferences, owner: str = Depends(owner_dependency)):
        with database(path) as db:
            db.execute('BEGIN IMMEDIATE')
            saved = preferences_for(db, owner)
            updated = saved.model_copy(update=payload.model_dump(exclude_unset=True))
            db.execute('INSERT OR REPLACE INTO preferences VALUES (?,?)', (owner, updated.model_dump_json()))
        return updated

    @router.put('/experience-feedback/{identifier}', response_model=ExperienceFeedback)
    def feedback(identifier: Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{64}$')],
                 payload: ExperienceFeedback, owner: str = Depends(owner_dependency)):
        with database(path) as db:
            updated = db.execute('UPDATE recommendations SET preference=? WHERE owner=? AND id=?',
                                 (payload.preference, owner, identifier))
            if not updated.rowcount:
                raise HTTPException(404, detail={'code': 'EXPERIENCE_RECOMMENDATION_NOT_FOUND'})
        return payload

    @router.post('/experience-recommendations', response_model=ExperienceRecommendations)
    async def recommendations(payload: ExperienceRecommendationQuery | None = None,
                              owner: str = Depends(owner_dependency)):
        payload = payload or ExperienceRecommendationQuery()
        if payload.query and retired_qq_only(normalize(payload.query)):
            raise HTTPException(422, detail={'code': 'INFORMATION_SEARCH_SOURCE_CONFLICT'})
        preferences, ratings = await asyncio.to_thread(preference_context, path, owner)
        saved, weights, folder = await asyncio.to_thread(
            library_context, library, owner, payload.folder_id, preferences.interests,
        )
        reduced = set()
        for identifier, topics, rating in ratings:
            weights.update({topic: 3 if rating == 'more' else -4 for topic in json.loads(topics)})
            if rating == 'less':
                reduced.add(identifier)
        query = normalize(payload.query) if payload.query else recommendation_query(preferences, folder, weights)
        if not query:
            return ExperienceRecommendations(items=[], needs_preferences=True)
        official = bool(payload.query and OFFICIAL_QUERY.search(payload.query))
        public = ('wechat', 'xiaohongshu', 'zhihu')
        platforms = ('official', *public) if official else public
        # Keep all configured targets even if a provider shortens its search phrase.
        school_targets = None
        if not payload.query and not folder and preferences.schools:
            groups = [explicit_schools(normalize(name)) for name in preferences.schools]
            # An unrecognized alias remains a search hint, without imposing a partial filter.
            school_targets = tuple(s for group in groups for s in group) if all(groups) else ()
        block = await build_block(
            owner, xhs_search, query, None, platforms, zhihu_searcher=zhihu_searcher,
            include_source=unsaved_filter(saved),
            result_limit=20, school_targets=school_targets,
        )
        excerpt_targets = explicit_schools(query) if school_targets is None else school_targets
        ranked = []
        for index, source in enumerate(block.sources):
            if not source.title or source.read_status not in ('readable', 'excerpt_only'):
                continue
            if conflicting_excerpt(source, excerpt_targets):
                continue
            topics = topics_in(f'{source.title} {source.excerpt}', preferences.interests)
            issuer = source.platform == 'official' or (source.platform == 'wechat' and source.bucket == 'university')
            if issuer and not (official and source.read_status == 'readable'):
                continue
            if not issuer and not topics:
                continue
            key = canonical(source.platform, source.url)
            if key is None:
                continue
            identifier = sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()
            if key in saved or (identifier in reduced and not payload.query):
                continue
            saved.add(key)
            item = ExperienceItem(
                id=identifier, title=source.title, url=source.url, platform=source.platform, excerpt=source.excerpt,
                category='official_notice' if issuer else 'experience',
                evidence_level='full_text' if source.read_status == 'readable' else 'search_excerpt',
            )
            ranked.append((sum(weights[t] for t in topics), index, item, sorted(topics)))
        ranked.sort(key=lambda row: (-row[0], row[1]))
        selected = ranked[:payload.limit]

        def save():
            with database(path) as db:
                db.executemany("""INSERT INTO recommendations (owner,id,topics) VALUES(?,?,?)
                    ON CONFLICT(owner,id) DO UPDATE SET topics=excluded.topics""", [
                        (owner, item.id, json.dumps(topics, ensure_ascii=False)) for _, _, item, topics in selected
                    ])
        await asyncio.to_thread(save)
        return ExperienceRecommendations(items=[row[2] for row in selected], blocked_sources=block.blocked_sources,
                                         busy_sources=block.busy_sources)

    return router
