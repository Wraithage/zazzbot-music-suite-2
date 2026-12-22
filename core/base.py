import json
import pathlib
import asyncio
import importlib
import disnake
from disnake.ext import commands

class MockMessage:
    """A dummy class to safely swallow .edit() and .delete() calls from legacy text routines."""
    async def edit(self, **kwargs):
        pass

    async def delete(self):
        pass

class ZazzService(commands.Cog):
    """
    The authoritative base class for all Zms2 services.
    Handles manifest registration, JIT worker lifecycle, and stream orchestration.
    """
    def __init__(self, bot):
        self.bot = bot
        self.kernel = bot
        self.manifest = self._load_manifest()
        
        self.__cog_name__ = self.manifest["service_id"]
        self.service_type = self.manifest.get("service_type", "on_demand")
        self.is_hidden = (self.service_type == "hidden")
        self.is_active = False
        
        self.current_metadata = {
            "artist": "Unknown", 
            "track": "Loading...", 
            "cover_art": None
        }
        self.jit_process = None

    def _load_manifest(self):
        module_folder = self.__module__.split('.')[1] 
        manifest_path = pathlib.Path("services") / module_folder / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest missing at {manifest_path}")
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)

    async def send_status(self, ctx, content: str):
        """Suppresses legacy plain-text outputs to enforce our clean Single-Pane UI rules."""
        return MockMessage()

    async def dispatch_dynamic_help(self, ctx, target="channel"):
        if self.is_hidden:
            return
        
        help_provider = self.manifest.get("help_provider")
        if not help_provider:
            return
            
        try:
            module = importlib.import_module(help_provider)
            prefix = self.bot.command_prefix
            if callable(prefix):
                prefix = prefix(self.bot, ctx.message)
                if asyncio.iscoroutine(prefix):
                    prefix = await prefix
            if isinstance(prefix, (list, tuple)):
                prefix = prefix[0]
            
            if target == "dm" and hasattr(module, "get_dm_text"):
                text = module.get_dm_text(prefix)
                try:
                    await ctx.author.send(text)
                except disnake.Forbidden:
                    pass 
            elif target == "channel" and hasattr(module, "get_channel_embed"):
                embed = module.get_channel_embed(prefix)
                await ctx.send(embed=embed)
        except Exception:
            pass

    async def get_audio_frame(self):
        raise NotImplementedError("Service must implement get_audio_frame()")

    async def start_jit_worker(self, query: str):
        raise NotImplementedError("Service must implement start_jit_worker()")

    async def stop_jit_worker(self):
        if self.jit_process:
            try:
                self.jit_process.terminate()
                await asyncio.wait_for(self.jit_process.wait(), timeout=2.0)
            except Exception:
                if self.jit_process:
                    self.jit_process.kill()
            self.jit_process = None
        self.is_active = False

    def update_metadata(self, artist: str, track: str, cover_art: str = None):
        new_data = {"artist": artist, "track": track, "cover_art": cover_art}
        if new_data != self.current_metadata:
            self.current_metadata = new_data
            self.bot.dispatch("zazz_metadata_update", self.manifest["service_id"], new_data)

    def cog_unload(self):
        asyncio.run_coroutine_threadsafe(self.stop_jit_worker(), self.bot.loop)