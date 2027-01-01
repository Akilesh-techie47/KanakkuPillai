plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.yuvabiller.yuva_owner"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = "28.2.13676358"

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "com.yuvabiller.yuva_owner"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    buildTypes {
        getByName("release") {
            signingConfig = null
            isDebuggable = false
            versionNameSuffix = "-early-access"
        }
    }
}

// Isolated private release rehearsal only. Never a production build or signer path.
tasks.matching { it.name == "preReleaseBuild" }.configureEach {
    doFirst {
        check(providers.gradleProperty("privateUnsignedEarlyAccessCandidate").orNull == "true") {
            "Unsigned early-access candidate requires -PprivateUnsignedEarlyAccessCandidate=true."
        }
        check(android.defaultConfig.applicationId == "com.yuvabiller.yuva_owner") { "Unexpected application identity in this candidate." }
        check(android.buildTypes.getByName("release").signingConfig == null) { "Signing forbidden." }
        check(!rootProject.file("key.properties").exists() && !project.file("key.properties").exists()) {
            "Refusing rehearsal workspace containing signing properties."
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

// Isolated test candidate only. Sign separately after review.
android { buildTypes { getByName("debug") { signingConfig = null } } }
