"""样本量估算（依据来源见 references/sources.md 中统计方法条目）。

支持的检验：
  - ttest    : 两独立样本 t 检验（双侧）
  - paired   : 配对 t 检验（同一动物前后两次 / 成对样本，纵向设计常用）
  - anova    : 单因素 ANOVA（k 组）
  - prop     : 两组比例差异检验

输出每个效应量对应的每组动物数 n（含脱落率封顶）。

用法：
  python sample_size.py ttest  --d 0.8 --alpha 0.05 --power 0.8 --dropout 0.1
  python sample_size.py paired --d 0.8 --alpha 0.05 --power 0.8
  python sample_size.py anova  --f 0.25 --k 3 --alpha 0.05 --power 0.8
  python sample_size.py prop   --p1 0.8 --p2 0.4 --alpha 0.05 --power 0.8

全部基于 scipy.stats 的精确非中心分布计算，不依赖经验查表。
"""
import argparse
import math
import sys

import numpy as np
from scipy.stats import nct, ncf, norm


def n_ttest(d, alpha, power):
    # 两独立样本 t 检验，Cohen's d 为效应量
    # 非中心参数 lambda = d * sqrt(n/2)，df = 2n-2
    def power_for(n):
        if n < 2:
            return 0.0
        df = 2 * n - 2
        lam = d * math.sqrt(n / 2.0)
        tcrit = nct.ppf(1 - alpha / 2.0, df, 0)
        return nct.sf(tcrit, df, lam)
    # 二分搜索最小 n
    lo, hi = 2, 5000
    if power_for(hi) < power:
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if power_for(mid) >= power:
            hi = mid
        else:
            lo = mid + 1
    return lo


def n_anova(f, k, alpha, power):
    # 单因素 ANOVA，Cohen's f 为效应量
    # 非中心参数 lambda = f^2 * n * k（即 f^2 * 总样本数），df1=k-1, df2=k*(n-1)
    def power_for(n):
        if n < 2:
            return 0.0
        df1 = k - 1
        df2 = k * (n - 1)
        lam = f * f * n * k
        fcrit = ncf.ppf(1 - alpha, df1, df2, 0)
        return ncf.sf(fcrit, df1, df2, lam)
    lo, hi = 2, 5000
    if power_for(hi) < power:
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if power_for(mid) >= power:
            hi = mid
        else:
            lo = mid + 1
    return lo


def n_paired(d, alpha, power):
    # 配对 t 检验（同一动物前后两次 / 配对的成对样本）
    # 效应量 Cohen's dz（配对差值的标准化效应量），非中心参数 lambda = d * sqrt(n)，
    # df = n-1，n 为配对数（即每组动物数）
    def power_for(n):
        if n < 2:
            return 0.0
        df = n - 1
        lam = d * math.sqrt(n)
        tcrit = nct.ppf(1 - alpha / 2.0, df, 0)
        return nct.sf(tcrit, df, lam)
    lo, hi = 2, 5000
    if power_for(hi) < power:
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if power_for(mid) >= power:
            hi = mid
        else:
            lo = mid + 1
    return lo


def n_prop(p1, p2, alpha, power):
    # 两组比例差异，正态近似
    z = norm.ppf
    za = z(1 - alpha / 2.0)
    zb = z(power)
    pbar = (p1 + p2) / 2.0
    n = ((za * math.sqrt(2 * pbar * (1 - pbar)) +
          zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 /
         (p1 - p2) ** 2)
    return int(math.ceil(n))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="test", required=True)

    t = sub.add_parser("ttest")
    t.add_argument("--d", type=float, required=True)
    t.add_argument("--alpha", type=float, default=0.05)
    t.add_argument("--power", type=float, default=0.80)
    t.add_argument("--dropout", type=float, default=0.0)

    pa = sub.add_parser("paired")
    pa.add_argument("--d", type=float, required=True)
    pa.add_argument("--alpha", type=float, default=0.05)
    pa.add_argument("--power", type=float, default=0.80)
    pa.add_argument("--dropout", type=float, default=0.0)

    a = sub.add_parser("anova")
    a.add_argument("--f", type=float, required=True)
    a.add_argument("--k", type=int, default=3)
    a.add_argument("--alpha", type=float, default=0.05)
    a.add_argument("--power", type=float, default=0.80)
    a.add_argument("--dropout", type=float, default=0.0)

    p = sub.add_parser("prop")
    p.add_argument("--p1", type=float, required=True)
    p.add_argument("--p2", type=float, required=True)
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--power", type=float, default=0.80)
    p.add_argument("--dropout", type=float, default=0.0)

    args = ap.parse_args()

    if args.test == "ttest":
        n = n_ttest(args.d, args.alpha, args.power)
        label = f"两独立样本 t 检验 (d={args.d})"
        k = 2
    elif args.test == "paired":
        n = n_paired(args.d, args.alpha, args.power)
        label = f"配对 t 检验 (dz={args.d}, 每组对数即动物数)"
        k = 1
    elif args.test == "anova":
        n = n_anova(args.f, args.k, args.alpha, args.power)
        label = f"单因素 ANOVA (f={args.f}, k={args.k})"
        k = args.k
    else:
        n = n_prop(args.p1, args.p2, args.alpha, args.power)
        label = f"两组比例差异 (p1={args.p1}, p2={args.p2})"
        k = 2

    if n is None:
        print(f"[结果] {label}：在给定参数下 5000 只/组仍达不到目标效能，请检查效应量。")
        sys.exit(0)

    n_plan = math.ceil(n / (1 - args.dropout)) if args.dropout < 1 else n
    total = k * n_plan
    print(f"[结果] {label}")
    print(f"  目标：alpha={args.alpha}, power={args.power}, dropout={args.dropout}")
    print(f"  每组最小 n = {n}")
    print(f"  计入脱落率后每组计划 n = {n_plan}")
    print(f"  总动物数 = {total}（{k} 组 × {n_plan}）")


if __name__ == "__main__":
    main()
