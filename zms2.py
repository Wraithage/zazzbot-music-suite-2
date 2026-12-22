import json
import asyncio
import logging
import disnake
from core.kernel import ZazzKernel

# === STEP 3: APPLIANCE-GRADE PRODUCTION LOGGING ENGINE ===
# Silence all standard debug, info, and verbose traffic from Python and libraries
root_logger = logging.getLogger()
root_logger.setLevel(logging.WARNING)

# Route only warnings or higher errors through a clean console handler layout
console_handler = logging.StreamHandler()
console_handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
root_logger.addHandler(console_handler)

def load_config():
    """Loads operational credentials from the local appliance workspace directory."""
    with open("config/config.json", "r") as f:
        return json.load(f)

async def main():
    config = load_config()
    
    # Initialize the Orchestrator with mandated Gateway Intents
    intents = disnake.Intents.default()
    intents.message_content = True  # Allows bot command vocabulary processing
    intents.voice_states = True     # Critical for low-level audio gateway control

    bot = ZazzKernel(
        owner_id=config["owner_id"],
        command_prefix=config["command_prefix"],
        intents=intents
    )
    
    # Attach config profile securely across core execution contexts
    bot.config = config

    try:
        # Use standard explicit stdout streams to report initialization checkpoints
        print("[BOOT] Launching ZazzBot Music Suite 2.0 Production Host Appliance Engine...")
        await bot.start(config["token"])
    finally:
        if not bot.is_closed():
            await bot.close()

if __name__ == "__main__":
    try:
        # Python loop lifecycle handler
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[INFO] ZazzBot Music Suite 2.0 engine shutting down cleanly.")