"""Syntax highlighting built on Qt's own ``QSyntaxHighlighter``.

Qt ships ``QSyntaxHighlighter`` with PySide6, so the editor gets highlighting
without adding a dependency. Rules are generated per language from the specs in
:mod:`ui.editor.file_types`, keeping coloured output consistent in light and
dark themes.
"""

from dataclasses import dataclass

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from ui.editor.file_types import (
    LANGUAGE_GRADLE,
    LANGUAGE_JAVA,
    LANGUAGE_PROPERTIES,
    LANGUAGE_XML,
    LanguageSpec,
)


@dataclass(frozen=True)
class HighlightPalette:
    """Colours for one theme; values are hex strings so tests can compare them."""

    keyword: str
    string: str
    comment: str
    number: str
    annotation: str
    tag: str
    attribute: str
    value: str
    declaration: str


LIGHT_PALETTE = HighlightPalette(
    keyword="#0033B3",
    string="#067D17",
    comment="#8C8C8C",
    number="#1750EB",
    annotation="#9E880D",
    tag="#0033B3",
    attribute="#871094",
    value="#067D17",
    declaration="#808080",
)

DARK_PALETTE = HighlightPalette(
    keyword="#CF8E6D",
    string="#6AAB73",
    comment="#7A7E85",
    number="#2AACB8",
    annotation="#B3AE60",
    tag="#E8BF6A",
    attribute="#BABABA",
    value="#6AAB73",
    declaration="#7A7E85",
)


def _format(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    char_format = QTextCharFormat()
    char_format.setForeground(QColor(color))
    if bold:
        char_format.setFontWeight(QFont.Weight.Bold)
    if italic:
        char_format.setFontItalic(True)
    return char_format


class CodeHighlighter(QSyntaxHighlighter):
    """Applies the syntax rules of one language to a document."""

    def __init__(
        self,
        document,
        language: LanguageSpec,
        dark: bool = False,
    ):
        super().__init__(document)
        self._language = language
        self._dark = dark
        self._palette = DARK_PALETTE if dark else LIGHT_PALETTE
        self._rules: list[tuple[QRegularExpression, QTextCharFormat]] = []
        self._block_start: QRegularExpression | None = None
        self._block_end: QRegularExpression | None = None
        self._block_format = _format(self._palette.comment, italic=True)
        self._build_rules()

    @property
    def language(self) -> LanguageSpec:
        return self._language

    @property
    def palette(self) -> HighlightPalette:
        return self._palette

    def set_language(self, language: LanguageSpec) -> None:
        self._language = language
        self._build_rules()
        self.rehighlight()

    def set_dark(self, dark: bool) -> None:
        if dark == self._dark:
            return
        self._dark = dark
        self._palette = DARK_PALETTE if dark else LIGHT_PALETTE
        self._block_format = _format(self._palette.comment, italic=True)
        self._build_rules()
        self.rehighlight()

    def _add_rule(self, pattern: str, char_format: QTextCharFormat) -> None:
        self._rules.append((QRegularExpression(pattern), char_format))

    def _build_rules(self) -> None:
        palette = self._palette
        self._rules = []
        self._block_start = None
        self._block_end = None

        keyword_format = _format(palette.keyword, bold=True)
        string_format = _format(palette.string)
        comment_format = _format(palette.comment, italic=True)
        number_format = _format(palette.number)
        annotation_format = _format(palette.annotation)
        number_pattern = r"\b(?:0[xX][0-9a-fA-F]+|[0-9]+(?:\.[0-9]+)?[fFdDlL]?)\b"

        if self._language.id in (LANGUAGE_JAVA, LANGUAGE_GRADLE):
            if self._language.keywords:
                self._add_rule(
                    r"\b(?:" + "|".join(self._language.keywords) + r")\b",
                    keyword_format,
                )
            self._add_rule(r"@[A-Za-z_]\w*", annotation_format)
            self._add_rule(number_pattern, number_format)
            self._add_rule(r'"(?:[^"\\\n]|\\.)*"', string_format)
            self._add_rule(r"'(?:[^'\\\n]|\\.)*'", string_format)
            self._add_rule(r"//[^\n]*", comment_format)
            self._block_start = QRegularExpression(r"/\*")
            self._block_end = QRegularExpression(r"\*/")

        elif self._language.id == LANGUAGE_XML:
            tag_format = _format(palette.tag, bold=True)
            attribute_format = _format(palette.attribute)
            value_format = _format(palette.value)
            declaration_format = _format(palette.declaration)
            self._add_rule(r"<\?.*?\?>", declaration_format)
            self._add_rule(r"</?[A-Za-z_][\w.:-]*", tag_format)
            self._add_rule(r"\b[A-Za-z_][\w.:-]*(?=\s*=)", attribute_format)
            self._add_rule(r'"[^"\n]*"', value_format)
            self._add_rule(r"'[^'\n]*'", value_format)
            self._block_start = QRegularExpression(r"<!--")
            self._block_end = QRegularExpression(r"-->")

        elif self._language.id == LANGUAGE_PROPERTIES:
            self._add_rule(r"^[ \t]*[#!].*", comment_format)
            self._add_rule(
                r"^[ \t]*[\w.\-/]+(?=[ \t]*[=:])",
                _format(palette.attribute),
            )

    # Highlighting

    def highlightBlock(self, text: str) -> None:
        for pattern, char_format in self._rules:
            iterator = pattern.globalMatch(text)
            while iterator.hasNext():
                match = iterator.next()
                self.setFormat(
                    match.capturedStart(),
                    match.capturedLength(),
                    char_format,
                )
        if self._block_start is not None and self._block_end is not None:
            self._highlight_block_comment(text)

    def _highlight_block_comment(self, text: str) -> None:
        self.setCurrentBlockState(0)

        if self.previousBlockState() == 1:
            start_index = 0
            in_comment = self._block_end.match(text, 0)
        else:
            start_match = self._block_start.match(text)
            start_index = start_match.capturedStart() if start_match.hasMatch() else -1
            in_comment = None

        while start_index >= 0:
            end_match = in_comment if in_comment is not None else self._block_end.match(
                text, start_index
            )
            in_comment = None

            if not end_match.hasMatch():
                self.setCurrentBlockState(1)
                self.setFormat(
                    start_index,
                    text.length() - start_index,
                    self._block_format,
                )
                return

            length = end_match.capturedStart() - start_index + end_match.capturedLength()
            self.setFormat(start_index, length, self._block_format)

            next_match = self._block_start.match(text, start_index + length)
            start_index = next_match.capturedStart() if next_match.hasMatch() else -1
