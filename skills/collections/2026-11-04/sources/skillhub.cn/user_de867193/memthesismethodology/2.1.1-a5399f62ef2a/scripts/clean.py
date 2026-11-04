#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clean.py — 数据清洗基础脚本（fallback）
用途：当没有 data-cleaner 时，对原始 CSV/Excel 做基础清洗。
用法：
    python scripts/clean.py --input raw.csv --output cleaned.csv
    python scripts/clean.py --input raw.xlsx --output cleaned.csv --sheet Sheet1

清洗步骤（默认）：
    1. 去除完全重复行
    2. 去除全空列
    3. 去除全空行
    4. 去除首尾空白字符
    5. 数值列保持原样（绘图脚本会自动 to_float，无需在此转换）

可选：
    --dropna-column 指定列，删除该列为空的行
    --fillna 0      用指定值填充缺失值

依赖：pandas, openpyxl（读 xlsx 时）
"""
import argparse
import sys

def main(argv=None):
    parser = argparse.ArgumentParser(description="数据清洗（fallback）")
    parser.add_argument("--input", required=True, help="输入 CSV/Excel 路径")
    parser.add_argument("--output", required=True, help="输出 CSV 路径")
    parser.add_argument("--sheet", default=0, help="Excel 工作表（默认第一个）")
    parser.add_argument("--dropna-column", default="", help="删除该列为空的行")
    parser.add_argument("--fillna", default="", help="缺失值填充值")
    args = parser.parse_args(argv)

    try:
        import pandas as pd
    except ImportError:
        print("[缺少依赖] pandas / openpyxl")
        print("  用途：读取与清洗 Excel / CSV 数据")
        print("  安装：pip install pandas openpyxl")
        print("  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐")
        return 2

    # 读取
    if args.input.endswith((".xlsx", ".xls")):
        df = pd.read_excel(args.input, sheet_name=args.sheet)
    else:
        df = pd.read_csv(args.input, encoding="utf-8-sig")

    before_rows = len(df)
    before_cols = len(df.columns)

    # 1. 去重
    df = df.drop_duplicates()

    # 2. 去全空列
    df = df.dropna(axis=1, how="all")

    # 3. 去全空行
    df = df.dropna(axis=0, how="all")

    # 4. 去首尾空白
    for col in df.select_dtypes(include=["object", "str"]).columns:
        df[col] = df[col].str.strip()

    # 5. 指定列的缺失处理
    if args.dropna_column and args.dropna_column in df.columns:
        df = df.dropna(subset=[args.dropna_column])
    if args.fillna != "":
        df = df.fillna(args.fillna)

    after_rows = len(df)
    after_cols = len(df.columns)

    df.to_csv(args.output, index=False, encoding="utf-8-sig")
    print(f"[OK] 清洗完成: {args.output}")
    print(f"行: {before_rows} → {after_rows}（去重/去空 {before_rows - after_rows} 行）")
    print(f"列: {before_cols} → {after_cols}")

if __name__ == "__main__":
    sys.exit(main())
