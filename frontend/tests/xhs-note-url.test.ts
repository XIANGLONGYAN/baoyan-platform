import assert from 'node:assert/strict';
import test from 'node:test';
import { keepOpenableXhsSource, openExternalHref, xhsNoteHref } from '../src/shared/xhsNoteUrl.ts';

const token = 'ABn7gPN5J4oeAIlgTdlZx3IIhXzM2qsoX_JqbPYCoYYjg=';
const note = '69a197b200000000220209b7';

test('click target keeps xsec token padding and source, and drops tracking', () => {
  const raw = `https://www.xiaohongshu.com/explore/${note}?utm_source=copy&xsec_token=${encodeURIComponent(token)}&xsec_source=pc_search`;
  const href = xhsNoteHref(raw);
  assert.equal(href, `https://www.xiaohongshu.com/explore/${note}?xsec_token=${token}&xsec_source=pc_search`);
  assert.equal(href?.includes('%3D'), false);
  assert.equal(openExternalHref(raw), href);
});

test('discovery item link is not rewritten into a bare explore url', () => {
  const raw = `https://xiaohongshu.com/discovery/item/${note}/?xsec_token=${token}&xsec_source=pc_feed`;
  assert.equal(
    xhsNoteHref(raw),
    `https://www.xiaohongshu.com/discovery/item/${note}?xsec_token=${token}&xsec_source=pc_feed`,
  );
});

test('a missing token is not invented and other sites stay untouched', () => {
  assert.equal(
    xhsNoteHref(`https://www.xiaohongshu.com/explore/${note}`),
    `https://www.xiaohongshu.com/explore/${note}`,
  );
  assert.equal(xhsNoteHref('https://xhslink.com/a/abc'), undefined);
  assert.equal(openExternalHref('https://mp.weixin.qq.com/s/abc'), 'https://mp.weixin.qq.com/s/abc');
  assert.equal(xhsNoteHref('https://user:secret@www.xiaohongshu.com/explore/' + note), undefined);
});

test('duplicate results keep the link that can open the note', () => {
  const open = `https://www.xiaohongshu.com/explore/${note}?xsec_token=${token}&xsec_source=pc_search`;
  const bare = { platform: 'xiaohongshu', url: `https://www.xiaohongshu.com/explore/${note}` };
  const ready = { platform: 'xiaohongshu', url: open };
  assert.equal(keepOpenableXhsSource(ready, bare).url, open);
  assert.equal(keepOpenableXhsSource(bare, ready).url, open);
  assert.equal(
    keepOpenableXhsSource({ platform: 'wechat', url: 'https://mp.weixin.qq.com/s/a' }, { platform: 'wechat', url: 'https://mp.weixin.qq.com/s/b' }).url,
    'https://mp.weixin.qq.com/s/b',
  );
});

test('evidence and the access URL survive independently in either arrival order', () => {
  const bare = 'https://www.xiaohongshu.com/explore/' + note;
  const url = bare + '?xsec_token=fixture_search&xsec_source=pc_feed';
  const clue = { platform: 'xiaohongshu', url, read_status: 'excerpt_only', title: 'card', excerpt: 'preview' };
  const read = { ...clue, url: bare, read_status: 'readable', title: 'detail', excerpt: 'verified body' };
  assert.deepEqual(keepOpenableXhsSource(clue, read), { ...read, url });
  assert.deepEqual(keepOpenableXhsSource(read, clue), { ...read, url });
  const fresh = url.replace('fixture_search', 'updated_access');
  assert.deepEqual(keepOpenableXhsSource({ ...read, url }, { ...clue, url: fresh }), { ...read, url: fresh });
});
