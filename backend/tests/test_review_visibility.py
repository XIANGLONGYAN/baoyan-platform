from baoyan.modules.mentor_matching.library.repository import visible_review


def test_review_body_requires_explicit_display_permission():
    row = {'text': '<script>alert(1)</script>', 'source_locations': [{'row': 3}], 'review_date': None}
    for permission in [None, 'withheld', 'private_display', 'pending']:
        assert 'text' not in visible_review({**row, 'display_permission': permission})
    assert visible_review({**row, 'display_permission': 'authenticated_display'})['text'] == row['text']
    assert row['text'] == '<script>alert(1)</script>'
