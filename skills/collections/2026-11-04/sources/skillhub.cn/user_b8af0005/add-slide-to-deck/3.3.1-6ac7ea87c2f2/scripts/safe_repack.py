#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
"""
safe_repack.py — 在原始 pptx 基础上「原地替换」重新打包。

为什么不能用 zipfile 新建整包：
    新建的 zip 会丢掉原包里的目录条目（_rels/、ppt/、ppt/media/ …）。
    这样的文件 XML 全部合法、zip testzip() 也通过，但 LibreOffice / WPS
    会直接报 "Error: source file could not be loaded"。

为什么必须连 create_system 一起还原：
    Office 系打包出的 zip 是 FAT 风格（create_system=0，不写 Unix 权限位）。
    若只抄 external_attr、而让 ZipInfo 的 create_system 取 Python 默认值 Unix(3)，
    条目的权限位就是 0 —— macOS 的 unzip 会据此把文件创建成 0000 权限，解压出来
    全是 ----------，连 rm 都删不掉。PowerPoint / LibreOffice 本身仍能打开，
    所以这个坑不会在「能否打开」的验证里暴露，但任何脚本解压都会踩。

做法：
    ① 遍历原包 infolist()，逐条还原 create_system / external_attr / date_time /
       compress_type；目录条目用 ZIP_STORED 空内容写回；
    ② 文件条目优先取解压目录里的改动版本，取不到就用原包字节；
    ③ 解压目录中新增、原包没有的部件，沿用原包的打包属性，追加到包末尾。

用法：
    python3 safe_repack.py <原始备份.pptx> <解压目录> <输出.pptx>

退出码：0 成功；非 0 表示校验不通过，输出文件不可用。

维护：陆凌燕（北京德恒（无锡）律师事务所）
"""
import os
import sys
import shutil
import zipfile


def clone_info(item, filename=None, compress_type=None):
    """复制原条目的打包元数据。

    create_system 必须与 external_attr 一起还原 —— 见模块 docstring 第 2 段。
    """
    zi = zipfile.ZipInfo(filename or item.filename, date_time=item.date_time)
    zi.create_system = item.create_system
    zi.external_attr = item.external_attr
    zi.compress_type = compress_type if compress_type is not None else item.compress_type
    return zi


def safe_repack(src_pptx, workdir, out_pptx):
    if not os.path.isfile(src_pptx):
        raise SystemExit(f'✗ 原始包不存在：{src_pptx}')
    if not os.path.isdir(workdir):
        raise SystemExit(f'✗ 解压目录不存在：{workdir}')

    workdir = os.path.abspath(workdir)
    tmp_out = '/tmp/_safe_repack_out.pptx'      # 放工作目录外，避免被自己的 walk 收进去

    zin = zipfile.ZipFile(src_pptx, 'r')
    infos = zin.infolist()
    original = zin.namelist()
    dirs = [n for n in original if n.endswith('/')]
    # 新增部件沿用原包首个文件条目的打包属性（原包通常 create_system=0 / external_attr=32）
    ref = next((i for i in infos if not i.filename.endswith('/')), None)
    written = set()
    added = []

    with zipfile.ZipFile(tmp_out, 'w') as zout:
        for item in infos:
            nm = item.filename
            # ① 目录条目原样写回
            if nm.endswith('/'):
                zout.writestr(clone_info(item, compress_type=zipfile.ZIP_STORED), b'')
                written.add(nm)
                continue
            # ② 优先用解压目录里的改动版本
            local = os.path.join(workdir, nm)
            data = open(local, 'rb').read() if os.path.isfile(local) else zin.read(nm)
            zout.writestr(clone_info(item), data)
            written.add(nm)

        # ③ 追加新增部件
        for dp, dn, fn in os.walk(workdir):
            dn[:] = [d for d in dn if not d.startswith('.')]
            for f in fn:
                if f.startswith('.') or f.endswith(('.py', '.pyc', '.pptx')):
                    continue
                full = os.path.join(dp, f)
                arc = os.path.relpath(full, workdir).replace(os.sep, '/')
                if arc in written:
                    continue
                if ref is not None:
                    zi = clone_info(ref, filename=arc, compress_type=zipfile.ZIP_DEFLATED)
                else:
                    zi = zipfile.ZipInfo(arc)
                zout.writestr(zi, open(full, 'rb').read())
                added.append(arc)
    zin.close()

    # ---- 自检 ----
    with zipfile.ZipFile(tmp_out) as chk:
        if chk.testzip() is not None:
            raise SystemExit('✗ 新包 CRC 校验失败')
        new_infos = chk.infolist()
        new_dirs = [i.filename for i in new_infos if i.filename.endswith('/')]
        if len(new_dirs) != len(dirs):
            raise SystemExit(f'✗ 目录条目数不符：原 {len(dirs)} → 新 {len(new_dirs)}')
        # 权限位自检：Unix create_system + 权限位 0 → macOS unzip 解出 0000 权限
        bad = [i.filename for i in new_infos
               if i.create_system == 3 and (i.external_attr >> 16) == 0]
        if bad:
            raise SystemExit(
                f'✗ {len(bad)} 个条目 create_system=Unix 但权限位为 0，'
                f'解压会得到 0000 权限：{bad[:3]}')

    shutil.move(tmp_out, out_pptx)
    print(f'✓ 已写出 {out_pptx}')
    print(f'  原包 {len(original)} 个条目（含 {len(dirs)} 个目录条目）')
    print(f'  新增 {len(added)} 个：{added}')
    return out_pptx


def main():
    if len(sys.argv) == 2 and sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        return
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    safe_repack(sys.argv[1], sys.argv[2], sys.argv[3])


if __name__ == '__main__':
    main()
