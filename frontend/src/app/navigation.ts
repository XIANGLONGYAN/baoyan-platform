import {
  BookOpen,
  ClipboardList,
  CalendarDays,
  Compass,
  FileCheck2,
  FileSearch,
  Files,
  GraduationCap,
  Image,
  Mail,
  MessagesSquare,
  Radar,
  Search,
  UserRound,
  Video,
} from "lucide-react";

const featureGroups = [
  {
    title: "我的资料",
    items: [
      {
        path: "/profile",
        title: "个人资料",
        description: "维护账号下的基础资料。",
        icon: UserRound,
        help: "修改个人基础资料，保存后可刷新检查。研究经历与目标可在“经历与研究兴趣”中整理。",
      },
      {
        path: "/application-profile",
        title: "经历与研究兴趣",
        description: "整理经历、研究兴趣与未来目标。",
        icon: GraduationCap,
        help: "填写真实经历和目标。AI辅助整理后，请逐项核对并确认，后续功能可使用指定画像版本。",
      },
      {
        path: "/materials",
        title: "材料工作台",
        description: "保存文件，起草、编辑和导出材料。",
        icon: Files,
        help: "上传原文件或新建材料。智能起草会使用你选择的画像版本，核对后再保存和导出。",
      },
      {
        path: "/resume-review",
        title: "简历修改",
        description: "逐条看建议，自主选择每一处修改。",
        icon: FileCheck2,
        help: "导入简历，固定画像与目标，再逐条选用、拒绝或手动修改建议。保存前可以检查差异。",
      },
    ],
  },
  {
    title: "导师推荐",
    items: [
      {
        path: "/mentor-library",
        title: "导师发现与匹配",
        description: "按姓名查阅已入库导师与来源。",
        icon: Search,
        help: "只在版本化知识库内查找导师。同名需核对学校与院系，缺失信息不自动补全。",
      },
      {
        path: "/mentor-library/matching",
        title: "知识库匹配比较",
        description: "根据确认画像检索并比较导师。",
        icon: Compass,
        help: "使用确认画像在知识库内匹配；限制未知的候选单独列出，推荐不代表招生或录取概率。",
      },
      {
        path: "/mentor-discovery",
        title: "联网查找导师（旧工具）",
        description: "从公开官网检索，需要联网模型配置。",
        icon: Search,
        help: "选择确认过的研究画像，设置学校和研究方向，再查看有官网依据的导师候选。",
      },
      {
        path: "/mentor-matching",
        title: "两样本匹配（旧工具）",
        description: "仅覆盖南京大学两位导师的历史样本。",
        icon: Compass,
        help: "用已确认的画像查看契合点与准备差距。每条建议都需要结合原始依据核对。",
      },
      {
        path: "/mentor-outreach",
        title: "导师联系准备",
        description: "读论文依据，准备有针对性的邮件。",
        icon: Mail,
        help: "从导师候选进入，核对公开论文和本人经历，再生成并编辑联系草稿。联系状态由你记录。",
      },
    ],
  },
  {
    title: "信息搜集",
    items: [
      {
        path: "/research",
        title: "信息搜集",
        description: "搜索保研经验，保留正文和出处。",
        icon: FileSearch,
        help: "输入学校、专业或关键词开始查询。提交后可以离开页面，稍后从历史记录查看结果。",
      },
      {
        path: "/notices",
        title: "官方公告",
        description: "关注招生通知与报名时间。",
        icon: Radar,
        help: "选择院校与专业查找官方通知。核对年份、条件和时间后，可以加入申请项目或开启关注。",
      },
      {
        path: "/reading",
        title: "图文与扫描件",
        description: "读取图片和扫描件，核对后整理文字。",
        icon: Image,
        help: "选择文件和需要读取的页图。逐项检查识别稿，修订后可以整理成材料。",
      },
    ],
  },
  {
    title: "面试准备",
    items: [
      {
        path: "/interview",
        title: "文字面试",
        description: "练习回答、应对追问，回看逐题反馈。",
        icon: MessagesSquare,
        help: "选定画像、材料和练习方向，逐题回答。可以暂停或结束，结束后查看反馈与复盘。",
      },
    ],
  },
  {
    title: "申请与进度",
    items: [
      {
        path: "/calendar",
        title: "申请日历",
        description: "按日期查看申请节点，标记每天的准备进展。",
        icon: CalendarDays,
        help: "日历自动显示申请中的重要时间。选择日期可以添加、编辑或完成个人标记，点击申请事项可查看对应项目。",
      },
      {
        path: "/applications",
        title: "申请管理",
        description: "管理目标、材料清单、截止日和 Offer。",
        icon: ClipboardList,
        help: "为每个目标新建项目，填写材料清单与时间，记录联系和面试进展。已收到的 Offer 可以并列比较。",
      },
    ],
  },
];
export const navigationItems = featureGroups.flatMap((group) => group.items);
const videoFeature = {
  path: "/interview/video",
  title: "视频面试",
  description: "视频模拟面试",
  icon: Video,
  help: "视频面试正在准备中，可以先进行文字面试。",
};
navigationItems.push(videoFeature);
// Route metadata only; the shared sidebar and home remain owned by the coordinator.
navigationItems.push({
  path: "/mentor-intents", title: "意向导师", description: "保存私人选择与研究依据。", icon: Compass,
  help: "从查找候选明确加入意向，保存备注、标签与本人优先级，比较后继续联系准备。",
});
navigationItems.push(
  { path: "/research/unified", title: "跨来源检索", description: "查找院校官网、公众号、小红书和已收 QQ 通知。", icon: Search,
    help: "按问题查找来源，也可以从导师报告带入限定名单。" },
  { path: "/research/library", title: "私人信息库", description: "查找收藏、笔记和固定来源整理。", icon: BookOpen,
    help: "搜索本人已保存的来源，收藏并填写标签笔记，勾选固定正文后生成整理。" },
  { path: "/research/messages", title: "关注与消息", description: "查看订阅和个人消息。", icon: MessagesSquare,
    help: "管理消息来源关键词，主动导入微信内容，查看获准来源的个人提醒。" },
);
export const featureSections = [
  [{ path: "/mentor-library", title: "发现导师" }, { path: "/mentor-library/matching", title: "画像匹配比较" }, { path: "/mentor-intents", title: "意向导师" }, { path: "/mentor-discovery", title: "联网查找（旧工具）" }, { path: "/mentor-matching", title: "两样本匹配（旧工具）" }],
  [
    { path: "/profile", title: "基本资料" },
    { path: "/application-profile", title: "经历与研究兴趣" },
  ],
  [
    { path: "/materials", title: "材料库与制作" },
    { path: "/resume-review", title: "简历修改" },
  ],
  [
    { path: "/research", title: "经验搜集" },
    { path: "/research/unified", title: "跨来源检索" },
    { path: "/research/library", title: "私人信息库" },
    { path: "/research/messages", title: "关注与消息" },
    { path: "/notices", title: "官方公告" },
    { path: "/reading", title: "图文读取" },
  ],
  [
    { path: "/applications", title: "申请管理" },
    { path: "/calendar", title: "申请日历" },
  ],
];
export const navigationGroups = featureGroups.map((group) => ({
  ...group,
  items: group.items
    .filter(
      (item) =>
        ![
          "/application-profile",
          "/resume-review",
          "/mentor-matching",
          "/mentor-discovery",
          "/mentor-library/matching",
          "/notices",
          "/reading",
          "/calendar",
        ].includes(item.path),
    )
    .concat(group.title === "面试准备" ? [videoFeature] : []),
}));
export function sectionFor(pathname: string) {
  return featureSections.find((section) =>
    section.some(
      (item) => pathname === item.path || pathname.startsWith(item.path + "/"),
    ),
  );
}
export function navigationPath(pathname: string) {
  return sectionFor(pathname)?.[0].path || pathname;
}
export const currentFeature = (pathname: string) =>
  [...navigationItems]
    .sort((a, b) => b.path.length - a.path.length)
    .find(
      (item) => pathname === item.path || pathname.startsWith(`${item.path}/`),
    );
export const homeHelp = {
  title: "工作台",
  help: "从常用功能开始，也可以继续最近的材料和调研。临近事项来自你在申请工作台填写的时间。",
  icon: BookOpen,
};
