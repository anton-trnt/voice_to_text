"""
    python -m PyInstaller AudioTranscriber.spec
"""

# ВАЖНО: сначала импортируем torch и whisper
import torch

# Подавление сообщений PyTorch о C-стеке
os.environ["PYTORCH_NO_CUDA_MEMORY_CACHING"] = "1"
os.environ["TORCH_USE_CUDA_DSA"] = "0"

import whisper
import os
import sys
import json
import threading
import gc

# Затем импортируем PyQt6
from PyQt6.QtWidgets import (QApplication, QMainWindow, QFileDialog, QMessageBox, 
                             QProgressBar, QStatusBar)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QTextCursor, QTextCharFormat, QColor, QFont, QAction, QTextBlock
from PyQt6.uic import loadUi

# Затем VLC
import vlc

# Подавляем предупреждения
import warnings
warnings.filterwarnings("ignore")

class WorkerSignals(QObject):
    finished = pyqtSignal(object)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)

class RecognitionThread(threading.Thread):
    def __init__(self, audio_path, model_size):
        super().__init__()
        self.audio_path = audio_path
        self.model_size = model_size
        self.signals = WorkerSignals()

    def run(self):
        try:
            self.signals.progress.emit("Загрузка модели...")
            model = whisper.load_model(self.model_size)

            self.signals.progress.emit("Распознавание речи...")
            result = model.transcribe(
                self.audio_path,
                language="ru",
                fp16=False,
                verbose=False
            )

            del model
            gc.collect()
            self.signals.finished.emit(result)
        except Exception as e:
            self.signals.error.emit(str(e))

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        ui_path = os.path.join(os.path.dirname(__file__), "main_window.ui")
        if os.path.exists(ui_path):
            loadUi(ui_path, self)
        else:
            print(f"UI файл не найден: {ui_path}")
            sys.exit(1)

        # Переменные
        self.current_audio_path = None
        self.current_session_path = None
        self.default_folder = os.path.expanduser("~")
        self.segments = []
        self.is_playing_full = False
        self.is_playing_fragment = False
        self.current_fragment_start = 0
        self.current_fragment_end = 0
        self.seeking = False
        self._updating_text = False

        # VLC в тихом режиме
        self.instance = vlc.Instance("--quiet", "--no-xlib")
        self.player = self.instance.media_player_new()

        self.position_timer = QTimer()
        self.position_timer.timeout.connect(self.update_playback_position)

        # Прогресс‑бар
        self.progress_bar = QProgressBar()
        self.statusBar.addPermanentWidget(self.progress_bar)
        self.progress_bar.setVisible(False)
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(0)

        # Интерфейс
        self.textSplitter.setSizes([120, 1080])
        self.speedCombo.setCurrentText("1.0x")
        self.modelCombo.setCurrentText("medium")
        self.textEdit.setFont(QFont("Consolas", 10))

        self.volumeSlider.valueChanged.connect(self.change_volume)
        self.volumeSlider.setValue(70)

        self.timelineSlider.sliderPressed.connect(self.slider_pressed)
        self.timelineSlider.sliderReleased.connect(self.slider_released)

        self.setAcceptDrops(True)
        self.setup_connections()
        self.show()

    def setup_connections(self):
        self.openAudioButton.clicked.connect(self.open_audio_file)
        self.openSessionButton.clicked.connect(self.open_session)
        self.recognizeButton.clicked.connect(self.start_recognition)
        self.prevTimestampButton.clicked.connect(self.prev_timestamp)
        self.nextTimestampButton.clicked.connect(self.next_timestamp)
        self.playFullButton.clicked.connect(self.play_full)
        self.playTimestampButton.clicked.connect(self.play_fragment)
        self.saveSessionButton.clicked.connect(self.save_session)
        self.saveTextButton.clicked.connect(self.save_text_only)
        self.saveTimestampsButton.clicked.connect(self.save_text_with_timestamps)
        self.copyAllButton.clicked.connect(self.copy_all_text)

        self.speedCombo.currentTextChanged.connect(self.change_speed)
        self.timelineSlider.sliderMoved.connect(self.seek_audio)
        self.timeEdit.returnPressed.connect(self.seek_to_time)

        self.timestampsList.itemClicked.connect(self.on_timestamp_clicked)
        self.timestampsList.itemDoubleClicked.connect(self.play_from_timestamp)

        self.textEdit.selectionChanged.connect(self.on_text_selection_changed)
        self.textEdit.textChanged.connect(self.on_text_changed)

    # ------------------- Drag & Drop -------------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                ext = os.path.splitext(path)[1].lower()
                if ext in ['.mp3', '.wav', '.m4a', '.flac', '.ogg']:
                    self.open_audio_file_path(path)
                elif ext == '.ats':
                    self.open_session_path(path)

    # ------------------- Открытие файлов -------------------
    def open_audio_file_path(self, file_path):
        if self.current_audio_path and not self.save_if_needed():
            return

        self.current_audio_path = file_path
        self.current_session_path = None
        self.audioFileNameLabel.setText(f"Файл: {os.path.basename(file_path)}")
        self.recognizeButton.setEnabled(True)

        # Очистка старых данных
        self.segments = []
        self.timestampsList.clear()
        self.textEdit.clear()
        self.enable_save_buttons(False)
        self.prevTimestampButton.setEnabled(False)
        self.nextTimestampButton.setEnabled(False)
        self.playTimestampButton.setEnabled(False)
        self.timelineSlider.setEnabled(False)
        self.timelineSlider.setValue(0)
        self.timeEdit.setText("00:00:00.000")
        self.durationLabel.setText("/ 00:00:00.000")

        media = self.instance.media_new(file_path)
        self.player.set_media(media)
        self.player.play()
        self.player.pause()
        QTimer.singleShot(500, self.get_duration)

    def open_audio_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать аудиофайл", self.default_folder,
            "Аудио (*.mp3 *.wav *.m4a *.flac *.ogg);;Все файлы (*.*)"
        )
        if path:
            self.open_audio_file_path(path)

    def open_session_path(self, file_path):
        if self.current_audio_path and not self.save_if_needed():
            return
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                session = json.load(f)
            self.current_session_path = file_path
            self.current_audio_path = session.get('audio_path')
            self.segments = session.get('segments', [])

            if self.current_audio_path and os.path.exists(self.current_audio_path):
                self.audioFileNameLabel.setText(f"Файл: {os.path.basename(self.current_audio_path)}")
                self.recognizeButton.setEnabled(True)
                media = self.instance.media_new(self.current_audio_path)
                self.player.set_media(media)
                self.player.play()
                self.player.pause()
                QTimer.singleShot(500, self.get_duration)

            self.update_display()
            self.enable_save_buttons(True)
            self.prevTimestampButton.setEnabled(True)
            self.nextTimestampButton.setEnabled(True)
            self.playTimestampButton.setEnabled(True)
            self.statusBar.showMessage(f"Загружено {len(self.segments)} фрагментов")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить сессию: {e}")

    def open_session(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть сессию", self.default_folder,
            "Session files (*.ats);;Все файлы (*.*)"
        )
        if path:
            self.open_session_path(path)

    def get_duration(self):
        dur = self.player.get_length() / 1000
        if dur > 0:
            self.audio_duration = dur
            self.durationLabel.setText(f"/ {self.format_time(dur)}")
            self.timelineSlider.setMaximum(int(dur * 1000))
            self.timelineSlider.setEnabled(True)
            self.player.stop()
            self.is_playing_full = False
            self.playFullButton.setText("▶")

    # ------------------- Сохранение -------------------
    def save_session(self):
        if not self.segments:
            QMessageBox.warning(self, "Предупреждение", "Нет данных для сохранения")
            return
        if not self.current_session_path:
            path, _ = QFileDialog.getSaveFileName(
                self, "Сохранить сессию", self.default_folder,
                "Session files (*.ats);;Все файлы (*.*)"
            )
            if not path:
                return
            if not path.endswith('.ats'):
                path += '.ats'
            self.current_session_path = path

        session = {
            'audio_path': self.current_audio_path,
            'segments': self.segments,
            'default_folder': self.default_folder
        }
        try:
            with open(self.current_session_path, 'w', encoding='utf-8') as f:
                json.dump(session, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "Успех", "Сессия сохранена")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить: {e}")

    def save_text_only(self):
        text = self.textEdit.toPlainText()
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить текст", self.default_folder,
            "Text files (*.txt);;Все файлы (*.*)"
        )
        if path:
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(text)
                QMessageBox.information(self, "Успех", "Текст сохранён")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить: {e}")

    def save_text_with_timestamps(self):
        lines = []
        for seg in self.segments:
            lines.append(f"[{self.format_time(seg['start'])}] {seg['edited_text']}")
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить с таймкодами", self.default_folder,
            "Text files (*.txt);;Все файлы (*.*)"
        )
        if path:
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write("\n".join(lines))
                QMessageBox.information(self, "Успех", "Файл сохранён")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить: {e}")

    def save_if_needed(self):
        if self.segments and not self.current_session_path:
            reply = QMessageBox.question(
                self, "Сохранение", "Сохранить текущую сессию?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.save_session()
                return True
            elif reply == QMessageBox.StandardButton.Cancel:
                return False
        return True

    def enable_save_buttons(self, en):
        self.saveSessionButton.setEnabled(en)
        self.saveTextButton.setEnabled(en)
        self.saveTimestampsButton.setEnabled(en)
        self.copyAllButton.setEnabled(en)

    # ------------------- Распознавание -------------------
    def start_recognition(self):
        if not self.current_audio_path:
            return
        model = self.modelCombo.currentText()
        self.recognizeButton.setEnabled(False)
        self.recognizeButton.setText("Распознавание...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)

        self.rec_thread = RecognitionThread(self.current_audio_path, model)
        self.rec_thread.signals.progress.connect(self.on_rec_progress)
        self.rec_thread.signals.finished.connect(self.on_rec_finished)
        self.rec_thread.signals.error.connect(self.on_rec_error)
        self.rec_thread.start()

    def on_rec_progress(self, msg):
        self.statusBar.showMessage(msg)

    def on_rec_finished(self, result):
        self.segments = []
        for seg in result["segments"]:
            self.segments.append({
                'start': seg['start'],
                'end': seg['end'],
                'text': seg['text'].strip(),
                'edited_text': seg['text'].strip()
            })
        self.update_display()
        self.recognizeButton.setEnabled(True)
        self.recognizeButton.setText("Распознать")
        self.progress_bar.setVisible(False)
        self.enable_save_buttons(True)
        self.prevTimestampButton.setEnabled(True)
        self.nextTimestampButton.setEnabled(True)
        self.playTimestampButton.setEnabled(True)
        self.statusBar.showMessage(f"Распознано {len(self.segments)} фрагментов")

    def on_rec_error(self, err):
        QMessageBox.critical(self, "Ошибка", f"Распознавание не удалось: {err}")
        self.recognizeButton.setEnabled(True)
        self.recognizeButton.setText("Распознать")
        self.progress_bar.setVisible(False)

    # ------------------- Отображение и редактирование -------------------
    def update_display(self):
        self.timestampsList.clear()
        self.textEdit.clear()
        for seg in self.segments:
            self.timestampsList.addItem(self.format_time(seg['start']))
        cursor = self.textEdit.textCursor()
        for i, seg in enumerate(self.segments):
            cursor.insertText(seg['edited_text'])
            if i < len(self.segments)-1:
                cursor.insertText("\n\n")
        self.highlight_edited_text()

    def on_text_changed(self):
        if self._updating_text:
            return
        self._updating_text = True
        full = self.textEdit.toPlainText()
        blocks = full.split("\n\n")
        if len(blocks) == len(self.segments):
            for i, blk in enumerate(blocks):
                if blk != self.segments[i]['edited_text']:
                    self.segments[i]['edited_text'] = blk
        self.highlight_edited_text()
        self._updating_text = False

    def highlight_edited_text(self):
        cursor = self.textEdit.textCursor()
        fmt_edited = QTextCharFormat()
        fmt_edited.setBackground(QColor(255, 200, 200))
        cursor.beginEditBlock()
        # Сброс форматирования всего документа
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.setCharFormat(QTextCharFormat())
        pos = 0
        for seg in self.segments:
            orig = seg['text']
            ed = seg['edited_text']
            if orig != ed:
                cursor.setPosition(pos)
                cursor.setPosition(pos + len(ed), QTextCursor.MoveMode.KeepAnchor)
                cursor.mergeCharFormat(fmt_edited)
            pos += len(ed) + 2
        cursor.endEditBlock()

    def on_timestamp_clicked(self, item):
        idx = self.timestampsList.row(item)
        if 0 <= idx < len(self.segments):
            self.select_text_segment(idx)

    def select_text_segment(self, idx):
        cursor = self.textEdit.textCursor()
        pos = 0
        for i in range(idx):
            pos += len(self.segments[i]['edited_text']) + 2
        cursor.setPosition(pos)
        cursor.setPosition(pos + len(self.segments[idx]['edited_text']), QTextCursor.MoveMode.KeepAnchor)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()
        self.timelineSlider.setValue(int(self.segments[idx]['start'] * 1000))
        self.timeEdit.setText(self.format_time(self.segments[idx]['start']))

    def on_text_selection_changed(self):
        cursor = self.textEdit.textCursor()
        if not cursor.hasSelection():
            return
        sel_start = cursor.selectionStart()
        pos = 0
        for i, seg in enumerate(self.segments):
            seg_len = len(seg['edited_text']) + 2
            if pos <= sel_start < pos + seg_len:
                self.timestampsList.setCurrentRow(i)
                self.timelineSlider.setValue(int(seg['start'] * 1000))
                self.timeEdit.setText(self.format_time(seg['start']))
                break
            pos += seg_len

    # ------------------- Воспроизведение -------------------
    def play_from_timestamp(self, item):
        idx = self.timestampsList.row(item)
        if 0 <= idx < len(self.segments):
            self.current_fragment_start = self.segments[idx]['start']
            self.current_fragment_end = self.segments[idx]['end']
            self.play_audio_from(self.current_fragment_start)
            self.is_playing_fragment = True
            self.playTimestampButton.setText("[⏸]")

    def play_audio_from(self, start_sec):
        if not self.current_audio_path:
            return
        self.player.stop()
        self.player.play()
        self.player.set_time(int(start_sec * 1000))
        self.position_timer.start(100)

    def slider_pressed(self):
        self.seeking = True
        self.position_timer.stop()

    def slider_released(self):
        self.seeking = False
        val = self.timelineSlider.value()
        self.player.set_time(int(val))
        if self.is_playing_full or self.is_playing_fragment:
            self.position_timer.start(100)

    def play_full(self):
        if not self.current_audio_path:
            return
        if self.is_playing_full:
            self.player.pause()
            self.is_playing_full = False
            self.playFullButton.setText("▶")
            self.position_timer.stop()
        else:
            if self.is_playing_fragment:
                self.is_playing_fragment = False
                self.playTimestampButton.setText("[▶]")
            self.player.play()
            self.is_playing_full = True
            self.playFullButton.setText("⏸")
            self.position_timer.start(100)

    def play_fragment(self):
        if not self.current_audio_path:
            return
        row = self.timestampsList.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Внимание", "Выберите фрагмент в списке таймкодов")
            return
        if self.is_playing_fragment:
            self.player.pause()
            self.is_playing_fragment = False
            self.playTimestampButton.setText("[▶]")
        else:
            if self.is_playing_full:
                self.is_playing_full = False
                self.playFullButton.setText("▶")
            self.current_fragment_start = self.segments[row]['start']
            self.current_fragment_end = self.segments[row]['end']
            self.play_audio_from(self.current_fragment_start)
            self.is_playing_fragment = True
            self.playTimestampButton.setText("[⏸]")

    def prev_timestamp(self):
        row = self.timestampsList.currentRow()
        if row > 0:
            self.timestampsList.setCurrentRow(row-1)
            self.on_timestamp_clicked(self.timestampsList.currentItem())

    def next_timestamp(self):
        row = self.timestampsList.currentRow()
        if row < len(self.segments)-1:
            self.timestampsList.setCurrentRow(row+1)
            self.on_timestamp_clicked(self.timestampsList.currentItem())

    def seek_audio(self, val):
        if self.seeking:
            self.timeEdit.setText(self.format_time(val / 1000.0))

    def seek_to_time(self):
        txt = self.timeEdit.text()
        try:
            parts = txt.split(':')
            if len(parts) == 3:
                sec = int(parts[0])*3600 + int(parts[1])*60 + float(parts[2])
                self.timelineSlider.setValue(int(sec*1000))
                if not self.seeking:
                    self.player.set_time(int(sec*1000))
        except:
            pass

    def update_playback_position(self):
        if self.seeking:
            return
        if self.player.is_playing():
            pos = self.player.get_time() / 1000.0
            dur = self.player.get_length() / 1000.0
            if dur > 0 and pos <= dur:
                self.timelineSlider.setValue(int(pos*1000))
                self.timeEdit.setText(self.format_time(pos))
                if self.is_playing_fragment and pos >= self.current_fragment_end:
                    self.player.stop()
                    self.is_playing_fragment = False
                    self.playTimestampButton.setText("[▶]")
                    self.position_timer.stop()
        else:
            if self.is_playing_fragment:
                self.is_playing_fragment = False
                self.playTimestampButton.setText("[▶]")
            elif self.is_playing_full:
                self.is_playing_full = False
                self.playFullButton.setText("▶")
            self.position_timer.stop()

    def change_volume(self, val):
        self.player.audio_set_volume(val)

    def change_speed(self, txt):
        speed = float(txt.replace('x', ''))
        self.player.set_rate(speed)

    def copy_all_text(self):
        QApplication.clipboard().setText(self.textEdit.toPlainText())
        self.statusBar.showMessage("Текст скопирован", 2000)

    def format_time(self, sec):
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h:02d}:{m:02d}:{s:06.3f}"

    def closeEvent(self, event):
        if self.save_if_needed():
            self.player.stop()
            event.accept()
        else:
            event.ignore()

def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()