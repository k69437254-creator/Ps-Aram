plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.parcelize)
    alias(libs.plugins.ksp)
}

val chiakiRoot = layout.projectDirectory.dir("../third_party/chiaki-ng")
val chiakiAndroidApp = chiakiRoot.dir("android/app")
val xstreamingNanoRoot = layout.projectDirectory.dir("../third_party/xstreaming-nano-rs")
val xstreamingNanoJniLibs = layout.buildDirectory.dir("generated/xstreamingNanoJniLibs")
val configuredOrigins = providers.gradleProperty("pslink.allowedOrigins").orElse("").get()
val escapedOrigins = configuredOrigins.replace("\\", "\\\\").replace("\"", "\\\"")
val configuredPublicBaseUrl = providers.gradleProperty("pslink.publicBaseUrl").orElse("").get()
val escapedPublicBaseUrl = configuredPublicBaseUrl.replace("\\", "\\\\").replace("\"", "\\\"")

// PSLINK_SAMSUNG_BROWSER_RECEIVER_ASSETS_V1
// Keep the phone-hosted TV browser page in sync with the canonical receiver sources.
val pslinkTvReceiverAssets = layout.buildDirectory.dir("generated/pslinkTvReceiverAssets")
val syncPsLinkTvReceiverAssets = tasks.register<org.gradle.api.tasks.Sync>("syncPsLinkTvReceiverAssets") {
    from("../receivers/web") {
        include("index.html", "app.css", "app.js", "pslink-client.js", "media-player.js", "receiver-capabilities.js")
        into("pslink-tv")
    }
    from("../receivers/web/vendor") {
        include("hls.min.js")
        into("pslink-tv/vendor")
    }
    from("../receivers/shared") {
        include("pslink-spatial-captions.js", "tv-remote.js")
        into("pslink-tv/shared")
    }
    into(pslinkTvReceiverAssets)
}


android {
    namespace = "com.metallic.chiaki" // Keep upstream R/package references stable.
    compileSdk = 35
    ndkVersion = "28.2.13676358"

    defaultConfig {
        applicationId = "com.pslink.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "0.2.0"
        // PS_LINK_DEVICE_ABI_PACKAGE_V1: ship the native phone build for 64-bit ARM.
        ndk {
            abiFilters += "arm64-v8a"
        }
        buildConfigField("String", "PSLINK_ALLOWED_ORIGINS", "\"$escapedOrigins\"")
        buildConfigField("String", "PSLINK_PUBLIC_BASE_URL", "\"$escapedPublicBaseUrl\"")
        externalNativeBuild {
            cmake {
                arguments += listOf(
                    "-DCHIAKI_ENABLE_TESTS=OFF",
                    "-DCHIAKI_ENABLE_CLI=OFF",
                    "-DCHIAKI_ENABLE_GUI=OFF",
                    "-DCHIAKI_ENABLE_SETSU=OFF",
                    "-DCHIAKI_ENABLE_ANDROID=ON",
                    "-DCHIAKI_ENABLE_FFMPEG_DECODER=OFF",
                    "-DCHIAKI_ENABLE_PI_DECODER=OFF",
                    "-DCHIAKI_LIB_ENABLE_OPUS=OFF",
                    "-DCHIAKI_LIB_OPENSSL_EXTERNAL_PROJECT=ON",
                    "-DCHIAKI_LIB_JSONC_EXTERNAL_PROJECT=ON",
                    "-DCHIAKI_LIB_MINIUPNPC_EXTERNAL_PROJECT=ON",
                    "-DCHIAKI_ENABLE_STEAM_SHORTCUT=OFF",
                    "-DCHIAKI_ENABLE_STEAMDECK_NATIVE=OFF",
                    "-DANDROID_STL=c++_shared",
                    "-DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON",
                    "-DCMAKE_SHARED_LINKER_FLAGS=-Wl,-z,max-page-size=16384 -Wl,-z,common-page-size=16384"
                )
            }
        }
    }

    buildFeatures {
        viewBinding = true
        prefab = true
        buildConfig = true
    }

    sourceSets.getByName("main") {
        java.srcDir(chiakiAndroidApp.dir("src/main/java"))
        res.srcDir(chiakiAndroidApp.dir("src/main/res"))
        assets.srcDir(pslinkTvReceiverAssets)
        jniLibs.srcDir(xstreamingNanoJniLibs)
        manifest.srcFile("src/main/AndroidManifest.xml")
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }


    externalNativeBuild {
        cmake {
            path = file("../third_party/chiaki-ng/CMakeLists.txt")
            version = "3.22.1"
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        optIn.add("kotlin.ExperimentalUnsignedTypes")
    }
}


// XSTREAMING_NANO_RUST_POC_V1
// Build the pinned upstream Rust JNI engine for Android arm64.
val buildXStreamingNanoRustArm64 =
    tasks.register("buildXStreamingNanoRustArm64") {
        group = "build"
        description = "Builds the pinned XStreaming nano-rs JNI library for arm64-v8a."

        inputs.files(fileTree(xstreamingNanoRoot.asFile) {
            include("Cargo.toml", "Cargo.lock", "build.rs", "src/**/*.rs")
        })
        inputs.property(
            "xstreamingUpstreamCommit",
            "7fc4e41b5c3e6d08f4bb032820d461c6699e6adc"
        )
        outputs.dir(xstreamingNanoJniLibs)

        doLast {
            val ndkDir = android.ndkDirectory
            if (!ndkDir.isDirectory) {
                throw GradleException("Android NDK directory is not configured: $ndkDir")
            }

            val hostTags = listOf(
                "linux-x86_64",
                "darwin-arm64",
                "darwin-x86_64"
            )

            val hostTag = hostTags.firstOrNull { tag ->
                file("${ndkDir.absolutePath}/toolchains/llvm/prebuilt/$tag").isDirectory
            } ?: throw GradleException(
                "No supported NDK host toolchain found. Checked: $hostTags"
            )

            val prebuilt = file(
                "${ndkDir.absolutePath}/toolchains/llvm/prebuilt/$hostTag"
            )

            val clang = file(
                "${prebuilt.absolutePath}/bin/aarch64-linux-android24-clang"
            )
            val llvmAr = file("${prebuilt.absolutePath}/bin/llvm-ar")

            if (!clang.isFile) {
                throw GradleException("Android arm64 clang not found: $clang")
            }
            if (!llvmAr.isFile) {
                throw GradleException("NDK llvm-ar not found: $llvmAr")
            }

            val cargoProcess = ProcessBuilder(
                "cargo",
                "build",
                "--locked",
                "--release",
                "--target",
                "aarch64-linux-android"
            ).directory(xstreamingNanoRoot.asFile).apply {
                environment()["CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER"] = clang.absolutePath
                environment()["CC_aarch64_linux_android"] = clang.absolutePath
                environment()["AR_aarch64_linux_android"] = llvmAr.absolutePath
                environment()["RUSTFLAGS"] =
                    "-C link-arg=-Wl,-z,max-page-size=16384 " +
                    "-C link-arg=-Wl,-z,common-page-size=16384"
            }.inheritIO().start()
            val cargoExitCode = cargoProcess.waitFor()
            if (cargoExitCode != 0) {
                throw GradleException("XStreaming nano-rs cargoProcess failed with exit code $cargoExitCode")
            }

            val builtLibrary = file(
                "${xstreamingNanoRoot.asFile.absolutePath}/target/" +
                "aarch64-linux-android/release/libnano_rs.so"
            )

            if (!builtLibrary.isFile) {
                throw GradleException(
                    "Rust build completed without libnano_rs.so: $builtLibrary"
                )
            }

            val generatedDir = xstreamingNanoJniLibs.get().asFile
            project.delete(generatedDir)

            val arm64Dir = file("${generatedDir.absolutePath}/arm64-v8a")
            arm64Dir.mkdirs()

            project.copy {
                from(builtLibrary)
                into(arm64Dir)
            }

            logger.lifecycle(
                "XStreaming nano-rs built: ${arm64Dir.resolve("libnano_rs.so")}"
            )
        }
    }

// Ensure generated browser assets exist before Android merges the asset source set.
tasks.configureEach {
    if (name.startsWith("merge") && name.endsWith("Assets")) {
        dependsOn(syncPsLinkTvReceiverAssets)
    }

    if (name == "preBuild" ||
        (name.startsWith("merge") &&
            (name.endsWith("NativeLibs") || name.endsWith("JniLibFolders")))) {
        dependsOn(buildXStreamingNanoRustArm64)
    }
}

ksp { arg("room.schemaLocation", "$projectDir/schemas") }

tasks.withType<org.gradle.api.tasks.testing.Test>().configureEach {
    // PSLINK_HLS_TEST_OUTPUT_CACHE_V1
    // Register the HLS fixture directory as a real Gradle task output.
    // This ensures Gradle restores it together with cached test results.
    val hlsIntegrationOutput = layout.buildDirectory.dir("hls-integration-test")
    outputs.dir(hlsIntegrationOutput)
    systemProperty(
        "pslink.hls.test.outputDir",
        hlsIntegrationOutput.get().asFile.absolutePath
    )
    // Separate output and fixture for real AAC integration.
    val hlsAacIntegrationOutput =
        layout.buildDirectory.dir("hls-aac-integration-test")
    val hlsAacFixture =
        layout.buildDirectory.file("aac-fixtures/test-tone.aac")

    outputs.dir(hlsAacIntegrationOutput)
    inputs.file(hlsAacFixture).optional()

    systemProperty(
        "pslink.hls.test.aacOutputDir",
        hlsAacIntegrationOutput.get().asFile.absolutePath
    )
    systemProperty(
        "pslink.hls.test.aacFixture",
        hlsAacFixture.get().asFile.absolutePath
    )
}

dependencies {
    implementation(project(":core:shared"))
    implementation(libs.activity.ktx)
    implementation(libs.appcompat)
    implementation(libs.core.ktx)
    implementation(libs.constraintlayout)
    implementation(libs.recyclerview)
    implementation(libs.preference.ktx)
    implementation(libs.material)
    implementation(libs.lifecycle.viewmodel.ktx)
    implementation(libs.lifecycle.runtime.ktx)
    implementation(libs.lifecycle.livedata.ktx)
    implementation(libs.coroutines.android)
    implementation(libs.room.runtime)
    implementation(libs.room.ktx)
    ksp(libs.room.compiler)
    implementation(libs.moshi)
    ksp(libs.moshi.kotlin.codegen)
    implementation(libs.oboe)

    // Bundled OCR models: they work without a first-run model download.
    implementation(libs.mlkit.text.latin)
    implementation(libs.mlkit.text.chinese)
    implementation(libs.mlkit.text.japanese)
    implementation(libs.mlkit.text.korean)

    // On-device translation. Language packs are downloaded once, then used offline.
    implementation(libs.mlkit.translate)
    // Google ML Kit GenAI Speech Recognition — on-device Basic mode.
    implementation("com.google.mlkit:genai-speech-recognition:1.0.0-alpha2")
    implementation(libs.okhttp)
    implementation(libs.ktor.server.core)
    implementation(libs.ktor.server.cio)
    implementation(libs.ktor.server.websockets)
    // PSLINK_ARABIC_OCR_V1 — Tesseract tess-two for Arabic OCR
    implementation("com.rmtheis:tess-two:9.1.0")

    testImplementation("junit:junit:4.13.2")
}
