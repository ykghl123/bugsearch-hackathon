"""离线验证：读取合成源码中的写法，用内存模型重放「集合截断」断言。"""
import os
from pathlib import Path

# 支持 run_demo.py 通过 DEMO_ROOT 注入实际合成示例根目录
_demo_root = os.environ.get('DEMO_ROOT')
if _demo_root:
    SRC = Path(_demo_root) / 'source' / 'demo-app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'demo'
else:
    # 直接在仓库内运行时，从脚本位置向上定位（verify/ → mini_audit/ → runs|examples/ → 仓库根）
    ROOT = Path(__file__).resolve().parents[3]
    SRC = ROOT / 'examples' / 'mini_audit' / 'source' / 'demo-app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'demo'
COLOR_LABELS = ['Color_Red', 'Color_Green', 'Color_Blue']


def buggy_get_color_labels(labels):
    return labels[1:]


def fixed_get_color_labels(labels):
    return list(labels)


def buggy_check_required_colors(labels):
    return labels[:2]


def fixed_check_required_colors(labels):
    return list(labels)


def main():
    registry = (SRC / 'LabelRegistry.java').read_text(encoding='utf-8')
    validator = (SRC / 'PolicyValidator.java').read_text(encoding='utf-8')
    assert 'colorLabels.subList(1, colorLabels.size())' in registry, '种子写法未在源码中找到'
    assert 'requiredColors.subList(0, 2)' in validator, '同条款写法未在源码中找到'

    rows = [
        ('种子 LabelRegistry.getColorLabels', COLOR_LABELS, buggy_get_color_labels, fixed_get_color_labels, 'Color_Red'),
        ('同条款 PolicyValidator.checkRequiredColors', COLOR_LABELS, buggy_check_required_colors,
         fixed_check_required_colors, 'Color_Blue'),
    ]
    for name, labels, buggy, fixed, missing in rows:
        got = buggy(labels)
        ref = fixed(labels)
        ok = len(got) == len(labels) - 1 and missing in labels and missing not in got and ref == labels
        print(f"{name}: buggy={got} fixed={ref} missing={missing} reproduced={ok}")
    print('离线验证完成：缺陷写法缺少成员，参考写法返回完整列表。')


if __name__ == '__main__':
    main()
