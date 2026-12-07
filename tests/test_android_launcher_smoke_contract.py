from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]
class AndroidLauncherSmokeContract(unittest.TestCase):
    def test_smoke_starts_the_exported_launcher_component_explicitly(self):
        source = (ROOT / ".github/scripts/smoke-test-mobile.sh").read_text()
        self.assertIn('LAUNCHER="com.pslink.mobile.PlatformHubActivity"', source)
        self.assertIn('adb shell am start -W -n "$PACKAGE/$LAUNCHER"', source)
        self.assertIn("Android did not confirm the exported launcher component.", source)
        self.assertNotIn('-p "$PACKAGE"', source)
        self.assertIn('grep -Fq "$PACKAGE/$LAUNCHER" <<<"$resumed_activities"', source)
        self.assertNotIn("am start -W -n com.pslink.app/com.metallic.chiaki.main.MainActivity", source)
    def test_smoke_waits_for_online_adb_before_install_and_launch(self):
        source = (ROOT / ".github/scripts/smoke-test-mobile.sh").read_text()
        self.assertIn("adb get-state", source)
        self.assertIn('[[ "$ready" == "1" ]]', source)
        self.assertLess(source.index('[[ "$ready" == "1" ]]'), source.index('adb install -r "$APK"'))
    def test_smoke_checks_actual_exported_launcher_activity(self):
        source = (ROOT / ".github/scripts/smoke-test-mobile.sh").read_text()
        manifest = (ROOT / "mobile/src/main/AndroidManifest.xml").read_text()
        self.assertIn('android:name="com.pslink.mobile.PlatformHubActivity" android:exported="true"', manifest)
        self.assertIn('android:name="android.intent.action.MAIN"', manifest)
        self.assertIn('android:name="android.intent.category.LAUNCHER"', manifest)
        self.assertIn("com.pslink.mobile.PlatformHubActivity", source)
        self.assertIn("PASS: exported PlatformHubActivity launcher remained resumed.", source)
    def test_apk_verifier_checks_the_packaged_mobile_launcher(self):
        verifier = (ROOT / "scripts/verify-apk.sh").read_text()
        self.assertIn('AAPT="$ANDROID_HOME/build-tools/35.0.0/aapt"', verifier)
        self.assertIn('BADGING="$("$AAPT" dump badging "$APK")"', verifier)
        self.assertIn('EXPECTED_LAUNCHER="com.pslink.mobile.PlatformHubActivity"', verifier)
        self.assertIn("launchable-activity: name=", verifier)
        self.assertIn("APK_LAUNCHER_VALIDATION_OK", verifier)

    def test_source_gate_runs_this_contract(self):
        gate = (ROOT / "scripts/check-source.sh").read_text()
        self.assertIn("python3 tests/test_android_launcher_smoke_contract.py", gate)
    def test_workflow_uses_the_repo_owned_emulator_runner(self):
        workflow = (ROOT / ".github/workflows/android.yml").read_text()
        self.assertIn('"emulator" \\', workflow)
        self.assertIn('"system-images;android-35;google_apis;x86_64"', workflow)
        self.assertIn("Enable KVM for Android emulator", workflow)
        self.assertIn("bash .github/scripts/run-mobile-emulator-smoke.sh", workflow)
        self.assertNotIn("reactivecircus/android-emulator-runner", workflow)

    def test_emulator_runner_waits_for_input_and_framework_services(self):
        runner = (ROOT / ".github/scripts/run-mobile-emulator-smoke.sh").read_text()
        self.assertIn("getprop sys.boot_completed", runner)
        self.assertIn("shell service check input", runner)
        self.assertIn("shell service check activity", runner)
        self.assertIn("shell service check package", runner)
        self.assertIn("shell settings get global window_animation_scale", runner)
        self.assertLess(runner.index("shell service check input"), runner.index("shell input keyevent 82"))
        self.assertLess(runner.index("shell service check package"), runner.index("shell input keyevent 82"))
        self.assertIn("bash .github/scripts/smoke-test-mobile.sh", runner)
        self.assertIn("Android emulator log (last 250 lines)", runner)


if __name__ == "__main__":
    unittest.main()
