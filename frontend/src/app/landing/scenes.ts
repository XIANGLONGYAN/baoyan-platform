import { CalendarDays, Files, MessagesSquare, Search, UsersRound } from "lucide-react";
import { areas } from "../areas";

export const experience = "清洗 326 份校园出行问卷，用 Python 比较不同通勤方式的碳排放。";

const chapters = [
  {
    id: "profile", path: "/application-profile", icon: Files,
    copy: "一份个人画像，帮你准备不同学校的申请材料。",
    steps: ["入门问卷", "个人画像", "我的材料"],
    entries: ["/application-profile", "/profile", "/materials"],
  },
  {
    id: "mentor", path: "/mentor-library", icon: UsersRound,
    copy: "从检索导师到匹配研究兴趣，让研路AI帮你了解一位导师，可以更简单",
    steps: ["发现导师", "匹配比较", "准备邮件"],
    entries: ["/mentor-library", "/mentor-discovery", "/mentor-outreach"],
  },
  {
    id: "research", path: "/research", icon: Search,
    copy: "从信息检索到消息速递，研路AI帮你打破保研信息差",
    steps: ["经验搜集", "消息速递", "收藏夹"],
    entries: ["/research", "/research/messages", "/research/library"],
  },
  {
    id: "interview", path: "/interview", icon: MessagesSquare,
    copy: "从文字练习到视频模拟，提前练一遍面试现场。",
    steps: ["简历提问", "口头回答", "现场追问"],
    entries: ["/interview", "/interview/video"],
  },
  {
    id: "application", path: "/applications", icon: CalendarDays,
    copy: "把每所学校的截止日期、材料和待办放在一起。",
    steps: ["记录截止", "关联简历", "查看待办"],
    entries: ["/applications", "/calendar"],
  },
] as const;

// The workbench owns the order, destination and display names of all areas.
export const features = areas.flatMap(area => {
  const chapter = chapters.find(item => item.path === area.path);
  if (!chapter) return [];
  const links = chapter.entries.map(path => area.tabs.find(tab => tab.path === path)!);
  return [{ ...chapter, name: area.title, links }];
});

export type Feature = (typeof features)[number];
