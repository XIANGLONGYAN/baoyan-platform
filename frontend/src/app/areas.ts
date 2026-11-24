import { featureSections, navigationGroups } from "./navigation";

// Top navigation is derived from the existing route metadata, so a page added to a
// group or a section in navigation.ts appears here without a second list to maintain.
const areaTitles: Record<string, string> = {
  导师推荐: "导师",
  信息搜集: "信息",
  面试准备: "面试",
  申请与进度: "申请",
};
const tabTitles: Record<string, string> = { "/mentor-outreach": "联系准备" };

export type AreaTab = { path: string; title: string };
export type Area = { title: string; path: string; tabs: AreaTab[] };

export const areas: Area[] = navigationGroups.map((group) => {
  const tabs: AreaTab[] = [];
  const add = ({ path, title }: AreaTab) => {
    if (!tabs.some((tab) => tab.path === path)) tabs.push({ path, title: tabTitles[path] || title });
  };
  for (const item of group.items) {
    const section = featureSections.find((entries) => entries.some((entry) => entry.path === item.path));
    if (section) section.forEach(add);
    else add(item);
  }
  if (group.title === "面试准备") return { title:"面试", path:"/interview", tabs:[{path:"/interview",title:"模拟面试"}] };
  return { title: areaTitles[group.title] || group.title, path: tabs[0]?.path || "/", tabs };
});

const matches = (pathname: string, path: string) => pathname === path || pathname.startsWith(`${path}/`);

/** The area and tab that own a path; the longest matching tab path wins. */
export function locate(pathname: string) {
  let found: { area: Area; tab: AreaTab } | undefined;
  for (const area of areas)
    for (const tab of area.tabs)
      if (matches(pathname, tab.path) && (!found || tab.path.length > found.tab.path.length)) found = { area, tab };
  return found;
}
