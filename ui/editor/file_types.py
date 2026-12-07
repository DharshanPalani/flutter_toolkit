"""Language and editing-mode registry for the built-in code editor.

The registry describes each supported file type declaratively so the editor
widgets never need per-format branches:

* :func:`language_for_path` selects the syntax rules used for highlighting and
  autocomplete.
* :func:`editor_modes_for_path` lists the editing modes a file supports. XML
  layout files already advertise a future ``design`` mode so a visual layout
  designer can be attached later without changing the file-opening code.
"""

from dataclasses import dataclass
from pathlib import Path

MODE_CODE = "code"
MODE_DESIGN = "design"

LANGUAGE_PLAIN = "plain"
LANGUAGE_JAVA = "java"
LANGUAGE_XML = "xml"
LANGUAGE_GRADLE = "gradle"
LANGUAGE_PROPERTIES = "properties"


@dataclass(frozen=True)
class EditorMode:
    """An editing mode a file can be opened in (Code today, Design later)."""

    id: str
    label: str
    available: bool = True
    description: str = ""


@dataclass(frozen=True)
class LanguageSpec:
    """Syntax description for one file type."""

    id: str
    label: str
    keywords: tuple[str, ...] = ()


JAVA_KEYWORDS = (
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "final", "finally", "float", "for", "goto", "if", "implements",
    "import", "instanceof", "int", "interface", "long", "native", "new",
    "package", "private", "protected", "public", "return", "short", "static",
    "strictfp", "super", "switch", "synchronized", "this", "throw", "throws",
    "transient", "try", "void", "volatile", "while", "true", "false", "null",
    "String", "Integer", "Long", "Double", "Float", "Boolean", "Character",
    "Object", "List", "Map", "Set", "Bundle", "View", "Activity", "Intent",
)

GRADLE_KEYWORDS = (
    "plugins", "buildscript", "allprojects", "repositories", "dependencies",
    "pluginManagement", "dependencyResolutionManagement", "include", "apply",
    "from", "implementation", "api", "compileOnly", "runtimeOnly",
    "testImplementation", "androidTestImplementation", "id", "version",
    "task", "doLast", "def", "ext", "if", "else", "for", "while", "return",
    "true", "false", "null", "android", "namespace", "compileSdk", "minSdk",
    "targetSdk", "applicationId", "versionCode", "versionName", "buildTypes",
    "release", "debug", "signingConfigs", "compileOptions", "jvmTarget",
    "sourceCompatibility", "targetCompatibility", "kotlinOptions",
)

LANGUAGES = {
    LANGUAGE_JAVA: LanguageSpec(LANGUAGE_JAVA, "Java", JAVA_KEYWORDS),
    LANGUAGE_XML: LanguageSpec(LANGUAGE_XML, "XML"),
    LANGUAGE_GRADLE: LanguageSpec(LANGUAGE_GRADLE, "Gradle", GRADLE_KEYWORDS),
    LANGUAGE_PROPERTIES: LanguageSpec(LANGUAGE_PROPERTIES, "Properties"),
    LANGUAGE_PLAIN: LanguageSpec(LANGUAGE_PLAIN, "Text"),
}

_EXTENSION_LANGUAGES = {
    ".java": LANGUAGE_JAVA,
    ".xml": LANGUAGE_XML,
    ".gradle": LANGUAGE_GRADLE,
    ".kts": LANGUAGE_GRADLE,
    ".properties": LANGUAGE_PROPERTIES,
    ".pro": LANGUAGE_PLAIN,
    ".md": LANGUAGE_PLAIN,
    ".txt": LANGUAGE_PLAIN,
    ".json": LANGUAGE_PLAIN,
    ".yml": LANGUAGE_PLAIN,
    ".yaml": LANGUAGE_PLAIN,
}

_GRADLE_FILE_NAMES = frozenset(
    {
        "build.gradle",
        "build.gradle.kts",
        "settings.gradle",
        "settings.gradle.kts",
        "gradle.properties",
        "gradlew",
        "gradlew.bat",
    }
)

_CODE_MODE = EditorMode(MODE_CODE, "Code")
_DESIGN_MODE = EditorMode(
    MODE_DESIGN,
    "Design",
    available=False,
    description="Visual layout designer (coming soon)",
)


def is_editable_path(path: str | Path) -> bool:
    """Return True when the file is a supported source or configuration file."""
    file_path = Path(path)
    if file_path.name.lower() in _GRADLE_FILE_NAMES:
        return True
    return file_path.suffix.lower() in _EXTENSION_LANGUAGES


def language_for_path(path: str | Path) -> LanguageSpec:
    """Return the syntax description for a file, defaulting to plain text."""
    file_path = Path(path)
    if file_path.name.lower() in _GRADLE_FILE_NAMES:
        return LANGUAGES[LANGUAGE_GRADLE]
    return LANGUAGES.get(
        _EXTENSION_LANGUAGES.get(file_path.suffix.lower(), LANGUAGE_PLAIN),
        LANGUAGES[LANGUAGE_PLAIN],
    )


def is_xml_layout(path: str | Path) -> bool:
    """Return True for Android layout XML files (``res/layout*/*.xml``)."""
    file_path = Path(path)
    if file_path.suffix.lower() != ".xml":
        return False
    parents = [part.lower() for part in file_path.parent.parts]
    return "res" in parents and any(part.startswith("layout") for part in parents)


def editor_modes_for_path(path: str | Path) -> tuple[EditorMode, ...]:
    """Return the editing modes a file supports, Code always coming first.

    XML layouts also list the Design mode. It is marked unavailable until the
    visual layout designer is implemented, which lets the tab show the future
    entry without pretending the feature exists.
    """
    modes = [_CODE_MODE]
    if is_xml_layout(path):
        modes.append(_DESIGN_MODE)
    return tuple(modes)
