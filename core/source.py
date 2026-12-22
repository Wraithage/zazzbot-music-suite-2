import disnake
import asyncio
import concurrent.futures

# High-Performance C-Vector audio scaling library configuration
try:
    import audioop_lts as audioop
except ImportError:
    try:
        import audioop
    except ImportError:
        audioop = None

class ZazzAudioSource(disnake.AudioSource):
    def __init__(self, service, dvr_path=None):
        self.current_service = service
        self.is_paused = False
        
        # --- UNIVERSAL ATTENUATION MATRIX ---
        # 0.15 establishes baseline 15% amplitude output to correct loudness complaints
        self.VOLUME_SCALING = 0.15

    def read(self) -> bytes:
        """Synchronous frame loop executed by Disnake's high-priority voice thread."""
        if self.is_paused:
            return b'\x00' * 3840

        service_type = getattr(self.current_service, 'manifest', {}).get('service_type', 'on_demand')
        is_switching = getattr(self.current_service.bot, 'is_switching', False) if hasattr(self.current_service, 'bot') else False

        frame = self._get_service_frame(self.current_service)
        if frame is None:
            if service_type == 'live' or is_switching:
                return b'\x00' * 3840
            return b''
            
        # UNIVERSAL ATTENUATION INTERCEPT STEP
        # Width 2 handles standard signed 16-bit little-endian linear PCM format data
        if audioop and frame and frame != b'\x00' * 3840:
            try:
                return audioop.mul(frame, 2, self.VOLUME_SCALING)
            except Exception:
                return frame

        return frame

    def _get_service_frame(self, service) -> bytes:
        """Extracts a raw 20ms PCM chunk from the specified service context safely."""
        if service is None:
            return None
        
        # Rule 1: Live stream services utilizing a DVR deque memory buffer
        if hasattr(service, 'dvr_buffer'):
            try:
                return service.dvr_buffer.popleft()
            except IndexError:
                return None
        
        # Rule 2: On-demand services utilizing asynchronous background generation loops
        if hasattr(service, 'get_audio_frame'):
            try:
                loop = service.bot.loop
                fut = asyncio.run_coroutine_threadsafe(service.get_audio_frame(), loop)
                return fut.result(timeout=0.02)
            except concurrent.futures.TimeoutError:
                return b'\x00' * 3840
            except Exception:
                return None
            
        return None

# === END OF FILE ===