import org.jetbrains.compose.desktop.application.dsl.TargetFormat
plugins { kotlin("jvm"); kotlin("plugin.compose"); kotlin("plugin.serialization"); id("org.jetbrains.compose") }
val appVersion = (findProperty("appVersion") as String?) ?: "0.1.0"
dependencies {
    implementation(compose.desktop.currentOs)
    implementation("org.jetbrains.compose.material3:material3:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:5.5.1")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-swing:1.10.2")
    implementation("net.java.dev.jna:jna-platform:5.19.1")
    testImplementation("junit:junit:4.13.2")
}
compose.desktop { application {
    mainClass = "m.MainKt"
    jvmArgs += listOf("-Xmx256m", "-Dfile.encoding=UTF-8")
    buildTypes.release.proguard { configurationFiles.from(project.file("rules.pro")) }
    nativeDistributions {
        targetFormats(TargetFormat.Exe, TargetFormat.Msi)
        packageName = "MonitorProbe"; packageVersion = appVersion; vendor = "probe"
        windows { perUserInstall = true; dirChooser = false; shortcut = true; menuGroup = "MonitorProbe"
            upgradeUuid = "7b0e3f52-6a55-4a55-9b1c-0d3f1f0a9e11" }
    }
} }
