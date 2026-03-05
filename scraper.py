import os
import json
import asyncio
import aiohttp
import aiofiles
import time
import re
import hashlib
from datetime import datetime
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from concurrent.futures import ThreadPoolExecutor
from playwright.async_api import async_playwright
from openai import AsyncOpenAI
from dotenv import load_dotenv
import threading

load_dotenv()

# ================= CONFIG =================
@dataclass
class Config:
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    MODEL: str = "gpt-4o-mini"
    TIMEOUT: int = 30000
    OUTPUT_JSON: str = "beans.json"
    CACHE_DIR: str = ".cache"
    MAX_CONCURRENT: int = 5  # Паралельні браузери
    DELAY_BETWEEN: float = 0.5
    
config = Config()
client = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
os.makedirs(config.CACHE_DIR, exist_ok=True)

# ================= GLOBAL STATE =================
class ScraperState:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.results = []
        self.stats = {
            'total': 0,
            'success': 0,
            'failed': 0,
            'current_roaster': '',
            'current_url': '',
            'start_time': None,
            'status': 'idle'
        }
        self.logs = []
        self.subscribers = []
    
    def log(self, level: str, msg: str):
        entry = {
            'time': datetime.now().strftime('%H:%M:%S'),
            'level': level,
            'msg': msg
        }
        self.logs.append(entry)
        if len(self.logs) > 500:
            self.logs = self.logs[-500:]
        
        # Колір для консолі
        colors = {'INFO': '\033[92m', 'WARN': '\033[93m', 'ERROR': '\033[91m', 'OK': '\033[96m'}
        color = colors.get(level, '\033[0m')
        print(f"{color}{entry['time']} | {level:5} | {msg}\033[0m")
        
        # Notify subscribers
        self.notify({'type': 'log', 'data': entry})
    
    def notify(self, data):
        for callback in self.subscribers:
            try:
                callback(data)
            except:
                pass
    
    async def add_result(self, roaster_id: str, roaster_name: str, bean: Dict):
        async with self.lock:
            # Шукаємо ростера
            roaster = None
            for r in self.results:
                if r['roasterId'] == roaster_id:
                    roaster = r
                    break
            
            if not roaster:
                roaster = {
                    'roasterId': roaster_id,
                    'roasterName': roaster_name,
                    'beans': []
                }
                self.results.append(roaster)
            
            roaster['beans'].append(bean)
            self.stats['success'] += 1
            
            # Зберігаємо одразу
            await self.save_results()
            
            self.notify({'type': 'result', 'data': bean})
    
    async def save_results(self):
        async with aiofiles.open(config.OUTPUT_JSON, 'w', encoding='utf-8') as f:
            await f.write(json.dumps(self.results, ensure_ascii=False, indent=2))

state = ScraperState()

# ================= UTILS =================
def get_cache_key(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()

def load_cache(url: str) -> Optional[Dict]:
    path = os.path.join(config.CACHE_DIR, f"{get_cache_key(url)}.json")
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return None

def save_cache(url: str, data: Dict):
    path = os.path.join(config.CACHE_DIR, f"{get_cache_key(url)}.json")
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
    except:
        pass

def clean_text(text: str) -> str:
    text = re.sub(r'\s+', ' ', text)
    return text.strip()[:4000]

def parse_gpt_json(text: str) -> Optional[Dict]:
    try:
        text = re.sub(r'```json\s*|\s*```', '', text)
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
            
            # Нормалізуємо дані - всі поля крім flavours мають бути рядками
            data = normalize_bean_data(data)
            
            return data
    except:
        pass
    return None

def normalize_bean_data(data: Dict) -> Dict:
    """Нормалізує дані - всі поля крім flavours мають бути рядками"""
    
    # Список країн для розпізнавання
    COUNTRIES = {
        'ethiopia', 'ethiopie', 'éthiopie', 'kenya', 'rwanda', 'uganda', 'ouganda',
        'tanzania', 'tanzanie', 'burundi', 'congo', 'drc',
        'brazil', 'brésil', 'bresil', 'colombia', 'colombie', 'peru', 'pérou', 'perou',
        'guatemala', 'honduras', 'el salvador', 'salvador', 'nicaragua', 'costa rica',
        'panama', 'mexico', 'mexique', 'bolivia', 'bolivie', 'ecuador', 'équateur',
        'india', 'inde', 'indonesia', 'indonésie', 'vietnam', 'yemen', 'yémen',
        'jamaica', 'jamaïque', 'hawaii', 'china', 'chine', 'thailand', 'thaïlande',
        'papua new guinea', 'papouasie'
    }
    
    def is_country(val):
        return val.lower().strip() in COUNTRIES
    
    # Спочатку обробляємо складні випадки (country як масив об'єктів)
    if 'country' in data and isinstance(data['country'], list):
        countries = []
        farms = []
        regions = []
        processes = []
        
        for item in data['country']:
            if isinstance(item, dict):
                for key, val in item.items():
                    if not val or key == 'percentage':
                        continue
                    val_str = str(val)
                    key_lower = key.lower()
                    
                    # Якщо це країна - в country
                    if is_country(val_str):
                        countries.append(val_str)
                    elif key_lower in ('farm', 'ferme', 'finca', 'fazenda'):
                        farms.append(val_str)
                    elif key_lower == 'process':
                        processes.append(val_str)
                    elif key_lower == 'region':
                        regions.append(val_str)
                    elif key_lower in ('name', 'country'):
                        countries.append(val_str)
                    elif key_lower == 'producer':
                        farms.append(val_str)
                        
            elif isinstance(item, str):
                if is_country(item):
                    countries.append(item)
        
        # Записуємо
        if countries:
            data['country'] = ', '.join(dict.fromkeys(countries))
        else:
            del data['country']
        
        if farms and 'farm' not in data:
            data['farm'] = ', '.join(dict.fromkeys(farms))
        if regions and 'region' not in data:
            data['region'] = ', '.join(dict.fromkeys(regions))
        if processes and 'process' not in data:
            data['process'] = ', '.join(dict.fromkeys(processes))
    
    # Перевіряємо чи в region записана країна
    if 'region' in data and isinstance(data['region'], str):
        if is_country(data['region']):
            if 'country' not in data:
                data['country'] = data['region']
            del data['region']
    
    # Обробляємо всі string поля
    string_fields = ['name', 'country', 'region', 'farm', 'producer', 
                     'process', 'variety', 'altitude', 'roast_level', 
                     'price', 'weight', 'description']
    
    for field in string_fields:
        if field not in data:
            continue
            
        value = data[field]
        
        if isinstance(value, list):
            str_parts = []
            for item in value:
                if isinstance(item, dict):
                    vals = [str(v) for v in item.values() if v]
                    if vals:
                        str_parts.append(vals[0])
                elif item:
                    str_parts.append(str(item))
            data[field] = ', '.join(str_parts) if str_parts else ''
        
        elif isinstance(value, dict):
            str_parts = [str(v) for v in value.values() if v]
            data[field] = ', '.join(str_parts) if str_parts else ''
        
        if field in data and not data[field]:
            del data[field]
    
    # Нормалізуємо flavours
    if 'flavours' in data:
        flavours = data['flavours']
        if isinstance(flavours, str):
            data['flavours'] = [f.strip() for f in re.split(r'[,;|]+', flavours) if f.strip()]
        elif isinstance(flavours, list):
            clean_flavours = []
            for f in flavours:
                if isinstance(f, str) and f.strip():
                    clean_flavours.append(f.strip())
                elif isinstance(f, dict):
                    vals = [str(v) for v in f.values() if v]
                    if vals:
                        clean_flavours.append(vals[0])
            data['flavours'] = clean_flavours
        
        if not data.get('flavours'):
            del data['flavours']
    
    return data

# ================= GPT =================
async def extract_with_gpt(text: str, url: str) -> Optional[Dict]:
    if not text or len(text) < 50:
        return None
    
    prompt = f"""Extract coffee data from this text. Return ONLY JSON with found fields.
DO NOT invent data - only extract what's clearly stated.

TEXT:
{text[:3000]}

FIELDS (include only if found):
- name: coffee name (REQUIRED) - STRING
- country: COUNTRY name like Ethiopia, Brazil, Kenya, Colombia - STRING (if blend: "Brazil, Ethiopia")
- region: region WITHIN a country like Yirgacheffe, Sidamo, Antioquia - STRING (NOT country!)
- farm: farm/station name - STRING
- producer: producer name - STRING
- flavours: flavor notes - ARRAY of strings ["note1", "note2"]
- process: processing method (washed, natural, honey) - STRING
- variety: coffee variety - STRING
- altitude: altitude - STRING
- roast_level: roast level - STRING
- price: price with currency - STRING
- weight: weight - STRING

CRITICAL RULES:
1. "country" = COUNTRY (Ethiopia, Brazil, Kenya) - NEVER put country in "region"!
2. "region" = area INSIDE country (Yirgacheffe is region, Ethiopia is country)
3. If multiple countries in blend - join as string: "Brazil, Ethiopia"
4. All fields are strings except "flavours" which is array

Return ONLY valid JSON, no explanations."""

    try:
        response = await client.chat.completions.create(
            model=config.MODEL,
            messages=[
                {"role": "system", "content": "Extract data to JSON. Only include fields with actual data."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=600
        )
        
        data = parse_gpt_json(response.choices[0].message.content)
        
        # ===== ЄДИНА ПЕРЕВІРКА: БЕЗ FLAVOURS НЕ КАВА =====
        if data and data.get('name'):
            # Головна умова: обов'язкова наявність flavours
            if not data.get('flavours') or len(data.get('flavours', [])) == 0:
                state.log('INFO', f"⏭️ Пропущено (немає flavours): {data['name']}")
                return None
            
            # Додаємо джерело і повертаємо
            data['source_url'] = url
            return data
        
        return None
        
    except Exception as e:
        state.log('ERROR', f"GPT error: {e}")
        return None

# ================= SCRAPER =================
async def scrape_url(context, url: str, roaster_id: str, roaster_name: str, semaphore: asyncio.Semaphore):
    async with semaphore:
        state.stats['current_url'] = url[:60] + '...'
        
        # Check cache
        cached = load_cache(url)
        if cached:
            state.log('OK', f"Cache: {cached.get('name', 'Unknown')[:40]}")
            await state.add_result(roaster_id, roaster_name, cached)
            return True
        
        page = None
        try:
            page = await context.new_page()
            await page.goto(url, timeout=config.TIMEOUT, wait_until='domcontentloaded')
            await asyncio.sleep(1)
            
            # Extract text
            text = await page.inner_text('body')
            text = clean_text(text)
            
            if len(text) < 50:
                state.log('WARN', f"No text: {url[:50]}")
                state.stats['failed'] += 1
                return False
            
            # GPT extraction
            data = await extract_with_gpt(text, url)
            
            if data:
                save_cache(url, data)
                await state.add_result(roaster_id, roaster_name, data)
                state.log('OK', f"✓ {data.get('name', 'Unknown')[:40]}")
                return True
            else:
                state.stats['failed'] += 1
                state.log('WARN', f"No data: {url[:50]}")
                return False
                
        except Exception as e:
            state.stats['failed'] += 1
            state.log('ERROR', f"Error: {str(e)[:50]}")
            return False
        finally:
            if page:
                await page.close()

async def run_scraper(input_data: List[Dict]):
    state.stats['status'] = 'running'
    state.stats['start_time'] = time.time()
    state.results = []
    
    # Count total
    total = sum(len(r.get('beans', [])) for r in input_data)
    state.stats['total'] = total
    state.log('INFO', f"Starting: {total} URLs from {len(input_data)} roasters")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={'width': 1280, 'height': 800},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        )
        
        semaphore = asyncio.Semaphore(config.MAX_CONCURRENT)
        
        for roaster in input_data:
            roaster_id = roaster.get('roasterId', '')
            roaster_name = roaster.get('roasterName', '')
            urls = roaster.get('beans', [])
            
            if not urls:
                continue
            
            state.stats['current_roaster'] = roaster_name
            state.log('INFO', f"🏭 {roaster_name}: {len(urls)} URLs")
            
            # Process URLs in parallel batches
            tasks = [
                scrape_url(context, url, roaster_id, roaster_name, semaphore)
                for url in urls
            ]
            
            await asyncio.gather(*tasks)
            await asyncio.sleep(config.DELAY_BETWEEN)
        
        await context.close()
        await browser.close()
    
    # Final stats
    elapsed = time.time() - state.stats['start_time']
    state.stats['status'] = 'done'
    state.log('INFO', f"═══════════════════════════════════════")
    state.log('INFO', f"✅ DONE in {elapsed:.1f}s")
    state.log('INFO', f"   Success: {state.stats['success']}/{state.stats['total']}")
    state.log('INFO', f"   Speed: {state.stats['total']/elapsed:.1f} URLs/sec")
    state.log('INFO', f"   Saved: {config.OUTPUT_JSON}")

# ================= MAIN =================
def start_scraper_thread(input_data):
    def run():
        asyncio.run(run_scraper(input_data))
    
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread

if __name__ == "__main__":
    # Test run
    try:
        with open("input.json", 'r', encoding='utf-8') as f:
            data = json.load(f)
        asyncio.run(run_scraper(data))
    except FileNotFoundError:
        print("Create input.json first")