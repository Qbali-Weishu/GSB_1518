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

sys.path.insert(0, str(Path(__file__).parent))

from main import (
    RegexReplaceRule, IncrementalNumberRule, 
    MetadataRule, ConflictResolver,
    PreviewWorker
)


def create_test_files(directory, count=10000, create_conflicts=True):
    """
    创建测试文件
    
    Args:
        directory: 目标目录
        count: 文件数量
        create_conflicts: 是否创建会产生冲突的文件
    """
    os.makedirs(directory, exist_ok=True)
    
    print(f"正在创建 {count} 个测试文件...")
    start_time = time.time()
    
    for i in range(count):
        filename = f"file_{i:05d}.txt"
        filepath = os.path.join(directory, filename)
        with open(filepath, 'wb') as f:
            f.write(b'x')
        
        if i % 1000 == 0 and i > 0:
            elapsed = time.time() - start_time
            print(f"  已创建 {i}/{count} 个文件，耗时 {elapsed:.2f}秒")
    
    if create_conflicts:
        print("\n正在创建会产生冲突的测试文件...")
        conflict_files = [
            "conflict_test_001.txt",
            "conflict_test_002.txt",
            "conflict_test_003.txt",
        ]
        for filename in conflict_files:
            filepath = os.path.join(directory, filename)
            with open(filepath, 'wb') as f:
                f.write(b'x')
        
        extra_files = [
            "photo_20230101.jpg",
            "photo_20230102.jpg",
            "song_artist_title.mp3",
        ]
        for filename in extra_files:
            filepath = os.path.join(directory, filename)
            with open(filepath, 'wb') as f:
                f.write(b'x')
    
    elapsed = time.time() - start_time
    total_files = len(os.listdir(directory))
    print(f"\n完成！共创建 {total_files} 个文件，总耗时 {elapsed:.2f}秒")
    print(f"每个文件大小: 1 字节")
    print(f"测试目录: {directory}")
    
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
            "name": "混合冲突",
            "original_names": ["file1.txt", "file2.txt", "file3.txt", "file4.txt"],
            "new_names": ["output.txt", "output.txt", "output_1.txt", "final.txt"],
            "expected": ["output_1.txt", "output_2.txt", "output_1_1.txt", "final.txt"]
        },
        {
            "name": "原始序号优先级测试",
            "original_names": ["a.txt", "b.txt", "c.txt"],
            "new_names": ["file.txt", "file_1.txt", "file.txt"],
            "expected": ["file_1.txt", "file_1_1.txt", "file_2.txt"]
        }
    ]
    
    all_passed = True
    
    for test_case in test_cases:
        print(f"\n测试用例: {test_case['name']}")
        print(f"  原始文件名: {test_case['original_names']}")
        print(f"  期望结果: {test_case['expected']}")
        
        resolved = ConflictResolver.resolve_all(
            test_case['original_names'],
            test_case['new_names']
        )
        
        print(f"  实际结果: {resolved}")
        
        if resolved == test_case['expected']:
            print("  ✓ 通过")
        else:
            print("  ✗ 失败")
            all_passed = False
    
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
        
        new_names = [f"result_{i % 100}.txt" for i in range(file_count)]
        resolved = []
        for idx in range(file_count):
            resolved_name = ConflictResolver.resolve(files[idx], new_names, idx)
            resolved.append(resolved_name)
        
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
