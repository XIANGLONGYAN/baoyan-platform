#!/usr/bin/env python3
"""
MEM论文工作区初始化脚本
跨平台兼容：Windows / Mac / Linux
用法：python setup_workspace.py [base_dir]
"""
import os
import sys
import json

def load_config(skill_dir):
    """加载 config.json"""
    config_path = os.path.join(skill_dir, 'config.json')
    if not os.path.exists(config_path):
        # 尝试上级目录
        config_path = os.path.join(os.path.dirname(skill_dir), 'config.json')
    if os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None

def resolve_base_dir(config, cli_arg=None):
    """解析基础目录"""
    # CLI 参数优先
    if cli_arg:
        return os.path.abspath(cli_arg)
    
    # 环境变量
    env_var = config.get('paths', {}).get('base_dir', {}).get('env_var', 'MEM_THESIS_BASE')
    env_val = os.environ.get(env_var)
    if env_val:
        return os.path.abspath(os.path.expanduser(env_val))
    
    # config.json 中的值
    base_val = config.get('paths', {}).get('base_dir', {}).get('value', '.')
    return os.path.abspath(os.path.expanduser(base_val))

def create_structure(base_dir, config):
    """创建目录结构"""
    paths = config.get('paths', {})
    
    dirs_to_create = []
    
    # workspace 子目录
    ws = paths.get('workspace', {})
    ws_val = ws.get('value', '00_原始资料库')
    for sub in ws.get('subdirs', ['papers', 'company_raw', 'reference']):
        dirs_to_create.append(os.path.join(ws_val, sub))
    
    # dev 子目录
    dev = paths.get('dev', {})
    dev_val = dev.get('value', '01_开发库')
    for sub in dev.get('subdirs', ['drafts', 'analysis', 'review']):
        dirs_to_create.append(os.path.join(dev_val, sub))
    
    # controlled
    ctrl_val = paths.get('controlled', {}).get('value', '02_受控库')
    dirs_to_create.append(ctrl_val)
    
    # release
    rel_val = paths.get('release', {}).get('value', '03_产品库')
    dirs_to_create.append(rel_val)
    
    # memory
    mem_val = paths.get('memory', {}).get('value', 'memory')
    dirs_to_create.append(mem_val)
    
    # output 子目录
    out = paths.get('output_dir', {})
    out_val = out.get('value', 'outputs')
    for sub in out.get('subdirs', ['literature_review', 'proposal', 'chapters', 'defense', 'final']):
        dirs_to_create.append(os.path.join(out_val, sub))
    
    # 创建目录
    created = 0
    for d in dirs_to_create:
        full = os.path.join(base_dir, d)
        if not os.path.exists(full):
            os.makedirs(full, exist_ok=True)
            created += 1
            print(f"  ✅ 创建: {d}")
        else:
            print(f"  ⏭️  已存在: {d}")
    
    return created

def main(argv=None):
    """入口。argv 为 None 时取 sys.argv[1:]；返回退出码 0=成功 / 2=运行错误。"""
    args = list(sys.argv[1:] if argv is None else argv)

    print("📁 MEM论文工作区初始化")
    print("=" * 40)
    
    # 确定 skill 目录
    script_dir = os.path.dirname(os.path.abspath(__file__))
    skill_dir = os.path.dirname(script_dir)  # scripts/ 的上级
    
    # 加载配置
    config = load_config(skill_dir)
    if not config:
        print("❌ 未找到 config.json，使用默认配置")
        config = {"paths": {}}
    
    # 帮助 / 未知选项：只打印用法，不建任何目录
    if args and args[0] in ('-h', '--help'):
        print("用法：python setup_workspace.py [base_dir]")
        print("  不带参数：按 config.json / 环境变量 MEM_THESIS_BASE 在当前目录初始化工作区")
        print("  base_dir：自定义工作区根目录（绝对或相对路径）")
        return 0
    if args and args[0].startswith('-'):
        print("未知选项：%s（本脚本只接受位置参数 base_dir，或用 -h/--help 查看用法）" % args[0], file=sys.stderr)
        return 2

    # 确定 base_dir
    cli_arg = args[0] if args else None
    base_dir = resolve_base_dir(config, cli_arg)
    
    print(f"\n📍 工作区根目录: {base_dir}")
    print(f"📍 Skill 目录: {skill_dir}")
    
    # 创建目录
    print("\n📂 创建目录结构:")
    created = create_structure(base_dir, config)
    
    print(f"\n✅ 完成！共创建 {created} 个新目录")
    print(f"📍 工作区就绪: {base_dir}")
    
    # 输出目录树
    print("\n📁 目录结构:")
    for item in sorted(os.listdir(base_dir)):
        if os.path.isdir(os.path.join(base_dir, item)):
            print(f"  📂 {item}/")

    return 0

if __name__ == '__main__':
    sys.exit(main())
