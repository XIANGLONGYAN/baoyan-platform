import { BookOpen, CalendarDays, MessagesSquare, Search, UsersRound } from "lucide-react";

export const experience = "清洗校园出行问卷，分析通勤方式与碳排放的关系。";

export const features = [
  {
    id: "profile", name: "我的资料", icon: BookOpen,
    copy: "一份个人画像，帮你准备不同学校的申请材料。",
    steps: ["入门问卷", "个人画像", "申请材料"],
    summaries: ["填写一段科研经历", "确认内容并存入画像", "在简历草稿中编辑这段经历"],
    entry: "/application-profile", action: "填写入门问卷",
  },
  {
    id: "mentor", name: "导师推荐", icon: UsersRound,
    copy: "从检索导师到匹配研究兴趣，让研路AI帮你了解一位导师，可以更简单",
    steps: ["检索姓名", "核对身份", "查看评价"],
    summaries: ["搜索同名候选", "按学校和院系选择导师", "展开所选导师的已有评价"],
    entry: "/mentor-library", action: "发现导师",
  },
  {
    id: "research", name: "信息搜集", icon: Search,
    copy: "从信息检索到消息速递，研路AI帮你打破保研信息差",
    steps: ["经验搜集", "收藏原文", "订阅更新"],
    summaries: ["核对公告和经验的出处", "将公告保存到收藏夹", "在消息速递查看已关注来源的更新"],
    entry: "/research", action: "开始信息搜集",
  },
  {
    id: "interview", name: "面试准备", icon: MessagesSquare,
    copy: "从文字练习到视频模拟，提前练一遍面试现场。",
    steps: ["根据材料提问", "回答问题", "查看追问"],
    summaries: ["从简历中的校园出行项目开始", "回答如何处理缺失值", "收到针对处理方法的追问"],
    entry: "/interview", action: "文字面试",
  },
  {
    id: "application", name: "申请进度", icon: CalendarDays,
    copy: "把每所学校的截止日期、材料和待办放在一起。",
    steps: ["设置日期", "关联材料", "跟进待办"],
    summaries: ["记录夏令营报名截止时间", "将申请简历关联到清单", "在日历查看截止与下一项待办"],
    entry: "/applications", action: "进入申请管理",
  },
] as const;

export type Feature = (typeof features)[number];
