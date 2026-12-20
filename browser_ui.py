"""Простой интерфейс PyQt для просмотра содержимого локальных HTML-файлов."""

import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QObject, QRunnable, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt6.QtQuickWidgets import QQuickWidget
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from css_styles import RuleIndex, load_rules
from html_parser import parse_html
from html_view import Layout, _image, prepare_page


def image_source(image):
    """Передать декодированное изображение сцене без повторного чтения файла."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("Не удалось подготовить изображение")
    return "data:image/png;base64," + bytes(buffer.data().toBase64()).decode("ascii")


class ImageSignals(QObject):
    """Доставить данные в поток интерфейса с номером документа."""

    ready = pyqtSignal(int, str, object)


class ImageTask(QRunnable):
    """Загрузить один ресурс без блокировки сцены."""

    def __init__(self, generation, url, signals):
        super().__init__()
        self.generation = generation
        self.url = url
        self.signals = signals

    def run(self):
        try:
            image = _image(self.url)
            resource = None if image.isNull() else (image_source(image), image)
        except Exception:
            resource = None
        self.signals.ready.emit(self.generation, self.url, resource)


class PageView(QQuickWidget):
    """Область страницы на Qt Quick Scene Graph."""

    def __init__(self):
        super().__init__()
        self.page = None
        self.document = None
        self.requested = set()
        self.resources = {}
        self.generation = 0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.signals = ImageSignals(self)
        self.signals.ready.connect(self.image_ready)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("Page.qml").resolve())))
        if self.rootObject() is None:
            raise RuntimeError("\n".join(error.toString() for error in self.errors()))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.reflow)

    def display(self, document, path):
        """Сохранить дерево и таблицы стилей для смены размера окна."""
        rules = load_rules(document, path, self.width(), self.height())
        page, images = prepare_page(document, path, rules)
        self.generation += 1
        self.pool.clear()
        self.timer.stop()
        self.document, self.path, self.rules = document, path, rules
        self.resources.clear()
        self.requested.clear()
        self.update_page(page, images)
        self.reflow()
        self.rootObject().setProperty("contentY", 0.0)
        self.rootObject().setProperty("contentX", 0.0)
        return len(images)

    def update_page(self, page, images):
        """Поставить в очередь только новые адреса видимых изображений."""
        self.page = page
        for url, image in images.items():
            if image is not None:
                self.resources[url] = (image_source(image), image)
            elif url not in self.requested:
                self.requested.add(url)
                self.pool.start(ImageTask(self.generation, url, self.signals))

    def image_ready(self, generation, url, resource):
        if generation == self.generation and resource is not None:
            self.resources[url] = resource
            if not self.timer.isActive():
                self.timer.start(180)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "page", None) is not None:
            self.timer.start(60)

    def reflow(self):
        """Пересчитать координаты при изменении ширины окна."""
        width, height = self.width(), self.height()
        if self.rules.conditions(width, height) != self.rules.active:
            self.rules = RuleIndex(self.rules.rules, width, height)
            self.update_page(*prepare_page(self.document, self.path, self.rules))
        layout = Layout(self.resources, (width, height))
        height = layout.block(self.page, 0, 0, max(1, self.width() - 12))
        normal = [item for item in layout.items if not item.get("fixed")]
        width = max((item["x"] + item["w"] for item in normal), default=0)
        height = max(height, max((item["y"] + item["h"] for item in normal), default=0))
        root = self.rootObject()
        root.setProperty("pageHeight", float(height))
        root.setProperty("pageWidth", float(width))
        root.setProperty("items", layout.items)


class TextBrowserWindow(QMainWindow):
    """Окно для открытия HTML-файла и просмотра его содержимого."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("HTML-браузер")
        self.resize(900, 650)

        self.file_label = QLabel("Файл не выбран")
        self.file_label.setWordWrap(True)

        self.file_button = QPushButton("Открыть HTML-файл")
        self.file_button.clicked.connect(self.open_file)

        file_layout = QHBoxLayout()
        file_layout.addWidget(self.file_label, 1)
        file_layout.addWidget(self.file_button)

        self.page_view = PageView()

        layout = QVBoxLayout()
        layout.addLayout(file_layout)
        layout.addWidget(self.page_view, 1)

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)
        self.statusBar().showMessage("Выберите HTML-файл на компьютере")

    def open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть HTML-файл",
            "",
            "HTML-файлы (*.html *.htm);;Все файлы (*)",
        )
        if not path:
            return

        try:
            source = Path(path).read_text(encoding="utf-8-sig", errors="replace")
            count = self.page_view.display(parse_html(source), path)
        except OSError as error:
            QMessageBox.warning(self, "Не удалось открыть файл", str(error))
            self.statusBar().showMessage("Не удалось открыть файл")
            return
        except Exception as error:
            QMessageBox.warning(self, "Ошибка обработки файла", str(error))
            self.statusBar().showMessage("Ошибка обработки файла")
            return

        self.file_label.setText(path)
        self.setWindowTitle(f"{Path(path).name} — HTML-браузер")
        self.statusBar().showMessage(f"Страница открыта. Ссылок на изображения: {count}", 5000)


def run() -> int:
    app = QApplication(sys.argv)
    window = TextBrowserWindow()
    window.show()
    return app.exec()
