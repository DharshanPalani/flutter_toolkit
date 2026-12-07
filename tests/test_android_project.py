import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from installer.android_project import (
    ANDROID_GRADLE_PLUGIN_VERSION,
    GRADLE_VERSION,
    GRADLE_WRAPPER_JAR_SHA256,
    TEMPLATE_ROOT,
    WRAPPER_FILES,
    android_build_environment,
    android_gradle_command,
    create_android_project,
    debug_apk_path,
    default_android_identifier,
    gradle_distribution_url,
    launch_component,
    missing_wrapper_files,
    read_wrapper_gradle_version,
    render_android_project,
    template_directory,
    verify_android_wrapper,
    wrapper_jar_is_valid,
    wrapper_jar_sha256,
)
from installer.env_manager import resolve_install_paths
from ui.editor.file_types import MODE_CODE, MODE_DESIGN, editor_modes_for_path


class TestAndroidJavaTemplate(unittest.TestCase):
    def test_template_bundles_every_gradle_wrapper_file(self):
        for relative in WRAPPER_FILES:
            with self.subTest(relative=relative):
                self.assertTrue(
                    (TEMPLATE_ROOT / relative).is_file(),
                    f"The bundled Android template is missing '{relative}'.",
                )

    def test_template_wrapper_jar_is_the_official_gradle_wrapper(self):
        jar_path = TEMPLATE_ROOT / "gradle" / "wrapper" / "gradle-wrapper.jar"

        self.assertTrue(wrapper_jar_is_valid(jar_path))
        self.assertEqual(wrapper_jar_sha256(jar_path), GRADLE_WRAPPER_JAR_SHA256)

    def test_wrapper_properties_pin_the_shared_gradle_distribution(self):
        properties = (TEMPLATE_ROOT / "gradle" / "wrapper" / "gradle-wrapper.properties").read_text(
            encoding="utf-8"
        )

        self.assertIn("distributionBase=GRADLE_USER_HOME", properties)
        self.assertIn("zipStoreBase=GRADLE_USER_HOME", properties)
        self.assertIn("gradle-{{GRADLE_VERSION}}-all.zip", properties)
        self.assertEqual(
            gradle_distribution_url(),
            f"https://services.gradle.org/distributions/gradle-{GRADLE_VERSION}-all.zip",
        )

    def test_template_defaults_match_the_supported_toolchain(self):
        properties = (TEMPLATE_ROOT / "gradle.properties").read_text(encoding="utf-8")
        app_build = (TEMPLATE_ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        settings = (TEMPLATE_ROOT / "settings.gradle.kts").read_text(encoding="utf-8")

        self.assertIn("org.gradle.jvmargs={{GRADLE_JVMARGS}}", properties)
        self.assertIn("android.useAndroidX=true", properties)
        # Keeps the pure-Java APK free of the Kotlin stdlib that AGP 9 injects by default.
        self.assertIn("android.builtInKotlin=false", properties)
        self.assertIn('id("com.android.application") version "{{AGP_VERSION}}"', settings)
        self.assertIn("dependencyResolutionManagement", settings)
        self.assertIn("compileSdk = {{COMPILE_SDK}}", app_build)
        self.assertIn("JavaVersion.VERSION_17", app_build)

    def test_template_ships_the_activity_layout_opened_by_design_mode(self):
        layout = (
            TEMPLATE_ROOT
            / "app"
            / "src"
            / "main"
            / "res"
            / "layout"
            / "activity_main.xml"
        )

        self.assertTrue(
            layout.is_file(),
            "The bundled Android template is missing res/layout/activity_main.xml; "
            "without it no generated project has a layout to open in Design mode.",
        )
        content = layout.read_text(encoding="utf-8")
        self.assertIn('android:text="@string/app_greeting"', content)
        self.assertNotIn("{{", content)

        # Design mode is only offered for res/layout* XML files, so the template
        # has to keep the layout under exactly that resource folder.
        self.assertEqual(
            [mode.id for mode in editor_modes_for_path(layout)],
            [MODE_DESIGN, MODE_CODE],
        )

        main_activity = (
            TEMPLATE_ROOT
            / "app"
            / "src"
            / "main"
            / "java"
            / "{{PACKAGE_PATH}}"
            / "MainActivity.java"
        ).read_text(encoding="utf-8")
        self.assertIn("setContentView(R.layout.activity_main);", main_activity)


class TestAndroidProjectRendering(unittest.TestCase):
    def _render(self, target: Path, **kwargs) -> dict:
        options = {"total_ram_gib": 8.0, "android_sdk_path": r"D:\mobile_app_development\android-sdk"}
        options.update(kwargs)
        return render_android_project(target, "sample_app", "com.example.sample_app", **options)

    def test_render_copies_the_wrapper_and_substitutes_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"

            result = self._render(target)

            for relative in WRAPPER_FILES:
                with self.subTest(relative=relative):
                    self.assertTrue((target / relative).is_file())
            self.assertEqual(
                wrapper_jar_sha256(target / "gradle" / "wrapper" / "gradle-wrapper.jar"),
                GRADLE_WRAPPER_JAR_SHA256,
            )
            self.assertEqual(result["gradle_version"], GRADLE_VERSION)
            self.assertEqual(result["agp_version"], ANDROID_GRADLE_PLUGIN_VERSION)
            self.assertEqual(missing_wrapper_files(target), [])
            self.assertEqual(read_wrapper_gradle_version(target), GRADLE_VERSION)

            main_activity = (
                target / "app" / "src" / "main" / "java" / "com" / "example" / "sample_app" / "MainActivity.java"
            )
            self.assertTrue(main_activity.is_file())
            self.assertIn("package com.example.sample_app;", main_activity.read_text(encoding="utf-8"))

            strings = target / "app" / "src" / "main" / "res" / "values" / "strings.xml"
            self.assertIn("sample_app", strings.read_text(encoding="utf-8"))

            layout = (
                target / "app" / "src" / "main" / "res" / "layout" / "activity_main.xml"
            )
            self.assertTrue(layout.is_file())
            self.assertIn("@string/app_greeting", layout.read_text(encoding="utf-8"))
            self.assertEqual(
                [mode.id for mode in editor_modes_for_path(layout)],
                [MODE_DESIGN, MODE_CODE],
            )

            settings = (target / "settings.gradle.kts").read_text(encoding="utf-8")
            self.assertIn('rootProject.name = "sample_app"', settings)
            self.assertIn(f'version "{ANDROID_GRADLE_PLUGIN_VERSION}"', settings)

            app_build = (target / "app" / "build.gradle.kts").read_text(encoding="utf-8")
            self.assertIn('namespace = "com.example.sample_app"', app_build)
            self.assertNotIn("{{", app_build)

            for created in result["files"]:
                if created.endswith(".jar"):
                    continue
                self.assertNotIn("{{", Path(created).read_text(encoding="utf-8", errors="replace"))

    def test_render_preserves_wrapper_line_endings_and_writes_local_properties(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"

            result = self._render(target)

            batch_file = (target / "gradlew.bat").read_bytes()
            self.assertIn(b"\r\n", batch_file)
            self.assertNotIn(b"{{", batch_file)

            local_properties = Path(result["local_properties"])
            self.assertEqual(local_properties, target / "local.properties")
            written = local_properties.read_text(encoding="utf-8")
            self.assertIn("sdk.dir=D\\:\\", written)
            self.assertIn("mobile_app_development\\\\android-sdk", written)

    def test_render_uses_ram_aware_gradle_jvmargs(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"

            self._render(target, total_ram_gib=8.0)

            properties = (target / "gradle.properties").read_text(encoding="utf-8")
            self.assertIn("org.gradle.jvmargs=-Xmx2G", properties)

    def test_render_without_sdk_path_skips_local_properties(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"

            result = render_android_project(target, "sample_app", total_ram_gib=8.0)

            self.assertIsNone(result["local_properties"])
            self.assertFalse((target / "local.properties").exists())
            self.assertEqual(result["android_identifier"], "com.example.sample_app")

    def test_render_refuses_to_overwrite_an_existing_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"
            target.mkdir()
            (target / "keep.txt").write_text("existing", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "not empty"):
                self._render(target)

    def test_render_requires_a_wrapper_in_the_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty_template = Path(tmp) / "template"
            empty_template.mkdir()

            with self.assertRaisesRegex(RuntimeError, "Gradle Wrapper"):
                render_android_project(
                    Path(tmp) / "project",
                    "sample_app",
                    template_dir=empty_template,
                    total_ram_gib=8.0,
                )

    def test_android_identifier_validation_and_default(self):
        self.assertEqual(default_android_identifier("sample_app"), "com.example.sample_app")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "application id"):
                render_android_project(
                    Path(tmp) / "invalid_identifier",
                    "sample_app",
                    android_identifier="com..example",
                    total_ram_gib=8.0,
                )
            with self.assertRaisesRegex(ValueError, "Java keyword"):
                render_android_project(
                    Path(tmp) / "keyword_identifier",
                    "sample_app",
                    android_identifier="com.class.app",
                    total_ram_gib=8.0,
                )


class TestAndroidTemplateDirectory(unittest.TestCase):
    def test_template_directory_resolves_the_bundled_template(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FLUTTER_TOOLKIT_ANDROID_TEMPLATE", None)
            self.assertEqual(template_directory(), TEMPLATE_ROOT)

    def test_template_directory_honors_the_environment_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            override = Path(tmp) / "custom_template"
            override.mkdir()

            with mock.patch.dict(
                os.environ,
                {"FLUTTER_TOOLKIT_ANDROID_TEMPLATE": str(override)},
                clear=False,
            ):
                self.assertEqual(template_directory(), override)

    def test_template_directory_falls_back_to_the_pyinstaller_bundle_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle_root = Path(tmp) / "bundle"
            bundled = bundle_root / "assets" / "templates" / "android_java"
            bundled.mkdir(parents=True)

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("FLUTTER_TOOLKIT_ANDROID_TEMPLATE", None)
                with mock.patch.object(sys, "_MEIPASS", str(bundle_root), create=True):
                    self.assertEqual(template_directory(), bundled)

    def test_template_directory_ignores_a_missing_override(self):
        with mock.patch.dict(
            os.environ,
            {"FLUTTER_TOOLKIT_ANDROID_TEMPLATE": str(Path("missing") / "template")},
            clear=False,
        ):
            self.assertEqual(template_directory(), TEMPLATE_ROOT)


class TestCreateAndroidProject(unittest.TestCase):
    def test_creates_the_project_inside_the_selected_parent_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / "parent folder"
            parent.mkdir()

            result = create_android_project(parent, "sample_android", total_ram_gib=8.0)

            target = parent / "sample_android"
            self.assertEqual(Path(result["path"]), target)
            self.assertEqual(result["android_identifier"], "com.example.sample_android")
            self.assertTrue((target / "settings.gradle.kts").is_file())
            self.assertTrue((target / "gradlew.bat").is_file())
            self.assertEqual(missing_wrapper_files(target), [])

    def test_rejects_a_missing_parent_folder_and_an_existing_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / "parent"
            with self.assertRaisesRegex(ValueError, "does not exist"):
                create_android_project(parent, "sample_android")

            parent.mkdir()
            (parent / "sample_android").mkdir()
            with self.assertRaisesRegex(ValueError, "already exists"):
                create_android_project(parent, "sample_android")

    def test_launch_component_targets_the_template_main_activity(self):
        self.assertEqual(
            launch_component("com.example.sample_android"),
            "com.example.sample_android/.MainActivity",
        )
        with self.assertRaisesRegex(ValueError, "application id"):
            launch_component("not a package")


class TestAndroidBuildHelpers(unittest.TestCase):
    def test_build_command_runs_the_bundled_gradlew(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"
            render_android_project(target, "sample_app", total_ram_gib=8.0)

            program, native_arguments = android_gradle_command(target)
            version_program, version_arguments = android_gradle_command(target, ("--version",))

            self.assertEqual(program, "cmd.exe")
            self.assertTrue(native_arguments.startswith('/d /s /c "'))
            self.assertIn("gradlew.bat", native_arguments)
            self.assertIn("assembleDebug", native_arguments)
            self.assertEqual(version_program, "cmd.exe")
            self.assertIn("--version", version_arguments)

    def test_build_command_requires_an_existing_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "Gradle Wrapper"):
                android_gradle_command(Path(tmp))

    def test_debug_apk_path_matches_the_assemble_debug_output(self):
        apk = debug_apk_path(r"D:\Projects\sample_app")

        self.assertEqual(
            apk,
            Path(r"D:\Projects\sample_app") / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk",
        )

    def test_build_environment_points_at_managed_tool_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mobile_app_development"
            paths = resolve_install_paths(root)
            java_home = Path(tmp) / "jdk-17"
            (java_home / "bin").mkdir(parents=True)
            (java_home / "bin" / "java.exe").write_text("", encoding="utf-8")
            installation = {
                "root_path": str(root),
                "paths": {key: str(value) for key, value in paths.items()},
                "environment": {"variables": {"JAVA_HOME": {"installed": str(java_home)}}},
            }

            with mock.patch.dict(os.environ, {"JAVA_HOME": ""}):
                env = android_build_environment(installation)

            self.assertEqual(env["ANDROID_HOME"], str(paths["android"]))
            self.assertEqual(env["ANDROID_SDK_ROOT"], str(paths["android"]))
            self.assertEqual(env["GRADLE_USER_HOME"], str(paths["gradle_home"]))
            self.assertEqual(env["JAVA_HOME"], str(java_home))
            self.assertIn(str(java_home / "bin"), env["PATH"].split(os.pathsep))

    def test_build_environment_honors_an_explicit_java_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mobile_app_development"
            paths = resolve_install_paths(root)
            installation = {
                "root_path": str(root),
                "paths": {key: str(value) for key, value in paths.items()},
            }
            explicit_java = Path(r"C:\Program Files\Java\jdk-17")

            env = android_build_environment(installation, java_home=explicit_java)

            self.assertEqual(env["JAVA_HOME"], str(explicit_java))
            self.assertIn(str(explicit_java / "bin"), env["PATH"].split(os.pathsep))

    def test_wrapper_verification_reports_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample_app"

            report = verify_android_wrapper(target)

            self.assertFalse(report["ok"])
            self.assertFalse(report["jar_valid"])
            self.assertEqual(report["missing"], list(WRAPPER_FILES))

            render_android_project(target, "sample_app", total_ram_gib=8.0)
            report = verify_android_wrapper(target)

            self.assertTrue(report["ok"])
            self.assertTrue(report["jar_genuine"])
            self.assertEqual(report["gradle_version"], GRADLE_VERSION)


if __name__ == "__main__":
    unittest.main()
