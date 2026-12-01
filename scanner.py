"""
scanner.py
Tüm piyasaları (Binance / BIST / NASDAQ) periyodik olarak tarayan,
strateji + risk + sentiment katmanlarını birleştirip Telegram'a ileten
ana orkestrasyon modülü.
"""
import asyncio
import logging

import config
import data_fetcher
import strategy_ict
import risk_manager
import sentiment_analyzer
import telegram_bot
import order_executor

logger = logging.getLogger("scanner")

# Aynı setup'ın tekrar tekrar gönderilmesini engellemek için basit bir cache.
# NOT: Prod ortamda kalıcılık için dosya/DB tabanlı bir cache önerilir.
_ALERTED_CACHE: set = set()


async def scan_symbol(symbol: str, market: str):
    """Tek bir sembol için tam MTF ICT analizini yürütür."""
    try:
        bias_tf = config.BIAS_TIMEFRAMES[1]    # örn. '4h'
        entry_tf = config.ENTRY_TIMEFRAMES[0]  # örn. '1h'

        htf_data = data_fetcher.fetch_multi_timeframe(symbol, market, [bias_tf])
        if bias_tf not in htf_data:
            return
        bias = strategy_ict.determine_htf_bias(htf_data[bias_tf])
        if bias is None:
            return

        ltf_data = data_fetcher.fetch_multi_timeframe(symbol, market, [entry_tf])
        if entry_tf not in ltf_data:
            return

        trigger = strategy_ict.find_ltf_entry_trigger(ltf_data[entry_tf], bias)
        if trigger is None:
            return

        direction = trigger["direction"]

        # Giriş fiyatı: FVG/OB bölgesinin sınırına (maker/limit uyumlu) yerleştirilir
        if direction == "LONG":
            entry = trigger["zone_top"]
            stop_loss = min(trigger["structure_stop"], trigger["zone_bottom"]) * 0.999
        else:
            entry = trigger["zone_bottom"]
            stop_loss = max(trigger["structure_stop"], trigger["zone_top"]) * 1.001

        # Take-Profit: risk mesafesinin >=2 katı (dinamik likidite hedefi basitleştirilmiş versiyon;
        # gerçek üretimde bir sonraki karşıt swing/likidite havuzuna göre hesaplanmalıdır)
        risk_distance = abs(entry - stop_loss)
        take_profit = entry + 2.2 * risk_distance if direction == "LONG" else entry - 2.2 * risk_distance

        cache_key = f"{symbol}-{direction}-{round(entry, 4)}"
        if cache_key in _ALERTED_CACHE:
            return

        account_balance = (
            order_executor.get_account_balance() if market == "crypto"
            else config.DEFAULT_ACCOUNT_BALANCE_USDT
        )

        risk_result = risk_manager.commission_shield_check(
            entry=entry, stop_loss=stop_loss, take_profit=take_profit,
            direction=direction, account_balance=account_balance,
        )

        if not risk_result.passed:
            logger.info(f"[{symbol}] Setup reddedildi: {risk_result.reject_reason}")
            return

        # Opsiyonel sentiment kontrolü (risk skorunu düşürür ama sinyali engellemez)
        base_symbol = symbol.split("/")[0]
        sentiment_label, _ = sentiment_analyzer.analyze_sentiment(base_symbol)
        if not sentiment_analyzer.sentiment_supports_setup(direction, sentiment_label):
            sentiment_label = f"{sentiment_label} (setup ile uyumsuz - dikkatli olun)"

        setup = strategy_ict.Setup(
            symbol=symbol,
            direction=direction,
            concept=f"{entry_tf.upper()} {trigger['concept']}",
            entry=entry,
            stop_loss=stop_loss,
            take_profit=take_profit,
            rr=risk_result.rr_ratio,
            bias_timeframe=bias_tf,
            entry_timeframe=entry_tf,
            htf_trend=bias,
        )

        await telegram_bot.send_setup_alert(setup, risk_result, sentiment_label, market)
        _ALERTED_CACHE.add(cache_key)
        logger.info(f"[{symbol}] Yeni setup gönderildi: {direction} @ {entry}")

    except Exception as e:
        logger.exception(f"[{symbol}] Tarama sırasında hata: {e}")


async def scan_market(symbols: list, market: str):
    for symbol in symbols:
        await scan_symbol(symbol, market)
        await asyncio.sleep(1)  # API rate-limit koruması


async def crypto_scan_loop():
    while True:
        await scan_market(config.CRYPTO_SYMBOLS, "crypto")
        await asyncio.sleep(config.SCAN_INTERVAL_SECONDS["crypto"])


async def stock_scan_loop():
    while True:
        await scan_market(config.BIST_SYMBOLS, "bist")
        await scan_market(config.NASDAQ_SYMBOLS, "nasdaq")
        await asyncio.sleep(config.SCAN_INTERVAL_SECONDS["stocks"])
