# -*- coding: utf-8 -*-
"""生成测试样例包（测试样例包.mdb）。

为什么需要这个脚本：
  SkillHub 平台不允许包内直接携带 .mdb 二进制文件，
  所以改为「拿到工具后现场生成」——只要本机能运行本工具
  （即装有 Microsoft Access 驱动），这个脚本就一定能成功。

用法：
  python make_sample.py            # 在脚本所在目录生成 测试样例包.mdb
  python make_sample.py 输出路径   # 生成到指定位置

样例内容：5 条完全虚构的学位论文记录，覆盖 未审/已改/已审 三种状态。
"""
import os
import sys
import ctypes
import ctypes.wintypes

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))

# 与 audit_tool.py 一致的表名与列（CLC_SEQ 由主程序自动补列，无需预建）
TABLE = "cddb"
COLUMNS = [
    ("馆藏号", "TEXT(50)"),
    ("正题名", "TEXT(255)"),
    ("作者", "TEXT(100)"),
    ("导师", "TEXT(100)"),
    ("专业", "TEXT(100)"),
    ("授予学位", "TEXT(50)"),
    ("授予学位单位", "TEXT(100)"),
    ("第四版分类号", "TEXT(50)"),
    ("关键词", "TEXT(255)"),
    ("第四版分类号改前", "TEXT(50)"),
    ("关键词改前", "TEXT(255)"),
    ("标引员", "TEXT(100)"),
]

ROWS = [
    ("TEST0001", "深度学习在医学图像分割中的应用研究", "张明", "李华教授",
     "计算机科学与技术", "博士", "北方科技大学", "TP391.4",
     "深度学习;图像分割;医学影像", "", "", ""),
    ("TEST0002", "乡村振兴战略下农村金融供给效率研究", "王芳", "赵强教授",
     "农业经济管理", "硕士", "江南农业大学", "F832.4",
     "乡村振兴;农村金融;供给效率", "F830.6", "农村金融;效率", ""),
    ("TEST0003", "基于CRISPR技术的基因编辑脱靶检测研究", "陈晨", "孙磊研究员",
     "生物学", "博士", "东海大学", "Q78",
     "CRISPR;基因编辑;脱靶检测", "", "", ""),
    ("TEST0004", "明代江南地区丝绸纹样研究", "周婷", "吴敏教授",
     "设计学", "硕士", "西子美术学院", "J523.1",
     "丝绸;纹样;明代;江南", "", "", "审核人 2026-09-18"),
    ("TEST0005", "新能源汽车动力电池热管理优化", "刘洋", "郑伟教授",
     "车辆工程", "硕士", "北辰工业大学", "U469.7",
     "新能源汽车;动力电池;热管理", "", "", ""),
]


def create_blank_mdb(path):
    """用系统 ODBC 的 CREATE_DB 能力新建空 .mdb（无需安装 Access 本体）。"""
    odbc = ctypes.WinDLL("ODBCCP32")
    ODBC_ADD_SYS_DSN = 1
    odbc.SQLConfigDataSourceW.restype = ctypes.wintypes.BOOL
    odbc.SQLConfigDataSourceW.argtypes = [
        ctypes.wintypes.HWND, ctypes.wintypes.WORD,
        ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPCWSTR]
    # 驱动名新旧两种都试
    for drv in ("Microsoft Access Driver (*.mdb, *.accdb)",
                "Microsoft Access Driver (*.mdb)"):
        attrs = "CREATE_DB=%s GENERAL\0" % path
        if odbc.SQLConfigDataSourceW(None, ODBC_ADD_SYS_DSN, drv, attrs):
            return drv
    raise RuntimeError(
        "CREATE_DB 失败：本机可能缺少 Microsoft Access 驱动。\n"
        "请先按 使用说明.md 安装与 Office 位数一致的 "
        "Access Database Engine 2016 Redistributable。")


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "测试样例包.mdb")
    out = os.path.abspath(out)
    if os.path.exists(out):
        os.remove(out)

    print("[1/3] 新建空数据库 ...")
    drv = create_blank_mdb(out)

    import pyodbc
    print("[2/3] 建表 %s（%d 列）..." % (TABLE, len(COLUMNS)))
    conn = None
    last_err = None
    for d in (drv, "Microsoft Access Driver (*.mdb, *.accdb)",
              "Microsoft Access Driver (*.mdb)"):
        try:
            conn = pyodbc.connect(
                "DRIVER={%s};DBQ=%s;" % (d, out), autocommit=False)
            break
        except Exception as e:
            last_err = e
    if conn is None:
        raise RuntimeError("无法连接刚生成的数据库：%s" % last_err)
    cur = conn.cursor()
    cols = ", ".join("[%s] %s" % (n, t) for n, t in COLUMNS)
    cur.execute("CREATE TABLE [%s] (%s)" % (TABLE, cols))

    print("[3/3] 插入 %d 条虚构记录 ..." % len(ROWS))
    names = [n for n, _ in COLUMNS]
    ph = ",".join("?" * len(names))
    sql = "INSERT INTO [%s] (%s) VALUES (%s)" % (TABLE, ",".join("[%s]" % n for n in names), ph)
    cur.executemany(sql, [list(r) for r in ROWS])
    conn.commit()

    n = cur.execute("SELECT COUNT(*) FROM [%s]" % TABLE).fetchone()[0]
    conn.close()
    print("完成：%s（%d 条记录）" % (out, n))
    print("下一步：启动工具 → 导入数据包 → 选中这个文件即可体验全流程。")


if __name__ == "__main__":
    main()
