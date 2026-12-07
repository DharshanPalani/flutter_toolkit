"""Inline find and replace bar for the code editor."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import set_widget_stylesheet


class FindReplaceBar(QWidget):
    """A compact bar that finds and replaces text in an attached editor."""

    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("findBar")
        set_widget_stylesheet(self, """
            QWidget#findBar {
                background-color: #F8F8F8;
                border-top: 1px solid #E5E5E5;
            }
            QLineEdit#findInput, QLineEdit#replaceInput {
                background-color: #FFFFFF;
                color: #242424;
                border: 1px solid #D4D4D4;
                border-radius: 3px;
                padding: 3px 8px;
                font-size: 12px;
                min-height: 20px;
            }
            QLineEdit#findInput:focus, QLineEdit#replaceInput:focus {
                border-color: #2563EB;
            }
            QPushButton#findBarButton {
                background-color: transparent;
                color: #343434;
                border: 1px solid #D4D4D4;
                border-radius: 3px;
                padding: 2px 9px;
                font-size: 12px;
                min-height: 22px;
            }
            QPushButton#findBarButton:hover {
                background-color: #ECECEC;
                border-color: #B0B0B0;
            }
            QPushButton#findBarButton:disabled {
                color: #8C8C8C;
                border-color: #E5E5E5;
            }
            QCheckBox#findCaseCheck {
                color: #343434;
                font-size: 12px;
                spacing: 4px;
            }
            QLabel#findResultLabel {
                color: #616161;
                font-size: 11px;
            }
        """)
        self._editor = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(4)

        find_row = QHBoxLayout()
        find_row.setSpacing(6)
        self.find_input = QLineEdit()
        self.find_input.setObjectName("findInput")
        self.find_input.setPlaceholderText("Find")
        find_row.addWidget(self.find_input, 1)

        self.prev_button = self._button("‹", "Find previous match")
        self.next_button = self._button("›", "Find next match")
        find_row.addWidget(self.prev_button)
        find_row.addWidget(self.next_button)

        self.case_check = QCheckBox("Aa")
        self.case_check.setObjectName("findCaseCheck")
        self.case_check.setToolTip("Match case")
        find_row.addWidget(self.case_check)

        self.result_label = QLabel("")
        self.result_label.setObjectName("findResultLabel")
        self.result_label.setMinimumWidth(90)
        find_row.addWidget(self.result_label)

        self.close_button = self._button("✕", "Close find bar")
        find_row.addWidget(self.close_button)
        layout.addLayout(find_row)

        replace_row = QHBoxLayout()
        replace_row.setSpacing(6)
        self.replace_input = QLineEdit()
        self.replace_input.setObjectName("replaceInput")
        self.replace_input.setPlaceholderText("Replace with")
        replace_row.addWidget(self.replace_input, 1)
        self.replace_button = self._button("Replace", "Replace current match")
        self.replace_all_button = self._button("Replace All", "Replace every match")
        replace_row.addWidget(self.replace_button)
        replace_row.addWidget(self.replace_all_button)
        layout.addLayout(replace_row)

        self.find_input.textChanged.connect(self._on_query_changed)
        self.find_input.returnPressed.connect(self.find_next)
        self.replace_input.returnPressed.connect(self.replace_current)
        self.next_button.clicked.connect(self.find_next)
        self.prev_button.clicked.connect(self.find_previous)
        self.replace_button.clicked.connect(self.replace_current)
        self.replace_all_button.clicked.connect(self.replace_all)
        self.close_button.clicked.connect(self.close_bar)
        self.hide()

    def _button(self, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("findBarButton")
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # Wiring

    def attach(self, editor) -> None:
        self._editor = editor

    def open_for(self, replace: bool = False) -> None:
        """Show the bar; ``replace`` focuses the replacement field."""
        self.show()
        if replace:
            self.replace_input.setFocus()
            self.replace_input.selectAll()
        else:
            self.find_input.setFocus()
            self.find_input.selectAll()
        if self.find_input.text():
            self.find_next()

    def close_bar(self) -> None:
        self.hide()
        if self._editor is not None:
            self._editor.setFocus()
        self.closed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_bar()
            return
        super().keyPressEvent(event)

    # Searching

    def _flags(self, backward: bool = False) -> QTextDocument.FindFlag:
        flags = QTextDocument.FindFlag(0)
        if self.case_check.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def _query(self) -> str:
        return self.find_input.text()

    def _on_query_changed(self, _text: str) -> None:
        self.result_label.setText("")

    def _set_result(self, message: str, success: bool) -> None:
        color = "#15803D" if success else "#A33A32"
        set_widget_stylesheet(
            self.result_label,
            f"color: {color}; font-size: 11px;",
        )
        self.result_label.setText(message)

    def find_next(self, backward: bool = False) -> bool:
        if self._editor is None:
            return False
        query = self._query()
        if not query:
            self._set_result("Enter text to find", False)
            return False

        document = self._editor.document()
        flags = self._flags(backward)
        match = document.find(query, self._editor.textCursor(), flags)
        if match.isNull():
            wrap_cursor = QTextCursor(document)
            if backward:
                wrap_cursor.movePosition(QTextCursor.MoveOperation.End)
            match = document.find(query, wrap_cursor, flags)
        if match.isNull():
            self._set_result("No matches", False)
            return False

        self._editor.setTextCursor(match)
        self._editor.ensureCursorVisible()
        self._set_result("Match found", True)
        return True

    def find_previous(self) -> bool:
        return self.find_next(backward=True)

    def _selection_matches_query(self) -> bool:
        cursor = self._editor.textCursor()
        if not cursor.hasSelection():
            return False
        selected = cursor.selectedText()
        query = self._query()
        if self.case_check.isChecked():
            return selected == query
        return selected.lower() == query.lower()

    def replace_current(self) -> None:
        if self._editor is None:
            return
        if not self._query():
            self._set_result("Enter text to find", False)
            return
        if not self._selection_matches_query():
            if not self.find_next():
                return
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        cursor.insertText(self.replace_input.text())
        cursor.endEditBlock()
        self._editor.setTextCursor(cursor)
        self.find_next()
        self._set_result("Replaced 1 match", True)

    def replace_all(self) -> None:
        if self._editor is None:
            return
        query = self._query()
        if not query:
            self._set_result("Enter text to find", False)
            return

        document = self._editor.document()
        flags = self._flags()
        replacement = self.replace_input.text()
        cursor = QTextCursor(document)
        count = 0
        cursor.beginEditBlock()
        while True:
            match = document.find(query, cursor, flags)
            if match.isNull():
                break
            match.insertText(replacement)
            cursor = match
            count += 1
        cursor.endEditBlock()

        if count:
            self._set_result(f"Replaced {count} match(es)", True)
        else:
            self._set_result("No matches", False)

