#set document(title: "[论文标题]", author: ())

#let song-font = ("Songti SC", "STSong", "Times New Roman")
#let hei-font = ("Heiti SC", "STHeiti", "Songti SC")
#let mono-font = ("Ubuntu Mono", "Courier New")
#let red-note(body) = body
#let blue-note(body) = body
#let hei(body, size: 12pt) = text(
  font: hei-font,
  weight: "bold",
  size: size,
)[#body]
#let dots = [......]
#let cn-heading-number(..nums) = {
  let ns = nums.pos()
  if ns.len() == 1 {
    numbering("一、", ns.at(0))
  } else {
    numbering("1.1", ..ns)
  }
}

#let three-line-table(caption, columns, header, body, inset: (x: 0.35em, y: 0.52em), cell-align: center) = {
  let col-count = header.len()
  let body-rows = calc.floor(body.len() / col-count)
  let bottom-y = body-rows + 1
  let styled-header = header.map(cell => strong(cell))

  block(width: 100%, breakable: false)[
    #align(center)[
      #box[
        #align(center)[#text(font: hei-font, size: 10.5pt, weight: "bold")[#caption]]
        #v(0.6em)
        #table(
          columns: columns,
          align: cell-align,
          stroke: none,
          inset: inset,
          table.hline(y: 0, stroke: 0.8pt),
          table.hline(y: 1, stroke: 0.5pt),
          table.hline(y: bottom-y, stroke: 0.8pt),
          ..styled-header,
          ..body,
        )
      ]
    ]
  ]
}

#set page(
  paper: "a4",
  margin: (top: 25.4mm, bottom: 25.4mm, left: 25mm, right: 25mm),
  numbering: none,
)
#set text(font: song-font, size: 12pt, lang: "zh")
#set par(
  first-line-indent: 2em,
  justify: true,
  leading: 0.83em,
  spacing: 0.12em,
)
#set enum(numbering: "1.", spacing: 0.18em)
#show figure.caption: it => text(size: 9pt)[#it]

#align(center)[
  #v(27mm)
  #hei([2026 第十届“数维杯”大学生], size: 25pt)\
  #hei([数学建模挑战赛论文], size: 25pt)
]

#v(14mm)
#grid(
  columns: (70pt, 1fr),
  align: (center, horizon),
  column-gutter: 18pt,
  [#hei([题 #h(1.2em) 目], size: 14pt)],
  [
    #align(center)[#hei([[论文标题]], size: 16pt)]
    #line(length: 100%, stroke: 1.1pt)
  ],
)

#v(14mm)
#align(center)[#hei([摘 #h(2em) 要], size: 15pt)]

#v(9mm)
#set text(size: 11.2pt)
#set par(
  first-line-indent: 2em,
  justify: true,
  leading: 1.02em,
  spacing: 0.46em,
)

#include("sections/Abstract.typ")

#v(1.4em)
#par(first-line-indent: 0pt)[
  #hei([关键词：], size: 12pt)关键词1；关键词2；关键词3
]

#pagebreak()

#set page(numbering: none)
#align(center)[#v(22mm)#text(size: 18pt, font: hei-font, weight: "bold")[目录]]
#v(1.5em)
#outline(title: none, depth: 3)

#pagebreak()
#counter(page).update(1)
#set page(
  paper: "a4",
  margin: (top: 25.4mm, bottom: 25.4mm, left: 25mm, right: 25mm),
  numbering: "1",
  header: [
    #grid(
      columns: (1fr, auto),
      align: (left, right),
      [#text(size: 10pt, "Team # [队伍编号]")],
      [#text(size: 10pt)[Page #context counter(page).display("1 of 1", both: true)]],
    )
    #line(length: 100%, stroke: 0.45pt)
  ],
  footer: align(center)[#text(size: 9pt)[#context counter(page).display()]],
)
#set text(font: song-font, size: 12pt, lang: "zh")
#set par(
  first-line-indent: (amount: 2em, all: true),
  justify: true,
  leading: 1.24em,
  spacing: 0.42em,
)
#set heading(numbering: cn-heading-number)
#set enum(numbering: "1.", spacing: 0.72em)
#show heading.where(level: 1): it => block(above: 1.35em, below: 0.82em)[
  #text(font: hei-font, size: 16pt, weight: "bold")[#it]
]
#show heading.where(level: 2): it => block(above: 1.08em, below: 0.82em)[
  #text(font: song-font, size: 15pt, weight: "bold")[#it]
]
#show heading.where(level: 3): it => block(above: 0.92em, below: 0.62em)[
  #text(font: song-font, size: 13.5pt, weight: "bold")[#it]
]

= 问题重述
== 引言
#include("sections/Introduction.typ")

== 要解决的具体问题
[在此处按题面顺序重述各子问题及其输入、输出和约束。]

#include("sections/2_analysis.typ")
#include("sections/3_assumptions.typ")
#include("sections/4_symbols.typ")
#include("sections/5_problem1.typ")
#include("sections/6_problem2.typ")
#include("sections/7_problem3.typ")
#include("sections/8_evaluation.typ")

#pagebreak()
= 参考文献
#set par(first-line-indent: 0pt, leading: 0.65em)
#include("references.typ")

#pagebreak()
= 附录
#include("sections/Appendices1.typ")
#include("sections/A_code.typ")
