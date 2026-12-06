from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import (
    DARK_THEME,
    LIGHT_THEME,
    load_theme,
    save_theme,
    set_widget_stylesheet,
)


class SettingsPage(QWidget):
    back_clicked = Signal()
    refresh_emulators_clicked = Signal()
    start_emulator_requested = Signal(str)
    stop_emulator_requested = Signal(str)
    reset_emulator_requested = Signal(str)
    theme_changed = Signal(str)

    # Mirrors installer.emulator_manager state values; kept local so the page stays a view.
    _STATE_LABELS = {
        "running": "Running",
        "booting": "Starting...",
        "stopped": "Stopped",
    }
    _STATE_STYLES = {
        "running": "font-size: 11px; font-weight: 600; color: #15803D;",
        "booting": "font-size: 11px; font-weight: 600; color: #B45309;",
        "stopped": "font-size: 11px; font-weight: 600; color: #77756F;",
    }

    def __init__(self):
        super().__init__()
        self.emulator_rows: dict[str, dict] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("settingsSidebar")
        sidebar.setFixedWidth(205)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(20, 20, 16, 18)
        sidebar_layout.setSpacing(12)

        sidebar_heading = QHBoxLayout()
        sidebar_heading.setContentsMargins(2, 0, 0, 0)
        sidebar_heading.setSpacing(8)

        self.back_button = QToolButton()
        self.back_button.setObjectName("settingsBackButton")
        self.back_button.setText("‹")
        self.back_button.setToolTip("Back to Projects")
        self.back_button.setAccessibleName("Back to Projects")
        self.back_button.setFixedSize(32, 32)
        self.back_button.clicked.connect(self.back_clicked.emit)
        sidebar_heading.addWidget(self.back_button)

        sidebar_title = QLabel("Settings")
        sidebar_title.setObjectName("settingsSidebarTitle")
        sidebar_title.setStyleSheet(
            "font-size: 16px; font-weight: 650; color: #242424;"
        )
        sidebar_heading.addWidget(sidebar_title)
        sidebar_heading.addStretch()
        sidebar_layout.addLayout(sidebar_heading)

        section_label = QLabel("TOOLS")
        section_label.setObjectName("settingsSectionLabel")
        section_label.setStyleSheet(
            "font-size: 10px; font-weight: 700; letter-spacing: 1px; "
            "color: #77756F; padding: 4px 8px; margin-top: 12px;"
        )
        sidebar_layout.addWidget(section_label)

        self.emulator_tab_button = QPushButton("Emulators")
        self.emulator_tab_button.setObjectName("settingsNavButton")
        self.emulator_tab_button.setCheckable(True)
        self.emulator_tab_button.setChecked(True)
        self.emulator_tab_button.setFixedHeight(40)
        self.emulator_tab_button.clicked.connect(
            lambda: self._show_section(0)
        )
        sidebar_layout.addWidget(self.emulator_tab_button)

        appearance_label = QLabel("PREFERENCES")
        appearance_label.setObjectName("settingsSectionLabel")
        appearance_label.setStyleSheet(
            "font-size: 10px; font-weight: 700; letter-spacing: 1px; "
            "color: #77756F; padding: 4px 8px; margin-top: 12px;"
        )
        sidebar_layout.addWidget(appearance_label)

        self.appearance_tab_button = QPushButton("Appearance")
        self.appearance_tab_button.setObjectName("settingsNavButton")
        self.appearance_tab_button.setCheckable(True)
        self.appearance_tab_button.setFixedHeight(40)
        self.appearance_tab_button.clicked.connect(
            lambda: self._show_section(1)
        )
        sidebar_layout.addWidget(self.appearance_tab_button)
        sidebar_layout.addStretch()

        root.addWidget(sidebar)

        self.content_stack = QStackedWidget()
        self.emulators_content = QWidget()
        self.emulators_content.setObjectName("settingsContent")
        content_layout = QVBoxLayout(self.emulators_content)
        content_layout.setContentsMargins(28, 24, 28, 24)
        content_layout.setSpacing(0)

        heading = QHBoxLayout()
        title = QLabel("Emulator management")
        title.setStyleSheet(
            "font-size: 20px; font-weight: 650; color: #242424;"
        )
        heading.addWidget(title, 1)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setObjectName("settingsRefreshButton")
        self.refresh_button.setFixedSize(82, 32)
        self.refresh_button.clicked.connect(self.refresh_emulators_clicked.emit)
        heading.addWidget(self.refresh_button)
        content_layout.addLayout(heading)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: #E5E7EB;")
        content_layout.addWidget(divider)
        content_layout.addSpacing(14)

        # Temporarily hide the AVD location from the settings UI.
        # self.avd_home_label = QLabel("")
        # self.avd_home_label.setWordWrap(True)
        # self.avd_home_label.setStyleSheet(
        #     "font-size: 11px; color: #77756F; margin-bottom: 8px;"
        # )
        # content_layout.addWidget(self.avd_home_label)

        self.emulator_list = QListWidget()
        self.emulator_list.setStyleSheet("""
            QListWidget {
                background-color: #FFFFFF;
                border: 1px solid #E5E7EB;
                border-radius: 6px;
                color: #242424;
                font-size: 13px;
                padding: 4px;
            }
            QListWidget::item {
                padding: 0px;
                border-bottom: 1px solid #F3F4F6;
            }
        """)
        content_layout.addWidget(self.emulator_list, 1)
        self.emulator_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "font-size: 12px; color: #77756F; margin-top: 10px;"
        )
        content_layout.addWidget(self.status_label)
        self.content_stack.addWidget(self.emulators_content)

        self.appearance_content = QWidget()
        self.appearance_content.setObjectName("appearanceContent")
        appearance_layout = QVBoxLayout(self.appearance_content)
        appearance_layout.setContentsMargins(34, 30, 34, 30)
        appearance_layout.setSpacing(0)

        appearance_title = QLabel("Appearance")
        appearance_title.setStyleSheet(
            "font-size: 20px; font-weight: 650; color: #242424; "
            "padding: 3px 4px 6px 4px;"
        )
        appearance_layout.addWidget(appearance_title)
        appearance_layout.addSpacing(10)
        appearance_divider = QFrame()
        appearance_divider.setFrameShape(QFrame.Shape.HLine)
        appearance_divider.setStyleSheet("color: #E5E7EB;")
        appearance_layout.addWidget(appearance_divider)
        appearance_layout.addSpacing(20)

        appearance_card = QWidget()
        appearance_card.setObjectName("appearanceCard")
        appearance_card.setStyleSheet("""
            QWidget#appearanceCard {
                background-color: #F8FAFC;
                border: 1px solid #E5E7EB;
                border-radius: 7px;
            }
            QWidget#appearanceCard QLabel {
                background-color: transparent;
            }
        """)
        card_layout = QHBoxLayout(appearance_card)
        card_layout.setContentsMargins(20, 17, 20, 17)
        card_layout.setSpacing(20)

        theme_title = QLabel("Theme")
        theme_title.setObjectName("themeTitle")
        theme_title.setStyleSheet(
            "font-size: 14px; font-weight: 600; color: #242424; "
            "padding-left: 2px;"
        )
        card_layout.addWidget(theme_title, 1)

        self.theme_selector = QComboBox()
        self.theme_selector.setObjectName("themeSelector")
        self.theme_selector.setFixedSize(148, 38)
        self.theme_selector.addItem("Light", LIGHT_THEME)
        self.theme_selector.addItem("Dark", DARK_THEME)
        self.theme_selector.setStyleSheet("""
            QComboBox#themeSelector {
                background-color: #FFFFFF;
                color: #242424;
                border: 1px solid #D1D5DB;
                border-radius: 6px;
                padding: 0 30px 0 12px;
                font-size: 12px;
                font-weight: 600;
            }
            QComboBox#themeSelector:hover {
                border-color: #9CA3AF;
            }
            QComboBox#themeSelector:focus {
                border-color: #2563EB;
            }
            QComboBox#themeSelector::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 28px;
                border-left: 1px solid #E5E7EB;
            }
            QComboBox#themeSelector QAbstractItemView {
                background-color: #FFFFFF;
                color: #242424;
                border: 1px solid #D1D5DB;
                selection-background-color: #EAF2FF;
                outline: none;
                padding: 4px;
            }
            QComboBox#themeSelector QAbstractItemView::item {
                min-height: 28px;
                padding: 6px 9px;
                border-radius: 4px;
            }
        """)
        selected_theme = load_theme()
        self.theme_selector.setCurrentIndex(
            self.theme_selector.findData(selected_theme)
        )
        self.theme_selector.currentIndexChanged.connect(
            self._on_theme_selected
        )
        card_layout.addWidget(self.theme_selector)
        appearance_layout.addWidget(appearance_card)
        appearance_layout.addStretch()
        self.content_stack.addWidget(self.appearance_content)
        root.addWidget(self.content_stack, 1)

        self.setStyleSheet("""
            QWidget#settingsSidebar {
                background-color: #F8FAFC;
                border-right: 1px solid #E5E7EB;
            }
            QWidget#settingsSidebar QLabel {
                background-color: transparent;
            }
            QWidget#settingsContent, QWidget#appearanceContent {
                background-color: #FFFFFF;
            }
            QWidget#settingsContent QLabel,
            QWidget#appearanceContent QLabel {
                background-color: transparent;
            }
            QPushButton#settingsNavButton {
                background-color: transparent;
                color: #404040;
                border: none;
                border-radius: 5px;
                font-size: 12px;
                font-weight: 600;
                text-align: left;
                padding: 0 12px;
            }
            QPushButton#settingsNavButton:checked {
                background-color: #EAF2FF;
                color: #1D4ED8;
            }
            QToolButton#settingsBackButton {
                background-color: transparent;
                color: #404040;
                border: 1px solid transparent;
                border-radius: 5px;
                font-size: 28px;
                padding-bottom: 4px;
            }
            QToolButton#settingsBackButton:hover {
                background-color: #F3F4F6;
                border-color: #E5E7EB;
            }
            QPushButton#settingsRefreshButton {
                background-color: #FFFFFF;
                color: #404040;
                border: 1px solid #D1D5DB;
                border-radius: 5px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#settingsRefreshButton:hover {
                background-color: #F9FAFB;
                border-color: #9CA3AF;
            }
        """)

    def _show_section(self, index: int):
        self.content_stack.setCurrentIndex(index)
        self.emulator_tab_button.setChecked(index == 0)
        self.appearance_tab_button.setChecked(index == 1)

    def _on_theme_selected(self, index: int):
        theme = self.theme_selector.itemData(index)
        if theme not in (LIGHT_THEME, DARK_THEME):
            return
        save_theme(theme)
        self.theme_changed.emit(theme)

    def set_emulators(self, emulators: list, avd_home: str | Path):
        """Render one row per emulator with Start, Stop and Reset actions.

        ``emulators`` accepts status dictionaries from
        :func:`installer.emulator_manager.list_avd_statuses` or plain names.
        """
        avd_home = Path(avd_home)
        self.emulator_list.clear()
        self.emulator_rows = {}

        for entry in emulators:
            info = self._emulator_info(entry)
            if not info["name"]:
                continue
            self._add_emulator_row(info, avd_home)

        count = len(self.emulator_rows)
        if not count:
            self.set_status_message("No emulators found in this location.", success=False)
            return

        running = sum(
            1 for info in self.emulator_rows.values() if info["state"] != "stopped"
        )
        summary = f"{count} emulator{'s' if count != 1 else ''} available"
        summary += f" · {running} running" if running else " · all stopped"
        self.set_status_message(summary, success=True)

    @staticmethod
    def _emulator_info(entry) -> dict:
        if isinstance(entry, dict):
            return {
                "name": str(entry.get("name") or ""),
                "state": str(entry.get("state") or "stopped"),
            }
        return {"name": str(entry), "state": "stopped"}

    def _action_button(self, text: str, accessible_name: str, is_primary: bool) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(
            "emulatorPrimaryAction" if is_primary else "emulatorActionButton"
        )
        button.setAccessibleName(accessible_name)
        button.setToolTip(accessible_name)
        button.setFixedSize(52, 24)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if is_primary:
            stylesheet = (
                "QPushButton#emulatorPrimaryAction { background-color: #2563EB; "
                "color: #FFFFFF; border: none; border-radius: 5px; font-size: 11px; "
                "font-weight: 600; }"
                " QPushButton#emulatorPrimaryAction:hover { background-color: #1D4ED8; }"
                " QPushButton#emulatorPrimaryAction:disabled { background-color: #93B4F5; "
                "color: #FFFFFF; }"
            )
        else:
            stylesheet = (
                "QPushButton#emulatorActionButton { background-color: #FFFFFF; "
                "color: #404040; border: 1px solid #D1D5DB; border-radius: 5px; "
                "font-size: 11px; font-weight: 600; }"
                " QPushButton#emulatorActionButton:hover { background-color: #F9FAFB; "
                "border-color: #9CA3AF; }"
                " QPushButton#emulatorActionButton:disabled { color: #A3A3A3; "
                "border-color: #E5E7EB; background-color: #F9FAFB; }"
            )
        set_widget_stylesheet(button, stylesheet)
        return button

    def _add_emulator_row(self, info: dict, avd_home: Path):
        name = info["name"]
        state = info["state"] if info["state"] in self._STATE_LABELS else "stopped"

        row = QWidget()
        row.setObjectName("emulatorRow")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(11, 3, 8, 3)
        row_layout.setSpacing(6)

        name_label = QLabel(name)
        name_label.setObjectName("emulatorName")
        name_label.setMinimumWidth(0)
        set_widget_stylesheet(
            name_label,
            "font-size: 13px; font-weight: 600; color: #242424; background-color: transparent;",
        )
        row_layout.addWidget(name_label, 1)

        state_label = QLabel(self._STATE_LABELS[state])
        state_label.setObjectName("emulatorStateLabel")
        set_widget_stylesheet(
            state_label, self._STATE_STYLES[state] + " background-color: transparent;"
        )
        row_layout.addWidget(state_label)

        start_button = self._action_button("Start", f"Start emulator {name}", True)
        stop_button = self._action_button("Stop", f"Stop emulator {name}", False)
        reset_button = self._action_button("Reset", f"Reset emulator {name}", False)
        start_button.setEnabled(state == "stopped")
        stop_button.setEnabled(state != "stopped")
        start_button.clicked.connect(
            lambda _checked=False, avd=name: self.start_emulator_requested.emit(avd)
        )
        stop_button.clicked.connect(
            lambda _checked=False, avd=name: self.stop_emulator_requested.emit(avd)
        )
        reset_button.clicked.connect(
            lambda _checked=False, avd=name: self.reset_emulator_requested.emit(avd)
        )
        row_layout.addWidget(start_button)
        row_layout.addWidget(stop_button)
        row_layout.addWidget(reset_button)

        item = QListWidgetItem(name)
        item.setToolTip(str(avd_home / f"{name}.avd"))
        item.setSizeHint(QSize(0, 32))
        self.emulator_list.addItem(item)
        self.emulator_list.setItemWidget(item, row)

        self.emulator_rows[name] = {
            "state": state,
            "widget": row,
            "status": state_label,
            "start": start_button,
            "stop": stop_button,
            "reset": reset_button,
        }

    def set_status_message(self, message: str, success: bool = True):
        set_widget_stylesheet(
            self.status_label,
            "font-size: 12px; margin-top: 10px; "
            + ("color: #77756F;" if success else "color: #DC2626;"),
        )
        self.status_label.setText(message)

    def set_error(self, message: str):
        self.emulator_list.clear()
        self.emulator_rows = {}
        set_widget_stylesheet(
            self.status_label,
            "font-size: 12px; color: #DC2626; margin-top: 10px;",
        )
        self.status_label.setText(message)

