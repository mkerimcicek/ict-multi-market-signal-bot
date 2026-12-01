"""
main.py
Sistemin giriş noktası: Telegram bot polling + kripto/hisse tarama
döngülerini eşzamanlı (asyncio) olarak başlatır.
"""
import asyncio
import logging
import os

import config
import scanner
import telegram_bot

os.makedirs(config.LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(f"{config.LOG_DIR}/bot.log"),
        logging.StreamHandler(),
    ],
)


async def main():
    logging.info("ICT Sinyal Botu başlatılıyor...")
    await asyncio.gather(
        telegram_bot.start_bot_polling(),
        scanner.crypto_scan_loop(),
        scanner.stock_scan_loop(),
    )


if __name__ == "__main__":
    asyncio.run(main())
