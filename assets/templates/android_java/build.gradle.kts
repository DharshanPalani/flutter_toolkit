// Top-level build file. Plugin versions are declared in settings.gradle.kts so
// that the Android Gradle Plugin is resolved before this file is evaluated.
tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
