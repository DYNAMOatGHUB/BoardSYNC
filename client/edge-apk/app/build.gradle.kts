plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.hilt)
    alias(libs.plugins.ksp)
}

android {
    namespace = "com.edge.smartboard"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.edge.smartboard"
        minSdk = 26
        targetSdk = 35
        // CI sets GITHUB_RUN_NUMBER, so every build from GitHub is a newer version than the last
        // and Android installs it as an update over the old one.
        val runNumber = System.getenv("GITHUB_RUN_NUMBER")?.toIntOrNull() ?: 1
        versionCode = 100 + runNumber
        versionName = "1.1.$runNumber"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        // The BoardSYNC server's fixed address, built into the app (Settings > Server > Change can override it).
        // Override at build time:  ./gradlew assembleDebug -PedgeServerUrl=http://10.0.0.5:8000/
        val edgeServerUrl = (project.findProperty("edgeServerUrl") as String?) ?: "http://192.168.76.21:8000/"
        buildConfigField("String", "BASE_URL", "\"$edgeServerUrl\"")
    }

    // One fixed signing key for every build (CI included). Each CI runner used to make its own random
    // debug key, so Android refused to update the app: it had to be uninstalled, losing the saved
    // login and settings. This key only signs test builds; it is not a release key.
    // The key file is not in git: CI writes it from the BOARDSYNC_KEYSTORE_B64 secret, and on the
    // server PC it sits in app/signing/. Without it the build falls back to the default debug key.
    val boardsyncKey = file("signing/boardsync-debug.keystore")
    signingConfigs {
        getByName("debug") {
            if (boardsyncKey.exists()) {
                storeFile = boardsyncKey
                storePassword = System.getenv("BOARDSYNC_KEYSTORE_PASSWORD") ?: "boardsync"
                keyAlias = "boardsync"
                keyPassword = System.getenv("BOARDSYNC_KEYSTORE_PASSWORD") ?: "boardsync"
            }
        }
    }

    buildTypes {
        debug {
            signingConfig = signingConfigs.getByName("debug")
        }
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.androidx.material.icons.extended)
    implementation(libs.androidx.navigation.compose)

    // Hilt
    implementation(libs.hilt.android)
    ksp(libs.hilt.compiler)
    implementation(libs.hilt.navigation.compose)
    implementation(libs.hilt.work)
    ksp(libs.hilt.work.compiler)

    // Room
    implementation(libs.room.runtime)
    implementation(libs.room.ktx)
    ksp(libs.room.compiler)

    // Retrofit
    implementation(libs.retrofit)
    implementation(libs.retrofit.gson)
    implementation(libs.okhttp)
    implementation(libs.okhttp.logging)
    implementation(libs.gson)

    // CameraX
    implementation(libs.camerax.core)
    implementation(libs.camerax.camera2)
    implementation(libs.camerax.lifecycle)
    implementation(libs.camerax.view)

    // ExoPlayer
    implementation(libs.exoplayer)
    implementation(libs.exoplayer.ui)

    // WorkManager
    implementation(libs.workmanager)

    // DataStore
    implementation(libs.datastore.preferences)

    // Coil
    implementation(libs.coil.compose)

    // Lottie
    implementation(libs.lottie.compose)

    // Accompanist
    implementation(libs.accompanist.permissions)

    // Coroutines
    implementation(libs.kotlinx.coroutines.android)

    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.ui.test.junit4)
    debugImplementation(libs.androidx.ui.tooling)
    debugImplementation(libs.androidx.ui.test.manifest)

    // OpenCV
    implementation("com.quickbirdstudios:opencv:4.5.3.0")
}
