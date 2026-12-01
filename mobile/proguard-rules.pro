# Keep JNI bridge methods/classes used by the upstream Chiaki native library.
-keep class com.metallic.chiaki.lib.** { *; }
-keepclasseswithmembernames class * { native <methods>; }
-keep class com.xstreaming.nano.NanoRustBridge { *; }

# PSLINK_VOSK_JNA_KEEP_RULES_V1
# Keep Vosk/JNA JNI entry points and native binding metadata.
-keep class org.vosk.** { *; }
-keep class com.sun.jna.** { *; }
-dontwarn com.sun.jna.**
