from urllib.parse import quote

from baoyan.modules.xiaohongshu.note_url import canonical_note_url, note_page_url

TOKEN = "ABn7gPN5J4oeAIlgTdlZx3IIhXzM2qsoX_JqbPYCoYYjg="
NOTE = "69a197b200000000220209b7"


def test_search_link_keeps_padding_and_rejects_query_injection():
    assert note_page_url(NOTE, TOKEN) == (
        f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token={TOKEN}&xsec_source=pc_search"
    )
    assert "%3D" not in note_page_url(NOTE, TOKEN)
    hostile = "aaaaaaaa&xsec_source=pc_feed&next=https://evil.example"
    bare = f"https://www.xiaohongshu.com/explore/{NOTE}"
    assert note_page_url(NOTE, hostile) == bare
    assert "evil.example" not in note_page_url(NOTE, hostile)
    assert note_page_url(NOTE, "") == bare
    assert note_page_url(NOTE, None) == bare


def test_canonical_link_preserves_discovery_path_and_rejects_other_notes():
    raw = (
        "https://xiaohongshu.com/discovery/item/"
        + NOTE
        + "/?utm_source=copy&xsec_token="
        + quote(TOKEN)
        + "&xsec_source=pc_feed"
    )
    assert canonical_note_url(NOTE, raw) == (
        f"https://www.xiaohongshu.com/discovery/item/{NOTE}?xsec_token={TOKEN}&xsec_source=pc_feed"
    )
    assert canonical_note_url(NOTE, f"https://www.xiaohongshu.com/explore/{NOTE}") == (
        f"https://www.xiaohongshu.com/explore/{NOTE}"
    )
    assert canonical_note_url(NOTE, "https://evil.example/explore/" + NOTE + "?xsec_token=" + TOKEN) is None
    assert canonical_note_url(NOTE, "https://www.xiaohongshu.com/explore/other?xsec_token=" + TOKEN) is None
    assert canonical_note_url(NOTE, "https://user:secret@www.xiaohongshu.com/explore/" + NOTE) is None


def test_signed_url_survives_repeated_normalization():
    url = note_page_url(NOTE, "fixture+value/with_padding=", "pc_feed")
    assert canonical_note_url(NOTE, canonical_note_url(NOTE, url)) == url
