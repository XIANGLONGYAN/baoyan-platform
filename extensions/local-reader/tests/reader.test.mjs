import assert from "node:assert/strict";
import { test } from "node:test";
import { readFile } from "node:fs/promises";
import { identify } from "../reader.js";

test("article identity includes exact platform, article and for answers its question", () => {
  assert.equal(
    identify("https://www.zhihu.com/question/12/answer/123?utm=1"),
    "zhihu:answer:12:123",
  );
  assert.notEqual(
    identify("https://www.zhihu.com/question/12/answer/123"),
    identify("https://www.zhihu.com/question/13/answer/123"),
  );
  assert.equal(
    identify("https://www.zhihu.com/question/12"),
    "zhihu:question:12",
  );
  assert.equal(
    identify("https://zhuanlan.zhihu.com/p/123"),
    "zhihu:article:123",
  );
  assert.equal(
    identify("https://mp.weixin.qq.com/s/Ab_123"),
    "wechat:slug:Ab_123",
  );
  assert.equal(
    identify("https://mp.weixin.qq.com/s?idx=1&mid=123&__biz=MjU=="),
    "wechat:msg:MjU==:123:1",
  );
  assert.equal(
    identify("https://www.xiaohongshu.com/explore/abcdef0123456789abcdef01"),
    identify("https://www.rednote.com/discovery/item/abcdef0123456789abcdef01"),
  );
});
test("WeChat originals keep literal plus and encoded public article identifiers", () => {
  const url = (biz) => 'https://mp.weixin.qq.com/s?mid=123&idx=1&__biz=' + biz + '&sn=ab&chksm=cd';
  for (const biz of ['fixture+1/==', 'fixture%2B1%2F%3D%3D']) {
    assert.equal(identify(url(biz)), 'wechat:msg:fixture+1/==:123:1');
  }
  assert.notEqual(identify(url('fixture+1')), identify(url('fixture-1')));
  assert.equal(identify(url('fixture%201')), null);
  assert.equal(identify(url('fixture%252B1')), null);
  assert.equal(identify(url('fixture+1') + '&%5F%5Fbiz=fixture%2B1'), null);
});
test("WeChat long identities require one bounded numeric mid and idx", () => {
  const base = 'https://mp.weixin.qq.com/s?__biz=fixture01';
  for (const query of ['&mid=one&idx=1', '&mid=1&idx=-1', '&mid=123456789012345678901&idx=1',
    '&mid=1&idx=12345', '&mid=1&idx=1&mid=', '&mid=1&idx=1&%69dx=1']) {
    assert.equal(identify(base + query), null);
  }
  assert.equal(identify('https://mp.weixin.qq.com/s?__biz=' + 'A'.repeat(81) + '&mid=1&idx=1'), null);
  assert.equal(identify('https://mp.weixin.qq.com.example.test/s?__biz=fixture01&mid=1&idx=1'), null);
});
test("apex and www Zhihu identify the same article without widening hosts", () => {
  assert.equal(identify("https://zhihu.com/question/12/answer/123"), identify("https://www.zhihu.com/question/12/answer/123"));
  assert.equal(identify("https://zhihu.com/question/12"), "zhihu:question:12");
  assert.equal(identify("https://zhihu.com.evil.test/question/12"), null);
  assert.equal(identify("https://zhihu.com/p/123"), null);
});
test("unsupported and ambiguous links cannot open tabs", () => {
  for (const raw of [
    "https://mp.weixin.qq.com/",
    "https://mp.weixin.qq.com/s?__biz=x&mid=1&idx=1&idx=2",
    "https://xhslink.com/a/short",
    "https://www.zhihu.com:9443/question/12",
    "https://www.zhihu.com.evil.test/question/12",
    "https://user@www.zhihu.com/question/12",
    "http://www.zhihu.com/question/12",
    "https://www.xiaohongshu.com/explore/abc",
  ])
    assert.equal(identify(raw), null);
});
test("manifest limits scripting to exact platform hosts and never asks for cookies", async () => {
  const manifest = JSON.parse(
    await readFile(new URL("../manifest.json", import.meta.url)),
  );
  assert.deepEqual(manifest.permissions, ["scripting", "storage"]);
  assert.ok(
    manifest.host_permissions.every(
      (host) =>
        !host.includes("://*") &&
        (host.startsWith("https://") ||
          ["http://localhost/*", "http://127.0.0.1/*"].includes(host)),
    ),
  );
  assert.ok(manifest.host_permissions.includes("https://zhihu.com/*"));
  assert.equal(manifest.externally_connectable, undefined);
});
