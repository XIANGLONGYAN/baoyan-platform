// =============================================================
// 简历模板（占位符版）—— 不含任何个人信息
// 用法：复制到申请项目文件夹改名，按 my-data/profile.yaml 与目标机构填写/精简。
// 编译：typst compile resume.example.typ
// 照片相对路径按项目层级调整（例：../../my-data/files/证件照/证件照原图.jpg）。
// =============================================================

#import "@preview/basic-resume:0.2.9": *

#let name = "〔你的英文名〕"
#let location = "〔City, Country〕"
#let email = "〔email〕"
#let phone = "〔phone〕"

#show: resume.with(
  author: name,
  location: location,
  email: email,
  phone: phone,
  accent-color: "#26428b",
  font: "Noto Serif CJK SC",
  paper: "a4",
  author-position: left,
  personal-info-position: left,
)

== Profile

〔一段个人简介，可取自 profile.yaml 的 one_liners.profile_en〕

== Education

#edu(
  institution: "〔学校 / 学院〕",
  location: "〔City, Country〕",
  dates: dates-helper(start-date: "〔Sep 20XX〕", end-date: "〔Jun 20XX〕"),
  degree: "〔学位 / 专业〕",
)
- GPA: *〔x.xx/4.00〕* | 〔加权均分〕 | 〔语言成绩〕
- Selected Coursework: 〔课程: 分数; …〕

== Research / Publications

// - 论文/专利，按 profile.yaml 的 research 部分填写，如实标注作者位次

== Experience

// #work(...) 实习/工作，按 profile.yaml 的 internships 填写

== Awards

// 获奖，按 profile.yaml 的 awards 填写

== Skills

// 技能，按 profile.yaml 的 skills 填写
