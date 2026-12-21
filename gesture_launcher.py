"""
Gesture App Launcher (Windows 11)

Setup (Python 3.10-3.12 recommended):
    pip install opencv-python mediapipe

Run:
    python gesture_launcher.py

Keys in the preview window:  q = quit,  p = pause/resume launching.
Edit config.json (next to this file) to change gestures, apps, and timings.
"""
__version__ = "0.1.0"
import atexit
import json
import math
import os
import subprocess
import sys
import time
import urllib.request

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
MODEL_PATH = os.path.join(HERE, "gesture_recognizer.task")
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
    "gesture_recognizer/float16/latest/gesture_recognizer.task"
)

# Landmark indices (MediaPipe hand model)
WRIST, THUMB_TIP, INDEX_TIP = 0, 4, 8
MIDDLE_MCP = 9
FINGERS = [(12, 10), (16, 14), (20, 18)]  # (tip, pip) for middle, ring, pinky

DEFAULT_CONFIG = {
    "camera_index": 0,
    "min_confidence": 0.6,
    "wake_required": False,
    "wake_gesture": "Open_Palm",
    "wake_hold_seconds": 1.5,
    "armed_seconds": 6,
    "action_hold_seconds": 0.8,
    "cooldown_seconds": 4,
    "window_gestures": True,
    "window_seq_hold_seconds": 0.25,
    "window_seq_window_seconds": 1.5,
    "window_cooldown_seconds": 2,
    "altab": True,
    "altab_enter_seconds": 0.28,
    "altab_grace_seconds": 0.2,
    "altab_timeout_seconds": 10,
    "altab_lean_deadzone": 0.07,
    "altab_full_lean": 0.15,
    "altab_repeat_slow": 0.5,
    "altab_repeat_fast": 0.18,
    "altab_min_gap_seconds": 0.12,
    "altab_together_ratio": 1.6,
    "actions": {
        "Victory": "brave",
        "Three": "app:Twitch",
        "Four": "app:Chatgpt",
        "OK": "app:Claude",
        "Thumb_Up": "app:YouTube",
        "Thumb_Down": "app:Spotify",
    },
}


def load_config():
    if not os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        print(f"Created default config at {CONFIG_PATH}")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    return merged


def ensure_model():
    if os.path.exists(MODEL_PATH):
        return
    print("Downloading gesture model (one time, ~8 MB)...")
    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    print("Done.")


def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def is_ok_sign(lm):
    """Thumb tip touching index tip, other three fingers extended."""
    hand_size = dist(lm[WRIST], lm[MIDDLE_MCP]) or 1e-6
    pinch = dist(lm[THUMB_TIP], lm[INDEX_TIP]) / hand_size
    if pinch > 0.25:
        return False
    for tip, pip in FINGERS:
        if dist(lm[WRIST], lm[tip]) < dist(lm[WRIST], lm[pip]) * 1.1:
            return False
    return True


def finger_states(lm):
    """Return extended? for (index, middle, ring, pinky)."""
    pairs = [(INDEX_TIP, 6), (12, 10), (16, 14), (20, 18)]
    return [dist(lm[WRIST], lm[tip]) >= dist(lm[WRIST], lm[pip]) * 1.1 for tip, pip in pairs]


def thumb_tucked(lm):
    """Thumb tip is clearly closer to the pinky base than its own knuckle is."""
    return dist(lm[THUMB_TIP], lm[17]) <= dist(lm[2], lm[17]) * 0.85


def is_four_fingers(lm):
    """Index, middle, ring and pinky extended, thumb folded across the palm."""
    return all(finger_states(lm)) and thumb_tucked(lm)


def is_three_fingers(lm):
    """Index, middle and ring extended, pinky folded, thumb folded across the palm."""
    idx, mid, ring, pinky = finger_states(lm)
    return idx and mid and ring and not pinky and thumb_tucked(lm)


# ---------- keyboard injection (Windows only) ----------
VK_TAB, VK_SHIFT, VK_MENU = 0x09, 0x10, 0x12
KEYEVENTF_KEYUP = 0x0002
_alt_down = False


def _key(vk, up=False):
    import ctypes
    ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP if up else 0, 0)


def alt_press():
    """Hold Alt and tap Tab once: this is what opens the Alt-Tab switcher."""
    global _alt_down
    _key(VK_MENU)
    _alt_down = True
    _key(VK_TAB)
    _key(VK_TAB, up=True)


def tab_step(backwards):
    if backwards:
        _key(VK_SHIFT)
    _key(VK_TAB)
    _key(VK_TAB, up=True)
    if backwards:
        _key(VK_SHIFT, up=True)


def alt_release():
    """Release Alt, which selects the highlighted window. Safe to call any time."""
    global _alt_down
    if _alt_down:
        _key(VK_SHIFT, up=True)
        _key(VK_MENU, up=True)
        _alt_down = False


atexit.register(alt_release)  # never leave Alt stuck down if the script exits


def is_two_together(lm, ratio_max):
    """Index and middle extended and pressed together, ring and pinky folded."""
    idx, mid, ring, pinky = finger_states(lm)
    if not (idx and mid) or ring or pinky:
        return False
    tip_gap = dist(lm[INDEX_TIP], lm[12])
    base_gap = dist(lm[5], lm[9]) or 1e-6
    return tip_gap / base_gap <= ratio_max


# ---------- window control (Windows only) ----------
SW_MAXIMIZE, SW_MINIMIZE = 3, 6
SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
PREVIEW_TITLE = "Gesture Launcher"
_last_target = None  # the last real window you were using (not this preview)


def _window_info(hwnd):
    import ctypes
    u = ctypes.windll.user32
    cls = ctypes.create_unicode_buffer(256)
    title = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, cls, 256)
    u.GetWindowTextW(hwnd, title, 256)
    return cls.value, title.value


def track_foreground():
    """Remember the last normal window you used, ignoring the desktop, taskbar and our preview."""
    global _last_target
    try:
        import ctypes
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd or not u.IsWindowVisible(hwnd):
            return
        cls, title = _window_info(hwnd)
        if cls in SKIP_CLASSES or title == PREVIEW_TITLE or not title:
            return
        _last_target = hwnd
    except Exception:  # noqa: BLE001
        pass


def window_action(action):
    """Maximize or minimize the last real window you used. Returns its title or None."""
    try:
        import ctypes
        u = ctypes.windll.user32
        if not _last_target or not u.IsWindow(_last_target):
            return None
        _cls, title = _window_info(_last_target)
        u.ShowWindow(_last_target, SW_MAXIMIZE if action == "maximize" else SW_MINIMIZE)
        return title
    except Exception as e:  # noqa: BLE001
        print(f"Window action failed: {e}")
        return None


def find_start_menu_shortcut(name):
    """Find an installed app's Start menu shortcut by name (e.g. 'Twitch')."""
    roots = [
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
    ]
    wanted = name.lower()
    for root in roots:
        for folder, _dirs, files in os.walk(root):
            for f in files:
                if f.lower().endswith(".lnk") and os.path.splitext(f)[0].lower() == wanted:
                    return os.path.join(folder, f)
    return None


def find_start_app_id(name):
    """
    Find an installed app's ID through Windows' own app list (the same list the
    Start menu uses). This covers packaged (MSIX/Store) apps like the standard
    Claude Desktop install, which often have no .lnk shortcut file.
    """
    ps = (
        "Get-StartApps | Where-Object { $_.Name -eq '%s' } "
        "| Select-Object -First 1 -ExpandProperty AppID" % name.replace("'", "''")
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=15,
        ).stdout.strip()
        return out or None
    except Exception:  # noqa: BLE001
        return None


def launch(target):
    """
    Open something. Formats:
      app:Twitch                 -> an installed app / Brave web app, found by its Start menu name
                                  (also finds packaged apps like Claude Desktop)
      C:\\path\\to\\file.exe     -> a program or shortcut by full path
      brave                      -> an app name Windows knows
      brave https://site.com     -> a command with arguments
    """
    print(f"Launching: {target}")
    try:
        if target.lower().startswith("app:"):
            name = target[4:].strip()
            lnk = find_start_menu_shortcut(name)
            if lnk:
                os.startfile(lnk)
            else:
                app_id = find_start_app_id(name)
                if app_id:
                    os.startfile("shell:AppsFolder\\" + app_id)
                else:
                    print(f"No installed app named '{name}' was found.")
        elif "://" in target or os.path.exists(target):
            os.startfile(target)
        else:
            subprocess.Popen(f'start "" {target}', shell=True)
    except Exception as e:  # noqa: BLE001
        print(f"Could not launch {target}: {e}")


def main():
    cfg = load_config()
    ensure_model()

    options = vision.GestureRecognizerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=MODEL_PATH),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
    )
    recognizer = vision.GestureRecognizer.create_from_options(options)

    cap = cv2.VideoCapture(cfg["camera_index"], cv2.CAP_DSHOW)
    if not cap.isOpened():
        print("Could not open the camera. Try changing camera_index in config.json.")
        sys.exit(1)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    current = None          # gesture currently being held
    since = time.time()     # when that gesture started
    consumed = False        # True once the current hold already did its job
    armed_until = 0.0
    cooldown_until = 0.0
    paused = False
    seq_pose = None          # last fist / open-hand pose seen
    seq_time = 0.0           # when it was last seen
    window_cooldown_until = 0.0
    msg, msg_until = "", 0.0
    altab_active = False
    altab_locked = False     # after a timeout, the pose must end before it can start again
    altab_start = altab_seen = 0.0
    altab_anchor = altab_x = 0.0
    altab_dir = 0
    altab_next = altab_last_fire = 0.0
    start = time.time()
    last_ts = -1

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)  # mirror view
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts = int((time.time() - start) * 1000)
        if ts <= last_ts:
            ts = last_ts + 1
        last_ts = ts
        result = recognizer.recognize_for_video(mp_image, ts)

        gesture, score = None, 0.0
        hand_x = None
        if result.gestures and result.hand_landmarks:
            top = result.gestures[0][0]
            lm = result.hand_landmarks[0]
            hand_x = lm[9].x  # palm position across the (mirrored) frame: right is right
            if is_four_fingers(lm):
                gesture, score = "Four", 1.0
            elif is_three_fingers(lm):
                gesture, score = "Three", 1.0
            elif is_ok_sign(lm):
                gesture, score = "OK", 1.0
            elif cfg["altab"] and is_two_together(lm, cfg["altab_together_ratio"]):
                gesture, score = "TwoTogether", 1.0
            elif top.category_name != "None" and top.score >= cfg["min_confidence"]:
                gesture, score = top.category_name, top.score

        now = time.time()
        if gesture != current:
            current, since, consumed = gesture, now, False
        held = now - since

        armed = (not cfg["wake_required"]) or now < armed_until

        if not paused and current and not consumed:
            if not armed and current == cfg["wake_gesture"] and held >= cfg["wake_hold_seconds"]:
                armed_until = now + cfg["armed_seconds"]
                consumed = True
                print("Armed.")
            elif armed and not altab_active and current in cfg["actions"] and held >= cfg["action_hold_seconds"]:
                if now >= cooldown_until:
                    launch(cfg["actions"][current])
                    cooldown_until = now + cfg["cooldown_seconds"]
                    armed_until = 0.0
                consumed = True

        # ---- Alt-Tab: hold two fingers together, lean right = Tab, lean left = Shift+Tab ----
        if current != "TwoTogether":
            altab_locked = False
        if altab_active:
            pose_now = (gesture == "TwoTogether" and hand_x is not None)
            if pose_now:
                altab_seen = now
                altab_x = 0.5 * altab_x + 0.5 * hand_x  # light smoothing against jitter
                dx = altab_x - altab_anchor
                dead = cfg["altab_lean_deadzone"]
                if abs(dx) > dead:
                    direction = 1 if dx > 0 else -1
                    ready = now >= altab_next or direction != altab_dir
                    if ready and now - altab_last_fire >= cfg["altab_min_gap_seconds"]:
                        tab_step(backwards=(direction < 0))
                        strength = min(1.0, (abs(dx) - dead) / cfg["altab_full_lean"])
                        slow, fast = cfg["altab_repeat_slow"], cfg["altab_repeat_fast"]
                        altab_next = now + slow - (slow - fast) * strength
                        altab_last_fire = now
                    altab_dir = direction
                else:
                    altab_dir, altab_next = 0, 0.0
            timed_out = now - altab_start > cfg["altab_timeout_seconds"]
            lost = now - altab_seen > cfg["altab_grace_seconds"]
            if paused or timed_out or lost:
                alt_release()
                altab_active = False
                altab_locked = timed_out
                altab_dir = 0
        elif (cfg["altab"] and not paused and armed and not altab_locked
              and current == "TwoTogether" and held >= cfg["altab_enter_seconds"]
              and hand_x is not None):
            alt_press()
            altab_active = True
            altab_start = altab_seen = now
            altab_anchor = altab_x = hand_x
            altab_dir, altab_next, altab_last_fire = 0, 0.0, now

        # ---- window controls: fist -> open hand = maximize, open hand -> fist = minimize ----
        track_foreground()
        if (cfg["window_gestures"] and not paused and armed and not altab_active
                and current in ("Closed_Fist", "Open_Palm")
                and held >= cfg["window_seq_hold_seconds"]):
            if current != seq_pose:
                if (seq_pose and now - seq_time <= cfg["window_seq_window_seconds"]
                        and now >= window_cooldown_until):
                    action = "maximize" if current == "Open_Palm" else "minimize"
                    title = window_action(action)
                    if title is not None:
                        print(f"{action.capitalize()}: {title}")
                        msg, msg_until = f"{action.upper()}: {title[:40]}", now + 2.0
                    window_cooldown_until = now + cfg["window_cooldown_seconds"]
                seq_pose = current
            seq_time = now

        # ---- preview overlay ----
        if paused:
            status = "PAUSED (press p)"
        elif armed:
            left = max(0.0, armed_until - now) if cfg["wake_required"] else 0
            status = "ARMED" + (f" {left:.1f}s" if cfg["wake_required"] else "")
        else:
            status = f"Idle - hold {cfg['wake_gesture']} to arm"
        cv2.putText(frame, status, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)
        label = f"{current} ({score:.2f})  held {held:.1f}s" if current else "No gesture"
        cv2.putText(frame, label, (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        if altab_active:
            w = frame.shape[1]
            dead_px = int(cfg["altab_lean_deadzone"] * w)
            ax = int(altab_anchor * w)
            cv2.line(frame, (ax - dead_px, 0), (ax - dead_px, frame.shape[0]), (255, 120, 0), 2)
            cv2.line(frame, (ax + dead_px, 0), (ax + dead_px, frame.shape[0]), (255, 120, 0), 2)
            cv2.circle(frame, (int(altab_x * w), 160), 10, (0, 200, 255), -1)
            left_s = max(0.0, cfg["altab_timeout_seconds"] - (now - altab_start))
            cv2.putText(frame, f"ALT-TAB  lean left/right  ({left_s:.0f}s)", (20, 120),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2)
        elif now < msg_until:
            cv2.putText(frame, msg, (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 200, 0), 2)
        cv2.imshow("Gesture Launcher", frame)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("p"):
            paused = not paused

    alt_release()
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()