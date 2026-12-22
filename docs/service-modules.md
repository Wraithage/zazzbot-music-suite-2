# Service Module Development Guide & Data Dictionary

ZazzBot Music Suite 2.0 (ZMS2) dynamically discovers and loads service modules from `./services/` at startup. Each module lives in its own subdirectory and registers itself via a `manifest.json` file.

---

## Directory Layout

Every service module follows this structure:

```text
services/
└── <folder_name>/
    ├── manifest.json   # Required: registration, branding, and command metadata
    ├── service.py      # Required: ZazzService subclass (disnake Cog)
    └── help_gen.py     # Optional: channel quick-help embed and DM manual
```

By default, `ZazzKernel` looks for:
- Module path: `services.<folder_name>.service`
- Class name: `<Folder_name>Service` (capitalized folder name + `Service`), unless overridden by `class_name` in `manifest.json`.

> Note: If your folder name contains underscores or abbreviations, set `class_name` explicitly in `manifest.json`.

---

## `manifest.json` Schema

| Field | Type | Required | Default | Description |
| :--- | :--- | :---: | :--- | :--- |
| `service_id` | `string` | Yes | — | Unique identifier for the module. Used as the cog name, metadata event key, and `orchestrate_playback()` target. |
| `service_name` | `string` | Yes | — | Human-readable display name shown in boot logs, queue embeds, help output, and the Now Playing footer. |
| `service_type` | `string` | No | `"on_demand"` | One of `"on_demand"`, `"live"`, or `"hidden"`. See [Service Types](#service-types). |
| `class_name` | `string` | No | `<Folder>Service` | Python class name inside `service.py` if it does not match the default capitalization rule. |
| `help_provider` | `string` | No | `None` | Dotted Python import path to the help module (for example `"services.example.help_gen"`). |
| `requires_local_assets` | `boolean` | No | `false` | When `true`, `ZazzKernel` attaches `current_metadata["local_art_path"]` as a Discord file upload instead of using a remote URL. |
| `branding` | `object` | Yes | — | Visual identity used in the Now Playing embed and Master Help output. |
| `branding.emoji` | `string` | Yes | `"🔌"` | Emoji displayed next to the service name in help and the embed footer. |
| `branding.color` | `string` | Yes | — | 6-character hex color string without `#` (for example `"3498DB"`). |
| `commands` | `object` | Yes | — | Map of Discord command names to command metadata objects. |
| `commands.<cmd>.description` | `string` | No | — | Short description shown under Available Services in `!help`. |
| `commands.<cmd>.aliases` | `array[string]` | No | `[]` | Optional command aliases registered with Discord. |
| `commands.<cmd>.help` | `string` | No | `description` | Optional command help text override. |

### Example `manifest.json`

```json
{
  "service_id": "example",
  "service_name": "Example Audio",
  "service_type": "on_demand",
  "help_provider": "services.example.help_gen",
  "branding": {
    "emoji": "🎵",
    "color": "3498DB"
  },
  "commands": {
    "example": {
      "description": "Play audio from Example Audio",
      "aliases": ["ex"]
    }
  }
}
```

---

## Service Types

| Type | Queue Behavior | Silence / Underrun Behavior | Help Visibility |
| :--- | :--- | :--- | :--- |
| `"on_demand"` | Inserts ahead of `"live"` items in the queue; plays sequentially and supports `!repeat`. | Returning `None` ends the track and advances the queue. | Listed in `!help`. |
| `"live"` | Appends to queue; switching to or from a `"live"` service clears the queue and switches immediately (`instant_override`). | Returning `None` sends 20ms of silence instead of terminating playback. | Listed in `!help`. |
| `"hidden"` | Same routing rules as requested by your service. | Same as `"on_demand"`. | Hidden from `!help` and suppresses `dispatch_dynamic_help()`. |

---

## `service.py` Contract (`ZazzService`)

Every service must subclass `core.base.ZazzService` (which subclasses `disnake.ext.commands.Cog`).

### Inherited Attributes

| Attribute | Description |
| :--- | :--- |
| `self.bot` / `self.kernel` | Reference to the running `ZazzKernel` bot instance. |
| `self.manifest` | Parsed `manifest.json` dictionary. |
| `self.service_type` | Value of `manifest["service_type"]` (defaults to `"on_demand"`). |
| `self.is_hidden` | `True` when `service_type == "hidden"`. |
| `self.is_active` | Boolean flag indicating whether the service worker is currently running. |
| `self.current_metadata` | Dict with `"artist"`, `"track"`, and `"cover_art"` (and optional `"local_art_path"` / `"hide_footer_label"`). |
| `self.jit_process` | Handle for a subprocess worker (automatically terminated by the default `stop_jit_worker()`). |

### Optional Attributes Recognized by Core

| Attribute | Description |
| :--- | :--- |
| `self.dvr_buffer` | A `collections.deque` of 20ms PCM frames. If present, `ZazzAudioSource.read()` pops from it directly instead of calling `get_audio_frame()`, and `!skip` fast-forwards it to 250 frames (~5 seconds). |
| `self.current_channel_name` | Shown in the Now Playing embed footer for `"live"` services (`<emoji> <service_name> - <current_channel_name>`). |
| `self.home_disabled` | If `True`, idle bot presence displays `"<service_name> Disabled"`. |

### Required & Hook Methods

#### `async def process_command(self, ctx, query: str)` (Required for commands)
Entry point invoked by `ZazzKernel.play_service()` whenever a user runs any command registered in `manifest.json`. Common pattern:
- Empty `query`: call `await self.dispatch_dynamic_help(ctx, target="channel")`.
- `query == "help"`: call `await self.dispatch_dynamic_help(ctx, target="dm")`.
- `query in ("q", "queue")`: call `await self.bot.display_queue(ctx)`.
- Otherwise: call `await self.bot.orchestrate_playback(ctx, self.manifest["service_id"], query, instant_override=False)`.

#### `async def start_jit_worker(self, query: str)` (Required)
Starts whatever subprocess, HTTP stream, or decoder produces audio for `query`, and sets `self.is_active = True`.

#### `async def stop_jit_worker(self)` (Inherited default, overridable)
Stops active playback workers and sets `self.is_active = False`. The base implementation terminates `self.jit_process` cleanly (with a 2-second timeout before `.kill()`). Override if you also need to cancel background `asyncio` tasks or close buffers.

#### `async def get_audio_frame(self) -> bytes | None` (Required for `"on_demand"` without `dvr_buffer`)
Returns one 20ms frame of **48 kHz, 16-bit signed little-endian stereo PCM** (`3840` bytes per frame).
- Return `b'\x00' * 3840` for momentary silence.
- Return `None` when the track has ended.
- `ZazzAudioSource` runs this via `run_coroutine_threadsafe` with a 20ms timeout and applies baseline volume scaling (`VOLUME_SCALING = 0.15`).

#### `async def resolve_metadata(self, query: str) -> str` (Optional)
Returns a human-readable title for the queue display before playback starts. Defaults to the raw `query` string if not implemented.

#### `def pause(self)` / `def resume(self)` (Optional)
Called by `ZazzKernel.pause_stream()` and `resume_stream()` alongside Discord voice-client pause/resume.

### Metadata Updates

Call `self.update_metadata(artist, track, cover_art=None)` whenever the active track changes. When the payload differs from `self.current_metadata`, `ZazzService` dispatches `zazz_metadata_update`, prompting `ZazzKernel` to refresh the Now Playing embed and bot presence.

If you need optional keys such as `local_art_path` (with `requires_local_assets: true`) or `hide_footer_label: true`, update `self.current_metadata` directly and dispatch:

```python
self.bot.dispatch("zazz_metadata_update", self.manifest["service_id"], self.current_metadata)
```

---

## `help_gen.py` Contract (Optional)

If `help_provider` is set in `manifest.json`, `dispatch_dynamic_help()` imports that module and calls one of two functions:

```python
import disnake

def get_channel_embed(prefix: str) -> disnake.Embed:
    embed = disnake.Embed(title="Quick Help", color=0x3498DB)
    embed.description = (
        f"**Usage:** `{prefix}example <input>`\n\n"
        f"• `{prefix}example help` - Sends full help to your DMs."
    )
    embed.set_footer(text="ZazzBot Music Suite • 🎵 Example Audio")
    return embed

def get_dm_text(prefix: str) -> str:
    return (
        "```\n"
        "=== ZAZZBOT MUSIC SUITE REFERENCE MANUAL: EXAMPLE AUDIO ===\n\n"
        f"  {prefix}example <query> -> Plays or queues the requested item.\n"
        "```"
    )
```

---

## Minimal Skeleton

```python
from core.base import ZazzService

class ExampleService(ZazzService):
    async def process_command(self, ctx, query: str):
        clean = query.strip()
        if not clean:
            await self.dispatch_dynamic_help(ctx, target="channel")
            return
        if clean.lower() == "help":
            await self.dispatch_dynamic_help(ctx, target="dm")
            return
        if clean.lower() in ("q", "queue"):
            await self.bot.display_queue(ctx)
            return
        await self.bot.orchestrate_playback(ctx, "example", clean)

    async def start_jit_worker(self, query: str):
        self.update_metadata(artist="Example Artist", track=query)
        self.is_active = True

    async def get_audio_frame(self):
        # Return 3840 bytes of 48kHz 16-bit stereo PCM, or None when finished
        return None
```
