# ICT / SMC Yarı-Otomatik Sinyal Botu

Binance (kripto), NASDAQ ve BIST100 (hisse) piyasalarını 7/24 tarayan; Fair Value Gap (FVG),
Order Block (OB), Change of Character (ChoCh) ve Likidite Alımı (Liquidity Sweep) konseptlerini
matematiksel olarak tespit eden; Multi-Timeframe (4H/1D bias + 1H/15m giriş) çalışan;
Komisyon Kalkanı ve minimum 1:2 Risk:Ödül şartını uygulayan; Telegram üzerinden interaktif
onay ile Binance'te Limit + OCO emir açan yarı-otomatik sinyal botu.

---

## 1. Mimari

```
ict_signal_bot/
├── config.py              # API anahtarları, semboller, zaman dilimleri, risk parametreleri
├── data_fetcher.py         # ccxt (Binance) ve yfinance (BIST/NASDAQ) veri katmanı
├── market_structure.py     # Swing High/Low + BOS/ChoCh tespiti (ortak alt yapı)
├── strategy_ict.py         # FVG, Order Block, Liquidity Sweep + MTF setup üretimi
├── risk_manager.py         # RR hesabı, pozisyon boyutlandırma, Komisyon Kalkanı
├── sentiment_analyzer.py   # Opsiyonel haber/duyarlılık analizi (NewsAPI)
├── order_executor.py       # Binance Limit giriş + OCO (TP/SL) emir gönderimi
├── telegram_bot.py         # aiogram bildirim + inline buton onay sistemi
├── scanner.py              # Tüm modülleri birleştiren tarama orkestrasyonu
├── main.py                 # Giriş noktası (asyncio ile paralel çalıştırma)
├── requirements.txt
└── .env.example
```

### Veri akışı

```
data_fetcher (4H/1D)  ──▶ strategy_ict.determine_htf_bias()  ──▶ bias (bullish/bearish)
data_fetcher (1H/15m) ──▶ strategy_ict.find_ltf_entry_trigger(bias)
                                │
                                ▼
                    Sweep + ChoCh + FVG/OB birleşimi bulunursa
                                │
                                ▼
                 risk_manager.commission_shield_check()
                    (RR >= 1:2   VE   komisyon <= kârın %10'u)
                                │  geçerse
                                ▼
              sentiment_analyzer.analyze_sentiment()  (bilgilendirme amaçlı)
                                │
                                ▼
                    telegram_bot.send_setup_alert()
                     (kripto ise inline butonlarla)
                                │  kullanıcı "Onayla" derse
                                ▼
        order_executor.execute_full_setup() → place_limit_entry()
                                │  emir dolunca (watch_and_place_oco)
                                ▼
                      order_executor.place_oco_exit()  (TP/SL OCO)
```

### Neden bu mimari?

- **Ayrıştırılmış katmanlar**: Strateji mantığı (`strategy_ict.py`) borsa/emir katmanından
  (`order_executor.py`) tamamen bağımsızdır. Böylece stratejiyi değiştirmek emir mantığını
  bozmaz, ya da farklı bir borsaya geçmek stratejiyi bozmaz.
- **`market_structure.py` ayrı modül**: Hem OB tespiti hem Liquidity Sweep hem de HTF bias
  belirleme aynı swing/BOS/ChoCh mantığına ihtiyaç duyduğu için tekrar kod yazmamak adına
  ortak bir modülde toplandı.
- **`Setup` dataclass**: Strateji çıktısı ile risk/Telegram/emir katmanları arasında net,
  tip-güvenli bir sözleşme (contract) sağlar.

---

## 2. ICT Algoritmalarının Mantığı (Özet)

- **FVG (`strategy_ict.detect_fvg`)**: 3 mumluk klasik ICT tanımı — 1. mumun tepesi ile
  3. mumun dibi arasında (veya tersi) fiyatın hiç işlem görmediği bir boşluk aranır.
  `fvg_filled` kolonu, boşluğun sonradan fiyat tarafından "doldurulup doldurulmadığını"
  takip eder; sadece **doldurulmamış (aktif)** FVG'ler giriş bölgesi adayı olur.
- **Order Block (`strategy_ict.detect_order_blocks`)**: Rastgele "son ters mum" değil,
  gerçekten bir BOS/ChoCh'a (yapısal kırılıma) neden olan impulsif hareketten hemen önceki
  zıt renkli mum olarak tanımlanır — bu, kurumsal OB tanımına en yakın matematiksel modeldir.
- **ChoCh / BOS (`market_structure.market_structure_events`)**: Fraktal swing noktaları
  (`detect_swing_points`) takip edilir; mevcut trend yönündeki kırılım BOS, trendin
  **tersi** yöndeki kırılım ChoCh olarak etiketlenir.
- **Liquidity Sweep (`strategy_ict.detect_liquidity_sweep`)**: Fiyatın bir swing seviyesinin
  ötesine **fitille** gidip o seviyenin **içine kapanması** (stop avı + red mumu) aranır.
- **Setup birleşimi (`find_ltf_entry_trigger`)**: HTF bias yönünde önce likidite alımı,
  ardından ChoCh, ardından ChoCh sonrası oluşan aktif FVG/OB aranır — bu üçlü teyit,
  sinyal kalitesini artırır.

⚠️ Bu, ICT konseptlerinin **algoritmik bir yorumudur**; manuel chart okumayla birebir
örtüşmeyebilir. Canlıya almadan önce geçmiş veri üzerinde (backtest) davranışını mutlaka
gözlemleyin ve parametreleri (`config.py` içindeki `SWING_LOOKBACK`, `FVG_MIN_GAP_PERCENT`
vb.) kendi risk iştahınıza göre ayarlayın.

---

## 3. Risk Yönetimi Detayları

- **Minimum RR 1:2**: `risk_manager.calculate_rr()` bunu hesaplar; sağlanmazsa sinyal iptal edilir.
- **Komisyon Kalkanı**: Giriş (maker) + çıkış (TP, maker) komisyonu toplamı hesaplanır;
  beklenen kârın %10'unu aşarsa sinyal **üretilmeden** iptal edilir (`commission_shield_check`).
- **Pozisyon boyutlandırma**: Hesap bakiyesinin sabit bir yüzdesi (`ACCOUNT_RISK_PER_TRADE`,
  varsayılan %1) risk edilir; miktar buna göre otomatik hesaplanır.
- **Emir tipi**: Kod hiçbir yerde `ORDER_TYPE_MARKET` kullanmaz — sadece `LIMIT` (giriş) ve
  `OCO` (çıkış) emirleri gönderilir.

---

## 4. Kurulum Adımları

### Adım 1 — Ortamı hazırlayın
```bash
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```
Python 3.10+ önerilir (dataclass ve tip ipuçları için).

### Adım 2 — Binance API anahtarı oluşturun
1. **Önce Binance Testnet** üzerinden anahtar oluşturun: https://testnet.binance.vision
   (Gerçek parayla test etmeden ASLA canlıya geçmeyin.)
2. Anahtara sadece **Spot Trading** iznini verin; **Withdrawal (Para Çekme) iznini KESİNLİKLE vermeyin.**
3. Mümkünse anahtarı sadece belirli bir IP adresinden erişime kısıtlayın (IP whitelist).

### Adım 3 — Telegram botu oluşturun
1. Telegram'da **@BotFather**'a `/newbot` yazın, bot adını belirleyin → size bir `TOKEN` verecek.
2. Botunuzla bir sohbet başlatıp `/start` yazın.
3. `https://api.telegram.org/bot<TOKEN>/getUpdates` adresine tarayıcıdan gidip
   `"chat":{"id": ...}` alanından **chat_id**'nizi öğrenin.

### Adım 4 — `.env` dosyasını doldurun
```bash
cp .env.example .env
```
Ardından `.env` içindeki `BINANCE_API_KEY`, `BINANCE_API_SECRET`, `TELEGRAM_BOT_TOKEN`,
`TELEGRAM_CHAT_ID` alanlarını doldurun. `BINANCE_TESTNET=true` olarak bırakın.

### Adım 5 — Ayarları gözden geçirin
`config.py` içinde:
- `CRYPTO_SYMBOLS`, `BIST_SYMBOLS`, `NASDAQ_SYMBOLS` listelerini kendi izlediğiniz
  sembollerle güncelleyin.
- `ACCOUNT_RISK_PER_TRADE`, `MIN_RISK_REWARD`, `MAX_COMMISSION_RATIO` değerlerini
  risk profilinize göre ayarlayın.

### Adım 6 — Botu çalıştırın
```bash
python main.py
```
Bot; Telegram polling'i, kripto tarama döngüsünü ve hisse tarama döngüsünü aynı anda
(asyncio ile) başlatır. Loglar hem konsola hem `logs/bot.log` dosyasına yazılır.

### Adım 7 — Testnet'te en az 1-2 hafta gözlemleyin
- Gelen sinyallerin mantıklı olup olmadığını manuel chart ile karşılaştırın.
- "Onayla" butonuna basarak Testnet üzerinde gerçek emir akışını (Limit → Fill → OCO) test edin.
- Ancak bundan sonra `BINANCE_TESTNET=false` yaparak gerçek (küçük miktarlı) sermaye ile geçin.

---

## 5. Önemli Uyarılar

- Bu kod **eğitim ve altyapı amaçlı bir başlangıç noktasıdır**, yatırım tavsiyesi değildir;
  geçmiş performans gelecekteki sonuçları garanti etmez.
- `PENDING_SETUPS` ve `_ALERTED_CACHE` şu an bellekte (RAM) tutulur; bot yeniden başlarsa
  sıfırlanır. Kalıcılık için (özellikle onay bekleyen sinyaller açısından) SQLite/Redis
  entegrasyonu eklemeniz önerilir.
- `watch_and_place_oco` polling tabanlıdır (5 sn aralık); daha düşük gecikme için Binance
  **User Data Stream (WebSocket)** kullanmanız önerilir.
- `sentiment_analyzer.py` basit bir lexicon örneğidir; daha güvenilir sonuç için
  `vaderSentiment`, `transformers` tabanlı bir FinBERT modeli veya bir LLM API'si entegre
  edebilirsiniz.
- Take-Profit hesaplaması bu sürümde basitleştirilmiştir (risk mesafesinin ~2.2 katı);
  gerçek dinamik likidite hedefleme için karşıt yöndeki bir sonraki swing/likidite
  havuzunun otomatik tespiti eklenmelidir (bir sonraki geliştirme adımı olarak önerilir).
- BIST/NASDAQ sinyalleri **sadece bilgilendirme amaçlıdır**; Midas gibi platformlarda API
  desteği kısıtlı olduğu için bu sinyaller manuel olarak uygulanmak üzere tasarlanmıştır.

---

## 6. Önerilen Sonraki Adımlar

- `backtester.py`: Bu stratejiyi geçmiş veri üzerinde çalıştırıp win-rate/RR istatistiği
  üreten bir backtest modülü eklemek (scikit-learn ile parametre optimizasyonu dahil).
- Binance **User Data Stream** ile gerçek zamanlı emir takibi.
- SQLite ile kalıcı sinyal/emir geçmişi ve performans raporlama.
- Dinamik TP hesaplaması için karşıt likidite havuzu (equal highs/lows) tespiti.
