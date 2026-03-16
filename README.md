# Whisper Voice Input for Windows

A system tray app that lets you speak into any text field on your PC —
Claude Desktop, claude.ai, Notepad, Slack, anywhere — using local Whisper.

No audio ever leaves your machine. Uses zero extra tokens with Claude.

---

## Install (one time)

**Option A — One-liner (PowerShell)**

```powershell
powershell -c "irm https://raw.githubusercontent.com/suryav0104/VoiceToText-Win/main/install.bat -OutFile $env:TEMP\install.bat; & $env:TEMP\install.bat"
```

**Option B — Manual**

1. Make sure **Python 3.9+** is installed → https://python.org
   _(tick "Add Python to PATH" during install)_

2. Double-click **`install.bat`**

That's it. The app starts immediately and will auto-start on every login.

---

## How to use

| Action | How |
|--------|-----|
| **Speak** | Click into any text field, hold **Right Ctrl**, speak, release |
| **Settings** | Right-click the 🎙 tray icon → "Edit config…" |
| **Quit** | Right-click tray icon → "Quit" |

The transcribed text types itself into whatever window you were focused on.

---

## Config options

Right-click tray → "Edit config…" opens `config.json`:

```json
{
  "hotkey":     "right ctrl",
  "model":      "base",
  "samplerate": 16000,
  "auto_enter": false,
  "notify":     true
}
```

| Setting | Options | Notes |
|---------|---------|-------|
| `hotkey` | any key name | e.g. `"right alt"`, `"f9"`, `"scroll lock"` |
| `model` | `tiny` `base` `small` `medium` | larger = more accurate but slower |
| `auto_enter` | `true` / `false` | press Enter automatically after pasting |
| `notify` | `true` / `false` | show Windows balloon notifications |

Save the file and restart the app (tray → Quit, then re-launch `launch.bat`) for changes to take effect.

---

## Whisper model sizes

| Model | Speed | Accuracy | RAM |
|-------|-------|----------|-----|
| `tiny` | ~1s | okay | 1 GB |
| `base` | ~2s | good ✓ | 1 GB |
| `small` | ~4s | better | 2 GB |
| `medium` | ~8s | best | 5 GB |

Model weights download automatically the first time the app launches (~150MB for `base`).

---

## Troubleshooting

**"keyboard" requires admin** — If hotkeys don't register, right-click `launch.bat` → Run as Administrator.

**No mic detected** — Make sure Windows has microphone access: Settings → Privacy → Microphone.

**Text pastes in wrong window** — After releasing the hotkey, wait ~0.5s before moving your mouse.
