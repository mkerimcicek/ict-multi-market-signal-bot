"""
telegram_bot.py
aiogram (v3) tabanlı Telegram bildirim ve yarı-otomatik onay sistemi.

- Setup bulunduğunda şık formatlanmış mesaj + (sadece kripto için) inline butonlar gönderir.
- 'İşlemi Onayla' butonuna basılınca callback_query ile order_executor.py tetiklenir.
"""
import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.filters import CommandStart

import config
from strategy_ict import Setup
from risk_manager import RiskCheckResult
import order_executor

logger = logging.getLogger("telegram_bot")

bot = Bot(token=config.TELEGRAM_BOT_TOKEN)
dp = Dispatcher()

# Gönderilen ama henüz onaylanmamış setup'ları tutan geçici bellek.
# NOT: Prod ortamda kalıcılık için Redis / SQLite kullanılması önerilir
# (bot yeniden başlarsa bu sözlük sıfırlanır).
PENDING_SETUPS: dict = {}
_setup_counter = 0


def _build_message(setup: Setup, risk: RiskCheckResult, sentiment_label: str, market: str) -> str:
    direction_emoji = "🟢" if setup.direction == "LONG" else "🔴"
    direction_text = "UZUN (LONG)" if setup.direction == "LONG" else "SHORT"

    return (
        f"{direction_emoji} <b>YENİ SETUP ({direction_text})</b> | <b>{setup.symbol}</b>\n"
        f"📊 Zaman Dilimi: {setup.bias_timeframe.upper()} Bias / {setup.entry_timeframe} Giriş\n"
        f"🎯 Konsept: {setup.concept}\n"
        f"💰 Giriş (Limit): <code>{setup.entry:.6g}</code>\n"
        f"🛑 Stop Loss: <code>{setup.stop_loss:.6g}</code>\n"
        f"✅ Take Profit: <code>{setup.take_profit:.6g}</code>\n"
        f"⚖️ Risk/Ödül (RR): 1:{risk.rr_ratio}\n"
        f"💸 Tahmini Komisyon: %{risk.commission_to_profit_ratio*100:.2f} "
        f"(limit %{config.MAX_COMMISSION_RATIO*100:.0f})\n"
        f"📰 Sentiment Puanı: {sentiment_label}\n"
        f"🌐 Piyasa: {market.upper()}"
    )


def _build_keyboard(setup_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🟢 İşlemi Onayla (Binance)", callback_data=f"confirm:{setup_id}"),
        InlineKeyboardButton(text="🔴 Pas Geç", callback_data=f"skip:{setup_id}"),
    ]])


async def send_setup_alert(setup: Setup, risk: RiskCheckResult, sentiment_label: str, market: str):
    """
    Yeni bir setup bulunduğunda çağrılır.
    market == 'crypto' ise interaktif onay butonları eklenir, aksi halde
    (BIST/NASDAQ) sadece bilgilendirme mesajı gönderilir (API entegrasyonu yok).
    """
    global _setup_counter
    _setup_counter += 1
    setup_id = str(_setup_counter)

    text = _build_message(setup, risk, sentiment_label, market)

    if market == "crypto":
        PENDING_SETUPS[setup_id] = {"setup": setup, "risk": risk}
        markup = _build_keyboard(setup_id)
        await bot.send_message(config.TELEGRAM_CHAT_ID, text, reply_markup=markup, parse_mode="HTML")
    else:
        await bot.send_message(config.TELEGRAM_CHAT_ID, text, parse_mode="HTML")


@dp.callback_query(F.data.startswith("confirm:"))
async def handle_confirm(callback: CallbackQuery):
    setup_id = callback.data.split(":")[1]
    data = PENDING_SETUPS.get(setup_id)

    if not data:
        await callback.answer("⚠️ Bu setup artık geçerli değil.", show_alert=True)
        return

    setup: Setup = data["setup"]
    risk: RiskCheckResult = data["risk"]

    await callback.answer("İşlem borsaya gönderiliyor...")
    try:
        result = order_executor.execute_full_setup(
            symbol=setup.symbol,
            direction=setup.direction,
            entry=setup.entry,
            stop_loss=setup.stop_loss,
            take_profit=setup.take_profit,
            quantity=risk.position_size,
        )
        order_id = result["entry_order"]["orderId"]

        # OCO kurulumu ana emir dolana kadar arka planda takip edilir
        asyncio.create_task(
            order_executor.watch_and_place_oco(setup.symbol, order_id, result["pending_oco"])
        )

        new_text = callback.message.html_text + "\n\n✅ <b>Bu işlem Binance üzerinde başarıyla sıraya alındı!</b>"
        await callback.message.edit_text(new_text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Emir gönderilemedi: {e}")
        await callback.message.edit_text(
            callback.message.html_text + f"\n\n❌ <b>Emir gönderilemedi:</b> {e}",
            parse_mode="HTML",
        )
    finally:
        PENDING_SETUPS.pop(setup_id, None)


@dp.callback_query(F.data.startswith("skip:"))
async def handle_skip(callback: CallbackQuery):
    setup_id = callback.data.split(":")[1]
    PENDING_SETUPS.pop(setup_id, None)
    await callback.answer("Pas geçildi.")
    new_text = callback.message.html_text + "\n\n🚫 <i>Pas geçildi.</i>"
    await callback.message.edit_text(new_text, parse_mode="HTML")


@dp.message(CommandStart())
async def handle_start(message):
    await message.answer("🤖 ICT Sinyal Botu aktif. Fırsat bulunduğunda burada bildirim alacaksınız.")


async def start_bot_polling():
    await dp.start_polling(bot)
