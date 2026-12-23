import {
  BookOpen,
  ClipboardList,
  CalendarDays,
  Compass,
  FileSearch,
  Files,
  GraduationCap,
  Mail,
  MessagesSquare,
  Search,
  UserRound,
} from "lucide-react";

const featureGroups = [
  {
    title: "我的资料",
    items: [
      {
        path: "/application-profile",
        title: "入门问卷",
        description: "回答问题，整理经历、研究兴趣与目标。",
        icon: GraduationCap,
        help: "按题填写经历和目标，也可以先上传简历自动填写。填完后保存到个人画像。",
      },
      {
        path: "/profile",
        title: "个人画像",
        description: "查看和修改自己的背景、经历与目标。",
        icon: UserRound,
        help: "每一块都可以单独编辑。空着的部分可以用入门问卷或简历补全。",
      },
      {
        path: "/materials",
        title: "我的材料",
        description: "起草、编辑和导出申请材料。",
        icon: Files,
        help: "上传原文件或新建材料。智能起草会使用你的个人画像，核对后再保存和导出。",
      },
    ],
  },
  {
    title: "导师推荐",
    items: [
      {
        path: "/mentor-library",
        title: "发现导师",
        description: "按姓名查阅已入库导师与来源。",
        icon: Search,
        help: "只在版本化知识库内查找导师。同名需核对学校与院系，缺失信息不自动补全。",
      },
      {
        path: "/mentor-discovery",
        title: "匹配比较",
        description: "使用画像或研究需求联网检索并比较导师。",
        icon: Compass,
        help: "由模型按画像或直接填写的研究需求联网检索，优先展示身份已核对到导师库的候选。",
      },
      {
        path: "/mentor-outreach",
        title: "联系准备",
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
        title: "经验搜集",
        description: "搜索保研公告、经验与导师线索，保留出处。",
        icon: FileSearch,
        help: "输入问题后按主题选择来源。从导师报告进入时，搜索限定在所选名单。",
      },

    ],
  },
  {
    title: "面试准备",
    items: [
      {
        path: "/interview",
        title: "面试",
        description: "选择方向与材料，文字或语音练习回答与追问。",
        icon: MessagesSquare,
        help: "选择方向、题数和可选材料，再选文字面试或语音面试。可以暂停或结束，结束后查看评分、反馈与复盘。",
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
// Route metadata only; the shared sidebar and home remain owned by the coordinator.
navigationItems.push({
  path: "/mentor-intents", title: "意向导师", description: "保存私人选择与研究依据。", icon: Compass,
  help: "从查找候选明确加入意向，保存备注、标签与本人优先级，比较后继续联系准备。",
});
navigationItems.push(
  { path: "/research/library", title: "收藏夹", description: "查找收藏、笔记和固定来源整理。", icon: BookOpen,
    help: "管理收藏和笔记，选择资料生成整理。" },
  { path: "/research/messages", title: "消息速递", description: "查找公众号文章、查看消息记录和导入微信内容。", icon: MessagesSquare,
    help: "查找公众号文章并打开原文，管理消息来源关键词，导入微信内容，查看院校公告和其他渠道提醒。" },
);
export const featureSections = [
  [
    { path: "/mentor-library", title: "发现导师" },
    { path: "/mentor-discovery", title: "匹配比较" },
    { path: "/mentor-intents", title: "意向导师" },
    { path: "/mentor-outreach", title: "联系准备" },
  ],
  [
    { path: "/application-profile", title: "入门问卷" },
    { path: "/profile", title: "个人画像" },
    { path: "/materials", title: "我的材料" },
  ],
  [
    { path: "/research", title: "经验搜集" },
    { path: "/research/messages", title: "消息速递" },
    { path: "/research/library", title: "收藏夹" },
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
          "/mentor-matching",
          "/mentor-discovery",
          "/mentor-library/matching",
          "/calendar",
        ].includes(item.path),
    )

}));
export function sectionFor(pathname: string) {
  if (pathname === "/files" || pathname.startsWith("/files/")) pathname = "/materials";
  return featureSections.find((section) =>
    section.some(
      (item) => pathname === item.path || pathname.startsWith(item.path + "/"),
    ),
  );
}
export function navigationPath(pathname: string) {
  if (pathname === "/notices" || pathname === "/reading") return "/research";
  if (pathname === "/mentor-matching" || pathname.startsWith("/mentor-matching/")) return "/mentor-library";
  return sectionFor(pathname)?.[0].path || pathname;
}
export const currentFeature = (pathname: string) =>
  [...navigationItems]
    .sort((a, b) => b.path.length - a.path.length)
    .find(
      (item) => (pathname === '/mentor-library/matching' ? '/mentor-discovery' : pathname) === item.path || pathname.startsWith(`${item.path}/`),
    );
export const homeHelp = {
  title: "工作台",
  help: "搜索院校和经验，查看申请截止、待办与提醒，或从常用功能继续准备。",
  icon: BookOpen,
};
