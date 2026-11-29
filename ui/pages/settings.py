from pathlib import Path

from PySide6.QtCore import Signal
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
    theme_changed = Signal(str)

    def __init__(self):
        super().__init__()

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

        description = QLabel(
            "Android Virtual Devices available to Flutter Toolkit."
        )
        description.setStyleSheet(
            "font-size: 12px; color: #77756F; margin: 8px 0 18px 0;"
        )
        content_layout.addWidget(description)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: #E5E7EB;")
        content_layout.addWidget(divider)
        content_layout.addSpacing(14)

        self.avd_home_label = QLabel("")
        self.avd_home_label.setWordWrap(True)
        self.avd_home_label.setStyleSheet(
            "font-size: 11px; color: #77756F; margin-bottom: 8px;"
        )
        content_layout.addWidget(self.avd_home_label)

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
                padding: 11px 10px;
                border-bottom: 1px solid #F3F4F6;
            }
        """)
        content_layout.addWidget(self.emulator_list, 1)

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

    def set_emulators(self, names: list[str], avd_home: str | Path):
        avd_home = Path(avd_home)
        self.avd_home_label.setText(f"AVD location: {avd_home}")
        self.emulator_list.clear()
        for name in names:
            item = QListWidgetItem(name)
            item.setToolTip(str(avd_home / f"{name}.avd"))
            self.emulator_list.addItem(item)

        count = len(names)
        if count:
            set_widget_stylesheet(
                self.status_label,
                "font-size: 12px; color: #77756F; margin-top: 10px;"
            )
            self.status_label.setText(
                f"{count} emulator{'s' if count != 1 else ''} available"
            )
        else:
            set_widget_stylesheet(
                self.status_label,
                "font-size: 12px; color: #77756F; margin-top: 10px;"
            )
            self.status_label.setText("No emulators found in this location.")

    def set_error(self, message: str):
        self.emulator_list.clear()
        self.avd_home_label.clear()
        set_widget_stylesheet(
            self.status_label,
            "font-size: 12px; color: #DC2626; margin-top: 10px;"
        )
        self.status_label.setText(message)
