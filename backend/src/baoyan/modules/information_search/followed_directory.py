"""Use only the latest verified listing of the caller's active notice follow."""
import re
import sqlite3
from urllib.parse import urlsplit

from baoyan.web_sources import official_url


def verified_url(store, owner, school, department, domain):
    # Read section metadata only, with both records scoped to the same owner.
    # The ordinary section cache can also contain one-off searches.
    try:
        with store.db() as db:
            rows = db.execute("""
                SELECT s.key
                FROM notice_follows f, json_each(f.body,'$.targets') t
                JOIN notice_jobs j ON j.owner = f.owner AND j.id = json_extract(t.value, '$.last_job_id')
                JOIN json_each(j.body, '$._state.sections') s
                WHERE f.owner = ? AND json_extract(f.body, '$.enabled') = 1
                  AND json_extract(f.body, '$.periodic') = 1
                  AND json_extract(t.value, '$.school') = ? AND json_extract(t.value, '$.department') = ?
                  AND json_extract(t.value, '$.last_success_at') IS NOT NULL
                  AND json_extract(t.value, '$.last_error') IS NULL
                  AND j.status = 'succeeded' AND json_extract(j.body, '$._owner') = f.owner
                  AND json_extract(s.value, '$.url') = s.key
                  AND json_extract(s.value, '$.checked_at') <> ''
                  AND json_extract(t.value, '$.source_url') IN ('', s.key)
                  AND json_extract(j.body, '$._follow.target_id') = json_extract(t.value, '$.id')
                  AND json_extract(j.body, '$._follow.school') = ?
                  AND json_extract(j.body, '$._follow.department') = ?
                LIMIT 8
                """, (owner, school, department, school, department)).fetchall()
        for (url,) in rows:
            if (official_url(url, (domain,)) == url and url.startswith('https://')
                    and not urlsplit(url).query and not urlsplit(url).port
                    and re.fullmatch(r'/(?:[\w-]+/)*[\w-]+(?:\.(?:html?|psp))?', urlsplit(url).path)):
                return url
    except (sqlite3.Error, AttributeError, TypeError, ValueError):
        # Old databases or incomplete metadata cannot authorize an entrance.
        return None
    return None
