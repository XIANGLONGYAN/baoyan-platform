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
