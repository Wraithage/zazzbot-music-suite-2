# ZazzBot Music Suite 2.0 (ZMS2)

Version: `0.30.7`

ZMS2 is a lightweight, modular Discord audio bot core built on `disnake`. It provides a single-pane interactive UI, queue management, playback controls, and dynamic service module loading—without bundling any third-party streaming integrations.

You bring your own audio sources by dropping self-contained service modules into `./services/`.

## Features

- **Dynamic service discovery**: Scans `./services/` for `manifest.json` files at startup and registers each module's cog and commands automatically.
- **Single-pane interactive UI**: Now Playing embed with Play/Pause, Skip, and Stop buttons, plus automatic cleanup of command messages.
- **Queue & playback controls**: `!queue`, `!shuffle`, `!repeat`, `!pause`, `!resume`, `!skip`, `!stop`, and dynamic `!help`.
- **Quiet & DM notification modes**: `!silent` suppresses channel messages and `!notify` streams live UI updates to user DMs.
- **Standardized PCM audio pipeline**: Expects 48 kHz, 16-bit signed stereo PCM frames (`3840` bytes / 20ms) with built-in baseline attenuation via `ZazzAudioSource`.
- **Owner-gated controls**: Prefix changes (`!prefix`) and interactive button controls are restricted to the configured `owner_id`.

## Prerequisites

- Python 3.10+ (Python 3.13+ uses `audioop-lts`, included automatically in `requirements.txt`)
- `libopus` (required by `disnake[voice]` for Discord voice playback)
- A Discord bot token with **Message Content Intent** enabled in the Discord Developer Portal

## Installation

1. **Clone the repository and create a virtual environment:**

   ```bash
   git clone https://github.com/Wraithage/zazzbot-music-suite-2.git zms2
   cd zms2
   python3 -m venv venv
   source venv/bin/activate
   ```

2. **Install dependencies:**

   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. **Create your configuration file:**

   ```bash
   cp config/config.example.json config/config.json
   ```

   Edit `config/config.json` with your Discord bot token and numeric Discord user ID:

   ```json
   {
     "token": "YOUR_DISCORD_BOT_TOKEN",
     "owner_id": 123456789012345678,
     "command_prefix": "!",
     "log_level": "INFO"
   }
   ```

4. **Add your own service modules (optional before first boot):**

   Place service module folders under `./services/`. ZMS2 will boot cleanly with no modules loaded and report `*No service modules loaded.*` in `!help`.

   See the [Service Module Development Guide & Data Dictionary](docs/service-modules.md) for the complete `manifest.json` schema, base class contract, audio frame format, and a minimal skeleton.

5. **Run ZMS2:**

   ```bash
   python zms2.py
   ```

### Example systemd service

To run ZMS2 as a background service (`/etc/systemd/system/zms2.service`):

```ini
[Unit]
Description=ZazzBot Music Suite 2.0 (ZMS2)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/path/to/zms2
ExecStart=/path/to/zms2/venv/bin/python /path/to/zms2/zms2.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now zms2.service
```

## Core Commands

| Command | Aliases | Description |
| :--- | :--- | :--- |
| `!help` | — | Shows core controls and loaded service modules. |
| `!pause` | — | Pauses playback. |
| `!resume` | — | Resumes playback. |
| `!stop` | `dc`, `leave` | Stops playback, disconnects, and clears the queue. |
| `!skip` | `next`, `ff` | Skips the current track (or trims live `dvr_buffer`). |
| `!queue` | `q` | Shows the current track and upcoming queue. |
| `!shuffle` | `sh` | Shuffles upcoming tracks in the queue. |
| `!repeat [on\|off]` | `loop` | Toggles or displays queue repeat mode. |
| `!silent [on\|off]` | — | Suppresses or restores text-channel UI output. |
| `!notify [on\|off]` | — | Streams live Now Playing updates to your DMs. |
| `!prefix <new>` | — | Owner-only: updates `command_prefix` and saves it to `config/config.json`. |

## Dependencies & Attribution

- [disnake](https://github.com/DisnakeDev/disnake) (`disnake[voice]`) — Discord API and voice framework.
- [audioop-lts](https://github.com/AbstractUmbra/audioop) — `audioop` compatibility on Python 3.13+.

## License

Released under the [MIT License](LICENSE).
