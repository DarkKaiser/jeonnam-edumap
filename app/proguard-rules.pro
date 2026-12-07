# Kotlinx Serialization
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.AnnotationsKt
-keepclassmembers class kotlinx.serialization.json.** {
    *** Companion;
}
-keepclasseswithmembers class kotlinx.serialization.json.** {
    kotlinx.serialization.KSerializer serializer(...);
}
-keep,includedescriptorclasses class com.darkkaiser.jeonnamedumap.data.sync.**$$serializer { *; }
-keepclassmembers class com.darkkaiser.jeonnamedumap.data.sync.** {
    *** Companion;
}

# Kakao Maps SDK v2
-keep class com.kakao.vectormap.** { *; }
-dontwarn com.kakao.vectormap.**
