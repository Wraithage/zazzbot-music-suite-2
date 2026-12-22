import os
import time
import json
import asyncio
import disnake
import tempfile
import importlib
import random
from pathlib import Path
from disnake.ext import commands
from core.source import ZazzAudioSource

class ZazzUI(disnake.ui.View):
    """Interactive Control Row for the Single-Pane UI Display."""
    def __init__(self, kernel):
        super().__init__(timeout=None)
        self.kernel = kernel

    @disnake.ui.button(emoji="⏯️", style=disnake.ButtonStyle.gray)
    async def toggle_pause(self, button, inter):
        if inter.author.id != self.kernel.owner_id:
            return
        await inter.response.defer()
        is_paused = getattr(self.kernel.active_source, 'is_paused', False)
        if is_paused:
            await self.kernel.resume_stream(inter)
        else:
            await self.kernel.pause_stream(inter)

    @disnake.ui.button(emoji="⏭️", style=disnake.ButtonStyle.gray)
    async def contextual_skip(self, button, inter):
        if inter.author.id != self.kernel.owner_id:
            return
        await inter.response.defer()
        await self.kernel.skip_action(inter)

    @disnake.ui.button(emoji="⏹️", style=disnake.ButtonStyle.red)
    async def stop(self, button, inter):
        if inter.author.id != self.kernel.owner_id:
            return
        await inter.response.defer()
        await self.kernel.stop_everything(inter)


class ZazzKernel(commands.Bot):
    def __init__(self, **kwargs):
        self.owner_id = kwargs.pop("owner_id", 0)
        super().__init__(**kwargs)
        
        self.active_source = None
        self.active_service = None
        self.ui_message = None
        self.queue = [] 
        self.is_switching = False
        
        # --- UX STATE MANAGEMENT ---
        self.silent_mode = False
        self.notify_users = set()
        self.dm_ui_messages = {}
        
        # --- TRACKING & PLAYBACK MODIFIERS ---
        self.repeat_mode = False
        self.current_track_payload = None

        # Strip default help to inject our Master Help System
        self.remove_command("help")

        # Unified System-Wide Command Registration
        self.add_command(commands.Command(self.stop_everything, name="stop", aliases=["dc", "leave"]))
        self.add_command(commands.Command(self.pause_stream, name="pause"))
        self.add_command(commands.Command(self.resume_stream, name="resume"))
        self.add_command(commands.Command(self.skip_action, name="skip", aliases=["next", "ff"]))
        self.add_command(commands.Command(self.display_queue, name="queue", aliases=["q"]))
        self.add_command(commands.Command(self.core_help, name="help"))
        self.add_command(commands.Command(self.toggle_silent, name="silent"))
        self.add_command(commands.Command(self.toggle_notify, name="notify"))
        self.add_command(commands.Command(self.change_prefix, name="prefix", hidden=True))
        self.add_command(commands.Command(self.shuffle_queue, name="shuffle", aliases=["sh"]))
        self.add_command(commands.Command(self.toggle_repeat, name="repeat", aliases=["loop"]))
        
        self.add_listener(self.on_zazz_metadata_update)

    async def on_ready(self):
        # Explicit initialization logging bypass block configurations
        print("[BOOT] Zms2 Engine Blueprint Core Gateway Deployment Activated.")
        await self.load_all_services()
        await self._update_idle_presence()

    async def on_command_error(self, ctx, error):
        """Catches blanks, typos, and unknowns to fire the Master Help Embed layout handles."""
        if isinstance(error, commands.CommandNotFound):
            try:
                await ctx.message.delete()
            except Exception:
                pass
            await self.send_master_help(ctx)

    async def _update_idle_presence(self):
        """Sets default presence, dynamically scanning cogs for local state lockout properties."""
        # FIXES CRITICAL BUG 1: Dynamic loop replacement maps any cog tracking local state overrides securely
        for cog in self.cogs.values():
            if getattr(cog, "home_disabled", False):
                svc_name = getattr(cog, "manifest", {}).get("service_name", getattr(cog, "__cog_name__", "Service"))
                await self.change_presence(activity=disnake.Game(name=f"{svc_name} Disabled"))
                return
            
        prefix = self.command_prefix
        if isinstance(prefix, (list, tuple)):
            prefix = prefix[0]
        await self.change_presence(activity=disnake.Activity(type=disnake.ActivityType.playing, name=f"{prefix}help"))

    # --- LOADER LAYER MODULES INTEGRATION ---
    async def load_all_services(self):
        """Scans the runtime directory framework and registers services without file dependency bloat."""
        services_dir = Path("./services")
        if not services_dir.exists():
            return

        for folder_path in services_dir.iterdir():
            if folder_path.is_dir():
                manifest_file = folder_path / "manifest.json"
                if manifest_file.exists():
                    with manifest_file.open("r", encoding="utf-8") as f:
                        manifest = json.load(f)
                    
                    service_id = manifest["service_id"]
                    module_name = f"services.{folder_path.name}.service"
                    
                    try:
                        module = importlib.import_module(module_name)
                    except ImportError:
                        continue
                    
                    class_name = manifest.get("class_name", f"{folder_path.name.capitalize()}Service")
                    cog_class = getattr(module, class_name)
                    
                    service_instance = cog_class(self)
                    self.add_cog(service_instance)
                    
                    for cmd_name, cmd_config in manifest.get("commands", {}).items():
                        self._inject_command(cmd_name, service_id, cmd_config)
                    
                    # Explicit initialization bypass console tracker print mapping
                    print(f"[BOOT] Service Module Locked: {manifest.get('service_name', service_id)}")

    def _inject_command(self, name, service_id, config):
        """Registers commands with aliases, help texts, and collision checks runtime layers."""
        if self.get_command(name):
            return

        async def dynamic_cmd(ctx, *, query: str = ""):
            await self.play_service(ctx, service_id, query)

        aliases = config.get("aliases", [])
        new_command = commands.Command(
            dynamic_cmd,
            name=name,
            aliases=aliases,
            help=config.get("help", config.get("description", f"Access the {service_id} service."))
        )
        self.add_command(new_command)

    # --- UX COMMANDS ---
    async def change_prefix(self, ctx, new_prefix: str = None):
        if ctx.author.id != self.owner_id:
            return
        try:
            await ctx.message.delete()
        except Exception:
            pass

        if not new_prefix:
            return

        self.command_prefix = new_prefix
        config_path = Path("config/config.json")
        if config_path.exists():
            try:
                with open(config_path, "r") as f:
                    config_data = json.load(f)
                config_data["command_prefix"] = new_prefix
                with open(config_path, "w") as f:
                    json.dump(config_data, f, indent=4)
            except Exception:
                pass

        await self._update_idle_presence()
        embed = disnake.Embed(description=f"✅ **Command prefix permanently updated to:** `{new_prefix}`", color=0x2f3136)
        await ctx.send(embed=embed, delete_after=10)

    async def toggle_silent(self, ctx, state: str = None):
        try:
            await ctx.message.delete()
        except Exception:
            pass
        
        if not state:
            current_state = "ON" if self.silent_mode else "OFF"
            embed = disnake.Embed(description=f"🔇 **Silent Mode is currently: {current_state}**", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=10)
            return
        
        if state and state.lower() == "on":
            self.silent_mode = True
            if self.ui_message:
                try:
                    await self.ui_message.delete()
                except Exception:
                    pass
                self.ui_message = None
            embed = disnake.Embed(description="🔇 **Silent Mode: ON** - Channel output suppressed.", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)
        elif state and state.lower() == "off":
            self.silent_mode = False
            embed = disnake.Embed(description="🔊 **Silent Mode: OFF** - Channel output restored.", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)
            await self._refresh_ui(ctx, self.active_service)

    async def toggle_notify(self, ctx, state: str = None):
        try:
            await ctx.message.delete()
        except Exception:
            pass
        
        uid = ctx.author.id
        if not state:
            current_state = "ON" if uid in self.notify_users else "OFF"
            embed = disnake.Embed(description=f"📬 **Notifications are {current_state} for {ctx.author.display_name}.**", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=10)
            return
            
        if state and state.lower() == "on":
            self.notify_users.add(uid)
            embed = disnake.Embed(description="📬 **Notify: ON** - Live UI will be streamed to your DMs.", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)
            await self._refresh_ui(ctx, self.active_service)
        elif state and state.lower() == "off":
            self.notify_users.discard(uid)
            if uid in self.dm_ui_messages:
                try:
                    await self.dm_ui_messages[uid].delete()
                except Exception:
                    pass
                del self.dm_ui_messages[uid]
            embed = disnake.Embed(description="📭 **Notify: OFF** - DM updates halted.", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)

    async def shuffle_queue(self, ctx):
        try:
            await ctx.message.delete()
        except Exception:
            pass

        if not self.queue:
            embed = disnake.Embed(description="⚠️ **The queue is currently empty.**", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)
            return

        random.shuffle(self.queue)
        embed = disnake.Embed(description="🔀 **Queue shuffled successfully.**", color=0x2f3136)
        await ctx.send(embed=embed, delete_after=5)
        await self._refresh_ui(ctx, self.active_service)

    async def toggle_repeat(self, ctx, state: str = None):
        try:
            await ctx.message.delete()
        except Exception:
            pass

        if not state:
            current_state = "ON" if self.repeat_mode else "OFF"
            embed = disnake.Embed(description=f"🔁 **Repeat Mode is currently: {current_state}**", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=10)
            return

        if state.lower() == "on":
            self.repeat_mode = True
            embed = disnake.Embed(description="🔁 **Repeat Mode: ON** - The queue will now loop continuously.", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)
        elif state.lower() == "off":
            self.repeat_mode = False
            embed = disnake.Embed(description="➡️ **Repeat Mode: OFF** - The queue will play linearly.", color=0x2f3136)
            await ctx.send(embed=embed, delete_after=5)

    async def core_help(self, ctx):
        try:
            await ctx.message.delete()
        except Exception:
            pass
        await self.send_master_help(ctx)

    async def send_master_help(self, ctx):
        prefix = self.command_prefix
        if isinstance(prefix, (list, tuple)):
            prefix = prefix[0]
        
        embed = disnake.Embed(title="Quick Help", color=0x2f3136)
        embed.description = ""
        
        core_text = (
            f"`{prefix}help` - Displays this help message.\n"
            f"`{prefix}pause` - Pauses playback.\n"
            f"`{prefix}resume` - Resumes playback.\n"
            f"`{prefix}stop` - Stops playback and clears the queue.\n"
            f"`{prefix}skip` - Skips the current track and plays the next track in the queue.\n"
            f"`{prefix}queue` - Displays the playback queue.\n"
            f"`{prefix}shuffle` - Shuffles the tracks currently in the queue.\n"
            f"`{prefix}repeat (on|off|<blank>)` - Toggles queue looping on or off. When on or off isn't specified, shows the current state.\n"
            f"`{prefix}silent (on|off|<blank>)` - Turns suppression of text channel messages on or off. When on or off isn't specified, shows the current state.\n"
            f"`{prefix}notify (on|off|<blank>)` - When silent is on, turns sending all messages to your DMs on or off. When on or off isn't specified, shows whether or not you're receiving messages.\n"
            f"`{prefix}<service>` - Sends service-specific Quick Help to the text channel.\n"
            f"`{prefix}<service> help` - Sends service-specific help to your DMs.\n"
        )
        embed.add_field(name="Basic Controls", value=core_text, inline=False)
        
        modules_text = ""
        for cog_name, cog in self.cogs.items():
            if hasattr(cog, 'manifest'):
                if cog.manifest.get('service_type') == 'hidden':
                    continue
                emoji = cog.manifest.get('branding', {}).get('emoji', '🔌')
                name = cog.manifest.get('service_name', cog_name)
                desc = list(cog.manifest.get('commands', {}).values())[0].get('description', f"Access the {name} service.") if cog.manifest.get('commands') else ""
                modules_text += f"**{emoji} `{prefix}{cog_name}`** - {desc}\n"
        
        if not modules_text: 
            modules_text = "*No service modules loaded.*"
            
        embed.add_field(name="Available Services", value=modules_text, inline=False)
        embed.set_footer(text="ZazzBot Music Suite • 👾 Help")
        try:
            await ctx.send(embed=embed)
        except disnake.Forbidden:
            pass

    # --- PLAYBACK ROUTER ORCHESTRATION ---
    async def look_ahead_prime(self):
        if self.queue:
            next_track = self.queue[0]
            next_service = self.get_cog(next_track["service_id"])
            if next_service and next_service.manifest.get('service_type') == 'live':
                if getattr(next_service, 'is_active', False):
                    return
                self.loop.create_task(next_service.start_jit_worker(next_track["query"]))

    async def play_service(self, ctx, service_id: str, query: str):
        try:
            await ctx.message.delete()
        except Exception:
            pass
        service = self.get_cog(service_id)
        if service and hasattr(service, "process_command"):
            await service.process_command(ctx, query)

    async def display_queue(self, ctx):
        try:
            await ctx.message.delete()
        except Exception:
            pass
        if not self.active_service and not self.queue:
            return
        
        description = ""
        if self.active_service:
            meta = self.active_service.current_metadata
            presence_text = f"{meta['artist']} - {meta['track']}" if meta['artist'] else meta['track']
            svc_name = self.active_service.manifest.get('service_name', 'Unknown')
            description += f"**Now Playing:**\n↳ {presence_text} `[{svc_name}]` \n\n"

        if self.queue:
            description += "**Up Next in Queue:**\n"
            for idx, item in enumerate(self.queue, start=1):
                svc_cog = self.get_cog(item["service_id"])
                svc_name = svc_cog.manifest.get('service_name', 'Unknown') if svc_cog else 'Unknown'
                svc_type = svc_cog.manifest.get('service_type', 'on_demand') if svc_cog else 'on_demand'
                title = item.get('resolved_title', item['query'])
                
                if svc_type == 'live':
                    description += f"`[-]` {title} `[{svc_name}]`\n"
                else:
                    description += f"`[{idx}]` {title} `[{svc_name}]`\n"
        else:
            description += "*No upcoming tracks enqueued.*"

        embed = disnake.Embed(description=description, color=0x2f3136)
        embed.set_footer(text="ZazzBot Music Suite 👾 • Queue")
        await ctx.send(embed=embed, delete_after=30)

    async def orchestrate_playback(self, ctx, service_id: str, query: str, instant_override: bool = False):
        service = self.get_cog(service_id)
        if not service:
            return
        
        target_type = service.manifest.get('service_type', 'on_demand')
        current_type = getattr(self.active_service, 'manifest', {}).get('service_type', 'on_demand') if self.active_service else None

        if self.active_service and self.active_source:
            if current_type == 'live' or instant_override:
                self.is_switching = True  
                self.queue.clear()
                await self.active_service.stop_jit_worker()
                if hasattr(self.active_service, 'dvr_buffer'):
                    self.active_service.dvr_buffer.clear()

                try:
                    await service.start_jit_worker(query)
                except Exception:
                    self.is_switching = False  
                    return

                self.active_source.current_service = service
                self.active_service = service
                self.is_switching = False  
                
                resolved_title = query
                if hasattr(service, 'resolve_metadata'):
                    try:
                        resolved_title = await service.resolve_metadata(query)
                    except Exception:
                        pass
                self.current_track_payload = {"service_id": service_id, "query": query, "resolved_title": resolved_title}
                
                await self._refresh_ui(ctx, service)
                return

        if self.active_service:
            if current_type == 'live':
                self.is_switching = True  
                await self.active_service.stop_jit_worker()
                if hasattr(self.active_service, 'dvr_buffer'):
                    self.active_service.dvr_buffer.clear()
                try:
                    await service.start_jit_worker(query)
                except Exception: 
                    self.is_switching = False
                    return
                
                self.active_source.current_service = service
                self.active_service = service
                self.is_switching = False  
                
                resolved_title = query
                if hasattr(service, 'resolve_metadata'):
                    try:
                        resolved_title = await service.resolve_metadata(query)
                    except Exception:
                        pass
                self.current_track_payload = {"service_id": service_id, "query": query, "resolved_title": resolved_title}
                
                await self._refresh_ui(ctx, service)
                return

            resolved_title = query
            if hasattr(service, 'resolve_metadata'):
                try:
                    resolved_title = await service.resolve_metadata(query)
                except Exception:
                    pass

            queue_item = {"service_id": service_id, "query": query, "resolved_title": resolved_title}

            if target_type == 'on_demand':
                insert_idx = len(self.queue)
                for idx, item in enumerate(self.queue):
                    item_service = self.get_cog(item["service_id"])
                    if item_service and item_service.manifest.get('service_type') == 'live':
                        insert_idx = idx
                        break
                self.queue.insert(insert_idx, queue_item)
            else:
                self.queue.append(queue_item)

            await self._refresh_ui(ctx, self.active_service)
            return

        resolved_title = query
        if hasattr(service, 'resolve_metadata'):
            try:
                resolved_title = await service.resolve_metadata(query)
            except Exception:
                pass
        self.current_track_payload = {"service_id": service_id, "query": query, "resolved_title": resolved_title}

        await self._start_playback(ctx, service, query)

    async def _start_playback(self, ctx, service, query, queue_guild=None):
        if not getattr(service, 'is_active', False):
            try:
                await service.start_jit_worker(query)
            except Exception:
                return

        temp_dir = Path(tempfile.gettempdir())
        dvr_path = temp_dir / f"zazz_{service.manifest['service_id']}_{int(asyncio.get_event_loop().time())}.raw"
        new_source = ZazzAudioSource(service, str(dvr_path))
        new_source.is_paused = False

        target_guild = queue_guild if queue_guild else ctx.guild
        vc = target_guild.voice_client

        if not vc:
            if ctx and ctx.author.voice:
                vc = await ctx.author.voice.channel.connect()
            else:
                return
            
        vc.play(new_source, after=lambda e: self.loop.create_task(self._handle_end(e, target_guild)))
        self.active_source = new_source
        self.active_service = service
        
        await asyncio.sleep(1.0)
        await self._refresh_ui(ctx, service)

    async def on_zazz_metadata_update(self, service_id, data):
        if self.active_service and self.active_service.manifest["service_id"] == service_id:
            await self._refresh_ui(None, self.active_service)

    async def stop_everything(self, inter_or_ctx):
        if isinstance(inter_or_ctx, commands.Context):
            try:
                await inter_or_ctx.message.delete()
            except Exception:
                pass
            
        self.queue.clear()
        self.current_track_payload = None
        vc = inter_or_ctx.guild.voice_client if hasattr(inter_or_ctx, 'guild') else None
        await self._teardown(vc)

    async def pause_stream(self, inter_or_ctx):
        if isinstance(inter_or_ctx, commands.Context):
            try:
                await inter_or_ctx.message.delete()
            except Exception:
                pass
            
        vc = inter_or_ctx.guild.voice_client if hasattr(inter_or_ctx, 'guild') else None
        if vc and vc.is_playing():
            vc.pause()
        if self.active_source:
            self.active_source.is_paused = True
        if self.active_service and hasattr(self.active_service, 'pause'):
            self.active_service.pause()
        await self._refresh_ui(inter_or_ctx, self.active_service)

    async def resume_stream(self, inter_or_ctx):
        if isinstance(inter_or_ctx, commands.Context):
            try:
                await inter_or_ctx.message.delete()
            except Exception:
                pass
            
        vc = inter_or_ctx.guild.voice_client if hasattr(inter_or_ctx, 'guild') else None
        if vc and vc.is_paused():
            vc.resume()
        if self.active_source:
            self.active_source.is_paused = False
        if self.active_service and hasattr(self.active_service, 'resume'):
            self.active_service.resume()
        await self._refresh_ui(inter_or_ctx, self.active_service)

    async def skip_action(self, inter_or_ctx):
        if isinstance(inter_or_ctx, commands.Context):
            try:
                await inter_or_ctx.message.delete()
            except Exception:
                pass
            
        if not self.active_service:
            return
        if hasattr(self.active_service, 'dvr_buffer'):
            buffer = self.active_service.dvr_buffer
            if len(buffer) > 250:
                while len(buffer) > 250:
                    buffer.popleft()
            await self._refresh_ui(inter_or_ctx, self.active_service)
        else:
            vc = inter_or_ctx.guild.voice_client if hasattr(inter_or_ctx, 'guild') else None
            if vc:
                vc.stop()

    async def _handle_end(self, error, guild):
        if self.is_switching:
            return
        if self.active_service:
            await self.active_service.stop_jit_worker()
        if self.active_source:
            if hasattr(self.active_source, 'dvr_file'):
                self.active_source.dvr_file.close()
            self.active_source = None
            
        # Append finished track back to queue if repeat mode is enabled
        if self.repeat_mode and self.current_track_payload:
            last_service = self.get_cog(self.current_track_payload["service_id"])
            if last_service and last_service.manifest.get('service_type', 'on_demand') == 'on_demand':
                self.queue.append(self.current_track_payload)
        
        if self.queue:
            next_track = self.queue.pop(0)
            self.current_track_payload = next_track
            service = self.get_cog(next_track["service_id"])
            if service:
                await self._start_playback(None, service, next_track["query"], queue_guild=guild)
        else:
            self.current_track_payload = None
            await self._teardown(guild.voice_client)

    async def _teardown(self, vc):
        if self.ui_message:
            try:
                await self.ui_message.delete()
            except Exception:
                pass
            self.ui_message = None
            
        for uid, msg in self.dm_ui_messages.items():
            try:
                await msg.delete()
            except Exception:
                pass
        self.dm_ui_messages.clear()
            
        if self.active_service:
            await self.active_service.stop_jit_worker()
        if vc:
            try:
                await vc.disconnect(force=True)
            except Exception:
                pass
            
        self.active_source = None
        self.active_service = None
        self.current_track_payload = None
        await self._update_idle_presence()

    async def _refresh_ui(self, ctx, service):
        if not service or not self.active_service:
            return
        manifest = service.manifest
        meta = service.current_metadata
        
        presence_text = f"{meta['artist']} - {meta['track']}" if meta['artist'] else meta['track']
        await self.change_presence(activity=disnake.Activity(type=disnake.ActivityType.listening, name=presence_text))
        
        description = f"Now Playing:\n**{presence_text}**"
        if self.queue:
            next_item = self.queue[0]
            next_title = next_item.get('resolved_title', next_item['query'])
            if len(self.queue) > 1:
                description += f"\n\n*Next: {next_title} (+{len(self.queue) - 1} more)*"
            else:
                description += f"\n\n*Next: {next_title}*"
            
        embed = disnake.Embed(description=description, color=int(manifest['branding']['color'], 16))
        footer_text = f"{manifest['branding']['emoji']} {manifest['service_name']}"
        
        if not meta.get("hide_footer_label", False):
            if manifest.get('service_type') == 'live' and hasattr(service, 'current_channel_name') and service.current_channel_name:
                footer_text += f" - {service.current_channel_name}"
            
        embed.set_footer(text=footer_text)

        cover_art = meta.get("cover_art")
        local_art_path = meta.get("local_art_path")

        image_url = cover_art
        local_file_needed = manifest.get("requires_local_assets", False) and local_art_path and os.path.exists(local_art_path)
        unique_filename = f"cover_{int(time.time() * 1000)}.png"

        if local_file_needed:
            image_url = f"attachment://{unique_filename}"

        if image_url:
            embed.set_thumbnail(url=image_url)

        view = ZazzUI(self)
        
        # FIXED memory leak file handle allocation via conditional context extraction limits
        opened_file = disnake.File(local_art_path, filename=unique_filename) if local_file_needed else None

        if not self.silent_mode:
            target_channel = None
            if self.ui_message:
                target_channel = getattr(self.ui_message, "channel", None)
                old_message = self.ui_message
                self.ui_message = None  
                try:
                    await old_message.delete()
                except Exception:
                    pass
            
            if not target_channel:
                target_channel = getattr(ctx, "channel", None)
            if not target_channel and hasattr(ctx, "guild") and ctx.guild and ctx.guild.voice_client:
                target_channel = ctx.guild.voice_client.channel
            
            if target_channel:
                try:
                    if opened_file:
                        self.ui_message = await target_channel.send(embed=embed, view=view, file=opened_file)
                    else:
                        self.ui_message = await target_channel.send(embed=embed, view=view)
                except Exception:
                    pass
        else:
            if self.ui_message:
                try:
                    await self.ui_message.delete()
                except Exception:
                    pass
                self.ui_message = None

        for uid in list(self.notify_users):
            user = self.get_user(uid)
            if not user:
                try:
                    user = await self.fetch_user(uid)
                except Exception:
                    continue
            
            if uid not in self.dm_ui_messages:
                try: 
                    if opened_file:
                        # Reset seek pointer for multi-dispatch safety rules
                        opened_file.fp.seek(0)
                        self.dm_ui_messages[uid] = await user.send(embed=embed, file=opened_file)
                    else:
                        self.dm_ui_messages[uid] = await user.send(embed=embed)
                except Exception:
                    pass
            else:
                try: 
                    if opened_file:
                        opened_file.fp.seek(0)
                        await self.dm_ui_messages[uid].edit(embed=embed, view=None, file=opened_file, attachments=[])
                    else:
                        await self.dm_ui_messages[uid].edit(embed=embed, view=None, attachments=[])
                except Exception:
                    try: 
                        if opened_file:
                            opened_file.fp.seek(0)
                            self.dm_ui_messages[uid] = await user.send(embed=embed, file=opened_file)
                        else:
                            self.dm_ui_messages[uid] = await user.send(embed=embed)
                    except Exception:
                        pass
        
        # Enforce resource disposal closure handling
        if opened_file:
            opened_file.close()