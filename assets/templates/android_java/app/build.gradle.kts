plugins {
    id("com.android.application")
}

android {
    namespace = "{{ANDROID_IDENTIFIER}}"
    compileSdk = {{COMPILE_SDK}}

    defaultConfig {
        applicationId = "{{ANDROID_IDENTIFIER}}"
        minSdk = {{MIN_SDK}}
        targetSdk = {{TARGET_SDK}}
        versionCode = 1
        versionName = "1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
        }
    }
}
