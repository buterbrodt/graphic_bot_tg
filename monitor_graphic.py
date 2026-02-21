import json
import requests
import time
import os
import re
from datetime import datetime, timedelta
from PIL import Image, ImageDraw, ImageFont
from dotenv import load_dotenv

load_dotenv()

API_URL = 'https://api.loe.lviv.ua/api/menus?page=1&type=photo-grafic'
BASE_DOMAIN = "https://api.loe.lviv.ua"
CHECK_INTERVAL = 20
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
TG_CHANNEL_ID = "@GrafikSvitloLviv"
TG_LINK_CAPTION = "https://t.me/GrafikSvitloLviv"
DOWNLOAD_FOLDER = './grafiki'
HISTORY_FILE = './grafiki/history.json'
WATERMARK_FILE = 'watermark_tg.png'
DAYS_TO_KEEP = 7

if not os.path.exists(DOWNLOAD_FOLDER):
    os.makedirs(DOWNLOAD_FOLDER)
known_links = set()
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError:
            print("Файл історії пошкоджений. Створено новий.")
            return{}
    return{}
def save_history(history):
    try:
        with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
            json.dump(history, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Не вдалося зберегти історію: {e}")
def cleanup_old_records(history):
    now = datetime.now()
    cutoff_time = now - timedelta(days=DAYS_TO_KEEP)
    to_delete = []
    for url, data in history.items():
        try:
            record_date = datetime.strptime(data['date'], "%Y-%m-%d %H:%M:%S")
            if record_date < cutoff_time:
                to_delete.append(url)
                base_name = data['filename']
                file_to_remove = [base_name, f"marked_{base_name}"]
                for fname in file_to_remove:
                    fpath = os.path.join(DOWNLOAD_FOLDER, fname)
                    if os.path.exists(fpath):
                        os.remove(fpath)
                        print(f"Видалено старий файл: {fname}")
        except (ValueError, KeyError):
            to_delete.append(url)
    if to_delete:
        for url in to_delete:
            del history[url]
        save_history(history) 
        print(f" Очищено старих записів: {len(to_delete)}")
    return history

def add_watermark(input_path, output_path):
    if not os.path.exists(WATERMARK_FILE):
        print(f"Увага: Файл {WATERMARK_FILE} не знайдено! Відправляю без вотермарки.")
        return False
    try:
        base_image = Image.open(input_path).convert("RGBA")
        watermark = Image.open(WATERMARK_FILE).convert("RGBA")
        TARGET_WIDTH = 450
        TARGET_HEIGHT = 70
        watermark.thumbnail((TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
        pos_x = 70
        pos_y = base_image.height - 180
        if pos_y < 0: pos_y = 10
        target_width = int(base_image.width * 0.25)
        transparent = Image.new('RGBA', base_image.size, (0,0,0,0))
        transparent.paste(watermark, (pos_x, pos_y))
        final_image = Image.alpha_composite(base_image, transparent)
        final_image = final_image.convert("RGB")
        final_image.save(output_path, quality=95)
        print(f"Вотермарку додано: {output_path}")
        return True
    except Exception as e:
        print(f"Помилка обробки фото: {e}")
        return False
    
def send_to_telegram(photo_path, caption):
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto"
    try:
        with open(photo_path, 'rb') as photo_file:
            payload = {
                'chat_id': TG_CHANNEL_ID,
                'caption': caption,
                'parse_mode': 'HTML'
            }
            files = {'photo': photo_file}
            response = requests.post(url, data=payload, files=files)
            if response.status_code == 200:
                print("ПОСТ ВІДПРАВЛЕНО У ТЕЛЕГРАМ!")
                return True
            else:
                print(f"Помилка Telegram API: {response.text}")
                return False
    except Exception as e:
        print(f"Помилка з'єднання з Telegram: {e}")
        return False

def extraxt_url(item):
    if item.get('slug'):
        return item['slug']
    description = item.get('description', '')
    if description:
        match = re.search(r'src="([^"]+)"', description)
        if match:
            return match.group(1)
    return None

def check_uodates(history):
    current_time = time.strftime('%H:%M:%S')
    print(f"[{current_time}] Перевірка API...", end='\r')
    try:
        response = requests.get(API_URL, headers=HEADERS,timeout=10)
        if response.status_code != 200:
            print(f"\n[{current_time}]  Помилка сервера: {response.status_code}")
            return history
        data = response.json()
        if isinstance(data, list):
            members = data
        else:
            members = data.get('hydra:member', [])
        found_something_new = False
        for member in members:
            if not isinstance(member, dict): continue
            menu_items = member.get('menuItems', [])
            if not isinstance(menu_items, list): continue
            for item in menu_items:
                if not isinstance(item, dict): continue
                name = item.get('name', 'Unknown')
                if name not in ["Today", "Tomorrow"]:
                    continue
                link = extraxt_url(item)
                if link:
                    if not link.startswith('http'):
                        full_link = BASE_DOMAIN + link
                    else:
                        full_link = link
                    if full_link not in history:
                        print(f"\n\n [{current_time}] ЗНАЙДЕНО ГРАФІК: {name}")
                        print(f" URL: {full_link}")
                        filename = full_link.split('/')[-1]
                        if not filename.endswith(('.png', '.jpg', '.jpeg')):
                            filename += ".png"
                        original_path = os.path.join(DOWNLOAD_FOLDER, filename)
                        marked_path = os.path.join(DOWNLOAD_FOLDER, f"marked_{filename}")
                        try:
                            print("Downloading...")
                            img_data = requests.get(full_link, headers=HEADERS).content
                            with open(original_path, 'wb') as f:
                                f.write(img_data)
                            success_mark = add_watermark(original_path, marked_path)
                            final_file_to_send = marked_path if success_mark else original_path
                            now_obj = datetime.now()
                            if name == "Tomorrow":
                                header_text = "⚡️ <b>ГРАФІК НА ЗАВТРА</b>"
                                target_date = (now_obj + timedelta(days=1)).strftime("%d.%m.%Y")
                            else:
                                header_text = "⚡️ <b>ОНОВЛЕННЯ ГРАФІКА</b>"
                                target_date = now_obj.strftime("%d.%m.%Y")
                                caption_text = (
                                    f"{header_text}\n\n"
                                    f"Львівобленерго оновило інформацію.\n"
                                    f"📅 Дата: {target_date}\n"
                                    f"🕒 Час виявлення: {current_time}\n\n"
                                    f"👇 <b>Слідкувати за змінами:</b>\n"
                                    f"<a href='{TG_LINK_CAPTION}'>Підписатись на канал</a>"
                                )
                            sent_ok = send_to_telegram(final_file_to_send, caption_text)
                            if sent_ok:
                                history[full_link] = {
                                    "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    "filename": filename
                                }
                                found_something_new = True
                                print(" Цикл завершено успішно.\n")
                            else:
                                print("Файл скачано, але не відправлено. Спробую наступного разу.")
                        except Exception as e:
                            print(f"Помилка завантаження файлу: {e}")
                        
        if found_something_new:
            save_history(history)
        
    except Exception as e:
        print(f"ПОМИЛКА З'ЄДНАННЯ: {e}")
    return history

print("Start monitoring LOE API...")
print(f"Folder: {os.path.abspath(DOWNLOAD_FOLDER)}")
print(f"History: {os.path.abspath(HISTORY_FILE)}")
print(f"Saving: {DAYS_TO_KEEP} days")
print("For exit - Ctrl+C")

app_history = load_history()
app_history = cleanup_old_records(app_history)

while True:
    try:
        app_history = check_uodates(app_history)
        app_history = cleanup_old_records(app_history)
        time.sleep(CHECK_INTERVAL)
    except KeyboardInterrupt:
        print("\n Роботу завершено. Історію збережено.")
        break
    except Exception as e:
        print(f"Критична помилка в циклі: {e}")
        time.sleep(CHECK_INTERVAL)