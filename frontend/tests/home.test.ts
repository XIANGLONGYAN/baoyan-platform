import assert from "node:assert/strict";
import test from "node:test";
import {
  countdown,
  daysUntil,
  nextEvent,
  stageIndex,
} from "../src/app/journey.ts";
import {
  navigationGroups,
  navigationPath,
  currentFeature,
} from "../src/app/navigation.ts";
import { areas, locate } from "../src/app/areas.ts";
import type { Data, Project } from "../src/modules/applications/api.ts";
const now = Date.parse("2026-11-16T15:30:00Z");
const record = (data: Partial<Data>) => ({ data }) as Project;

test("countdown uses Shanghai calendar days and preserves overdue state", () => {
  assert.equal(daysUntil("2026-11-16T16:30:00Z", now), 1);
  assert.equal(countdown("2026-11-16T15:40:00Z", now), "就在今天");
  assert.equal(countdown("2026-11-16T15:00:00Z", now), "时间已过");
  assert.equal(countdown("2026-11-14T15:30:00Z", now), "已过期 2 天");
});
test("closed applications do not show a successful current stage", () => {
  for (const stage of ["rejected", "withdrawn"] as const) {
    assert.equal(stageIndex({ stage } as Data), -1);
    assert.equal(
      nextEvent(record({ stage, deadline: "2026-11-20T00:00:00Z" }), now),
      undefined,
    );
  }
});
test("submitted applications count down to interview instead of old application deadline", () => {
  assert.equal(
    nextEvent(
      record({
        stage: "submitted",
        deadline: "2026-11-17T00:00:00Z",
        interview_at: "2026-11-20T00:00:00Z",
      }),
      now,
    )?.title,
    "面试",
  );
});
test("accepted offers have no pending confirmation countdown", () => {
  assert.equal(
    nextEvent(
      record({
        stage: "offer",
        offer: { decision: "accepted", confirm_by: "2026-11-20T00:00:00Z" },
      }),
      now,
    ),
    undefined,
  );
});
test("nearest future event is selected, with overdue fallback", () => {
  assert.equal(
    nextEvent(
      record({
        stage: "preparing",
        deadline: "2026-11-15T00:00:00Z",
        follow_up_at: "2026-11-18T00:00:00Z",
      }),
      now,
    )?.title,
    "联系跟进",
  );
  assert.equal(
    nextEvent(
      record({ stage: "preparing", deadline: "2026-11-15T00:00:00Z" }),
      now,
    )?.title,
    "申请截止",
  );
});
test("sidebar entries retain merged sections and include the database library", () => {
  assert.equal(navigationGroups.flatMap((group) => group.items).length, 9);
  for (const [child, parent] of [
    ["/profile", "/application-profile"],
    ["/materials", "/application-profile"],
    ["/files", "/application-profile"],
    ["/mentor-matching", "/mentor-library"],
    ["/notices", "/research"],
    ["/reading", "/research"],
    ["/research/example", "/research"],
    ["/calendar", "/applications"],
    ["/mentor-intents", "/mentor-library"],
    ["/research/library", "/research"],
    ["/research/messages", "/research"],
  ]) {
    assert.equal(navigationPath(child), parent);
  }
  assert.equal(currentFeature("/interview/video")?.title, "视频面试");
  assert.equal(currentFeature("/resume-review"), undefined);
  assert.equal(currentFeature("/calendar")?.title, "申请日历");
  assert.equal(currentFeature("/mentor-library/matching")?.title, "匹配比较");
  assert.equal(navigationPath("/mentor-library/matching"), "/mentor-library");
  const mentorEntry = navigationGroups.find(group => group.title === "导师推荐")!.items[0];
  assert.equal(mentorEntry.path, "/mentor-library");
  assert.equal(currentFeature("/mentor-discovery")?.title, "匹配比较");
  assert.equal(navigationPath("/mentor-discovery"), "/mentor-library");
  assert.equal(locate("/mentor-discovery")?.area.title, "导师推荐");
  assert.equal(locate("/mentor-discovery")?.tab.title, "匹配比较");
  assert.deepEqual(areas.find(area => area.title === "导师推荐")!.tabs.map(tab => tab.title),
    ["发现导师", "匹配比较", "意向导师", "联系准备"]);
});

test("我的资料 has four tabs and the old resume review has no tab", () => {
  const mine = areas.find((area) => area.title === "我的资料");
  assert.deepEqual(mine?.tabs, [
    { path: "/application-profile", title: "入门问卷" },
    { path: "/profile", title: "个人画像" },
    { path: "/materials", title: "材料制作" },
    { path: "/files", title: "文件夹" },
  ]);
  assert.equal(locate("/profile")?.tab.title, "个人画像");
  assert.deepEqual(areas.map((area) => area.title), ["我的资料", "导师推荐", "信息搜集", "面试准备", "申请进度"]);
  assert.equal(locate("/resume-review"), undefined);
  assert.ok(!areas.some((area) => area.tabs.some((tab) => tab.path === "/resume-review")));
  for (const item of navigationGroups.flatMap((group) => group.items))
    assert.doesNotMatch(item.help + item.description + item.title, /个人资料|研究画像/);
});

test("new nested research pages resolve their own title instead of a generic ancestor", () => {
  assert.equal(currentFeature("/research/library")?.title, "收藏夹");
  assert.equal(currentFeature("/research/messages")?.title, "消息速递");
  assert.equal(currentFeature("/mentor-intents")?.title, "意向导师");
  assert.equal(currentFeature("/research/example")?.title, "经验搜集");
});

test('scholarship search results expose the original page and no admission save action', async () => {
  const { createServer } = await import('vite');
  const { createElement } = await import('react');
  const { renderToStaticMarkup } = await import('react-dom/server');
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' });
  try {
    const { NoticeResult } = await server.ssrLoadModule('/src/modules/notices/NoticeSearch.tsx');
    const render = (title: string) => renderToStaticMarkup(createElement(NoticeResult, {
      source: { title, url: 'https://tju.edu.cn/notice', excerpt: '公告原文摘录' },
      canSave: true, saving: false, onSave: () => assert.fail('Unexpected extraction'),
    }));
    const scholarship = render('研究生奖学金公示');
    assert.match(scholarship, /href="https:\/\/tju.edu.cn\/notice"/);
    assert.match(scholarship, /仅招生公告可加入通知库/);
    assert.doesNotMatch(scholarship, /<button/);
    assert.match(render('夏令营通知'), /提取并保存通知/);
  } finally {
    await server.close();
  }
});
