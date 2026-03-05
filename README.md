# ☕ Coffee Scraper з Web-інтерфейсом

Швидкий асинхронний скрапер кавових зерен з real-time веб-інтерфейсом.

## 🚀 Що покращено

| До | Після |
|---|---|
| Синхронний | **Асинхронний** (5 паралельних браузерів) |
| Зберігання в кінці | **Інкрементальне** (одразу після кожного результату) |
| Консольний вивід | **Web-інтерфейс** з вкладками |
| ~1 URL/сек | **~3-5 URL/сек** |

## 📦 Встановлення

```bash
# 1. Встановити залежності
pip install -r requirements.txt

# 2. Встановити Playwright браузери
playwright install chromium

# 3. Створити .env файл
echo "OPENAI_API_KEY=sk-your-key-here" > .env
```

## 🎮 Запуск

```bash
# Запустити веб-сервер
python server.py

# Відкрити браузер
# http://localhost:5000
```

## 🖥️ Інтерфейс

### Вкладка "Logs"
- Real-time логи скрапінгу
- Кольорове виділення рівнів (INFO, OK, WARN, ERROR)
- Auto-scroll

### Вкладка "Results"  
- Результати по ростерах
- Розгортання списку зерен
- Теги: країна, процес, ціна

### Вкладка "Config"
- Max Concurrent: кількість паралельних браузерів (1-10)
- Timeout: таймаут завантаження сторінки
- Output File: файл для збереження

## 📊 Формат input.json

```json
[
  {
    "roasterId": "roaster-1",
    "roasterName": "Coffee Roaster",
    "beans": [
      "https://example.com/product/coffee-1",
      "https://example.com/product/coffee-2"
    ]
  }
]
```

## 📊 Формат output (beans.json)

```json
[
  {
    "roasterId": "roaster-1",
    "roasterName": "Coffee Roaster",
    "beans": [
      {
        "name": "Ethiopia Yirgacheffe",
        "country": "Ethiopia",
        "process": "Washed",
        "flavours": ["citrus", "floral", "bergamot"],
        "price": "15.00",
        "source_url": "https://..."
      }
    ]
  }
]
```

## ⚡ Оптимізації

1. **Паралельність**: 5 браузерів одночасно (налаштовується)
2. **Кешування**: результати зберігаються в `.cache/`
3. **Інкрементальне збереження**: дані записуються одразу
4. **WebSocket**: real-time оновлення без перезавантаження
5. **Оптимізований GPT промпт**: менше токенів, швидша відповідь

## 🛠️ API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Web-інтерфейс |
| `/api/stats` | GET | Поточна статистика |
| `/api/logs` | GET | Останні 100 логів |
| `/api/results` | GET | Всі результати |
| `/api/start` | POST | Запустити скрапер |
| `/api/config` | GET/POST | Конфігурація |

## 🔧 Troubleshooting

**Playwright не встановлюється:**
```bash
playwright install --with-deps chromium
```

**Порт 5000 зайнятий:**
```python
# В server.py змінити порт
socketio.run(app, port=5001)
```

**OpenAI помилки:**
- Перевірте API ключ в `.env`
- Перевірте баланс на рахунку
