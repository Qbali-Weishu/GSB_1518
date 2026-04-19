import sys
import os
import re
import threading
import json
import tempfile
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QFileDialog, QListWidget, QListWidgetItem, QLabel, QPushButton,
    QSpinBox, QLineEdit, QCheckBox, QGroupBox, QSplitter, QMessageBox,
    QComboBox, QTabWidget, QScrollArea, QTextEdit
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QMutex
from PyQt5.QtGui import QColor
from qfluentwidgets import (
    setTheme, Theme, PushButton, LineEdit, SpinBox, CheckBox,
    ComboBox, TabWidget, StrongBodyLabel, CaptionLabel, SubtitleLabel,
    InfoBar, InfoBarPosition, ListWidget, SimpleCardWidget, CardWidget
)
from PIL import Image
from PIL.ExifTags import TAGS
import mutagen


class MetadataCache:
    """元数据缓存管理器"""
    
    def __init__(self):
        self._cache = {}
        self._cache_dir = None
        self._lock = threading.Lock()
    
    def set_directory(self, directory):
        """设置当前目录，目录变化时清空缓存"""
        with self._lock:
            if self._cache_dir != directory:
                self._cache_dir = directory
                self._cache.clear()
    
    def get(self, filepath):
        """获取缓存的元数据"""
        with self._lock:
            return self._cache.get(filepath)
    
    def set(self, filepath, metadata):
        """设置元数据到缓存"""
        with self._lock:
            self._cache[filepath] = metadata
    
    def clear(self):
        """清空缓存"""
        with self._lock:
            self._cache.clear()


class RenameRule:
    def apply(self, filename, index, total_count, file_path=None):
        raise NotImplementedError


class RegexReplaceRule(RenameRule):
    def __init__(self, pattern, replacement, case_sensitive=True):
        self.pattern = pattern
        self.replacement = replacement
        self.flags = 0 if case_sensitive else re.IGNORECASE
        self._is_valid = True
        self._error_message = None
        
        try:
            re.compile(pattern)
        except re.error as e:
            self._is_valid = False
            self._error_message = str(e)
    
    def is_valid(self):
        return self._is_valid
    
    def get_error(self):
        return self._error_message
    
    def apply(self, filename, index, total_count, file_path=None):
        if not self._is_valid:
            return filename
        
        name, ext = os.path.splitext(filename)
        try:
            new_name = re.sub(self.pattern, self.replacement, name, flags=self.flags)
            return new_name + ext
        except Exception:
            return filename


class IncrementalNumberRule(RenameRule):
    def __init__(self, start=1, padding=3, position='suffix', separator='_'):
        self.start = start
        self.padding = padding
        self.position = position
        self.separator = separator
    
    def apply(self, filename, index, total_count, file_path=None):
        name, ext = os.path.splitext(filename)
        number = str(self.start + index).zfill(self.padding)
        if self.position == 'suffix':
            return f"{name}{self.separator}{number}{ext}"
        elif self.position == 'prefix':
            return f"{number}{self.separator}{name}{ext}"
        else:
            return f"{name}{self.separator}{number}{ext}"


class MetadataRule(RenameRule):
    def __init__(self, source_type, format_str=None, cache=None):
        self.source_type = source_type
        self.format_str = format_str or "{date}_{original}"
        self._cache = cache or MetadataCache()
    
    def _safe_format(self, template, **kwargs):
        """安全的字符串格式化，处理不存在的占位符"""
        class DefaultDict(dict):
            def __missing__(self, key):
                return f"{{{key}}}"
        
        return template.format_map(DefaultDict(**kwargs))
    
    def _get_exif_date(self, file_path, timeout=2):
        """带超时和缓存的 EXIF 日期读取"""
        if self._cache:
            cached = self._cache.get(file_path)
            if cached is not None:
                return cached.get('date')
        
        result = [None]
        
        def read_exif():
            try:
                with Image.open(file_path) as img:
                    exif_data = img._getexif()
                    if exif_data:
                        for tag_id, value in exif_data.items():
                            tag = TAGS.get(tag_id, tag_id)
                            if tag in ['DateTimeOriginal', 'DateTimeDigitized', 'DateTime']:
                                try:
                                    dt = datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
                                    result[0] = dt.strftime("%Y%m%d")
                                    return
                                except:
                                    pass
            except:
                pass
        
        thread = threading.Thread(target=read_exif)
        thread.daemon = True
        thread.start()
        thread.join(timeout)
        
        if self._cache and result[0] is not None:
            self._cache.set(file_path, {'date': result[0], 'title': None})
        
        return result[0]
    
    def _get_audio_metadata(self, file_path, timeout=2):
        """带超时和缓存的音频元数据读取"""
        if self._cache:
            cached = self._cache.get(file_path)
            if cached is not None:
                return cached.get('title')
        
        result = [None]
        
        def read_audio():
            try:
                audio = mutagen.File(file_path)
                if audio:
                    if hasattr(audio, 'tags'):
                        tags = audio.tags
                        if tags:
                            if 'TIT2' in tags:
                                result[0] = str(tags['TIT2'])
                                return
                            if 'title' in tags:
                                result[0] = str(tags['title'][0] if hasattr(tags['title'], '__getitem__') else tags['title'])
                                return
            except:
                pass
        
        thread = threading.Thread(target=read_audio)
        thread.daemon = True
        thread.start()
        thread.join(timeout)
        
        if self._cache and result[0] is not None:
            self._cache.set(file_path, {'date': None, 'title': result[0]})
        
        return result[0]
    
    def apply(self, filename, index, total_count, file_path=None):
        if not file_path:
            return filename
        
        name, ext = os.path.splitext(filename)
        metadata_value = None
        
        if self.source_type == 'photo_date':
            metadata_value = self._get_exif_date(file_path)
        elif self.source_type == 'music_title':
            metadata_value = self._get_audio_metadata(file_path)
        
        date_value = metadata_value if self.source_type == 'photo_date' else ""
        title_value = metadata_value if self.source_type == 'music_title' else ""
        
        try:
            formatted = self._safe_format(
                self.format_str,
                date=date_value or "",
                title=title_value or "",
                original=name
            )
            return formatted + ext
        except Exception:
            return filename


class ConflictResolver:
    """
    冲突解决器 - 最终版
    
    核心原则：
    1. 原始转换结果具有最高优先级
    2. 不冲突的名字（在列表内和磁盘上都唯一）保持不变
    3. 冲突时编号，但跳过已占用的名字
    4. 检查磁盘上已存在的文件，但排除原始文件列表（因为它们会被重命名）
    
    关键修正：
    - 原始文件列表中的文件会被重命名，它们不会保持原名
    - 所以不应该把原始文件列表中的文件当成"磁盘已存在"的冲突
    - 真正的磁盘冲突 = 磁盘上所有文件 - 原始文件列表
    """
    
    @staticmethod
    def get_external_disk_files(directory, original_files_set):
        """
        获取目标目录中除了原始文件列表之外的所有文件
        因为原始文件会被重命名，它们不应该被视为冲突
        
        Args:
            directory: 目标目录
            original_files_set: 原始文件名集合（这些会被重命名）
            
        Returns:
            真正可能冲突的外部文件集合
        """
        external_files = set()
        try:
            if directory and os.path.exists(directory):
                for item in os.listdir(directory):
                    if os.path.isfile(os.path.join(directory, item)):
                        if item not in original_files_set:
                            external_files.add(item)
        except:
            pass
        return external_files
    
    @staticmethod
    def resolve_all(original_names, new_names, directory=None):
        """
        批量处理所有文件名冲突
        
        Args:
            original_names: 原始文件名列表
            new_names: 初步转换后的新文件名列表
            directory: 目标目录（用于检查磁盘文件）
            
        Returns:
            (最终文件名列表, 冲突信息列表)
        """
        name_counts = defaultdict(int)
        for name in new_names:
            name_counts[name] += 1
        
        original_files_set = set(original_names)
        external_disk_files = ConflictResolver.get_external_disk_files(directory, original_files_set)
        
        used_names = set()
        result = [None] * len(new_names)
        conflict_info = [None] * len(new_names)
        
        for idx, (original, new_name) in enumerate(zip(original_names, new_names)):
            is_unique_in_list = name_counts[new_name] <= 1
            is_unique_on_disk = new_name not in external_disk_files
            
            if is_unique_in_list and (is_unique_on_disk or directory is None):
                result[idx] = new_name
                used_names.add(new_name)
                conflict_info[idx] = {
                    'index': idx,
                    'original_name': original,
                    'raw_new_name': new_name,
                    'final_name': new_name,
                    'was_conflict': False,
                    'was_modified': False,
                    'reason': '无冲突，保持原名'
                }
        
        for idx, (original, new_name) in enumerate(zip(original_names, new_names)):
            if result[idx] is not None:
                continue
            
            is_unique_in_list = name_counts[new_name] <= 1
            is_unique_on_disk = new_name not in external_disk_files
            
            if is_unique_in_list and new_name not in used_names:
                if is_unique_on_disk or directory is None:
                    result[idx] = new_name
                    used_names.add(new_name)
                    conflict_info[idx] = {
                        'index': idx,
                        'original_name': original,
                        'raw_new_name': new_name,
                        'final_name': new_name,
                        'was_conflict': False,
                        'was_modified': False,
                        'reason': '无冲突'
                    }
                    continue
            
            name_part, ext = os.path.splitext(new_name)
            counter = 0
            final_name = None
            reason = None
            
            if not is_unique_in_list:
                reason = f"列表内有 {name_counts[new_name]} 个文件同名"
            elif new_name in external_disk_files:
                reason = "磁盘上已存在同名文件（外部文件）"
            elif new_name in used_names:
                reason = "已被其他文件占用"
            
            while True:
                counter += 1
                candidate = f"{name_part}_{counter}{ext}"
                
                candidate_unique_on_disk = candidate not in external_disk_files
                candidate_not_used = candidate not in used_names
                
                if candidate_unique_on_disk and candidate_not_used:
                    final_name = candidate
                    used_names.add(final_name)
                    break
                
                if counter > 10000:
                    final_name = f"{name_part}_{datetime.now().strftime('%Y%m%d%H%M%S')}{ext}"
                    used_names.add(final_name)
                    break
            
            result[idx] = final_name
            conflict_info[idx] = {
                'index': idx,
                'original_name': original,
                'raw_new_name': new_name,
                'final_name': final_name,
                'was_conflict': True,
                'was_modified': True,
                'reason': reason
            }
        
        for idx in range(len(new_names)):
            if conflict_info[idx] is None:
                conflict_info[idx] = {
                    'index': idx,
                    'original_name': original_names[idx],
                    'raw_new_name': new_names[idx],
                    'final_name': result[idx],
                    'was_conflict': False,
                    'was_modified': result[idx] != new_names[idx],
                    'reason': '处理完成'
                }
        
        return result, conflict_info


class RollbackManager:
    """回滚管理器"""
    
    def __init__(self, log_dir=None):
        self.log_dir = log_dir or tempfile.gettempdir()
        self.operation_log = []
        self.log_file = None
    
    def start_session(self):
        """开始新的重命名会话"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_file = os.path.join(self.log_dir, f"rename_rollback_{timestamp}.log")
        self.operation_log = []
    
    def log_rename(self, old_path, new_path):
        """记录重命名操作"""
        entry = {
            'timestamp': datetime.now().isoformat(),
            'operation': 'rename',
            'old_path': old_path,
            'new_path': new_path
        }
        self.operation_log.append(entry)
        self._append_to_log_file(entry)
    
    def _append_to_log_file(self, entry):
        """追加到日志文件"""
        try:
            if self.log_file:
                with open(self.log_file, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + '\n')
        except:
            pass
    
    def get_log_file(self):
        """获取日志文件路径"""
        return self.log_file
    
    def get_operations(self):
        """获取所有操作记录"""
        return self.operation_log.copy()
    
    def rollback(self):
        """执行回滚"""
        rollback_results = []
        errors = []
        
        for entry in reversed(self.operation_log):
            if entry['operation'] == 'rename':
                old_path = entry['new_path']
                new_path = entry['old_path']
                
                try:
                    if os.path.exists(old_path):
                        os.rename(old_path, new_path)
                        rollback_results.append({
                            'success': True,
                            'from': old_path,
                            'to': new_path
                        })
                    else:
                        rollback_results.append({
                            'success': False,
                            'from': old_path,
                            'to': new_path,
                            'error': '源文件不存在'
                        })
                        errors.append(f"源文件不存在: {old_path}")
                except Exception as e:
                    rollback_results.append({
                        'success': False,
                        'from': old_path,
                        'to': new_path,
                        'error': str(e)
                    })
                    errors.append(f"回滚失败: {old_path} -> {new_path}: {e}")
        
        return rollback_results, errors


class PreviewWorker(QThread):
    progress = pyqtSignal(int, int)
    finished = pyqtSignal(list, list)
    error = pyqtSignal(str)
    
    def __init__(self, files, rules, directory, metadata_cache=None):
        super().__init__()
        self.files = files
        self.rules = rules
        self.directory = directory
        self._metadata_cache = metadata_cache
        self._is_cancelled = False
        self.mutex = QMutex()
    
    def cancel(self):
        self.mutex.lock()
        self._is_cancelled = True
        self.mutex.unlock()
    
    def is_cancelled(self):
        self.mutex.lock()
        result = self._is_cancelled
        self.mutex.unlock()
        return result
    
    def run(self):
        preview_results = []
        total = len(self.files)
        
        for idx, filename in enumerate(self.files):
            if self.is_cancelled():
                return
            
            new_name = filename
            file_path = os.path.join(self.directory, filename)
            
            for rule in self.rules:
                if self.is_cancelled():
                    return
                new_name = rule.apply(new_name, idx, total, file_path)
            
            preview_results.append((filename, new_name))
            
            if idx % 100 == 0 or idx == total - 1:
                self.progress.emit(idx + 1, total)
        
        self.progress.emit(total, total)
        
        original_names = [old for old, _ in preview_results]
        raw_new_names = [new for _, new in preview_results]
        
        resolved_names, conflict_info = ConflictResolver.resolve_all(
            original_names, raw_new_names, self.directory
        )
        
        final_results = []
        for idx, (old_name, _) in enumerate(preview_results):
            final_results.append((old_name, resolved_names[idx]))
        
        self.finished.emit(final_results, conflict_info)


class RenameWorker(QThread):
    progress = pyqtSignal(int, int)
    finished = pyqtSignal(bool, str, str)
    rollback_complete = pyqtSignal(str)
    
    def __init__(self, directory, rename_pairs):
        super().__init__()
        self.directory = directory
        self.rename_pairs = rename_pairs
        self._is_cancelled = False
        self.mutex = QMutex()
        self.rollback_manager = RollbackManager()
    
    def cancel(self):
        self.mutex.lock()
        self._is_cancelled = True
        self.mutex.unlock()
    
    def is_cancelled(self):
        self.mutex.lock()
        result = self._is_cancelled
        self.mutex.unlock()
        return result
    
    def run(self):
        try:
            self.rollback_manager.start_session()
            
            temp_names = []
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            
            for i, (old_name, new_name) in enumerate(self.rename_pairs):
                if self.is_cancelled():
                    self._do_rollback()
                    log_file = self.rollback_manager.get_log_file()
                    self.finished.emit(False, "操作已取消，已回滚", log_file)
                    return
                
                old_path = os.path.join(self.directory, old_name)
                temp_name = f"__temp_{timestamp}_{i}_{old_name}"
                temp_path = os.path.join(self.directory, temp_name)
                
                try:
                    os.rename(old_path, temp_path)
                    self.rollback_manager.log_rename(old_path, temp_path)
                    temp_names.append((temp_path, os.path.join(self.directory, new_name)))
                except Exception as e:
                    self._do_rollback()
                    log_file = self.rollback_manager.get_log_file()
                    self.finished.emit(False, f"重命名失败: {str(e)}", log_file)
                    return
                
                self.progress.emit(i + 1, len(self.rename_pairs) * 2)
            
            for i, (temp_path, new_path) in enumerate(temp_names):
                if self.is_cancelled():
                    self._do_rollback()
                    log_file = self.rollback_manager.get_log_file()
                    self.finished.emit(False, "操作已取消，已回滚", log_file)
                    return
                
                try:
                    os.rename(temp_path, new_path)
                    self.rollback_manager.log_rename(temp_path, new_path)
                except Exception as e:
                    self._do_rollback()
                    log_file = self.rollback_manager.get_log_file()
                    self.finished.emit(False, f"重命名失败: {str(e)}", log_file)
                    return
                
                self.progress.emit(len(self.rename_pairs) + i + 1, len(self.rename_pairs) * 2)
            
            log_file = self.rollback_manager.get_log_file()
            self.finished.emit(True, f"成功重命名 {len(self.rename_pairs)} 个文件", log_file)
            
        except Exception as e:
            self._do_rollback()
            log_file = self.rollback_manager.get_log_file()
            self.finished.emit(False, f"重命名失败: {str(e)}", log_file)
    
    def _do_rollback(self):
        """执行回滚"""
        results, errors = self.rollback_manager.rollback()
        
        if errors:
            log_file = self.rollback_manager.get_log_file()
            if log_file:
                self.rollback_complete.emit(f"回滚完成，日志文件: {log_file}\n错误: {'; '.join(errors)}")
            else:
                self.rollback_complete.emit(f"回滚完成\n错误: {'; '.join(errors)}")


class FileRenameTool(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("文件批量重命名工具")
        self.setMinimumSize(1200, 800)
        self.resize(1400, 900)
        
        self.directory = None
        self.files = []
        self.preview_results = []
        self.conflict_info = []
        self.active_rules = []
        self.preview_worker = None
        self.rename_worker = None
        self._metadata_cache = MetadataCache()
        self._last_regex_error = None
        
        self.init_ui()
    
    def init_ui(self):
        setTheme(Theme.AUTO)
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(20, 20, 20, 20)
        
        header_card = SimpleCardWidget()
        header_layout = QHBoxLayout(header_card)
        
        title_label = SubtitleLabel("文件批量重命名工具", self)
        header_layout.addWidget(title_label)
        header_layout.addStretch()
        
        self.select_folder_btn = PushButton("选择文件夹", self)
        self.select_folder_btn.clicked.connect(self.select_folder)
        header_layout.addWidget(self.select_folder_btn)
        
        main_layout.addWidget(header_card)
        
        content_splitter = QSplitter(Qt.Vertical)
        
        preview_card = SimpleCardWidget()
        preview_layout = QVBoxLayout(preview_card)
        
        preview_header = QHBoxLayout()
        self.file_count_label = CaptionLabel("已选择 0 个文件", self)
        preview_header.addWidget(self.file_count_label)
        preview_header.addStretch()
        
        self.regex_error_label = CaptionLabel("", self)
        self.regex_error_label.setStyleSheet("color: red; font-weight: bold;")
        preview_header.addWidget(self.regex_error_label)
        preview_header.addSpacing(20)
        
        self.refresh_preview_btn = PushButton("刷新预览", self)
        self.refresh_preview_btn.clicked.connect(self.refresh_preview)
        self.refresh_preview_btn.setEnabled(False)
        preview_header.addWidget(self.refresh_preview_btn)
        preview_layout.addLayout(preview_header)
        
        file_splitter = QSplitter(Qt.Horizontal)
        
        original_widget = QWidget()
        original_layout = QVBoxLayout(original_widget)
        original_layout.setContentsMargins(0, 0, 0, 0)
        
        original_label = StrongBodyLabel("原始文件名", self)
        original_layout.addWidget(original_label)
        
        self.original_list = ListWidget(self)
        self.original_list.setSelectionMode(QListWidget.ExtendedSelection)
        original_layout.addWidget(self.original_list)
        
        file_splitter.addWidget(original_widget)
        
        preview_widget = QWidget()
        preview_layout_inner = QVBoxLayout(preview_widget)
        preview_layout_inner.setContentsMargins(0, 0, 0, 0)
        
        preview_label = StrongBodyLabel("预览新文件名", self)
        preview_layout_inner.addWidget(preview_label)
        
        self.preview_list = ListWidget(self)
        self.preview_list.setSelectionMode(QListWidget.ExtendedSelection)
        preview_layout_inner.addWidget(self.preview_list)
        
        file_splitter.addWidget(preview_widget)
        file_splitter.setSizes([400, 400])
        
        preview_layout.addWidget(file_splitter)
        content_splitter.addWidget(preview_card)
        
        rules_card = SimpleCardWidget()
        rules_layout = QVBoxLayout(rules_card)
        
        rules_label = StrongBodyLabel("重命名规则", self)
        rules_layout.addWidget(rules_label)
        
        self.tab_widget = TabWidget(self)
        
        regex_tab = QWidget()
        regex_layout = QVBoxLayout(regex_tab)
        regex_layout.setSpacing(15)
        
        regex_group = CardWidget()
        regex_group_layout = QVBoxLayout(regex_group)
        regex_group_layout.setSpacing(10)
        
        regex_header = QHBoxLayout()
        regex_header.addWidget(StrongBodyLabel("正则表达式替换", self))
        regex_header.addStretch()
        self.regex_enabled = CheckBox("启用", self)
        self.regex_enabled.setChecked(False)
        self.regex_enabled.stateChanged.connect(self.on_rule_changed)
        regex_header.addWidget(self.regex_enabled)
        regex_group_layout.addLayout(regex_header)
        
        pattern_layout = QHBoxLayout()
        pattern_layout.addWidget(QLabel("查找模式:"))
        self.regex_pattern = LineEdit(self)
        self.regex_pattern.setPlaceholderText("例如: (\\d+) 或 img_(\\d+)")
        self.regex_pattern.textChanged.connect(self.on_regex_pattern_changed)
        pattern_layout.addWidget(self.regex_pattern, 1)
        self.regex_case_sensitive = CheckBox("区分大小写", self)
        self.regex_case_sensitive.setChecked(True)
        self.regex_case_sensitive.stateChanged.connect(self.on_rule_changed)
        pattern_layout.addWidget(self.regex_case_sensitive)
        regex_group_layout.addLayout(pattern_layout)
        
        replace_layout = QHBoxLayout()
        replace_layout.addWidget(QLabel("替换为:  "))
        self.regex_replacement = LineEdit(self)
        self.regex_replacement.setPlaceholderText("例如: photo_\\1 或 new_\\g<0>")
        self.regex_replacement.textChanged.connect(self.on_rule_changed)
        replace_layout.addWidget(self.regex_replacement, 1)
        regex_group_layout.addLayout(replace_layout)
        
        regex_layout.addWidget(regex_group)
        regex_layout.addStretch()
        
        self.tab_widget.addTab(regex_tab, "正则替换")
        
        number_tab = QWidget()
        number_layout = QVBoxLayout(number_tab)
        number_layout.setSpacing(15)
        
        number_group = CardWidget()
        number_group_layout = QVBoxLayout(number_group)
        number_group_layout.setSpacing(10)
        
        number_header = QHBoxLayout()
        number_header.addWidget(StrongBodyLabel("递增序号", self))
        number_header.addStretch()
        self.number_enabled = CheckBox("启用", self)
        self.number_enabled.setChecked(False)
        self.number_enabled.stateChanged.connect(self.on_rule_changed)
        number_header.addWidget(self.number_enabled)
        number_group_layout.addLayout(number_header)
        
        start_layout = QHBoxLayout()
        start_layout.addWidget(QLabel("起始序号:"))
        self.number_start = SpinBox(self)
        self.number_start.setRange(0, 999999)
        self.number_start.setValue(1)
        self.number_start.valueChanged.connect(self.on_rule_changed)
        start_layout.addWidget(self.number_start)
        start_layout.addSpacing(30)
        
        start_layout.addWidget(QLabel("补零位数:"))
        self.number_padding = SpinBox(self)
        self.number_padding.setRange(1, 10)
        self.number_padding.setValue(3)
        self.number_padding.valueChanged.connect(self.on_rule_changed)
        start_layout.addWidget(self.number_padding)
        start_layout.addSpacing(30)
        
        start_layout.addWidget(QLabel("位置:"))
        self.number_position = ComboBox(self)
        self.number_position.addItems(["后缀", "前缀"])
        self.number_position.currentTextChanged.connect(self.on_rule_changed)
        start_layout.addWidget(self.number_position)
        start_layout.addStretch()
        
        number_group_layout.addLayout(start_layout)
        
        separator_layout = QHBoxLayout()
        separator_layout.addWidget(QLabel("分隔符:"))
        self.number_separator = LineEdit(self)
        self.number_separator.setText("_")
        self.number_separator.setMaximumWidth(100)
        self.number_separator.textChanged.connect(self.on_rule_changed)
        separator_layout.addWidget(self.number_separator)
        separator_layout.addStretch()
        
        number_group_layout.addLayout(separator_layout)
        
        number_layout.addWidget(number_group)
        number_layout.addStretch()
        
        self.tab_widget.addTab(number_tab, "递增序号")
        
        metadata_tab = QWidget()
        metadata_layout = QVBoxLayout(metadata_tab)
        metadata_layout.setSpacing(15)
        
        metadata_group = CardWidget()
        metadata_group_layout = QVBoxLayout(metadata_group)
        metadata_group_layout.setSpacing(10)
        
        metadata_header = QHBoxLayout()
        metadata_header.addWidget(StrongBodyLabel("媒体元数据", self))
        metadata_header.addStretch()
        self.metadata_enabled = CheckBox("启用", self)
        self.metadata_enabled.setChecked(False)
        self.metadata_enabled.stateChanged.connect(self.on_rule_changed)
        metadata_header.addWidget(self.metadata_enabled)
        metadata_group_layout.addLayout(metadata_header)
        
        source_layout = QHBoxLayout()
        source_layout.addWidget(QLabel("数据来源:"))
        self.metadata_source = ComboBox(self)
        self.metadata_source.addItems(["照片拍摄日期", "音乐标题"])
        self.metadata_source.currentTextChanged.connect(self.on_rule_changed)
        source_layout.addWidget(self.metadata_source)
        source_layout.addStretch()
        
        metadata_group_layout.addLayout(source_layout)
        
        format_layout = QHBoxLayout()
        format_layout.addWidget(QLabel("格式模板:"))
        self.metadata_format = LineEdit(self)
        self.metadata_format.setText("{date}_{original}")
        self.metadata_format.setPlaceholderText("{date}, {title}, {original} - 可同时使用多个")
        self.metadata_format.textChanged.connect(self.on_rule_changed)
        format_layout.addWidget(self.metadata_format, 1)
        
        format_help = CaptionLabel("提示: {date}=拍摄日期, {title}=音乐标题, {original}=原始文件名 (未知占位符保持原样)", self)
        format_help.setStyleSheet("color: #666;")
        metadata_group_layout.addLayout(format_layout)
        metadata_group_layout.addWidget(format_help)
        
        metadata_layout.addWidget(metadata_group)
        metadata_layout.addStretch()
        
        self.tab_widget.addTab(metadata_tab, "媒体元数据")
        
        rules_layout.addWidget(self.tab_widget)
        content_splitter.addWidget(rules_card)
        content_splitter.setSizes([400, 350])
        
        main_layout.addWidget(content_splitter)
        
        action_card = SimpleCardWidget()
        action_layout = QHBoxLayout(action_card)
        
        action_layout.addStretch()
        
        self.execute_btn = PushButton("执行重命名", self)
        self.execute_btn.clicked.connect(self.execute_rename)
        self.execute_btn.setEnabled(False)
        action_layout.addWidget(self.execute_btn)
        
        main_layout.addWidget(action_card)
    
    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择文件夹", "")
        if folder:
            self.directory = folder
            self._metadata_cache.set_directory(folder)
            self.load_files()
    
    def load_files(self):
        self.files = []
        if self.directory:
            try:
                for item in os.listdir(self.directory):
                    item_path = os.path.join(self.directory, item)
                    if os.path.isfile(item_path):
                        self.files.append(item)
            except Exception as e:
                InfoBar.error(
                    title="错误",
                    content=f"无法读取目录: {str(e)}",
                    orient=Qt.Horizontal,
                    isClosable=True,
                    position=InfoBarPosition.TOP,
                    duration=5000,
                    parent=self
                )
                return
        
        self.original_list.clear()
        self.preview_list.clear()
        
        for filename in self.files:
            self.original_list.addItem(filename)
            self.preview_list.addItem(filename)
        
        self.file_count_label.setText(f"已选择 {len(self.files)} 个文件")
        self.refresh_preview_btn.setEnabled(len(self.files) > 0)
        
        if self.files:
            self.refresh_preview()
    
    def on_regex_pattern_changed(self):
        """正则表达式改变时检查语法错误"""
        pattern = self.regex_pattern.text()
        
        if not pattern:
            self.regex_error_label.setText("")
            self._last_regex_error = None
            self.on_rule_changed()
            return
        
        try:
            re.compile(pattern)
            self.regex_error_label.setText("")
            self._last_regex_error = None
        except re.error as e:
            error_msg = f"正则表达式错误: {str(e)}"
            self.regex_error_label.setText(error_msg)
            self._last_regex_error = error_msg
            
            InfoBar.warning(
                title="正则表达式错误",
                content=str(e),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )
            return
        
        self.on_rule_changed()
    
    def on_rule_changed(self):
        if self.files:
            self.refresh_preview()
    
    def build_rules(self):
        rules = []
        
        if self.regex_enabled.isChecked():
            pattern = self.regex_pattern.text()
            if pattern:
                rule = RegexReplaceRule(
                    pattern,
                    self.regex_replacement.text(),
                    self.regex_case_sensitive.isChecked()
                )
                
                if not rule.is_valid():
                    InfoBar.error(
                        title="正则表达式无效",
                        content=f"错误: {rule.get_error()}\n该规则将被忽略",
                        orient=Qt.Horizontal,
                        isClosable=True,
                        position=InfoBarPosition.TOP,
                        duration=3000,
                        parent=self
                    )
                else:
                    rules.append(rule)
        
        if self.number_enabled.isChecked():
            position_map = {"后缀": "suffix", "前缀": "prefix"}
            rule = IncrementalNumberRule(
                start=self.number_start.value(),
                padding=self.number_padding.value(),
                position=position_map.get(self.number_position.currentText(), "suffix"),
                separator=self.number_separator.text()
            )
            rules.append(rule)
        
        if self.metadata_enabled.isChecked():
            source_map = {"照片拍摄日期": "photo_date", "音乐标题": "music_title"}
            rule = MetadataRule(
                source_type=source_map.get(self.metadata_source.currentText(), "photo_date"),
                format_str=self.metadata_format.text(),
                cache=self._metadata_cache
            )
            rules.append(rule)
        
        return rules
    
    def refresh_preview(self):
        if not self.files or not self.directory:
            return
        
        rules = self.build_rules()
        self.active_rules = rules
        
        if self.preview_worker and self.preview_worker.isRunning():
            self.preview_worker.cancel()
            self.preview_worker.wait()
        
        self.preview_worker = PreviewWorker(
            self.files, rules, self.directory, self._metadata_cache
        )
        self.preview_worker.progress.connect(self.on_preview_progress)
        self.preview_worker.finished.connect(self.on_preview_finished)
        self.preview_worker.start()
    
    def on_preview_progress(self, current, total):
        if total > 0:
            percent = (current / total) * 100
            self.file_count_label.setText(f"正在预览... {current}/{total} ({percent:.1f}%)")
    
    def on_preview_finished(self, results, conflict_info):
        self.preview_results = results
        self.conflict_info = conflict_info
        
        self.preview_list.clear()
        
        conflict_count = 0
        modified_count = 0
        
        for info in conflict_info:
            item = QListWidgetItem(info['final_name'])
            
            if info['was_modified']:
                item.setForeground(QColor(0, 120, 215))
                modified_count += 1
            
            if info['was_conflict']:
                item.setBackground(QColor(255, 240, 240))
                conflict_count += 1
            
            if info['reason']:
                item.setToolTip(info['reason'])
            
            self.preview_list.addItem(item)
        
        status_parts = [f"已选择 {len(self.files)} 个文件"]
        if modified_count > 0:
            status_parts.append(f"将修改 {modified_count} 个文件")
        if conflict_count > 0:
            status_parts.append(f"检测到 {conflict_count} 个冲突已自动解决")
        
        self.file_count_label.setText(" | ".join(status_parts))
        
        self.execute_btn.setEnabled(len(self.files) > 0)
    
    def execute_rename(self):
        if not self.preview_results:
            return
        
        conflicts_on_disk = []
        for info in self.conflict_info:
            if info['was_conflict'] and "磁盘上已存在" in (info.get('reason') or ''):
                conflicts_on_disk.append(info['raw_new_name'])
        
        if conflicts_on_disk:
            unique_conflicts = list(set(conflicts_on_disk))[:5]
            conflict_msg = f"检测到 {len(conflicts_on_disk)} 个文件与磁盘现有文件冲突:\n"
            conflict_msg += "\n".join(f"  - {name}" for name in unique_conflicts)
            if len(unique_conflicts) < len(conflicts_on_disk):
                conflict_msg += f"\n  ... 还有 {len(conflicts_on_disk) - len(unique_conflicts)} 个"
            conflict_msg += "\n\n这些文件将被自动重命名（追加序号）"
            
            reply = QMessageBox.question(
                self, "磁盘文件冲突",
                conflict_msg,
                QMessageBox.Ok | QMessageBox.Cancel,
                QMessageBox.Cancel
            )
            
            if reply != QMessageBox.Ok:
                return
        
        reply = QMessageBox.question(
            self, "确认重命名",
            f"确定要重命名文件吗？\n\n"
            f"总文件数: {len(self.preview_results)}\n"
            f"将修改: {sum(1 for info in self.conflict_info if info['was_modified'])} 个文件\n"
            f"冲突数: {sum(1 for info in self.conflict_info if info['was_conflict'])}\n\n"
            f"支持中途取消和自动回滚\n"
            f"操作日志将保存到临时文件",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
        
        rename_pairs = []
        for old_name, new_name in self.preview_results:
            if old_name != new_name:
                rename_pairs.append((old_name, new_name))
        
        if not rename_pairs:
            InfoBar.info(
                title="提示",
                content="没有需要重命名的文件",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
            return
        
        if self.rename_worker and self.rename_worker.isRunning():
            self.rename_worker.cancel()
            self.rename_worker.wait()
        
        self.rename_worker = RenameWorker(self.directory, rename_pairs)
        self.rename_worker.progress.connect(self.on_rename_progress)
        self.rename_worker.finished.connect(self.on_rename_finished)
        self.rename_worker.rollback_complete.connect(self.on_rollback_message)
        self.rename_worker.start()
        
        self.execute_btn.setEnabled(False)
        self.execute_btn.setText("取消操作")
        self.execute_btn.clicked.disconnect()
        self.execute_btn.clicked.connect(self.cancel_rename)
    
    def cancel_rename(self):
        if self.rename_worker and self.rename_worker.isRunning():
            self.rename_worker.cancel()
            InfoBar.info(
                title="正在取消",
                content="正在回滚已执行的操作...",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self
            )
    
    def on_rollback_message(self, message):
        """回滚消息处理"""
        InfoBar.warning(
            title="回滚完成",
            content=message,
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=10000,
            parent=self
        )
    
    def on_rename_progress(self, current, total):
        if total > 0:
            percent = (current / total) * 100
            self.file_count_label.setText(f"正在重命名... {current}/{total} ({percent:.1f}%)")
    
    def on_rename_finished(self, success, message, log_file):
        self.execute_btn.setEnabled(True)
        self.execute_btn.setText("执行重命名")
        self.execute_btn.clicked.disconnect()
        self.execute_btn.clicked.connect(self.execute_rename)
        
        if success:
            full_message = message
            if log_file:
                full_message += f"\n日志文件: {log_file}"
            
            InfoBar.success(
                title="成功",
                content=message,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )
            
            if log_file:
                print(f"操作日志: {log_file}")
            
            self.load_files()
        else:
            full_message = message
            if log_file:
                full_message += f"\n日志文件: {log_file}"
            
            InfoBar.error(
                title="错误",
                content=full_message,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=10000,
                parent=self
            )
            
            if log_file:
                print(f"操作日志: {log_file}")


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    
    window = FileRenameTool()
    window.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
