#!/usr/bin/env python3
"""
独立的测试文件创建脚本
创建一万个各种类型的1字节大小的测试文件
"""

import os
import sys
import time
import argparse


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
            filename = f"conflict_file.txt"
            filepath = os.path.join(directory, f"{filename[:-4]}_{i:02d}{filename[-4:]}")
            with open(filepath, 'wb') as f:
                f.write(b'x')
        
        for i in range(5):
            filename = f"same_name.jpg"
            filepath = os.path.join(directory, f"same_name_{i:02d}.jpg")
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


def main():
    parser = argparse.ArgumentParser(
        description='创建测试文件脚本 - 生成一万个各种类型的1字节测试文件'
    )
    parser.add_argument(
        '--dir', '-d',
        type=str,
        default='./test_files',
        help='目标目录 (默认: ./test_files)'
    )
    parser.add_argument(
        '--count', '-c',
        type=int,
        default=10000,
        help='文件数量 (默认: 10000)'
    )
    parser.add_argument(
        '--no-conflicts',
        action='store_true',
        help='不创建冲突测试文件'
    )
    
    args = parser.parse_args()
    
    print("="*60)
    print("文件批量重命名工具 - 测试文件创建器")
    print("="*60)
    print(f"  目标目录: {args.dir}")
    print(f"  文件数量: {args.count}")
    print(f"  创建冲突文件: {'否' if args.no_conflicts else '是'}")
    
    create_test_files(
        args.dir,
        args.count,
        not args.no_conflicts
    )


if __name__ == "__main__":
    main()
