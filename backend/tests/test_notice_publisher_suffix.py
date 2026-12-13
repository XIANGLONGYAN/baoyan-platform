from baoyan.modules.official_notices import reader, store
from test_official_notices import TEXT, data


def test_html_publisher_suffix_does_not_reset_read_status(tmp_path):
    db = store.NoticeStore(tmp_path / 'notices')
    db.init()

    def html(suffix, text=TEXT):
        addr = 'https://synthetic.edu.cn/notice/detail.htm'
        doc = f'<html><head><title>{data().title}{suffix}</title></head><body><article>{text}</article></body></html>'
        return reader.direct_read(addr, ('synthetic.edu.cn',),
                                  downloaded=(addr, 'text/html;charset=utf-8', doc.encode()))

    row, _ = db.upsert('one', html(''), data(), [], None)
    assert db.read_notice('one', row['id'])
    for suffix in [' | 合成大学', ' - 合成大学合成院系', '｜合成院系', '']:
        item = html(suffix)
        assert db.touch('one', row['id'], source=item, revision=1)
        again, changed = db.upsert('one', item, data(), [], None)
        assert not changed and not again['unread'] and again['revision'] == 1
    for item in [html('（更正）'), html(' | 其他大学'), html(' | 合成大学', TEXT + '补充地点'),
                 html(' | 合成大学') | {'text_truncated': True},
                 html(' | 合成大学') | {'_discovery': {'kind': 'document'}}]:
        assert not db.touch('one', row['id'], source=item, revision=1)
    updated, changed = db.upsert('one', html('（更正）'), data(), [], None)
    assert changed and updated['unread'] and updated['revision'] == 2
    assert not db.notice('two', row['id'])
