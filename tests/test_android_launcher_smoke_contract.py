from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]
class AndroidLauncherSmokeContract(unittest.TestCase):
    def test_smoke_uses_package_launcher_not_non_exported_chiaki_activity(self):
        source = (ROOT / ".github/scripts/smoke-test-mobile.sh").read_text()
        self.assertIn("android.intent.action.MAIN", source)
        self.assertIn("android.intent.category.LAUNCHER", source)
        self.assertIn('-p "$PACKAGE"', source)
        self.assertIn("com.pslink.mobile.PlatformHubActivity", source)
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
    def test_source_gate_runs_this_contract(self):
        gate = (ROOT / "scripts/check-source.sh").read_text()
        self.assertIn("python3 tests/test_android_launcher_smoke_contract.py", gate)
if __name__ == "__main__":
    unittest.main()
