export const experience = "清洗校园出行问卷，分析通勤方式与碳排放的关系。";

export const features = [
  {
    id: "profile", name: "我的资料",
    copy: "一份个人画像，帮你准备不同学校的申请材料。",
    steps: ["入门问卷", "个人画像", "申请材料"],
    summaries: ["填写一段科研经历", "确认内容并存入画像", "在简历草稿中编辑这段经历"],
    entries: [["/application-profile", "填写入门问卷"], ["/materials", "我的材料"]],
  },
  {
    id: "mentor", name: "导师推荐",
    copy: "从检索导师到匹配研究兴趣，让研路AI帮你了解一位导师，可以更简单",
    steps: ["发现导师", "匹配兴趣", "核对评价"],
    summaries: ["查看候选档案", "比较科研经历与研究方向的联系", "展开学生评价，核对导师主页"],
    entries: [["/mentor-library", "发现导师"], ["/mentor-discovery", "匹配比较"]],
  },
  {
    id: "research", name: "信息搜集",
    copy: "从信息检索到消息速递，研路AI帮你打破保研信息差",
    steps: ["跨站检索", "收藏公告", "消息速递"],
    summaries: ["对照不同来源", "将原文收进申请文件夹", "查看已关注院系的新通知"],
    entries: [["/research", "开始信息搜集"], ["/research/messages", "消息速递"]],
  },
  {
    id: "interview", name: "面试准备",
    copy: "从文字练习到视频模拟，提前练一遍面试现场。",
    steps: ["简历提问", "口头回答", "现场追问"],
    summaries: ["从简历中的校园出行项目开始", "回答如何处理缺失值", "收到针对处理方法的追问"],
    entries: [["/interview", "文字面试"], ["/interview/video", "视频面试"]],
  },
  {
    id: "application", name: "申请进度",
    copy: "把每所学校的截止日期、材料和待办放在一起。",
    steps: ["记录截止", "关联简历", "查看待办"],
    summaries: ["记录夏令营报名截止时间", "将申请简历关联到清单", "在日历查看截止与下一项待办"],
    entries: [["/applications", "进入申请管理"], ["/calendar", "申请日历"]],
  },
] as const;

export type Feature = (typeof features)[number];
