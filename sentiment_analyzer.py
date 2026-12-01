"""
sentiment_analyzer.py
Opsiyonel duyarlılık (sentiment) analizi.
NewsAPI üzerinden başlıkları çekip basit bir kelime-skoru (lexicon) ile
Pozitif/Nötr/Negatif etiketi üretir.

NOT: Production için 'vaderSentiment' veya bir LLM tabanlı sınıflandırma
kullanmanız önerilir; burada dış bağımlılığı azaltmak için hafif bir
lexicon-tabanlı yaklaşım örneklenmiştir.
"""
import logging
import requests
import config

logger = logging.getLogger("sentiment")

POSITIVE_WORDS = {"surge", "rally", "bullish", "beat", "growth", "upgrade", "record",
                   "gain", "soar", "breakthrough", "approval", "partnership"}
NEGATIVE_WORDS = {"crash", "plunge", "bearish", "miss", "downgrade", "lawsuit",
                   "hack", "ban", "sell-off", "recession", "default", "fraud"}


def fetch_headlines(query: str, page_size: int = 15) -> list:
    """NewsAPI üzerinden ilgili sembol/şirket için son başlıkları çeker."""
    if not config.NEWS_API_KEY:
        logger.warning("NEWS_API_KEY tanımlı değil, sentiment analizi 'Nötr' dönecek.")
        return []

    url = "https://newsapi.org/v2/everything"
    params = {
        "q": query,
        "sortBy": "publishedAt",
        "language": "en",
        "pageSize": page_size,
        "apiKey": config.NEWS_API_KEY,
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        articles = resp.json().get("articles", [])
        return [a["title"] for a in articles if a.get("title")]
    except Exception as e:
        logger.error(f"Haber verisi çekilemedi ({query}): {e}")
        return []


def analyze_sentiment(query: str):
    """
    Basit lexicon-tabanlı skor: (pozitif kelime - negatif kelime) / toplam eşleşme
    Dönüş: (etiket: 'Pozitif'|'Nötr'|'Negatif', skor: float[-1, 1])
    """
    headlines = fetch_headlines(query)
    if not headlines:
        return "Nötr", 0.0

    pos, neg = 0, 0
    for title in headlines:
        words = title.lower().split()
        pos += sum(1 for w in words if w in POSITIVE_WORDS)
        neg += sum(1 for w in words if w in NEGATIVE_WORDS)

    if pos + neg == 0:
        return "Nötr", 0.0

    score = (pos - neg) / max(pos + neg, 1)
    if score > 0.15:
        return "Pozitif", round(score, 2)
    elif score < -0.15:
        return "Negatif", round(score, 2)
    return "Nötr", round(score, 2)


def sentiment_supports_setup(direction: str, sentiment_label: str) -> bool:
    """Sentiment, setup yönünü destekliyor mu? (risk skorlamasında kullanılır)"""
    if direction == "LONG":
        return sentiment_label in ("Pozitif", "Nötr")
    return sentiment_label in ("Negatif", "Nötr")
