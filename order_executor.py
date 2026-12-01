"""
order_executor.py
Binance üzerinde LIMIT giriş emri ve ardından OCO (TP/SL) emri gönderimi.
python-binance kütüphanesi kullanılır (OCO desteği ccxt'e göre daha stabildir).
"""
import asyncio
import logging
from binance.client import Client
from binance.enums import (
    SIDE_BUY, SIDE_SELL, ORDER_TYPE_LIMIT, TIME_IN_FORCE_GTC,
)
import config

logger = logging.getLogger("order_executor")

_client = Client(
    config.BINANCE_API_KEY,
    config.BINANCE_API_SECRET,
    testnet=config.BINANCE_TESTNET,
)


def get_account_balance(asset: str = "USDT") -> float:
    """Spot cüzdanındaki kullanılabilir bakiyeyi döndürür."""
    try:
        balance = _client.get_asset_balance(asset=asset)
        return float(balance["free"]) if balance else config.DEFAULT_ACCOUNT_BALANCE_USDT
    except Exception as e:
        logger.error(f"Bakiye sorgulanamadı, varsayılan değer kullanılıyor: {e}")
        return config.DEFAULT_ACCOUNT_BALANCE_USDT


def _round_step(value: float, step_size: float) -> float:
    """Binance lot/price step-size kurallarına göre değeri yuvarlar."""
    precision = max(0, str(step_size)[::-1].find('.'))
    return round(round(value / step_size) * step_size, precision)


def get_symbol_filters(symbol: str) -> dict:
    """Sembolün LOT_SIZE ve PRICE_FILTER kurallarını borsadan çeker."""
    info = _client.get_symbol_info(symbol.replace("/", ""))
    filters = {f["filterType"]: f for f in info["filters"]}
    return {
        "step_size": float(filters["LOT_SIZE"]["stepSize"]),
        "tick_size": float(filters["PRICE_FILTER"]["tickSize"]),
        "min_qty": float(filters["LOT_SIZE"]["minQty"]),
    }


def place_limit_entry(symbol: str, direction: str, entry_price: float, quantity: float) -> dict:
    """
    Ana giriş emrini LIMIT (maker) olarak borsaya gönderir.
    direction: 'LONG' -> BUY, 'SHORT' -> SELL
    """
    binance_symbol = symbol.replace("/", "")
    filters = get_symbol_filters(symbol)

    qty = _round_step(quantity, filters["step_size"])
    price = _round_step(entry_price, filters["tick_size"])
    side = SIDE_BUY if direction == "LONG" else SIDE_SELL

    order = _client.create_order(
        symbol=binance_symbol,
        side=side,
        type=ORDER_TYPE_LIMIT,
        timeInForce=TIME_IN_FORCE_GTC,
        quantity=qty,
        price=str(price),
    )
    logger.info(f"Limit giriş emri gönderildi: {order}")
    return order


def place_oco_exit(symbol: str, direction: str, quantity: float,
                    take_profit: float, stop_loss: float, stop_limit_offset_pct: float = 0.3) -> dict:
    """
    Ana emir gerçekleştikten SONRA çağrılmalıdır.
    Pozisyonu kapatacak OCO (One-Cancels-the-Other) emrini kurar:
      - Take-Profit bacağı: LIMIT_MAKER
      - Stop-Loss bacağı: STOP_LOSS_LIMIT (tetiklenince limit emre döner)

    direction burada POZİSYONUN yönüdür (LONG ise OCO satış, SHORT ise OCO alış yapar).
    """
    binance_symbol = symbol.replace("/", "")
    filters = get_symbol_filters(symbol)

    qty = _round_step(quantity, filters["step_size"])
    tp_price = _round_step(take_profit, filters["tick_size"])
    sl_stop_price = _round_step(stop_loss, filters["tick_size"])

    # Stop tetiklendiğinde biraz daha kötü bir fiyattan limit emir kurulur (slippage payı)
    offset = sl_stop_price * (stop_limit_offset_pct / 100)
    sl_limit_price = _round_step(
        sl_stop_price - offset if direction == "LONG" else sl_stop_price + offset,
        filters["tick_size"],
    )

    side = SIDE_SELL if direction == "LONG" else SIDE_BUY

    oco_order = _client.create_oco_order(
        symbol=binance_symbol,
        side=side,
        quantity=qty,
        price=str(tp_price),                 # Take-Profit (limit) bacağı
        stopPrice=str(sl_stop_price),         # Stop-Loss tetik fiyatı
        stopLimitPrice=str(sl_limit_price),   # Stop-Loss limit fiyatı
        stopLimitTimeInForce=TIME_IN_FORCE_GTC,
    )
    logger.info(f"OCO (TP/SL) emri gönderildi: {oco_order}")
    return oco_order


def execute_full_setup(symbol: str, direction: str, entry: float,
                        stop_loss: float, take_profit: float, quantity: float) -> dict:
    """
    Telegram 'İşlemi Onayla' butonuna basıldığında çağrılan ana fonksiyon:
      1) Limit giriş emrini gönderir.
      2) OCO, ancak ana emir GERÇEKLEŞTİKTEN sonra kurulabildiği için burada
         bir 'pending_oco' kaydı döndürülür; watch_and_place_oco() bu kaydı
         arka planda takip edip emir dolduğunda OCO'yu otomatik kurar.
    """
    entry_order = place_limit_entry(symbol, direction, entry, quantity)
    return {
        "entry_order": entry_order,
        "pending_oco": {
            "symbol": symbol,
            "direction": direction,
            "quantity": quantity,
            "take_profit": take_profit,
            "stop_loss": stop_loss,
        },
    }


async def watch_and_place_oco(symbol: str, order_id: int, pending_oco: dict,
                               poll_interval: int = 5, timeout: int = 3600):
    """
    Ana LIMIT emrinin FILLED durumuna geçmesini bekler; gerçekleştiğinde
    otomatik olarak OCO (TP/SL) emrini kurar. telegram_bot.py tarafından
    asyncio task olarak arka planda çalıştırılır.

    NOT: Prod ortamda polling yerine Binance User Data Stream (WebSocket)
    kullanmak gecikmeyi azaltır; burada basitlik için polling tercih edildi.
    """
    binance_symbol = symbol.replace("/", "")
    elapsed = 0
    while elapsed < timeout:
        order = _client.get_order(symbol=binance_symbol, orderId=order_id)
        if order["status"] == "FILLED":
            logger.info(f"Ana emir doldu ({symbol}), OCO kuruluyor...")
            return place_oco_exit(
                symbol=pending_oco["symbol"],
                direction=pending_oco["direction"],
                quantity=pending_oco["quantity"],
                take_profit=pending_oco["take_profit"],
                stop_loss=pending_oco["stop_loss"],
            )
        elif order["status"] in ("CANCELED", "REJECTED", "EXPIRED"):
            logger.warning(f"Ana emir {order['status']} durumunda, OCO kurulmadı.")
            return None
        await asyncio.sleep(poll_interval)
        elapsed += poll_interval

    logger.warning("OCO bekleme zaman aşımına uğradı, emir hâlâ açık olabilir.")
    return None
