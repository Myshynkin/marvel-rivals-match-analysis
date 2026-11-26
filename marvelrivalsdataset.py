import os
import csv
import time
import json
import requests
from collections import deque

# === НАСТРОЙКИ ===
API_BASE = "https://marvelrivalsapi.com"
API_KEY = os.environ["MARVEL_API_KEY"]
SEED_PLAYER = os.environ["MARVEL_SEED_PLAYER"]
TARGET_ROWS_TO_ADD = 700

# Пути к файлам
OUTPUT_DIR = os.environ.get("MARVEL_OUTPUT_DIR") or os.path.join(os.path.dirname(__file__), "data")
os.makedirs(OUTPUT_DIR, exist_ok=True)
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "marvel_matches.csv")
STATE_FILE = os.path.join(OUTPUT_DIR, "spider_state.json")  # ФАЙЛ ПАМЯТИ

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
    "x-api-key": API_KEY
}


def load_saved_matches():
    saved = set()
    if not os.path.exists(OUTPUT_FILE):
        return saved
    with open(OUTPUT_FILE, 'r', encoding='utf-8') as f:
        reader = csv.reader(f)
        next(reader, None)
        for row in reader:
            if row:
                saved.add(row[0])
    return saved


def load_spider_state():
    """Загружает очередь и историю посещений из файла, если он есть."""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                queue = deque(data.get("queue", []))
                visited = set(data.get("visited", []))
                print(f"[MEMORY] Загружено из памяти: {len(queue)} игроков в очереди.")
                return queue, visited
        except Exception as e:
            print(f"[MEMORY] Ошибка чтения памяти: {e}. Начинаем с нуля.")

    # Если файла нет, возвращаем пустую очередь и пустой сет
    return deque(), set()


def save_spider_state(queue, visited):
    """Сохраняет состояние паука в файл."""
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump({
            "queue": list(queue),
            "visited": list(visited)
        }, f, ensure_ascii=False, indent=2)
    print("\n[MEMORY] 💾 Состояние паука успешно сохранено. В следующий раз он продолжит отсюда.")


def get_main_hero(player_data):
    heroes = player_data.get("player_heroes", [])
    if not heroes:
        return player_data.get("cur_hero_id")
    best_hero = max(heroes, key=lambda h: h.get("play_time", 0))
    return best_hero.get("hero_id")


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    saved_matches = load_saved_matches()
    print(f"[INIT] Уже собрано уникальных матчей: {len(saved_matches)}")

    if not os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, 'w', encoding='utf-8', newline='') as f:
            f.write("match_uid,team0_win,team0_main_heroes,team1_main_heroes\n")

    # Восстанавливаем память
    player_queue, visited_players = load_spider_state()

    # Если очередь пуста (первый запуск), добавляем стартового игрока
    if not player_queue and SEED_PLAYER:
        player_queue.append(SEED_PLAYER)

    added = 0
    session = requests.Session()
    session.headers.update(HEADERS)

    # Используем try...finally, чтобы сохранить прогресс при любой остановке
    try:
        while player_queue and added < TARGET_ROWS_TO_ADD:
            player_uid = player_queue.popleft()

            if player_uid in visited_players:
                continue

            visited_players.add(player_uid)

            print(f"[PLAYER] Сканирую историю игрока: {player_uid} (Осталось в очереди: {len(player_queue)})")
            url = f"{API_BASE}/api/v2/player/{player_uid}/match-history?limit=50&page=1"

            try:
                resp = session.get(url, timeout=10)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                print(f"  [ERROR] Ошибка доступа к игроку: {e}")
                continue

            match_history = data.get("match_history", []) if isinstance(data, dict) else data
            if not match_history:
                continue

            for item in match_history:
                if added >= TARGET_ROWS_TO_ADD:
                    break

                match_uid = item.get("match_uid")
                if not match_uid or match_uid in saved_matches:
                    continue

                print(f"  [MATCH] Обработка нового матча: {match_uid}")
                try:
                    m_resp = session.get(f"{API_BASE}/api/v1/match/{match_uid}", timeout=10)
                    m_data = m_resp.json()
                    details = m_data.get("match_details", {})
                except Exception:
                    continue

                game_mode = details.get("game_mode", {}).get("game_mode_name", "")
                if game_mode.lower() != "competitive":
                    continue

                players = details.get("match_players", [])
                team0, team1 = [], []
                team0_win = 0

                for p in players:
                    hero_id = get_main_hero(p)
                    if p.get("camp") == 0:
                        team0.append(hero_id)
                        if p.get("is_win") == 1: team0_win = 1
                    else:
                        team1.append(hero_id)

                    # Добавляем новых игроков в очередь
                    new_uid = str(p.get("player_uid"))
                    if new_uid not in visited_players and new_uid not in player_queue:
                        player_queue.append(new_uid)

                t0_str = ";".join(map(str, sorted(team0)))
                t1_str = ";".join(map(str, sorted(team1)))

                with open(OUTPUT_FILE, 'a', encoding='utf-8', newline='') as f:
                    # Добавляем quoting=csv.QUOTE_ALL, чтобы вернуть кавычки как в C#
                    writer = csv.writer(f, quoting=csv.QUOTE_ALL)
                    writer.writerow([match_uid, team0_win, t0_str, t1_str])

                saved_matches.add(match_uid)
                added += 1
                time.sleep(0.3)  # Анти-бан пауза

    except KeyboardInterrupt:
        print("\n[STOP] Скрипт остановлен вручную (Ctrl+C).")
    finally:
        session.close()
        # Этот блок сработает всегда: и при успехе, и при ошибке, и при Ctrl+C
        save_spider_state(player_queue, visited_players)
        print(f"[DONE] За этот сеанс добавлено строк: {added}. Всего матчей в базе: {len(saved_matches)}")


if __name__ == "__main__":
    main()