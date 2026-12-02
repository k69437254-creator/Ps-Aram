#!/usr/bin/env python3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
helper = (ROOT / "scripts/prepare_pslink_gameplay_experience.py").read_text(encoding="utf-8")
editor = (ROOT / "mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt").read_text(encoding="utf-8")

required_helper_markers = (
    "PSLINK_PREMIUM_TOUCH_CONTROLS_V1",
    "pslink_analog_base",
    "pslink_analog_handle",
    "pslink_dpad_surface",
    "pslink_touchpad_surface",
    "pslink_control_chip",
    "pslink_face_cross_idle",
    "pslink_face_circle_idle",
    "pslink_face_square_idle",
    "pslink_face_triangle_idle",
    "PSLINK_BUTTON_VIEW_PRESS_STATE_V1",
    "layout_constraintStart_toEndOf",
    "layout_constraintEnd_toStartOf",
)
for marker in required_helper_markers:
    if marker not in helper:
        raise SystemExit(f"Missing premium touch-control implementation marker: {marker}")

if "PSLINK_TOUCH_LAYOUT_PRESET_MIGRATION_V2" not in editor:
    raise SystemExit("Old custom layout migration is missing")
for key in ('"x_"', '"y_"', '"w_"', '"h_"', '"alpha_"'):
    if f"key.startsWith({key})" not in editor:
        raise SystemExit(f"Layout migration does not clear obsolete geometry key: {key}")
if 'key.startsWith("map_")' in editor:
    raise SystemExit("Layout migration must preserve user button remappings")

print("Premium DualSense-style touch-control source and saved-layout migration checks passed.")
