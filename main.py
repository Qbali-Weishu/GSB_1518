import sys
import os
import re
from pathlib import Path
from datetime import datetime
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QFileDialog, QListWidget, QListWidgetItem, QLabel, QPushButton,
    QSpinBox, QLineEdit, QCheckBox, QGroupBox, QSplitter, QMessageBox,
    QComboBox, QTabWidget, QScrollArea
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QColor
from qfluentwidgets import (
    setTheme, Theme, PushButton, LineEdit, SpinBox, CheckBox,
    ComboBox, TabWidget, StrongBodyLabel, CaptionLabel, SubtitleLabel,
    InfoBar, InfoBarPosition, ListWidget, SimpleCardWidget, CardWidget
)
from PIL import Image
from PIL.ExifTags import TAGS
import mutagen


class RenameRule:
    def apply(self, filename, index, total_count, file_path=None):
        raise NotImplementedError


class RegexReplaceRule(RenameRule):
    def __init__(self, pattern, replacement, case_sensitive=True):
        self.pattern = pattern
        self.replacement = replacement
        self.flags = 0 if case_sensitive else re.IGNORECASE
    
    def apply(self, filename, index, total_count, file_path=None):
        name, ext = os.path.splitext(filename)
        try:
            new_name = re.sub(self.pattern, self.replacement, name, flags=self.flags)
            return new_name + ext
        except re.error:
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
    def __init__(self, source_type, format_str=None):
        self.source_type = source_type
        self.format_str = format_str or "{date}_{original}"
    
    def _get_exif_date(self, file_path):
        try:
            with Image.open(file_path) as img:
                exif_data = img._getexif()
                if exif_data:
                    for tag_id, value in exif_data.items():
                        tag = TAGS.get(tag_id, tag_id)
                        if tag in ['DateTimeOriginal', 'DateTimeDigitized', 'DateTime']:
                            try:
                                dt = datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
                                return dt.strftime("%Y%m%d")
                            except:
                                pass
        except:
            pass
        return None
    
    def _get_audio_metadata(self, file_path):
        try:
            audio = mutagen.File(file_path)
            if audio:
                if hasattr(audio, 'tags'):
                    tags = audio.tags
                    if tags:
                        if 'TIT2' in tags:
                            return str(tags['TIT2'])
                        if 'title' in tags:
                            return str(tags['title'][0] if hasattr(tags['title'], '__getitem__') else tags['title'])
        except:
            pass
        return None
    
    def apply(self, filename, index, total_count, file_path=None):
        if not file_path:
            return filename
        
        name, ext = os.path.splitext(filename)
        metadata_value = None
        
        if self.source_type == 'photo_date':
            metadata_value = self._get_exif_date(file_path)
        elif self.source_type == 'music_title':
            metadata_value = self._get_audio_metadata(file_path)
        
        if metadata_value:
            return self.format_str.format(date=metadata_value, title=metadata_value, original=name) + ext
        return filename


class ConflictResolver:
    @staticmethod
    def resolve_all(original_names, new_names):
        """
        批量处理所有文件名冲突
        
        Args:
            original_names: 原始文件名列表
            new_names: 初步转换后的新文件名列表
            
        Returns:
            解决冲突后的最终文件名列表
        """
        from collections import defaultdict
        
        name_counts = defaultdict(int)
        for name in new_names:
            name_counts[name] += 1
        
        used_names = set()
        counters = defaultdict(int)
        result = []
        
        for idx, (original, new_name) in enumerate(zip(original_names, new_names)):
            if name_counts[new_name] <= 1 and new_name not in used_names:
                result.append(new_name)
                used_names.add(new_name)
            else:
                name, ext = os.path.splitext(new_name)
                while True:
                    counters[new_name] += 1
                    candidate = f"{name}_{counters[new_name]}{ext}"
                    if candidate not in used_names:
                        result.append(candidate)
                        used_names.add(candidate)
                        break
        
        return result
    
    @staticmethod
    def resolve(original_name, new_names, current_index):
        """
        单个文件冲突处理（保留旧接口兼容）
        注意：此方法仅用于单个文件处理，不处理跨文件的序号分配
        """
        if new_names.count(new_names[current_index]) <= 1:
            return new_names[current_index]
        
        name, ext = os.path.splitext(new_names[current_index])
        counter = 1
        while True:
            candidate = f"{name}_{counter}{ext}"
            if candidate not in new_names:
                return candidate
            counter += 1


class PreviewWorker(QThread):
    progress = pyqtSignal(int, int)
    finished = pyqtSignal(list)
    
    def __init__(self, files, rules, directory):
        super().__init__()
        self.files = files
        self.rules = rules
        self.directory = directory
    
    def run(self):
        preview_results = []
        total = len(self.files)
        
        for idx, filename in enumerate(self.files):
            new_name = filename
            file_path = os.path.join(self.directory, filename)
            
            for rule in self.rules:
                new_name = rule.apply(new_name, idx, total, file_path)
            
            preview_results.append((filename, new_name))
            
            if idx % 100 == 0:
                self.progress.emit(idx, total)
        
        self.progress.emit(total, total)
        self.finished.emit(preview_results)


class RenameWorker(QThread):
    progress = pyqtSignal(int, int)
    finished = pyqtSignal(bool, str)
    
    def __init__(self, directory, rename_pairs):
        super().__init__()
        self.directory = directory
        self.rename_pairs = rename_pairs
    
    def run(self):
        try:
            temp_names = []
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            
            for i, (old_name, new_name) in enumerate(self.rename_pairs):
                temp_name = f"__temp_{timestamp}_{i}_{old_name}"
                old_path = os.path.join(self.directory, old_name)
                temp_path = os.path.join(self.directory, temp_name)
                os.rename(old_path, temp_path)
                temp_names.append((temp_path, os.path.join(self.directory, new_name)))
                self.progress.emit(i + 1, len(self.rename_pairs) * 2)
            
            for i, (temp_path, new_path) in enumerate(temp_names):
                os.rename(temp_path, new_path)
                self.progress.emit(len(self.rename_pairs) + i + 1, len(self.rename_pairs) * 2)
            
            self.finished.emit(True, f"成功重命名 {len(self.rename_pairs)} 个文件")
        except Exception as e:
            self.finished.emit(False, f"重命名失败: {str(e)}")


class FileRenameTool(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("文件批量重命名工具")
        self.setMinimumSize(1200, 800)
        self.resize(1400, 900)
        
        self.directory = None
        self.files = []
        self.preview_results = []
        self.active_rules = []
        self.preview_worker = None
        self.rename_worker = None
        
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
        self.regex_pattern.textChanged.connect(self.on_rule_changed)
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
        self.metadata_format.setPlaceholderText("{date}, {title}, {original}")
        self.metadata_format.textChanged.connect(self.on_rule_changed)
        format_layout.addWidget(self.metadata_format, 1)
        
        metadata_group_layout.addLayout(format_layout)
        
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
            self.load_files()
    
    def load_files(self):
        self.files = []
        if self.directory:
            for item in os.listdir(self.directory):
                item_path = os.path.join(self.directory, item)
                if os.path.isfile(item_path):
                    self.files.append(item)
        
        self.original_list.clear()
        self.preview_list.clear()
        
        for filename in self.files:
            self.original_list.addItem(filename)
            self.preview_list.addItem(filename)
        
        self.file_count_label.setText(f"已选择 {len(self.files)} 个文件")
        self.refresh_preview_btn.setEnabled(len(self.files) > 0)
        
        if self.files:
            self.refresh_preview()
    
    def on_rule_changed(self):
        if self.files:
            self.refresh_preview()
    
    def build_rules(self):
        rules = []
        
        if self.regex_enabled.isChecked():
            pattern = self.regex_pattern.text()
            if pattern:
                try:
                    re.compile(pattern)
                    rule = RegexReplaceRule(
                        pattern,
                        self.regex_replacement.text(),
                        self.regex_case_sensitive.isChecked()
                    )
                    rules.append(rule)
                except re.error:
                    pass
        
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
                format_str=self.metadata_format.text()
            )
            rules.append(rule)
        
        return rules
    
    def refresh_preview(self):
        if not self.files or not self.directory:
            return
        
        rules = self.build_rules()
        self.active_rules = rules
        
        if self.preview_worker and self.preview_worker.isRunning():
            self.preview_worker.terminate()
        
        self.preview_worker = PreviewWorker(self.files, rules, self.directory)
        self.preview_worker.progress.connect(self.on_preview_progress)
        self.preview_worker.finished.connect(self.on_preview_finished)
        self.preview_worker.start()
    
    def on_preview_progress(self, current, total):
        if total > 0:
            percent = (current / total) * 100
            self.file_count_label.setText(f"正在预览... {current}/{total} ({percent:.1f}%)")
    
    def on_preview_finished(self, results):
        self.preview_results = results
        
        raw_old_names = [old_name for old_name, _ in results]
        raw_new_names = [new_name for _, new_name in results]
        
        resolved_names = ConflictResolver.resolve_all(raw_old_names, raw_new_names)
        
        resolved_results = []
        for idx, (old_name, _) in enumerate(results):
            resolved_results.append((old_name, resolved_names[idx]))
        
        self.preview_results = resolved_results
        
        self.preview_list.clear()
        
        from collections import defaultdict
        name_counts = defaultdict(int)
        for name in raw_new_names:
            name_counts[name] += 1
        
        conflict_count = 0
        for idx, (old_name, new_name) in enumerate(self.preview_results):
            item = QListWidgetItem(new_name)
            if old_name != new_name:
                item.setForeground(QColor(0, 120, 215))
            if name_counts[raw_new_names[idx]] > 1:
                item.setBackground(QColor(255, 240, 240))
                conflict_count += 1
            self.preview_list.addItem(item)
        
        self.file_count_label.setText(
            f"已选择 {len(self.files)} 个文件 | 检测到 {conflict_count} 个冲突已自动解决"
        )
        
        self.execute_btn.setEnabled(len(self.files) > 0)
    
    def execute_rename(self):
        if not self.preview_results:
            return
        
        reply = QMessageBox.question(
            self, "确认重命名",
            f"确定要重命名 {len(self.preview_results)} 个文件吗？\n此操作不可撤销。",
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
            self.rename_worker.terminate()
        
        self.rename_worker = RenameWorker(self.directory, rename_pairs)
        self.rename_worker.progress.connect(self.on_rename_progress)
        self.rename_worker.finished.connect(self.on_rename_finished)
        self.rename_worker.start()
        
        self.execute_btn.setEnabled(False)
    
    def on_rename_progress(self, current, total):
        if total > 0:
            percent = (current / total) * 100
            self.file_count_label.setText(f"正在重命名... {current}/{total} ({percent:.1f}%)")
    
    def on_rename_finished(self, success, message):
        self.execute_btn.setEnabled(True)
        
        if success:
            InfoBar.success(
                title="成功",
                content=message,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self
            )
            self.load_files()
        else:
            InfoBar.error(
                title="错误",
                content=message,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=5000,
                parent=self
            )


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    
    window = FileRenameTool()
    window.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
