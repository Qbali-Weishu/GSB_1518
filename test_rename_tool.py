#!/usr/bin/env python3
"""
文件批量重命名工具测试脚本
功能：
1. 创建大量测试文件（1万+，每个文件1字节）
2. 验证冲突处理算法
3. 性能测试
"""

import os
import sys
import time
import tempfile
import shutil
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent))

from main import (
    RegexReplaceRule, IncrementalNumberRule, 
    MetadataRule, ConflictResolver,
    PreviewWorker
)


def create_test_files(directory, count=10000, create_conflicts=True):
    """
    创建各种类型的测试文件
    
    Args:
        directory: 目标目录
        count: 文件数量
        create_conflicts: 是否创建会产生冲突的文件
    """
    os.makedirs(directory, exist_ok=True)
    
    extensions = [
        '.txt', '.jpg', '.png', '.gif', '.bmp',
        '.mp3', '.mp4', '.avi', '.mkv',
        '.doc', '.docx', '.pdf', '.xls', '.xlsx',
        '.py', '.js', '.java', '.cpp', '.h',
        '.zip', '.rar', '.7z', '.tar', '.gz'
    ]
    
    filename_patterns = [
        'file_{:05d}',
        'photo_{:05d}',
        'image_{:05d}',
        'song_{:05d}',
        'video_{:05d}',
        'doc_{:05d}',
        'data_{:05d}'
    ]
    
    print(f"\n{'='*60}")
    print(f"正在创建 {count} 个测试文件...")
    print(f"{'='*60}\n")
    
    start_time = time.time()
    
    for i in range(count):
        pattern = filename_patterns[i % len(filename_patterns)]
        ext = extensions[i % len(extensions)]
        filename = pattern.format(i) + ext
        
        filepath = os.path.join(directory, filename)
        with open(filepath, 'wb') as f:
            f.write(b'x')
        
        if (i + 1) % 1000 == 0:
            elapsed = time.time() - start_time
            remaining = (elapsed / (i + 1)) * (count - i - 1)
            print(f"  进度: {i+1}/{count} ({(i+1)/count*100:.1f}%) - "
                  f"已耗时 {elapsed:.2f}秒, 预计剩余 {remaining:.2f}秒")
    
    if create_conflicts:
        print("\n正在创建会产生重名冲突的测试文件...")
        
        for i in range(10):
            filename = f"conflict_test_{i:02d}.txt"
            filepath = os.path.join(directory, filename)
            with open(filepath, 'wb') as f:
                f.write(b'x')
        
        for i in range(5):
            filename = f"same_name_{i:02d}.jpg"
            filepath = os.path.join(directory, filename)
            with open(filepath, 'wb') as f:
                f.write(b'x')
    
    elapsed = time.time() - start_time
    total_files = len(os.listdir(directory))
    
    print(f"\n{'='*60}")
    print(f"创建完成！")
    print(f"{'='*60}")
    print(f"  总文件数: {total_files} 个")
    print(f"  总耗时: {elapsed:.2f} 秒")
    print(f"  平均速度: {total_files/elapsed:.1f} 文件/秒")
    print(f"  每个文件大小: 1 字节")
    print(f"  测试目录: {os.path.abspath(directory)}")
    print(f"{'='*60}\n")
    
    print("文件类型分布示例:")
    ext_count = {}
    for f in os.listdir(directory):
        _, ext = os.path.splitext(f)
        ext = ext.lower()
        ext_count[ext] = ext_count.get(ext, 0) + 1
    
    for ext, count in sorted(ext_count.items(), key=lambda x: x[1], reverse=True)[:10]:
        print(f"  {ext}: {count} 个")
    
    return total_files


def test_conflict_resolver():
    """测试冲突处理算法"""
    print("\n" + "="*60)
    print("测试冲突处理算法")
    print("="*60)
    
    test_cases = [
        {
            "name": "基本冲突测试",
            "original_names": ["a.txt", "b.txt", "c.txt"],
            "new_names": ["result.txt", "result.txt", "other.txt"],
            "expected": ["result_1.txt", "result_2.txt", "other.txt"]
        },
        {
            "name": "多个相同文件名",
            "original_names": ["1.txt", "2.txt", "3.txt", "4.txt"],
            "new_names": ["same.txt", "same.txt", "same.txt", "unique.txt"],
            "expected": ["same_1.txt", "same_2.txt", "same_3.txt", "unique.txt"]
        },
        {
            "name": "无冲突测试",
            "original_names": ["a.txt", "b.txt", "c.txt"],
            "new_names": ["a_new.txt", "b_new.txt", "c_new.txt"],
            "expected": ["a_new.txt", "b_new.txt", "c_new.txt"]
        },
        {
            "name": "带扩展名的冲突",
            "original_names": ["img1.jpg", "img2.jpg", "img3.jpg"],
            "new_names": ["photo.jpg", "photo.jpg", "photo.png"],
            "expected": ["photo_1.jpg", "photo_2.jpg", "photo.png"]
        },
        {
            "name": "混合冲突 - 原始序号文件会被正确处理",
            "original_names": ["file1.txt", "file2.txt", "file3.txt", "file4.txt"],
            "new_names": ["output.txt", "output.txt", "output_1.txt", "final.txt"],
            "expected": ["output_1.txt", "output_2.txt", "output_1_1.txt", "final.txt"]
        },
        {
            "name": "原始序号优先级测试",
            "original_names": ["a.txt", "b.txt", "c.txt"],
            "new_names": ["file.txt", "file_1.txt", "file.txt"],
            "expected": ["file_1.txt", "file_1_1.txt", "file_2.txt"]
        },
        {
            "name": "原始文件名已有序号后缀 - 应该保持不变除非冲突",
            "original_names": ["photo_001.jpg", "photo_002.jpg", "other.jpg"],
            "new_names": ["photo_001.jpg", "photo_002.jpg", "photo.jpg"],
            "expected": ["photo_001.jpg", "photo_002.jpg", "photo.jpg"]
        },
        {
            "name": "原始文件名有序号但发生冲突",
            "original_names": ["img_1.jpg", "img_2.jpg", "img_3.jpg"],
            "new_names": ["image.jpg", "image.jpg", "image.jpg"],
            "expected": ["image_1.jpg", "image_2.jpg", "image_3.jpg"]
        },
        {
            "name": "冲突信息测试",
            "original_names": ["a.txt", "b.txt", "c.txt"],
            "new_names": ["same.txt", "same.txt", "unique.txt"],
            "expected": ["same_1.txt", "same_2.txt", "unique.txt"],
            "expected_conflict_indices": [0, 1]
        }
    ]
    
    all_passed = True
    
    for test_case in test_cases:
        print(f"\n测试用例: {test_case['name']}")
        print(f"  原始文件名: {test_case['original_names']}")
        print(f"  规则转换后: {test_case['new_names']}")
        print(f"  期望结果: {test_case['expected']}")
        
        resolved, conflict_info = ConflictResolver.resolve_all(
            test_case['original_names'],
            test_case['new_names']
        )
        
        actual_names = resolved
        print(f"  实际结果: {actual_names}")
        
        if actual_names == test_case['expected']:
            print("  ✓ 结果正确")
        else:
            print("  ✗ 结果错误")
            all_passed = False
        
        if 'expected_conflict_indices' in test_case:
            actual_conflict_indices = [info['index'] for info in conflict_info if info['was_conflict']]
            expected_conflict = test_case['expected_conflict_indices']
            print(f"  期望冲突索引: {expected_conflict}")
            print(f"  实际冲突索引: {actual_conflict_indices}")
            
            if set(actual_conflict_indices) == set(expected_conflict):
                print("  ✓ 冲突信息正确")
            else:
                print("  ✗ 冲突信息错误")
                all_passed = False
        
        for info in conflict_info:
            print(f"    索引 {info['index']}: {info['original_name']} -> {info['raw_new_name']} -> {info['final_name']}, "
                  f"冲突={info['was_conflict']}, 修改={info['was_modified']}")
    
    print("\n" + "-"*60)
    if all_passed:
        print("所有冲突处理测试通过！")
    else:
        print("部分测试失败，请检查算法")
    
    return all_passed


def test_regex_rule():
    """测试正则表达式规则"""
    print("\n" + "="*60)
    print("测试正则表达式规则")
    print("="*60)
    
    test_cases = [
        {
            "name": "简单替换",
            "pattern": r"img",
            "replacement": "photo",
            "filenames": ["img_001.jpg", "IMG_002.png", "image_003.jpg"],
            "expected": ["photo_001.jpg", "IMG_002.png", "image_003.jpg"]
        },
        {
            "name": "带分组替换",
            "pattern": r"file_(\d+)",
            "replacement": r"document_\1",
            "filenames": ["file_123.txt", "file_456.txt", "other.txt"],
            "expected": ["document_123.txt", "document_456.txt", "other.txt"]
        },
        {
            "name": "不区分大小写",
            "pattern": r"img",
            "replacement": "photo",
            "filenames": ["IMG_001.jpg", "img_002.jpg"],
            "case_sensitive": False,
            "expected": ["photo_001.jpg", "photo_002.jpg"]
        },
        {
            "name": "移除前缀",
            "pattern": r"^prefix_",
            "replacement": "",
            "filenames": ["prefix_file1.txt", "prefix_file2.txt", "no_prefix.txt"],
            "expected": ["file1.txt", "file2.txt", "no_prefix.txt"]
        },
        {
            "name": "无效正则表达式应该返回原文件名",
            "pattern": r"[invalid",
            "replacement": "test",
            "filenames": ["file1.txt", "file2.txt"],
            "expected": ["file1.txt", "file2.txt"]
        }
    ]
    
    all_passed = True
    
    for test_case in test_cases:
        print(f"\n测试用例: {test_case['name']}")
        print(f"  模式: {test_case['pattern']}")
        print(f"  替换: {test_case['replacement']}")
        
        case_sensitive = test_case.get('case_sensitive', True)
        rule = RegexReplaceRule(
            test_case['pattern'],
            test_case['replacement'],
            case_sensitive
        )
        
        results = []
        for idx, filename in enumerate(test_case['filenames']):
            result = rule.apply(filename, idx, len(test_case['filenames']))
            results.append(result)
        
        print(f"  输入: {test_case['filenames']}")
        print(f"  期望: {test_case['expected']}")
        print(f"  实际: {results}")
        
        if results == test_case['expected']:
            print("  ✓ 通过")
        else:
            print("  ✗ 失败")
            all_passed = False
    
    return all_passed


def test_incremental_number_rule():
    """测试递增序号规则"""
    print("\n" + "="*60)
    print("测试递增序号规则")
    print("="*60)
    
    test_cases = [
        {
            "name": "后缀模式",
            "start": 1,
            "padding": 3,
            "position": "suffix",
            "separator": "_",
            "filenames": ["photo.jpg", "photo.jpg", "photo.jpg"],
            "expected": ["photo_001.jpg", "photo_002.jpg", "photo_003.jpg"]
        },
        {
            "name": "前缀模式",
            "start": 1,
            "padding": 2,
            "position": "prefix",
            "separator": "_",
            "filenames": ["file.txt", "file.txt"],
            "expected": ["01_file.txt", "02_file.txt"]
        },
        {
            "name": "自定义起始值",
            "start": 100,
            "padding": 4,
            "position": "suffix",
            "separator": "-",
            "filenames": ["doc.pdf", "doc.pdf"],
            "expected": ["doc-0100.pdf", "doc-0101.pdf"]
        },
        {
            "name": "不同扩展名",
            "start": 1,
            "padding": 3,
            "position": "suffix",
            "separator": "_",
            "filenames": ["image.jpg", "image.png", "image.gif"],
            "expected": ["image_001.jpg", "image_002.png", "image_003.gif"]
        }
    ]
    
    all_passed = True
    
    for test_case in test_cases:
        print(f"\n测试用例: {test_case['name']}")
        print(f"  起始: {test_case['start']}, 补零: {test_case['padding']}, 位置: {test_case['position']}")
        
        rule = IncrementalNumberRule(
            start=test_case['start'],
            padding=test_case['padding'],
            position=test_case['position'],
            separator=test_case['separator']
        )
        
        results = []
        for idx, filename in enumerate(test_case['filenames']):
            result = rule.apply(filename, idx, len(test_case['filenames']))
            results.append(result)
        
        print(f"  输入: {test_case['filenames']}")
        print(f"  期望: {test_case['expected']}")
        print(f"  实际: {results}")
        
        if results == test_case['expected']:
            print("  ✓ 通过")
        else:
            print("  ✗ 失败")
            all_passed = False
    
    return all_passed


def test_metadata_template():
    """测试元数据模板的安全格式化"""
    print("\n" + "="*60)
    print("测试元数据模板安全格式化")
    print("="*60)
    
    rule = MetadataRule('photo_date', '{date}_{title}_{original}')
    
    test_cases = [
        {
            "name": "所有占位符都有值",
            "template": "{date}_{title}_{original}",
            "date": "20230101",
            "title": "MySong",
            "original": "photo001",
            "expected": "20230101_MySong_photo001"
        },
        {
            "name": "部分占位符为空",
            "template": "{date}_{title}_{original}",
            "date": "",
            "title": "",
            "original": "photo001",
            "expected": "__photo001"
        },
        {
            "name": "未知占位符应该保持原样",
            "template": "{date}_{unknown}_{original}",
            "date": "20230101",
            "title": "",
            "original": "photo001",
            "expected": "20230101_{unknown}_photo001"
        },
        {
            "name": "只使用部分占位符",
            "template": "IMG_{date}",
            "date": "20231225",
            "title": "",
            "original": "test",
            "expected": "IMG_20231225"
        }
    ]
    
    all_passed = True
    
    for test_case in test_cases:
        print(f"\n测试用例: {test_case['name']}")
        print(f"  模板: {test_case['template']}")
        
        rule.format_str = test_case['template']
        result = rule._safe_format(
            test_case['template'],
            date=test_case['date'],
            title=test_case['title'],
            original=test_case['original']
        )
        
        print(f"  期望: {test_case['expected']}")
        print(f"  实际: {result}")
        
        if result == test_case['expected']:
            print("  ✓ 通过")
        else:
            print("  ✗ 失败")
            all_passed = False
    
    return all_passed


def test_performance(file_count=10000):
    """性能测试"""
    print("\n" + "="*60)
    print(f"性能测试（{file_count} 个文件）")
    print("="*60)
    
    test_dir = tempfile.mkdtemp(prefix="rename_test_")
    
    try:
        print(f"\n创建 {file_count} 个测试文件...")
        start = time.time()
        
        for i in range(file_count):
            filepath = os.path.join(test_dir, f"file_{i:05d}.txt")
            with open(filepath, 'wb') as f:
                f.write(b'x')
        
        create_time = time.time() - start
        print(f"文件创建耗时: {create_time:.2f} 秒")
        
        files = [f"file_{i:05d}.txt" for i in range(file_count)]
        
        print("\n测试正则表达式规则性能...")
        start = time.time()
        
        rule = RegexReplaceRule(r"file_(\d+)", r"doc_\1")
        for idx, filename in enumerate(files):
            rule.apply(filename, idx, len(files))
        
        regex_time = time.time() - start
        print(f"正则规则处理 {file_count} 个文件: {regex_time:.2f} 秒")
        print(f"平均速度: {file_count / regex_time:.1f} 文件/秒")
        
        print("\n测试递增序号规则性能...")
        start = time.time()
        
        rule = IncrementalNumberRule(start=1, padding=5, position='suffix')
        for idx, filename in enumerate(files):
            rule.apply(filename, idx, len(files))
        
        number_time = time.time() - start
        print(f"序号规则处理 {file_count} 个文件: {number_time:.2f} 秒")
        print(f"平均速度: {file_count / number_time:.1f} 文件/秒")
        
        print("\n测试冲突处理算法性能...")
        start = time.time()
        
        raw_new_names = [f"result_{i % 100}.txt" for i in range(file_count)]
        original_names = files
        
        resolved, conflict_info = ConflictResolver.resolve_all(original_names, raw_new_names)
        
        conflict_time = time.time() - start
        print(f"冲突处理 {file_count} 个文件: {conflict_time:.2f} 秒")
        print(f"平均速度: {file_count / conflict_time:.1f} 文件/秒")
        
        print("\n" + "-"*60)
        print("性能测试总结:")
        print(f"  文件创建: {create_time:.2f} 秒")
        print(f"  正则规则: {regex_time:.2f} 秒")
        print(f"  序号规则: {number_time:.2f} 秒")
        print(f"  冲突处理: {conflict_time:.2f} 秒")
        print(f"  总处理时间: {regex_time + number_time + conflict_time:.2f} 秒")
        print("-"*60)
        
        return True
        
    finally:
        shutil.rmtree(test_dir)


def main():
    """主测试函数"""
    print("="*60)
    print("文件批量重命名工具测试套件")
    print("="*60)
    
    import argparse
    parser = argparse.ArgumentParser(description='测试文件批量重命名工具')
    parser.add_argument('--create-files', type=int, default=0,
                       help='创建指定数量的测试文件')
    parser.add_argument('--test-dir', type=str, default=None,
                       help='测试文件目录')
    parser.add_argument('--no-tests', action='store_true',
                       help='不运行单元测试')
    parser.add_argument('--performance', action='store_true',
                       help='运行性能测试')
    parser.add_argument('--perf-count', type=int, default=10000,
                       help='性能测试文件数量')
    
    args = parser.parse_args()
    
    if args.create_files > 0:
        test_dir = args.test_dir or tempfile.mkdtemp(prefix="rename_test_")
        create_test_files(test_dir, args.create_files)
        return
    
    all_passed = True
    
    if not args.no_tests:
        if not test_conflict_resolver():
            all_passed = False
        
        if not test_regex_rule():
            all_passed = False
        
        if not test_incremental_number_rule():
            all_passed = False
        
        if not test_metadata_template():
            all_passed = False
    
    if args.performance:
        test_performance(args.perf_count)
    
    print("\n" + "="*60)
    if all_passed:
        print("所有测试通过！")
    else:
        print("部分测试失败，请检查代码")
    print("="*60)
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
