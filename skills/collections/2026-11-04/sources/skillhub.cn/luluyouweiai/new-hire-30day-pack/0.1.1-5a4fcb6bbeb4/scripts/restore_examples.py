"""把 examples 里为上架而改名的示例文件还原（只用标准库）。

SkillHub 不收 csv/xlsx/docx/eml 等文件，所以上架包里：
  xxx.csv.txt  → xxx.csv
  xxx.xlsx.b64.txt → xxx.xlsx（base64 解码）
在技能目录下运行：python scripts/restore_examples.py
"""
import base64, os, sys

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples')
n = 0
for d, _, fs in os.walk(base):
    for f in fs:
        p = os.path.join(d, f)
        if f.endswith('.b64.txt'):
            out = p[:-len('.b64.txt')]
            if not os.path.exists(out):
                with open(p, 'rb') as src, open(out, 'wb') as dst:
                    dst.write(base64.b64decode(src.read()))
                n += 1
        elif f.endswith(('.csv.txt', '.tsv.txt', '.eml.txt', '.mbox.txt', '.jsonl.txt')):
            out = p[:-len('.txt')]
            if not os.path.exists(out):
                with open(p, 'rb') as src, open(out, 'wb') as dst:
                    dst.write(src.read())
                n += 1
print(f'已还原 {n} 个示例文件' + ('' if n else '（已是还原状态）'))
