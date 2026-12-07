"""Простой интерфейс PyQt для просмотра содержимого локальных HTML-файлов."""

import sys
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QTextDocument
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from html_parser import parse_html
from html_view import prepare_html_view


class TextBrowserWindow(QMainWindow):
    """Окно для открытия HTML-файла и просмотра его содержимого."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Текстовый HTML-браузер")
        self.resize(900, 650)

        self.file_label = QLabel("Файл не выбран")
        self.file_label.setWordWrap(True)

        self.file_button = QPushButton("Открыть HTML-файл")
        self.file_button.clicked.connect(self.open_file)

        file_layout = QHBoxLayout()
        file_layout.addWidget(self.file_label, 1)
        file_layout.addWidget(self.file_button)

        self.text_view = QTextBrowser()
        self.text_view.setReadOnly(True)
        self.text_view.setOpenLinks(False)
        self.text_view.setOpenExternalLinks(False)
        self.text_view.setPlaceholderText(
            "Здесь появится содержимое выбранного HTML-файла."
        )

        layout = QVBoxLayout()
        layout.addLayout(file_layout)
        layout.addWidget(self.text_view, 1)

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
            markup, images = prepare_html_view(parse_html(source), path)
        except OSError as error:
            QMessageBox.warning(self, "Не удалось открыть файл", str(error))
            self.statusBar().showMessage("Не удалось открыть файл")
            return
        except Exception as error:
            QMessageBox.warning(self, "Ошибка обработки файла", str(error))
            self.statusBar().showMessage("Ошибка обработки файла")
            return

        document = QTextDocument(self.text_view)
        document.setBaseUrl(QUrl.fromLocalFile(str(Path(path).resolve())))
        document.setHtml(markup)
        for resource_url, image in images.items():
            document.addResource(
                QTextDocument.ResourceType.ImageResource,
                QUrl(resource_url),
                image,
            )
        self.text_view.setDocument(document)

        self.file_label.setText(path)
        self.setWindowTitle(f"{Path(path).name} — Текстовый HTML-браузер")
        self.statusBar().showMessage(
            f"Страница открыта; изображений: {len(images)}, "
            "поддерживаются списки и таблицы",
            5000,
        )


def run() -> int:
    app = QApplication(sys.argv)
    window = TextBrowserWindow()
    window.show()
    return app.exec()
