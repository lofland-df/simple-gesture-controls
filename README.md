# Gesture Launcher

Control your Windows PC with hand gestures from a webcam. It opens apps, maximizes and minimizes windows, and runs an Alt-Tab window switcher, all by recognizing hand poses in real time.

Everything runs locally on your machine. The camera feed is processed on your PC and nothing is sent anywhere, apart from the one-time model download on first run.

> **Status:** early development. The current version is in `__version__` at the top of `gesture_launcher.py`.

## What it does

### 1. Launch apps with a hand pose

Hold a pose for about 0.8 seconds to launch whatever you mapped to it.

| Gesture | Pose | Default action |
|---|---|---|
| `Victory` | Index and middle fingers up, spread apart | `brave` |
| `Three` | Index, middle and ring fingers up, pinky and thumb folded | `app:Twitch` |
| `Four` | Four fingers up, thumb tucked across the palm | `app:Chatgpt` |
| `OK` | Thumb and index fingertip touching, other three fingers up | `app:Claude` |
| `Thumb_Up` | Thumbs up | `app:YouTube` |
| `Thumb_Down` | Thumbs down | `app:Spotify` |

The defaults are only examples. Change them in `config.json` (see below).

Other built-in poses from MediaPipe (`Pointing_Up`, `ILoveYou`) can also be mapped in `actions`.

### 2. Maximize and minimize windows

- **Closed fist, then open hand:** maximizes the window you were last using.
- **Open hand, then closed fist:** minimizes it.

The camera preview window itself, the desktop, and the taskbar are ignored.

### 3. Alt-Tab with your hand

1. Press your **index and middle fingers together** (ring and pinky folded) and hold for about 0.3 seconds. Alt goes down and the switcher opens.
2. While you keep the pose, **move your hand right** to go to the next window, or **left** to go back. Moving it further from where you started repeats faster.
3. **Drop the pose** (or move your hand out of view) to release Alt and switch to the highlighted window.

A 10-second safety timeout releases Alt automatically. Alt is also released if you quit, pause, or the script exits.

The camera image is mirrored, so moving your hand to your right is "right" on screen and in the controls.

### 4. Optional arming

If accidental triggers are a problem, set `"wake_required": true`. Every gesture then needs an open palm held for about 1.5 seconds first, which arms the system for a few seconds.

## Requirements

- **Windows 10 or 11.** Key injection and window control use Windows APIs.
- **A webcam.** A basic 720p one at 30 fps works. Good, even lighting matters more than camera quality.
- **Python 3.9 or newer.** Developed and tested on 3.12.

## Install

```
pip install -r requirements.txt
```

## Run

```
python gesture_launcher.py
```

On first run it downloads a small gesture model (about 8 MB) next to the script and creates a default `config.json` if there isn't one.

Run it from a terminal rather than double-clicking, so you can see any messages.

**In the preview window:** `q` quits, `p` pauses or resumes.

## Configuration

Copy `config.example.json` to `config.json` and edit it. JSON doesn't allow comments, so the options are explained here.

| Option | Default | Meaning |
|---|---|---|
| `camera_index` | `0` | Which camera to use. Try `1`, `2` if the wrong one opens. |
| `min_confidence` | `0.6` | How sure MediaPipe must be about a built-in pose. |
| `wake_required` | `false` | Require the open-palm "arming" gesture first. |
| `wake_gesture` | `Open_Palm` | The gesture that arms the system. |
| `wake_hold_seconds` | `1.5` | How long to hold the wake gesture. |
| `armed_seconds` | `6` | How long it stays armed. |
| `action_hold_seconds` | `0.8` | How long to hold a pose to launch its app. |
| `cooldown_seconds` | `4` | Pause after a launch, so nothing opens twice. |
| `window_gestures` | `true` | Turn fist/open-hand maximize and minimize on or off. |
| `window_seq_hold_seconds` | `0.25` | How long each pose must be held. |
| `window_seq_window_seconds` | `1.5` | Maximum time between the two poses. |
| `window_cooldown_seconds` | `2` | Pause after a window action. |
| `altab` | `true` | Turn the Alt-Tab gesture on or off. |
| `altab_enter_seconds` | `0.28` | How long to hold the pose before Alt-Tab starts. |
| `altab_grace_seconds` | `0.2` | How long a tracking flicker is tolerated before it ends. |
| `altab_timeout_seconds` | `10` | Maximum Alt-Tab time before Alt is released. |
| `altab_lean_deadzone` | `0.07` | How far you must move your hand sideways from where you started before it steps (fraction of frame width). |
| `altab_full_lean` | `0.15` | Sideways distance beyond the dead zone at which stepping repeats fastest. |
| `altab_repeat_slow` | `0.5` | Seconds between steps when you've moved just past the dead zone. |
| `altab_repeat_fast` | `0.18` | Seconds between steps at the fastest repeat. |
| `altab_min_gap_seconds` | `0.12` | Minimum time between steps, to prevent jitter. |
| `altab_together_ratio` | `1.6` | How close together the two fingers must be. Raise it if the pose isn't recognized, lower it if a spread victory sign triggers Alt-Tab. |
| `actions` | see example | Maps a gesture name to what it launches. |

### What an action can be

| Format | Example | Opens |
|---|---|---|
| `app:Name` | `app:Spotify` | An installed app, found by its Start menu name. Works for packaged (Store/MSIX) apps and for Chrome/Brave web apps. |
| Full path | `C:\\Program Files\\App\\app.exe` | A program or shortcut. Use doubled backslashes in JSON. |
| Program name | `notepad` | Anything Windows can start by name. |
| Command | `brave https://example.com` | A program with arguments. |
| Link | `https://...`, `steam://...` | Anything with a `://` link, opened with its default handler. |

## Notes and limitations

- **Accidental triggers are possible**, especially with arming off. Turn on `wake_required` if it bothers you.
- **Windows running as administrator** can't receive injected keys from a normal program, so Alt-Tab may do nothing while one is focused.
- **Four, Three, OK and the two-fingers-together pose are custom detections** built on MediaPipe hand landmarks. They work best with the whole hand visible and well lit, and may need threshold tuning for your hand and camera.
- **Windows only** for now.

## Troubleshooting

- **"Could not open the camera":** change `camera_index` in `config.json`.
- **"No installed app named ... was found":** the name after `app:` must match the app's name in the Start menu.
- **Gestures are flaky or slow:** add light in front of your hand and keep the whole hand inside the frame.

## Built with

[MediaPipe](https://ai.google.dev/edge/mediapipe) (hand tracking and gesture recognition) and [OpenCV](https://opencv.org/) (camera capture and preview).
