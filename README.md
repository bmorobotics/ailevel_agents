# ailevel-agents

AI Level News platformunun haber toplama, işleme ve sadeleştirme ajan paketi.

NewsAPI'den haberler toplar, içerikleri çıkarır, tekilleştirir, Claude API ile CEFR seviyelerine göre sadeleştirir ve quiz soruları üretir. ARQ worker tarafından arka planda çalıştırılır.

---

## İçindekiler

- [Ajan Mimarisi](#ajan-mimarisi)
- [Proje Yapısı](#proje-yapısı)
- [Kurulum](#kurulum)
- [Prompt Versiyonlama](#prompt-versiyonlama)
- [Ajanları Ayrı Çalıştırma](#ajanları-ayrı-çalıştırma)
- [CEFR Seviyeleri Referansı](#cefr-seviyeleri-referansı)
- [Yeni Ajan Ekleme](#yeni-ajan-ekleme)

---

## Ajan Mimarisi

```
NewsAPI / Twitter/X
        │
        ▼
┌─────────────────┐
│   collectors/   │  Haberleri kaynaklardan çeker
│   news_api.py   │  URL hash ile tekillik kontrolü
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  processors/    │
│  dedup.py       │  Redis sorted set — başlık benzerliği %85
│  parser.py      │  trafilatura → tam metin çıkarma
│  classifier.py  │  LLM ile konu sınıflandırma
│  media.py       │  Görsel → WebP, R2'ye yükle
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│      ai/        │
│  simplifier.py  │  Prompt dosyasından yükle → Claude → JSON
│  quiz_gen.py    │  5 soru üret → JSON array
└────────┬────────┘
         │
         ▼
   PostgreSQL (article_versions, quizzes)
```

**Lazy Generation:** İlk sadeleştirme kullanıcının seviyesinde yapılır. Diğer seviyeler (A1/A2/B2/C1) ilk talep anında on-demand üretilir. LLM maliyeti ~5x yerine ortalama 1.5x olur.

---

## Proje Yapısı

```
agents/
├── collectors/
│   ├── news_api.py        # NewsAPI.org entegrasyonu
│   └── twitter_agent.py   # Twitter/X v2 API (Phase 3)
├── processors/
│   ├── dedup.py           # URL hash + Redis başlık benzerliği
│   ├── parser.py          # trafilatura + readability fallback
│   ├── classifier.py      # LLM konu sınıflandırma
│   └── media.py           # Görsel işleme + CDN yükleme
├── ai/
│   ├── simplifier.py      # CEFR sadeleştirici
│   └── quiz_generator.py  # Quiz soru üretici
├── prompts/               # Versiyonlu prompt dosyaları
│   ├── simplify_a1_v1.txt
│   ├── simplify_a2_v1.txt
│   ├── simplify_b1_v1.txt
│   ├── simplify_b2_v1.txt
│   ├── simplify_c1_v1.txt
│   ├── quiz_v1.txt
│   └── daily_digest_v1.txt
├── scheduler/
│   └── jobs.py            # ARQ job tanımları
└── pyproject.toml
```

---

## Kurulum

### Gereksinimler

- Python 3.11+
- [uv](https://github.com/astral-sh/uv)
- PostgreSQL + Redis (backend ile paylaşımlı)
- `ANTHROPIC_API_KEY` ve `NEWSAPI_KEY` `.env`'de tanımlı

### Bağımlılıkları Yükle

```bash
uv sync
uv sync --dev  # test + lint için
```

### Ortam Değişkenleri

Agents paketi `../backend/.env` dosyasını okumaz — çevre değişkenlerini doğrudan shell'den veya `.env` ile sağla:

```bash
export DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/ailevel_news"
export REDIS_URL="redis://localhost:6379/0"
export ANTHROPIC_API_KEY="sk-ant-..."
export NEWSAPI_KEY="..."
```

---

## Prompt Versiyonlama

**Temel kural:** Hiçbir prompt Python koduna hardcode edilmez. Tüm promptlar `agents/prompts/` klasöründe `.txt` dosyası olarak saklanır.

```python
# Doğru kullanım
from agents.ai.simplifier import simplify_to_level

result = await simplify_to_level(
    llm_service=llm,
    article_body="Full article text...",
    level="B1",
    version="v1",  # prompts/simplify_b1_v1.txt kullanılır
)
# result: {"title": "...", "body": "...", "prompt_hash": "sha256..."}
```

**Prompt güncellemek için:**

1. Mevcut dosyaya dokunma (`simplify_b1_v1.txt`)
2. Yeni versiyon oluştur (`simplify_b1_v2.txt`)
3. `version="v2"` ile çağır

`article_versions.prompt_hash` sütunu hangi promptun kullanıldığını izler → A/B test mümkün.

---

## Ajanları Ayrı Çalıştırma

### NewsAPI Koleksiyonu (manuel test)

```python
import asyncio
from agents.collectors.news_api import collect_all_categories

asyncio.run(collect_all_categories())
```

### Tek Makale Sadeleştirme

```python
import asyncio
from app.services.llm_service import LLMService
from agents.ai.simplifier import simplify_to_level

llm = LLMService()

result = asyncio.run(simplify_to_level(
    llm_service=llm,
    article_body="""
        Scientists have discovered a new species of deep-sea fish
        living at depths of over 2,000 metres...
    """,
    level="A1",
))
print(result["title"])
print(result["body"])
```

### Tekillik Kontrolü

```python
import asyncio
from agents.processors.dedup import is_duplicate

url = "https://example.com/news/article-123"
title = "Scientists Find New Fish Species"

is_dup = asyncio.run(is_duplicate(url, title))
print("Duplicate:", is_dup)
```

### İçerik Çıkarma

```python
import asyncio
from agents.processors.parser import extract_full_content

content = asyncio.run(extract_full_content("https://www.bbc.com/news/..."))
print(content["title"])
print(content["body"][:200])
```

---

## CEFR Seviyeleri Referansı

| Seviye | Kelime Haznesi | Maks Cümle | Yapılar |
|--------|---------------|-----------|---------|
| A1 | ~500 en yaygın | 8 kelime | Şimdiki/geçmiş, basit |
| A2 | ~1000 | 12 kelime | Basit bağlaçlar |
| B1 | ~3000 | 18 kelime | Modal fiiller, basit pasif |
| B2 | ~5000 | 25 kelime | Karmaşık yapılar, idioms |
| C1 | Tam | 30+ | Akademik, idiomatic, nuanced |

Her seviye için prompt dosyası bu kurallara göre yazılmıştır. LLM çıktısı her zaman JSON formatında alınır:

```json
{"title": "Simplified title here", "body": "Article body with paragraphs..."}
```

---

## Yeni Ajan Ekleme

1. `agents/collectors/` veya `agents/processors/` altında yeni dosya oluştur
2. `async def main_function(ctx: dict) -> None` imzasını kullan (ARQ uyumlu)
3. `scheduler/jobs.py`'ye job fonksiyonunu ekle
4. `backend/app/tasks/arq_app.py`'deki `WorkerSettings.functions` listesine ekle
5. Gerekirse `cron_jobs`'a çalışma zamanını ekle

```python
# scheduler/jobs.py'e ekle
async def run_my_new_agent(ctx: dict) -> None:
    from agents.collectors.my_agent import collect_data
    await collect_data()
```

---

## Lint & Test

```bash
uv run ruff check --fix .
uv run ruff format .
uv run pytest -v
```
