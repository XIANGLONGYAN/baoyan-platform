import { featureSections, navigationGroups } from "./navigation.ts";

// Top navigation is derived from the existing route metadata, so a page added to a
// group or a section in navigation.ts appears here without a second list to maintain.
// Every area name is four characters, matching 我的资料.
// 我的资料的三个标签及顺序来自 navigation.ts 的同一区段。
const areaTitles: Record<string, string> = { 申请与进度: "申请进度" };

export type AreaTab = { path: string; title: string };
export type Area = { title: string; path: string; tabs: AreaTab[] };

export const areas: Area[] = navigationGroups.map((group) => {
  const tabs: AreaTab[] = [];
  const add = ({ path, title }: AreaTab) => {
    if (!tabs.some((tab) => tab.path === path)) tabs.push({ path, title });
  };
  for (const item of group.items) {
    const section = featureSections.find((entries) => entries.some((entry) => entry.path === item.path));
    if (section) section.forEach(add);
    else add(item);
  }
  return { title: areaTitles[group.title] || group.title, path: tabs[0]?.path || "/", tabs };
});

const matches = (pathname: string, path: string) => pathname === path || pathname.startsWith(`${path}/`);

/** The area and tab that own a path; the longest matching tab path wins. */
export function locate(pathname: string) {
  if (pathname === "/files" || pathname.startsWith("/files/")) pathname = "/materials";
  let found: { area: Area; tab: AreaTab } | undefined;
  for (const area of areas)
    for (const tab of area.tabs)
      if (matches(pathname, tab.path) && (!found || tab.path.length > found.tab.path.length)) found = { area, tab };
  return found;
}
