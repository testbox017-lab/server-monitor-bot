plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

// Версия приходит из тега app-vX.Y.Z (у сборки funnel — funnel-vX.Y.Z, своя нумерация; workflow передаёт
// -PappVersion=X.Y.Z для каждой сборки отдельно), локально — 0.1.0
val appVersion = (findProperty("appVersion") as String?) ?: "0.1.0"
val parts = appVersion.split(".").map { it.toIntOrNull() ?: 0 } + listOf(0, 0, 0)
val appVersionCode = parts[0] * 10000 + parts[1] * 100 + parts[2]

// Ключ подписи — из переменных окружения (секреты GitHub), в репозитории его нет
val keystoreFile = System.getenv("ANDROID_KEYSTORE_FILE")

android {
    namespace = "io.github.testbox017lab.monitor"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.testbox017lab.monitor"
        minSdk = 31
        targetSdk = 36
        versionCode = maxOf(appVersionCode, 1)
        versionName = appVersion
    }

    // Две сборки одного кода, ставятся рядом (разные пакеты, имена и иконки):
    //  tailnet — «Монитор»: адрес API в сети Tailscale (Tailscale на телефоне нужен);
    //  funnel  — «Монитор · Funnel»: публичный HTTPS-адрес Tailscale Funnel (api.funnel_url бота), без Tailscale на телефоне.
    flavorDimensions += "net"
    productFlavors {
        create("tailnet") {
            dimension = "net"
            buildConfigField("boolean", "FUNNEL", "false")
        }
        create("funnel") {
            dimension = "net"
            applicationIdSuffix = ".funnel"
            buildConfigField("boolean", "FUNNEL", "true")
        }
    }

    signingConfigs {
        if (keystoreFile != null) {
            create("release") {
                storeFile = file(keystoreFile)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            // R8: убирает неиспользуемый код Compose/Kotlin и ресурсы — APK в несколько раз меньше debug
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (keystoreFile != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    // CI (lintDebug): сборка падает, если код зовёт API новее minSdk
    lint {
        checkOnly += "NewApi"
        abortOnError = true
        checkReleaseBuilds = false
    }
}

kotlin {
    jvmToolchain(17)
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.10.00")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("com.google.zxing:core:3.4.1")   // «🖼 QR из фото» — та же версия, что тянет zxing-embedded
    implementation("androidx.biometric:biometric:1.1.0")   // отпечаток перед действиями (Lock.kt)
    implementation("androidx.fragment:fragment-ktx:1.8.5")
    // Push: без плагина google-services — настройки Firebase приходят с сервера бота
    implementation(platform("com.google.firebase:firebase-bom:34.4.0"))
    implementation("com.google.firebase:firebase-messaging")
    testImplementation("junit:junit:4.13.2")
}
