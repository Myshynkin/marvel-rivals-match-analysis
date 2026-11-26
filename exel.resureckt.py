import os
import re

# Пути к файлам
OUTPUT_DIR = os.environ.get("MARVEL_OUTPUT_DIR") or os.path.join(os.path.dirname(__file__), "data")
os.makedirs(OUTPUT_DIR, exist_ok=True)
BAD_FILE = os.path.join(OUTPUT_DIR, "marvel_matches.csv")
FIXED_FILE = os.path.join(OUTPUT_DIR, "marvel_matches_fixed.csv")


def resurrect_data():
    if not os.path.exists(BAD_FILE):
        print("❌ Исходный файл marvel_matches.csv не найден!")
        return

    # Читаем сломанный файл как обычный текст
    with open(BAD_FILE, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.readlines()

    recovered_count = 0

    # Открываем новый файл для записи спасенных данных
    with open(FIXED_FILE, 'w', encoding='utf-8') as f:
        # Пишем правильный заголовок
        f.write("match_uid,team0_win,team0_main_heroes,team1_main_heroes\n")

        for line in lines:
            line = line.strip()
            if not line or "match_uid" in line:
                continue

            # 1. Ищем ID матча (формат: число_число_число_число_число)
            uid_match = re.search(r'(\d+_\d+_\d+_\d+_\d+)', line)
            if not uid_match:
                continue
            uid = uid_match.group(1)

            # 2. Ищем индикатор победы (0 или 1) сразу после ID матча
            after_uid = line[uid_match.end():]
            # Ищем первую цифру 0 или 1, окруженную запятыми/кавычками/точками с запятой
            win_match = re.search(r'^[^0-9]*([01])[^0-9]', after_uid)
            if not win_match:
                continue
            win = win_match.group(1)

            # 3. Достаем героев (все числа, начинающиеся на 10, длиной 4-5 символов)
            after_win = after_uid[win_match.end():]

            # Пытаемся найти стык двух команд (обычно там есть кавычка и запятая `","` или `";"`)
            split_point = after_win.find('","')
            if split_point == -1:
                split_point = after_win.find('";"')
            if split_point == -1:
                split_point = after_win.find('"')  # Ищем любую кавычку

            if split_point != -1:
                team0_raw = after_win[:split_point]
                team1_raw = after_win[split_point:]
            else:
                # Если разделителя нет, просто делим оставшуюся строку пополам
                half = len(after_win) // 2
                team0_raw = after_win[:half]
                team1_raw = after_win[half:]

            # Извлекаем ID героев (регулярное выражение ищет 10xx или 10xxx)
            # Использование (?<!\d) и (?!\d) гарантирует, что мы не вырвем кусок из огромного числа
            t0_heroes = re.findall(r'(?<!\d)(10\d{2,3})(?!\d)', team0_raw)
            t1_heroes = re.findall(r'(?<!\d)(10\d{2,3})(?!\d)', team1_raw)

            # Удаляем дубликаты и сортируем
            t0_clean = ";".join(sorted(list(set(t0_heroes))))
            t1_clean = ";".join(sorted(list(set(t1_heroes))))

            # Сохраняем строку только если удалось найти героев для обеих команд
            if t0_clean and t1_clean:
                # Записываем в пуленепробиваемом формате с кавычками, как в твоем старом C# коде
                f.write(f'"{uid}","{win}","{t0_clean}","{t1_clean}"\n')
                recovered_count += 1

    print(f"✅ Операция завершена!")
    print(f"🦸‍♂️ Успешно спасено и восстановлено матчей: {recovered_count}")
    print(f"📁 Новый чистый файл сохранен на рабочем столе как: marvel_matches_fixed.csv")


if __name__ == "__main__":
    resurrect_data()