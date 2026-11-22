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
  assert.equal(navigationGroups.flatMap((group) => group.items).length, 8);
  for (const [child, parent] of [
    ["/application-profile", "/profile"],
    ["/resume-review", "/materials"],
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
  assert.equal(currentFeature("/calendar")?.title, "申请日历");
  assert.equal(currentFeature("/mentor-library/matching")?.title, "知识库匹配比较");
  assert.equal(navigationPath("/mentor-library/matching"), "/mentor-library");
  const mentorEntry = navigationGroups.find(group => group.title === "导师推荐")!.items[0];
  assert.equal(mentorEntry.path, "/mentor-library");
  assert.equal(currentFeature("/mentor-discovery")?.title, "联网查找导师（旧工具）");
});

test("new nested research pages resolve their own title instead of a generic ancestor", () => {
  assert.equal(currentFeature("/research/library")?.title, "私人信息库");
  assert.equal(currentFeature("/research/messages")?.title, "关注与消息");
  assert.equal(currentFeature("/mentor-intents")?.title, "意向导师");
  assert.equal(currentFeature("/research/example")?.title, "信息搜集");
});
