#!/usr/bin/env python3
"""uni-app x 蒸汽模式离线打包：把 HBuilderX 生成的本地资源塞进官方
xvnativeproject 模板，Gradle 出正式 APK。不经过 DCloud 云打包。

前置：已用 HBuilderX CLI 生成 unpackage/resources/app-android 资源。
环境变量：DCLOUD_OFFLINE_APPKEY、ANDROID_KEYSTORE_PATH、
ANDROID_KEY_PASSWORD、ANDROID_STORE_PASSWORD。
"""
import os
import re
import shutil
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from pathlib import Path

APP_ID = "__UNI__F7D611F"
PACKAGE = "com.wumian.huangguo"
APP_NAME = "黄果短剧·改版"

# 不需要的 SDK aar（广告/支付/登录/推送/地图/人脸/直播/扫码等）
EXCLUDE_AAR = (
    "uniad", "uni-ad", "adalliance", "windad", "open_ad", "ks_adsdk",
    "baidu_mobads", "gromore", "advista", "oauth", "payment", "share", "push", "location", "map",
    "facial", "live-", "barcode", "scan", "camera", "editor",
    "install-wgt", "verify", "authentication", "bluetooth",
    "calendar", "compass", "gyroscope", "accelerometer", "recorder",
    "backgroundaudio", "makephonecall", "phonecontact",
    "requestmerchanttransfer", "getprovider", "debug-server",
    "v8-inspector", "withicu", "cronet-gms", "aliyun", "faceguard",
    "securitysdk", "funlink", "gdt", "ks_", "ms-sdk", "octopus",
    "open_ad", "advista", "beizi", "baidu", "wind", "wm_ad", "ymdcloud",
    "pldroid", "nativeobj", "richtext", "canvas", "editor",
    "chooselocation", "openlocation", "backgroundaudio", "sse",
    "zstd", "uni-memory", "createinneraudiocontext", "audio-mp3aac",
    "uni-media", "opendocument", "sharewithsystem", "getprovider",
)


def fail(msg):
    print("ERROR: " + msg, flush=True)
    sys.exit(1)


def main():
    sdk_root = Path(sys.argv[1]).resolve()          # Android-uni-app-x-vapor-SDK@...
    project = Path(sys.argv[2]).resolve()           # uni-app x 项目根
    out_apk = Path(sys.argv[3]).resolve()
    appkey = os.environ.get("DCLOUD_OFFLINE_APPKEY", "").strip()
    if not appkey:
        fail("缺少 DCLOUD_OFFLINE_APPKEY")
    keystore = os.environ.get("ANDROID_KEYSTORE_PATH", "")
    if not keystore or not Path(keystore).exists():
        fail("缺少 ANDROID_KEYSTORE_PATH")

    manifest = (project / "manifest.json").read_text(encoding="utf-8")
    version_name = re.search(r'"versionName"\s*:\s*"([^"]+)"', manifest).group(1)
    version_code = re.search(r'"versionCode"\s*:\s*"([^"]+)"', manifest).group(1)
    print(f"version {version_name} ({version_code})", flush=True)

    res_root = project / "unpackage" / "resources" / "app-android"
    if not res_root.exists():
        # 兼容 unpackage/resource 单数
        alt = project / "unpackage" / "resource" / "app-android"
        if alt.exists():
            res_root = alt
    print("resources:", res_root, flush=True)
    if res_root.exists():
        for p in sorted(res_root.iterdir()):
            print("  ", p.name, flush=True)
    app_res = res_root / APP_ID
    if not app_res.exists():
        fail(f"本地打包资源不存在: {app_res}（先跑 cli publish app-android --type appResource）")

    work = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "xvbuild"
    if work.exists():
        shutil.rmtree(work)
    tpl = sdk_root / "xvnativeproject"
    build = work / "xvnativeproject"
    shutil.copytree(tpl, build, ignore=shutil.ignore_patterns(
        ".kotlin", ".gradle", "build", ".DS_Store"))
    # SDK libs/plugins 保持相对位置 ../../SDK、../plugins
    shutil.copytree(sdk_root / "SDK", work / "SDK")
    shutil.copytree(sdk_root / "plugins", work / "plugins")

    # ---- UTS 插件模块：从本地资源 uni_modules 生成 ----
    uts_modules = []
    uni_modules = res_root / "uni_modules"
    if uni_modules.exists():
        for mod in sorted(uni_modules.iterdir()):
            android_dir = mod / "utssdk" / "app-android"
            if not android_dir.exists():
                continue
            src_dir = android_dir / "src"
            kt_files = list(android_dir.rglob("*.kt")) + list(android_dir.rglob("*.java"))
            if not kt_files:
                continue
            name = mod.name
            dest = build / name
            (dest / "src" / "main" / "java").mkdir(parents=True, exist_ok=True)
            if src_dir.exists():
                shutil.copytree(src_dir, dest / "src" / "main" / "java",
                                dirs_exist_ok=True)
            else:
                for f in kt_files:
                    shutil.copy2(f, dest / "src" / "main" / "java" / f.name)
            # 插件自带 res（dock 图标等，漏了文字会偏位）
            res = android_dir / "res"
            if res.exists():
                shutil.copytree(res, dest / "src" / "main" / "res",
                                dirs_exist_ok=True)
            # 插件自带 libs
            libs = android_dir / "libs"
            if libs.exists():
                shutil.copytree(libs, dest / "libs")
            ns = "uts.sdk.modules." + re.sub(r"[^A-Za-z0-9]", "", name)
            # 从 kt 文件 package 行取真实包名
            for f in kt_files:
                m = re.search(r"^package\s+([\w.]+)", f.read_text(
                    encoding="utf-8", errors="ignore"), re.M)
                if m:
                    ns = m.group(1)
                    break
            (dest / "src" / "main" / "AndroidManifest.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<manifest xmlns:android="http://schemas.android.com/apk/res/android" />\n',
                encoding="utf-8")
            extra_deps = ""
            cfg = android_dir / "config.json"
            if cfg.exists():
                import json as _json
                try:
                    deps = _json.loads(cfg.read_text(encoding="utf-8")).get("dependencies", [])
                except Exception:
                    deps = []
                extra_deps = "\n".join(
                    f'    implementation "{d}"' for d in deps)
            (dest / "build.gradle").write_text(f"""plugins {{
    alias(libs.plugins.android.library)
    id 'io.dcloud.uts.kotlin'
    id 'io.dcloud.uts.auto-register'
}}

android {{
    namespace '{ns}'
    compileSdk {{ version = release(36) }}
    defaultConfig {{ minSdk 24 }}
    compileOptions {{
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }}
}}

dependencies {{
    compileOnly fileTree(include: ['*.aar'], dir: '../../SDK/libs')
    compileOnly "com.alibaba:fastjson:1.2.83"
    compileOnly "androidx.core:core-ktx:1.10.1"
    compileOnly "org.jetbrains.kotlin:kotlin-reflect:2.2.0"
    compileOnly "org.jetbrains.kotlinx:kotlinx-coroutines-core:1.7.3"
    compileOnly "org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3"
{extra_deps}
}}
""", encoding="utf-8")
            uts_modules.append(name)
            print("UTS module:", name, "ns:", ns, flush=True)

    # ---- settings.gradle：只留 app/uniappx/UTS ----
    settings = (build / "settings.gradle").read_text(encoding="utf-8")
    settings = re.sub(r"include ':.*'\n", "", settings)
    includes = ["include ':app'", "include ':uniappx'"] + \
        [f"include ':{m}'" for m in uts_modules]
    (build / "settings.gradle").write_text(
        settings.rstrip() + "\n" + "\n".join(includes) + "\n", encoding="utf-8")
    # 删掉模板 demo 模块目录
    keep = {"app", "uniappx", "gradle"} | set(uts_modules)
    for d in build.iterdir():
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d)

    # SDK aar 白名单
    libs_dir = work / "SDK" / "libs"
    keep_aars = []
    for f in sorted(libs_dir.iterdir()):
        low = f.name.lower()
        if any(k in low for k in EXCLUDE_AAR):
            continue
        keep_aars.append(f.name)
    print("keep aars:", len(keep_aars), flush=True)
    for n in keep_aars:
        print("  ", n, flush=True)

    # ---- uniappx 模块：换资源、改 appid ----
    assets_apps = build / "uniappx" / "src" / "main" / "assets" / "apps"
    if assets_apps.exists():
        shutil.rmtree(assets_apps)
    assets_apps.mkdir(parents=True)
    shutil.copytree(app_res, assets_apps / APP_ID)
    ux_manifest = build / "uniappx" / "src" / "main" / "AndroidManifest.xml"
    ux_manifest.write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:tools="http://schemas.android.com/tools">
    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />

    <application
        android:name="io.dcloud.uniappxv.UniApplication"
        android:allowBackup="true"
        android:debuggable="false"
        android:supportsRtl="true"
        android:largeHeap="true"
        tools:ignore="HardcodedDebugMode"
        tools:replace="android:allowBackup">
        <activity
            android:name="io.dcloud.uniappxv.UniAppActivity"
            android:configChanges="orientation|keyboardHidden|screenSize|mcc|mnc|fontScale|keyboard|smallestScreenSize|screenLayout|uiMode"
            android:exported="true"
            android:screenOrientation="portrait"
            android:theme="@style/Theme.AppCompat.DayNight.NoActionBar"
            android:windowSoftInputMode="adjustResize"
            tools:replace="android:exported,android:theme,android:configChanges,android:windowSoftInputMode">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
        <meta-data
            android:name="DCLOUD_UNI_APPID"
            android:value="{APP_ID}" />
    </application>
</manifest>
""", encoding="utf-8")
    # uniappx 依赖去掉 demo 模块
    ux_gradle = build / "uniappx" / "build.gradle"
    ux_aars = "\n".join(
        f"    implementation files('../../SDK/libs/{n}')"
        for n in keep_aars)
    ux_gradle.write_text(f"""plugins {{
    alias(libs.plugins.android.library)
    id 'io.dcloud.uts.kotlin'
    id 'io.dcloud.uts.auto-register'
}}

android {{
    namespace 'com.example.xv_native_project'
    compileSdk {{ version = release(36) }}
    defaultConfig {{ minSdk 23 }}
    buildTypes {{
        release {{ optimization {{ enable false }} }}
    }}
    compileOptions {{
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }}
    androidResources {{
        noCompress "uni-app-x-framework-vapor", "uni-app-x-framework-vapor-dev", "js"
        ignoreAssetsPattern '!.svn:!.git:.*:!CVS:!thumbs.db:!picasa.ini:!*.scc:*~'
    }}
    packagingOptions {{
        pickFirst 'lib/*/libstlport_shared.so'
        pickFirst 'lib/*/libc++_shared.so'
        jniLibs {{ useLegacyPackaging false }}
    }}
}}

dependencies {{
    implementation "androidx.tracing:tracing-ktx:1.3.0"
    implementation "androidx.core:core-ktx:1.10.1"
    implementation "androidx.appcompat:appcompat:1.6.1"
    implementation "androidx.constraintlayout:constraintlayout:2.2.1"
    implementation "androidx.exifinterface:exifinterface:1.3.6"
    implementation "com.google.android.material:material:1.10.0"
    implementation "org.jetbrains.kotlin:kotlin-reflect:2.2.0"
    implementation "org.jetbrains.kotlinx:kotlinx-coroutines-core:1.7.3"
    implementation "org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3"
    implementation "com.facebook.fresco:fresco:3.4.0"
    implementation "com.facebook.fresco:animated-base:3.4.0"
    implementation "com.facebook.fresco:animated-gif:3.4.0"
    implementation "com.facebook.fresco:animated-webp:3.4.0"
    implementation "com.facebook.fresco:webpsupport:3.4.0"
    implementation "com.facebook.fresco:imagepipeline:3.4.0"
    implementation "com.facebook.fresco:drawee:3.4.0"
    implementation "com.facebook.fresco:middleware:3.4.0"
    implementation "com.caverock:androidsvg:1.4"
    implementation "com.alibaba:fastjson:1.2.83"
    implementation "com.github.getActivity:XXPermissions:18.63"
    implementation "androidx.profileinstaller:profileinstaller:1.4.1"
    implementation "com.squareup.okhttp3:okhttp:3.12.12"
    implementation "androidx.activity:activity-ktx:1.9.2"
    implementation "androidx.media3:media3-exoplayer:1.8.0"
    implementation "androidx.media3:media3-exoplayer-hls:1.8.0"
    implementation "androidx.webkit:webkit:1.6.0"
    implementation "com.github.bumptech.glide:glide:4.16.0"
{ux_aars}
}}
""", encoding="utf-8")

    # ---- app 模块 ----
    app_dir = build / "app"
    main_java = app_dir / "src" / "main" / "java"
    if main_java.exists():
        shutil.rmtree(main_java)
    layout = app_dir / "src" / "main" / "res" / "layout"
    if layout.exists():
        shutil.rmtree(layout)
    # 图标
    icon_map = {"hdpi": "72x72", "xhdpi": "96x96",
                "xxhdpi": "144x144", "xxxhdpi": "192x192"}
    for density, size in icon_map.items():
        src = project / "static" / "app-icons" / f"{size}.png"
        if src.exists():
            dst = app_dir / "src" / "main" / "res" / f"mipmap-{density}"
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / "ic_launcher.png")
    strings = app_dir / "src" / "main" / "res" / "values" / "strings.xml"
    strings.parent.mkdir(parents=True, exist_ok=True)
    strings.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
        f'    <string name="app_name">{APP_NAME}</string>\n</resources>\n',
        encoding="utf-8")
    (app_dir / "src" / "main" / "AndroidManifest.xml").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:tools="http://schemas.android.com/tools">

    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" />
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" />
    <uses-permission android:name="android.permission.VIBRATE" />
    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />
    <uses-permission android:name="android.permission.CAMERA" tools:node="remove" />
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" tools:node="remove" />
    <uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION" tools:node="remove" />
    <uses-permission android:name="android.permission.ACCESS_WIFI_STATE" tools:node="remove" />
    <uses-permission android:name="android.permission.CHANGE_NETWORK_STATE" tools:node="remove" />
    <uses-permission android:name="com.wumian.huangguo.permission.GYRECEIVER" tools:node="remove" />

    <application
        android:allowBackup="true"
        android:icon="@mipmap/ic_launcher"
        android:label="@string/app_name"
        android:theme="@style/Theme.AppCompat.DayNight.NoActionBar"
        android:extractNativeLibs="true"
        android:enableOnBackInvokedCallback="false"
        tools:replace="android:allowBackup,android:theme,android:icon,android:label,android:extractNativeLibs">
        <meta-data
            android:name="dcloud_appkey"
            android:value="{appkey}" />
    </application>
</manifest>
""", encoding="utf-8")

    aar_lines = "\n".join(
        f"    implementation files('../../SDK/libs/{n}')" for n in keep_aars
        if n != "app-runtime-release.aar")
    uts_deps = "\n".join(f"    implementation project(':{m}')" for m in uts_modules)

    (app_dir / "build.gradle").write_text(f"""plugins {{
    alias(libs.plugins.android.application)
    id 'io.dcloud.uts.kotlin'
    id 'io.dcloud.uts.auto-register'
}}

android {{
    namespace '{PACKAGE}'
    compileSdk {{ version = release(36) }}

    signingConfigs {{
        release {{
            storeFile file(System.getenv('ANDROID_KEYSTORE_PATH'))
            storePassword System.getenv('ANDROID_STORE_PASSWORD')
            keyAlias 'huangguo'
            keyPassword System.getenv('ANDROID_KEY_PASSWORD')
            v1SigningEnabled true
            v2SigningEnabled true
        }}
    }}

    defaultConfig {{
        applicationId "{PACKAGE}"
        minSdk 24
        targetSdk 36
        versionCode {version_code}
        versionName "{version_name}"
        ndk {{ abiFilters 'arm64-v8a' }}
        buildFeatures {{ buildConfig true }}
        manifestPlaceholders = [WX_APPID: '', PUSH_APPID: '', GETUI_APPID: '', GY_APP_ID: '']
        buildConfigField 'String', 'DCLOUDUnionId', '\\"\\"'
        buildConfigField 'String', 'UTSRegisterProviders', '\\"[]\\"'
        buildConfigField 'String[]', 'UTSHooksClassArray', '{{\\"uts.sdk.modules.DCloudUniCrash.CrashHook\\"}}'
    }}
    buildTypes {{
        release {{
            signingConfig signingConfigs.release
            minifyEnabled false
            shrinkResources false
        }}
    }}
    compileOptions {{
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }}
    androidResources {{
        noCompress "uni-app-x-framework-vapor", "uni-app-x-framework-vapor-dev", "js"
        ignoreAssetsPattern '!.svn:!.git:.*:!CVS:!thumbs.db:!picasa.ini:!*.scc:*~'
    }}
    packagingOptions {{
        pickFirst 'lib/*/libstlport_shared.so'
        pickFirst 'lib/*/libc++_shared.so'
        jniLibs {{ useLegacyPackaging true }}
    }}
}}

dependencies {{
    implementation project(':uniappx')
{uts_deps}
    implementation "androidx.tracing:tracing-ktx:1.3.0"
    implementation "androidx.core:core-ktx:1.10.1"
    implementation "androidx.appcompat:appcompat:1.6.1"
    implementation "androidx.constraintlayout:constraintlayout:2.2.1"
    implementation "androidx.exifinterface:exifinterface:1.3.6"
    implementation "com.google.android.material:material:1.10.0"
    implementation "org.jetbrains.kotlin:kotlin-reflect:2.2.0"
    implementation "org.jetbrains.kotlinx:kotlinx-coroutines-core:1.7.3"
    implementation "org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3"
    implementation "com.facebook.fresco:fresco:3.4.0"
    implementation "com.facebook.fresco:animated-base:3.4.0"
    implementation "com.facebook.fresco:animated-gif:3.4.0"
    implementation "com.facebook.fresco:animated-webp:3.4.0"
    implementation "com.facebook.fresco:webpsupport:3.4.0"
    implementation "com.facebook.fresco:imagepipeline:3.4.0"
    implementation "com.facebook.fresco:drawee:3.4.0"
    implementation "com.facebook.fresco:middleware:3.4.0"
    implementation "com.caverock:androidsvg:1.4"
    implementation "com.alibaba:fastjson:1.2.83"
    implementation "com.github.getActivity:XXPermissions:18.63"
    implementation "androidx.profileinstaller:profileinstaller:1.4.1"
    implementation "com.squareup.okhttp3:okhttp:3.12.12"
    implementation "androidx.activity:activity-ktx:1.9.2"
    implementation "androidx.media3:media3-exoplayer:1.8.0"
    implementation "androidx.media3:media3-exoplayer-hls:1.8.0"
    implementation "androidx.webkit:webkit:1.6.0"
    implementation files('../../SDK/libs/app-runtime-release.aar')
{aar_lines}
}}
""", encoding="utf-8")

    # daemon JVM 钉定 25 改掉，用本机 JDK
    daemon_jvm = build / "gradle" / "gradle-daemon-jvm.properties"
    if daemon_jvm.exists():
        daemon_jvm.unlink()
    props = build / "gradle.properties"
    props.write_text(props.read_text(encoding="utf-8")
                     .replace("org.gradle.configuration-cache=true",
                              "org.gradle.configuration-cache=false")
                     .replace("-Xmx2048m", "-Xmx4096m"), encoding="utf-8")

    # 模板 wrapper 指向腾讯镜像且校验和对不上，换官方源
    wrapper_props = build / "gradle" / "wrapper" / "gradle-wrapper.properties"
    wp = wrapper_props.read_text(encoding="utf-8")
    wp = re.sub(r"distributionUrl=.*",
                r"distributionUrl=https\\://services.gradle.org/distributions/gradle-9.2.1-bin.zip", wp)
    wp = re.sub(r"distributionSha256Sum=.*\n", "", wp)
    wrapper_props.write_text(wp, encoding="utf-8")

    gradlew = build / ("gradlew.bat" if os.name == "nt" else "gradlew")
    if os.name != "nt":
        gradlew.chmod(0o755)
    print("gradle assembleRelease ...", flush=True)
    r = subprocess.run([str(gradlew), ":app:assembleRelease",
                        "--no-daemon", "--stacktrace"],
                       cwd=build)
    if r.returncode != 0:
        fail("gradle assembleRelease 失败")
    apk = build / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
    if not apk.exists():
        fail(f"APK 不存在: {apk}")
    out_apk.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(apk, out_apk)
    print(f"OK {out_apk} {out_apk.stat().st_size} bytes", flush=True)


if __name__ == "__main__":
    main()
