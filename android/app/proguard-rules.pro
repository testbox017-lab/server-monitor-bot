# Модели ответов API разбирает kotlinx.serialization: сохраняем их сериализаторы
-keepattributes *Annotation*, InnerClasses
-keep,includedescriptorclasses class io.github.testbox017lab.monitor.**$$serializer { *; }
-keepclassmembers class io.github.testbox017lab.monitor.** {
    *** Companion;
}
-keepclasseswithmembers class io.github.testbox017lab.monitor.** {
    kotlinx.serialization.KSerializer serializer(...);
}
# Сканер QR (zxing-android-embedded) запускается по имени активности
-keep class com.journeyapps.barcodescanner.** { *; }
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**
