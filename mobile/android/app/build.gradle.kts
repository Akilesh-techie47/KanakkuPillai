plugins {
    id("com.android.application")
    id("dev.flutter.flutter-gradle-plugin")
}
android {
    namespace = "com.kanakkupillai.mobile"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = "28.2.13676358"
    buildTypes {
        getByName("debug") { signingConfig = null }
        getByName("release") {
            signingConfig = null
            isDebuggable = false
            versionNameSuffix = "-early-access"
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    defaultConfig {
        applicationId = "com.kanakkupillai.mobile"
        minSdk = 26
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }
}
flutter { source = "../.." }
// Isolated private release rehearsal only. Never a production build or signer path.
tasks.matching { it.name == "preReleaseBuild" }.configureEach {
    doFirst {
        check(providers.gradleProperty("privateUnsignedEarlyAccessCandidate").orNull == "true") {
            "Unsigned early-access candidate requires -PprivateUnsignedEarlyAccessCandidate=true."
        }
        check(android.defaultConfig.applicationId == "com.kanakkupillai.mobile") { "Unexpected application identity in this candidate." }
        check(android.buildTypes.getByName("release").signingConfig == null) { "Signing forbidden." }
        check(!rootProject.file("key.properties").exists() && !project.file("key.properties").exists()) {
            "Refusing rehearsal workspace containing signing properties."
        }
    }
}
