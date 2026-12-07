"""The editor widget itself: ``QPlainTextEdit`` plus editor conveniences.

``QPlainTextEdit`` is the plain-text widget that ships with Qt (it backs the
well-known Qt "Code Editor" example), so line numbers, current-line
highlighting and bracket matching are implemented directly without pulling in
a third-party editor dependency.
"""

import re

from PySide6.QtCore import QModelIndex, QRect, QSize, Qt, QStringListModel
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import QCompleter, QPlainTextEdit, QTextEdit, QWidget

from ui.editor.file_types import LanguageSpec
from ui.editor.highlighter import CodeHighlighter
from ui.editor.text_utils import (
    BRACKET_PAIRS,
    indent_for_new_line,
    is_identifier_char,
    matching_bracket_position,
    next_indent_column,
)

_WORD_UNDER_CURSOR = re.compile(r"[A-Za-z_$][\w$]*$")
_WORD_PATTERN = re.compile(r"[A-Za-z_$][\w$]{1,}")
_COMPLETION_TRIGGER = re.compile(r"[A-Za-z0-9_$.]")
_MAX_DOCUMENT_WORDS = 2000
_MAX_BRACKET_SCAN_BLOCKS = 20000
_AUTO_CLOSE_CHARS = "([{\"'"
_QUOTE_CHARS = ('"', "'")


class LineNumberArea(QWidget):
    """Gutter painted by :class:`CodeEditor`."""

    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self._editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    """Plain-text code editor with highlighting, gutter and smart editing."""

    INDENT_WIDTH = 4

    def __init__(
        self,
        language: LanguageSpec,
        dark: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self._language = language
        self._dark = dark
        self._current_line_background = ""
        self._bracket_background = ""
        self._gutter_background = ""
        self._gutter_text = ""
        self._gutter_current_text = ""
        self._words_cache: list[str] = []
        self._words_cache_revision = -1

        self.setObjectName("codeEditor")
        self.setFont(self._editor_font())
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabChangesFocus(False)
        self.setUndoRedoEnabled(True)
        self.setTabStopDistance(
            QFontMetricsF(self.font()).horizontalAdvance(" ") * self.INDENT_WIDTH
        )

        self._line_number_area = LineNumberArea(self)
        self._highlighter = CodeHighlighter(self.document(), language, dark)
        self._setup_completer()
        self._apply_theme_colors(dark)

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._update_extra_selections)
        self.textChanged.connect(self._update_extra_selections)
        self._update_line_number_area_width(0)
        self._update_extra_selections()

    # Theme / setup

    @staticmethod
    def _editor_font() -> QFont:
        font = QFont("Consolas", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        return font

    @property
    def language(self) -> LanguageSpec:
        return self._language

    @property
    def highlighter(self) -> CodeHighlighter:
        return self._highlighter

    def refresh_theme(self, dark: bool) -> None:
        self.set_dark(dark)

    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        self._highlighter.set_dark(dark)
        self._apply_theme_colors(dark)
        self._update_extra_selections()
        self.viewport().update()
        self._line_number_area.update()

    def _apply_theme_colors(self, dark: bool) -> None:
        if dark:
            self._current_line_background = "#2A2A30"
            self._bracket_background = "#2D4260"
            self._gutter_background = "#202024"
            self._gutter_text = "#71717A"
            self._gutter_current_text = "#D4D4D8"
        else:
            self._current_line_background = "#F3F4F6"
            self._bracket_background = "#DBEAFE"
            self._gutter_background = "#F8FAFC"
            self._gutter_text = "#8A8983"
            self._gutter_current_text = "#404040"

    # Gutter

    def line_number_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_number_area_width(self, _block_count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(
                0, rect.y(), self._line_number_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        contents = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(
                contents.left(),
                contents.top(),
                self.line_number_area_width(),
                contents.height(),
            )
        )

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self._line_number_area)
        painter.fillRect(event.rect(), QColor(self._gutter_background))
        painter.setFont(self.font())

        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        width = self._line_number_area.width() - 8
        height = self.fontMetrics().height()
        current_number = self.textCursor().blockNumber()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(
                    QColor(
                        self._gutter_current_text
                        if number == current_number
                        else self._gutter_text
                    )
                )
                painter.drawText(
                    0,
                    int(top),
                    width,
                    height,
                    Qt.AlignmentFlag.AlignRight,
                    str(number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            number += 1

    # Current line and bracket match

    def _update_extra_selections(self) -> None:
        selections: list[QTextEdit.ExtraSelection] = []

        current_line = QTextEdit.ExtraSelection()
        current_line.format.setBackground(QColor(self._current_line_background))
        current_line.format.setProperty(
            QTextFormat.Property.FullWidthSelection, True
        )
        current_line.cursor = self.textCursor()
        current_line.cursor.clearSelection()
        selections.append(current_line)

        bracket = self._bracket_selection()
        if bracket is not None:
            selections.append(bracket)
        self.setExtraSelections(selections)

    def _bracket_selection(self) -> "QTextEdit.ExtraSelection | None":
        if self.document().blockCount() > _MAX_BRACKET_SCAN_BLOCKS:
            return None
        text = self.toPlainText()
        position = self.textCursor().position()
        for candidate in (position, position - 1):
            match = matching_bracket_position(text, candidate)
            if match is not None:
                selection = QTextEdit.ExtraSelection()
                selection.format.setBackground(QColor(self._bracket_background))
                highlight = QTextCursor(self.document())
                highlight.setPosition(candidate)
                highlight.movePosition(
                    QTextCursor.MoveOperation.Right,
                    QTextCursor.MoveMode.KeepAnchor,
                )
                selection.cursor = highlight
                return selection
        return None

    # Autocomplete

    def _setup_completer(self) -> None:
        self._completer = QCompleter(self)
        self._completer.setModel(QStringListModel([], self._completer))
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setWrapAround(False)
        self._completer.activated.connect(self._insert_completion)

    def _insert_completion(self, completion) -> None:
        if isinstance(completion, QModelIndex):
            completion_text = completion.data(Qt.ItemDataRole.DisplayRole) or ""
        else:
            completion_text = str(completion)
        if not completion_text:
            return
        cursor = self.textCursor()
        prefix_length = self._completion_prefix()[1]
        cursor.movePosition(
            QTextCursor.MoveOperation.Left,
            QTextCursor.MoveMode.KeepAnchor,
            prefix_length,
        )
        cursor.insertText(completion_text)
        self.setTextCursor(cursor)

    def _completion_prefix(self) -> tuple[str, int]:
        prefix = self.textCursor().block().text()[
            : self.textCursor().positionInBlock()
        ]
        match = _WORD_UNDER_CURSOR.search(prefix)
        if not match:
            return "", 0
        return match.group(0), len(match.group(0))

    def completion_candidates(self) -> list[str]:
        revision = self.document().revision()
        if revision != self._words_cache_revision:
            words = set(self._language.keywords)
            words.update(_WORD_PATTERN.findall(self.toPlainText()))
            self._words_cache = sorted(words)[:_MAX_DOCUMENT_WORDS]
            self._words_cache_revision = revision
        return self._words_cache

    def _update_completion_prefix(self) -> None:
        prefix, _length = self._completion_prefix()
        popup = self._completer.popup()
        if len(prefix) < 2:
            popup.hide()
            return
        self._completer.setModel(
            QStringListModel(self.completion_candidates(), self._completer)
        )
        self._completer.setCompletionPrefix(prefix)
        if self._completer.completionCount() == 0:
            popup.hide()
            return
        rect = self.cursorRect()
        rect.setWidth(
            popup.sizeHintForColumn(0)
            + popup.verticalScrollBar().sizeHint().width()
            + 24
        )
        self._completer.complete(rect)

    # Key handling

    def keyPressEvent(self, event) -> None:
        popup = self._completer.popup()
        if popup.isVisible() and event.key() in (
            Qt.Key.Key_Enter,
            Qt.Key.Key_Return,
            Qt.Key.Key_Escape,
            Qt.Key.Key_Tab,
            Qt.Key.Key_Backtab,
        ):
            event.ignore()
            return

        if event.text() and not popup.isVisible():
            if self._try_auto_pair(event.text()):
                return

        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._insert_indented_newline()
            return
        if event.key() == Qt.Key.Key_Tab:
            self._indent_selection_or_cursor()
            return
        if event.key() == Qt.Key.Key_Backtab:
            self._unindent_selection_or_cursor()
            return
        if event.key() == Qt.Key.Key_Backspace and self._smart_backspace():
            return

        super().keyPressEvent(event)

        if event.text() and _COMPLETION_TRIGGER.match(event.text()):
            self._update_completion_prefix()
        elif popup.isVisible():
            popup.hide()

    # Editing helpers

    def _character_at(self, position: int) -> str:
        document = self.document()
        if position < 0 or position >= document.characterCount() - 1:
            return ""
        block = document.findBlock(position)
        return block.text()[position - block.position() :][:1]

    def _try_auto_pair(self, text: str) -> bool:
        if len(text) != 1 or text not in _AUTO_CLOSE_CHARS:
            return False
        cursor = self.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText().replace("\u2029", "\n")
            closing = BRACKET_PAIRS.get(text, text)
            cursor.insertText(f"{text}{selected}{closing}")
            self.setTextCursor(cursor)
            return True
        if text in _QUOTE_CHARS:
            next_character = self._character_at(cursor.position())
            if next_character and (
                is_identifier_char(next_character) or next_character == text
            ):
                return False
            cursor.insertText(text * 2)
            cursor.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(cursor)
            return True
        cursor.insertText(text + BRACKET_PAIRS[text])
        cursor.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cursor)
        return True

    def _insert_indented_newline(self) -> None:
        cursor = self.textCursor()
        cursor.beginEditBlock()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        block_text = cursor.block().text()
        indent = indent_for_new_line(
            block_text[: cursor.positionInBlock()],
            self.INDENT_WIDTH,
        )
        cursor.insertText("\n" + indent)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _selected_block_numbers(self, cursor: QTextCursor) -> tuple[int, int]:
        start_block = self.document().findBlock(cursor.selectionStart()).blockNumber()
        end_block = self.document().findBlock(cursor.selectionEnd()).blockNumber()
        return start_block, end_block

    def _indent_selection_or_cursor(self) -> None:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            column = cursor.positionInBlock()
            spaces = next_indent_column(column, self.INDENT_WIDTH) - column
            cursor.insertText(" " * spaces)
            self.setTextCursor(cursor)
            return

        start, end = self._selected_block_numbers(cursor)
        selection_start = cursor.selectionStart()
        selection_end = cursor.selectionEnd()
        cursor.beginEditBlock()
        for block_number in range(start, end + 1):
            block = self.document().findBlockByNumber(block_number)
            cursor.setPosition(block.position())
            cursor.insertText(" " * self.INDENT_WIDTH)
        cursor.endEditBlock()

        added = self.INDENT_WIDTH * (end - start + 1)
        cursor.setPosition(selection_start + self.INDENT_WIDTH)
        cursor.setPosition(selection_end + added, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def _unindent_selection_or_cursor(self) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            start, end = self._selected_block_numbers(cursor)
            block_numbers = range(end, start - 1, -1)
        else:
            block_numbers = [cursor.blockNumber()]

        cursor.beginEditBlock()
        for block_number in block_numbers:
            block = self.document().findBlockByNumber(block_number)
            text = block.text()
            removable = min(
                len(text) - len(text.lstrip(" ")),
                self.INDENT_WIDTH,
            )
            if not removable:
                continue
            cursor.setPosition(block.position())
            cursor.movePosition(
                QTextCursor.MoveOperation.Right,
                QTextCursor.MoveMode.KeepAnchor,
                removable,
            )
            cursor.removeSelectedText()
        cursor.endEditBlock()

    def _smart_backspace(self) -> bool:
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        prefix = cursor.block().text()[: cursor.positionInBlock()]
        if not prefix or prefix.strip():
            return False
        removable = len(prefix) % self.INDENT_WIDTH or self.INDENT_WIDTH
        cursor.beginEditBlock()
        cursor.movePosition(
            QTextCursor.MoveOperation.Left,
            QTextCursor.MoveMode.KeepAnchor,
            min(removable, len(prefix)),
        )
        cursor.removeSelectedText()
        cursor.endEditBlock()
        return True


