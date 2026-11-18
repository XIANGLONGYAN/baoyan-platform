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
} from "lucide-react";

export const navigationGroups = [
  {
    title: "我的资料",
    items: [
      {
        path: "/profile",
        title: "个人资料",
        description: "维护账号下的基础资料。",
        icon: UserRound,
        help: "修改个人基础资料，保存后可刷新检查。研究经历与目标请到研究画像中整理。",
      },
      {
        path: "/application-profile",
        title: "研究画像",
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
        path: "/mentor-discovery",
        title: "导师发现",
        description: "按方向检索，了解导师的研究。",
        icon: Search,
        help: "选择确认过的研究画像，设置学校和研究方向，再查看有官网依据的导师候选。",
      },
      {
        path: "/mentor-matching",
        title: "匹配比较",
        description: "对照研究兴趣、经历与准备差距。",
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
        title: "小红书调研",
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
        title: "面试练习",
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
export const navigationItems = navigationGroups.flatMap((group) => group.items);
export const currentFeature = (pathname: string) =>
  navigationItems.find(
    (item) => pathname === item.path || pathname.startsWith(`${item.path}/`),
  );
export const homeHelp = {
  title: "工作台",
  help: "从常用功能开始，也可以继续最近的材料和调研。临近事项来自你在申请工作台填写的时间。",
  icon: BookOpen,
};
