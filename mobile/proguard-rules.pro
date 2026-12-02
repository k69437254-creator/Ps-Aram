# Keep JNI bridge methods/classes used by the upstream Chiaki native library.
-keep class com.metallic.chiaki.lib.** { *; }
-keepclasseswithmembernames class * { native <methods>; }
-keep class com.xstreaming.nano.NanoRustBridge { *; }

# PSLINK_MOONSHINE_JNI_KEEP_RULES_V1
-keep class ai.moonshine.voice.** { *; }
