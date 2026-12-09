"""The designer's right sidebar: the editable properties of the selected view.

The panel is the only place properties are typed, but it owns nothing: it renders
the form described by :mod:`ui.designer.properties`, shows the values the designer
hands it and reports every edit as a signal. What a legal value is, and what an
edit means for the layout, stays with the designer and the element tree.

The form is rebuilt only when the kind of component changes, and values are
written back with their signals blocked, so switching between two buttons keeps
each button's own text and never fires an edit of its own.
"""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ui.designer.element import LayoutElement
from ui.designer.properties import (
    IDENTITY_SECTION,
    KIND_CHECK,
    KIND_CHOICE,
    KIND_COLOR,
    KIND_DIMENSION,
    KIND_ID,
    KIND_INT,
    PropertySpec,
    is_color,
    normalise_dimension,
    properties_for,
    property_spec,
)
from ui.theme import set_widget_stylesheet

_STYLE = """
    QWidget#designerProperties {
        background-color: #F8F8F8;
        border-left: 1px solid #E5E5E5;
    }
    QWidget#designerPropertiesHeader,
    QWidget#designerPropertiesBody,
    QWidget#designerPropertiesEmpty,
    QWidget#designerPropertiesDetailsPage,
    QWidget#designerPropertiesForm,
    QScrollArea#designerPropertiesScroll,
    QScrollArea#designerPropertiesScroll > QWidget {
        background-color: transparent;
    }
    QScrollArea#designerPropertiesScroll {
        border: none;
    }
    QLabel#designerHeading {
        color: #8C8C8C;
        font-size: 10px;
        font-weight: 600;
    }
    QLabel#designerSection {
        color: #8C8C8C;
        font-size: 10px;
        font-weight: 600;
        padding-top: 4px;
    }
    QLabel#designerEmptyTitle {
        color: #616161;
        font-size: 12px;
    }
    QLabel#designerEmptyHint {
        color: #8C8C8C;
        font-size: 11px;
    }
    QLabel#designerFieldLabel {
        color: #8C8C8C;
        font-size: 11px;
    }
    QLabel#designerFieldValue {
        color: #242424;
        font-size: 12px;
    }
    QLabel#designerFieldError {
        color: #DC2626;
        font-size: 10px;
    }
    QLineEdit#designerFieldInput,
    QComboBox#designerFieldInput,
    QSpinBox#designerFieldInput {
        background-color: #FFFFFF;
        border: 1px solid #D4D4D4;
        border-radius: 4px;
        color: #262626;
        font-size: 11px;
        min-height: 17px;
        padding: 1px 5px;
    }
    QLineEdit#designerFieldInput:focus,
    QComboBox#designerFieldInput:focus,
    QSpinBox#designerFieldInput:focus {
        border: 1px solid #2563EB;
    }
    QLineEdit#designerFieldInput[invalid="true"] {
        border: 1px solid #DC2626;
    }
    QCheckBox#designerFieldCheck {
        color: #242424;
        font-size: 11px;
    }
    QPushButton#designerDeleteButton {
        background-color: #F3F4F6;
        color: #DC2626;
        border: 1px solid #E5E5E5;
        border-radius: 5px;
        padding: 5px 10px;
        font-size: 11px;
        font-weight: 600;
    }
    QPushButton#designerDeleteButton:hover {
        background-color: #E5E7EB;
    }
    QPushButton#designerDeleteButton:disabled {
        color: #8C8C8C;
    }
    QPushButton#designerDuplicateButton {
        background-color: #F3F4F6;
        color: #242424;
        border: 1px solid #E5E5E5;
        border-radius: 5px;
        padding: 5px 10px;
        font-size: 11px;
        font-weight: 600;
    }
    QPushButton#designerDuplicateButton:hover {
        background-color: #E5E7EB;
    }
    QPushButton#designerDuplicateButton:disabled {
        color: #8C8C8C;
    }
"""

NO_PARENT = "\u2014"


class PropertiesPanel(QWidget):
    """Right sidebar that shows and edits the properties of the selected view."""

    property_changed = Signal(str, object)
    id_changed = Signal(str)
    delete_requested = Signal()
    duplicate_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerProperties")
        set_widget_stylesheet(self, _STYLE)

        self._component = ""
        self._element_id = ""
        self._fields: dict[str, QWidget] = {}
        self._sections: list[str] = []
        self._form: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())

        self.body = QWidget()
        self.body.setObjectName("designerPropertiesBody")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(12, 8, 10, 12)
        body_layout.setSpacing(6)
        body_layout.addWidget(self._build_empty_state(), 1)
        body_layout.addWidget(self._build_details_page(), 1)
        layout.addWidget(self.body, 1)

        self.clear()

    # Building

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("designerPropertiesHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 10, 12, 6)
        header_layout.setSpacing(6)
        heading = QLabel("PROPERTIES")
        heading.setObjectName("designerHeading")
        header_layout.addWidget(heading, 1)
        return header

    def _build_empty_state(self) -> QWidget:
        self.empty_state = QWidget()
        self.empty_state.setObjectName("designerPropertiesEmpty")
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setSpacing(4)
        empty_layout.addStretch(1)
        self.empty_title = QLabel("No element selected")
        self.empty_title.setObjectName("designerEmptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_hint = QLabel(
            "Select a view in the preview to edit its properties."
        )
        self.empty_hint.setObjectName("designerEmptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        empty_layout.addWidget(self.empty_hint)
        empty_layout.addStretch(1)
        return self.empty_state

    def _build_details_page(self) -> QWidget:
        """The selected state: a scrolling form, the error line, the delete action."""
        self.details_page = QWidget()
        self.details_page.setObjectName("designerPropertiesDetailsPage")
        page_layout = QVBoxLayout(self.details_page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(8)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("designerPropertiesScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        page_layout.addWidget(self.scroll, 1)

        self.error_label = QLabel("")
        self.error_label.setObjectName("designerFieldError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        page_layout.addWidget(self.error_label)
        page_layout.addWidget(self._build_actions())
        return self.details_page

    def _build_actions(self) -> QWidget:
        """The two things that act on a view as a whole: copy it, or remove it."""
        actions = QWidget()
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(6)

        self.duplicate_button = QPushButton("Duplicate")
        self.duplicate_button.setObjectName("designerDuplicateButton")
        self.duplicate_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.duplicate_button.setToolTip("Copy the selected view (Ctrl+D).")
        self.duplicate_button.clicked.connect(self._on_duplicate_clicked)
        actions_layout.addWidget(self.duplicate_button, 1)
        actions_layout.addWidget(self._build_delete_button(), 1)
        return actions

    def _on_duplicate_clicked(self) -> None:
        self.duplicate_requested.emit()

    def _build_delete_button(self) -> QPushButton:
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("designerDeleteButton")
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.clicked.connect(self._on_delete_clicked)
        return self.delete_button

    def _on_delete_clicked(self) -> None:
        self.delete_requested.emit()

    # Form

    def _rebuild(self, component: str) -> None:
        """Build the form for ``component`` from its property definitions."""
        self._dispose_form()
        form = QWidget()
        form.setObjectName("designerPropertiesForm")
        grid = QGridLayout(form)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(0, 50)

        self._fields = {}
        self._sections = []

        self.type_value = QLabel(NO_PARENT)
        self.parent_value = QLabel(NO_PARENT)
        for label in (self.type_value, self.parent_value):
            label.setObjectName("designerFieldValue")
            label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )

        row = self._add_heading(grid, 0, IDENTITY_SECTION)
        id_spec = property_spec(component, "id")
        if id_spec is not None:
            row = self._add_row(grid, row, id_spec.label, self._create_field(id_spec))
        row = self._add_row(grid, row, "Type", self.type_value)
        row = self._add_row(grid, row, "Parent", self.parent_value)

        section = ""
        for spec in properties_for(component):
            if spec.kind == KIND_ID:
                continue
            if spec.section != section:
                section = spec.section
                row = self._add_heading(grid, row, section)
            row = self._add_row(grid, row, spec.label, self._create_field(spec))
        grid.setRowStretch(row, 1)

        self.scroll.setWidget(form)
        self._form = form

    def _dispose_form(self) -> None:
        """Throw the current form away, so a new kind of component fits."""
        if self._form is None:
            return
        self.scroll.takeWidget()
        self._form.deleteLater()
        self._form = None

    def _add_heading(self, grid: QGridLayout, row: int, title: str) -> int:
        label = QLabel(title.upper())
        label.setObjectName("designerSection")
        grid.addWidget(label, row, 0, 1, 2)
        self._sections.append(title)
        return row + 1

    def _add_row(
        self,
        grid: QGridLayout,
        row: int,
        title: str,
        field: QWidget,
    ) -> int:
        label = QLabel(title)
        label.setObjectName("designerFieldLabel")
        label.setBuddy(field)
        grid.addWidget(
            label,
            row,
            0,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        )
        grid.addWidget(field, row, 1)
        return row + 1

    def _create_field(self, spec: PropertySpec) -> QWidget:
        """Build the widget one property is edited with."""
        if spec.kind == KIND_ID:
            field = self._create_id_field(spec)
        elif spec.kind == KIND_DIMENSION:
            field = self._create_dimension_field(spec)
        elif spec.kind == KIND_INT:
            field = self._create_int_field(spec)
        elif spec.kind == KIND_CHOICE:
            field = self._create_choice_field(spec)
        elif spec.kind == KIND_CHECK:
            field = self._create_check_field(spec)
        elif spec.kind == KIND_COLOR:
            field = self._create_colour_field(spec)
        else:
            field = self._create_text_field(spec)
        if spec.summary:
            field.setToolTip(spec.summary)
        self._fields[spec.key] = field
        return field

    def _create_id_field(self, spec: PropertySpec) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName("designerFieldInput")
        field.setPlaceholderText(spec.placeholder)
        field.textEdited.connect(self.id_changed.emit)
        return field

    def _create_text_field(self, spec: PropertySpec) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName("designerFieldInput")
        if spec.placeholder:
            field.setPlaceholderText(spec.placeholder)
        field.textEdited.connect(
            lambda text, key=spec.key: self.property_changed.emit(key, text)
        )
        return field

    def _create_colour_field(self, spec: PropertySpec) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName("designerFieldInput")
        if spec.placeholder:
            field.setPlaceholderText(spec.placeholder)
        field.textEdited.connect(
            lambda text, key=spec.key, widget=field: self._on_colour_edited(
                key, text, widget
            )
        )
        return field

    def _create_dimension_field(self, spec: PropertySpec) -> QComboBox:
        field = QComboBox()
        field.setObjectName("designerFieldInput")
        field.setEditable(True)
        field.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        field.addItems(spec.choices)
        field.lineEdit().setPlaceholderText(spec.placeholder or "120dp")
        field.currentTextChanged.connect(
            lambda text, key=spec.key: self._on_dimension_edited(key, text)
        )
        return field

    def _create_int_field(self, spec: PropertySpec) -> QSpinBox:
        field = QSpinBox()
        field.setObjectName("designerFieldInput")
        field.setRange(spec.minimum, spec.maximum)
        if spec.suffix:
            field.setSuffix(spec.suffix)
        field.setKeyboardTracking(False)
        field.valueChanged.connect(
            lambda value, key=spec.key: self.property_changed.emit(key, int(value))
        )
        return field

    def _create_choice_field(self, spec: PropertySpec) -> QComboBox:
        field = QComboBox()
        field.setObjectName("designerFieldInput")
        field.addItems(spec.choices)
        field.currentTextChanged.connect(
            lambda text, key=spec.key: self.property_changed.emit(key, text)
        )
        return field

    def _create_check_field(self, spec: PropertySpec) -> QCheckBox:
        field = QCheckBox()
        field.setObjectName("designerFieldCheck")
        field.toggled.connect(
            lambda checked, key=spec.key: self.property_changed.emit(
                key, bool(checked)
            )
        )
        return field

    def _on_dimension_edited(self, key: str, text: str) -> None:
        """Only a complete dimension is an edit; half-typed text waits."""
        value = normalise_dimension(text)
        if value is None:
            return
        self.property_changed.emit(key, value)

    def _on_colour_edited(self, key: str, text: str, widget: QLineEdit) -> None:
        text = text.strip()
        valid = not text or is_color(text)
        self._set_invalid(widget, not valid)
        if valid:
            self.property_changed.emit(key, text)

    # Values

    def _apply(self, key: str, value: object) -> None:
        """Show ``value`` in the field of ``key`` without reporting an edit."""
        widget = self._fields.get(key)
        if widget is None:
            return
        blocker = QSignalBlocker(widget)
        try:
            if isinstance(widget, QLineEdit):
                if widget.text() != str(value):
                    widget.setText(str(value))
                self._set_invalid(widget, False)
            elif isinstance(widget, QSpinBox):
                widget.setValue(int(value or 0))
            elif isinstance(widget, QComboBox):
                widget.setCurrentText(str(value))
            elif isinstance(widget, QCheckBox):
                widget.setChecked(bool(value))
        finally:
            del blocker

    @staticmethod
    def _set_invalid(widget: QWidget, invalid: bool) -> None:
        """Paint a refused value with the red border the style sheet asks for."""
        if bool(widget.property("invalid")) == invalid:
            return
        widget.setProperty("invalid", "true" if invalid else "false")
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def show_element(
        self,
        element: LayoutElement,
        parent_component: str | None = None,
        deletable: bool = True,
    ) -> None:
        """Show the values of ``element``, rebuilding the form if the kind changed.

        Elements of the same kind share their form, so switching between two
        buttons only swaps values - and each element keeps its own, because every
        value is read from the element, never cached by the panel.
        """
        if element.component != self._component:
            self._rebuild(element.component)
        self._component = element.component
        self._element_id = element.element_id

        self._apply("id", element.element_id)
        self.type_value.setText(element.component)
        self.parent_value.setText(parent_component or NO_PARENT)
        for spec in properties_for(element.component):
            if spec.kind == KIND_ID:
                continue
            self._apply(spec.key, element.property(spec.key, spec.default))

        self.empty_state.hide()
        self.details_page.show()
        self.set_delete_enabled(deletable)
        self.set_id_error(None)

    def clear(self) -> None:
        """Go back to the empty state, e.g. after deselecting or deleting."""
        self._component = ""
        self._element_id = ""
        if self._form is not None:
            self.type_value.setText(NO_PARENT)
            self.parent_value.setText(NO_PARENT)
            self._apply("id", "")
        self.details_page.hide()
        self.empty_state.show()
        self.set_id_error(None)

    def set_delete_enabled(self, enabled: bool) -> None:
        """Disable the actions that need a real view, e.g. for the root layout."""
        self.delete_button.setEnabled(enabled)
        self.delete_button.setToolTip(
            "Delete the selected view."
            if enabled
            else "The root layout cannot be deleted."
        )
        self.duplicate_button.setEnabled(enabled)
        self.duplicate_button.setToolTip(
            "Copy the selected view (Ctrl+D)."
            if enabled
            else "The root layout cannot be duplicated."
        )

    def set_id_error(self, message: str | None) -> None:
        """Show, or clear, the reason an identifier was refused."""
        field = self._fields.get("id")
        if field is not None:
            self._set_invalid(field, bool(message))
        self.error_label.setText(message or "")
        self.error_label.setVisible(bool(message))

    # State

    def element_type(self) -> str:
        """The component shown right now, or an empty string."""
        return self._component

    def is_empty(self) -> bool:
        """True while no element is selected."""
        return not self._component

    def empty_message(self) -> str:
        """Return the text the empty state currently shows."""
        return self.empty_title.text()

    @property
    def id_value(self) -> QLineEdit | None:
        """The field the identifier is typed into."""
        return self._fields.get("id")

    def field(self, key: str) -> QWidget | None:
        """The widget editing ``key``, if the selection has that property."""
        return self._fields.get(key)

    def field_value(self, key: str) -> object:
        """The value the field of ``key`` currently shows."""
        widget = self._fields.get(key)
        if isinstance(widget, QLineEdit):
            return widget.text()
        if isinstance(widget, QSpinBox):
            return widget.value()
        if isinstance(widget, QComboBox):
            return widget.currentText()
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        return None

    def property_keys(self) -> list[str]:
        """The properties the current selection exposes, in display order."""
        return list(self._fields)

    def has_property(self, key: str) -> bool:
        """True when the selected kind of view has an editable ``key``."""
        return key in self._fields

    def section_titles(self) -> list[str]:
        """The section headings of the form, in display order."""
        return list(self._sections)

