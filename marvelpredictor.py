import os
import pandas as pd
import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox
import joblib

from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score
from xgboost import XGBClassifier
from sklearn.neural_network import MLPClassifier

# === НАСТРОЙКИ ===
OUTPUT_DIR = os.environ.get("MARVEL_OUTPUT_DIR") or os.path.join(os.path.dirname(__file__), "data")
os.makedirs(OUTPUT_DIR, exist_ok=True)
CSV_PATH = os.path.join(OUTPUT_DIR, "marvel_matches.csv")
MODEL_PATH = os.path.join(OUTPUT_DIR, "marvel_ai_weights.pt")

HEROES_DICT = {
    "1011": "Халк", "1014": "Каратель", "1015": "Шторм", "1016": "Локи",
    "1017": "Человек-факел", "1018": "Доктор Стрэндж", "1020": "Мантис",
    "1021": "Соколиный глаз", "1022": "Капитан Америка", "1023": "Ракета",
    "1024": "Хела", "1025": "Плащ и Кинжал", "1026": "Черная Пантера",
    "1027": "Грут", "1028": "Альтрон", "1029": "Мэджик", "1030": "Лунный рыцарь",
    "1031": "Луна Сноу", "1032": "Девочка-белочка", "1033": "Черная Вдова",
    "1034": "Железный Человек", "1035": "Веном", "1036": "Человек-паук",
    "1037": "Магнето", "1038": "Алая Ведьма", "1039": "Тор",
    "1040": "Мистер Фантастик", "1041": "Зимний Солдат", "1042": "Пени Паркер",
    "1043": "Звездный Лорд", "1044": "Блэйд", "1045": "Нэмор",
    "1046": "Адам Уорлок", "1047": "Акула Джефф", "1048": "Псайлок",
    "1049": "Росомаха", "1050": "Невидимая леди", "1051": "Существо",
    "1052": "Железный Кулак", "1053": "Эмма Фрост", "1054": "Феникс",
    "1055": "Анджела", "1056": "Сорвиголова",
    "1057": "Дэдпул (База)", "10571": "Дэдпул (Танк)", "10572": "Дэдпул (Урон)", "10573": "Дэдпул (Саппорт)",
    "1058": "Гамбит", "1059": "Эльза Бладстоун", "1060": "Белая Лиса",
    "1065": "Шельма (Роуг)"
}

HERO_NAMES = sorted(list(set(HEROES_DICT.values())))
HERO_NAMES.insert(0, "- Brak -")


class MarvelPredictorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Marvel Rivals: AI Predictor")
        self.root.geometry("850x650")

        self.xgb_model = None
        self.mlp_model = None
        self.feature_columns = None

        self.setup_ui()
        self.check_for_saved_models()

    def setup_ui(self):
        top_frame = tk.Frame(self.root, pady=10)
        top_frame.pack(fill=tk.X)

        self.btn_train = tk.Button(top_frame, text="🔥 Trenuj i zapisz model",
                                   font=("Arial", 12, "bold"), bg="#4CAF50", fg="white",
                                   command=self.train_models)
        self.btn_train.pack(pady=5)

        self.progress = ttk.Progressbar(top_frame, orient=tk.HORIZONTAL, length=400, mode='determinate')
        self.progress.pack(pady=5)

        self.lbl_status = tk.Label(top_frame, text="Oczekiwanie", font=("Arial", 10))
        self.lbl_status.pack()

        mid_frame = tk.Frame(self.root, pady=10)
        mid_frame.pack(fill=tk.BOTH, expand=True)

        t1_f = tk.LabelFrame(mid_frame, text="TEAM 1", fg="blue", padx=10, pady=10)
        t1_f.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=20)
        self.t1_cb = [self.create_combo(t1_f) for _ in range(6)]

        t2_f = tk.LabelFrame(mid_frame, text="TEAM 2", fg="red", padx=10, pady=10)
        t2_f.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=20)
        self.t2_cb = [self.create_combo(t2_f) for _ in range(6)]

        bot_frame = tk.Frame(self.root, pady=10)
        bot_frame.pack(fill=tk.X, side=tk.BOTTOM)

        self.btn_predict = tk.Button(bot_frame, text="KTO WYGRA?", font=("Arial", 14, "bold"),
                                     bg="#2196F3", fg="white", command=self.predict_winner, state=tk.DISABLED)
        self.btn_predict.pack(pady=10)

        self.res_xgb = tk.Label(bot_frame, text="", font=("Arial", 12, "bold"))
        self.res_xgb.pack()
        self.res_mlp = tk.Label(bot_frame, text="", font=("Arial", 12, "bold"))
        self.res_mlp.pack()

    def create_combo(self, parent):
        cb = ttk.Combobox(parent, values=HERO_NAMES, font=("Arial", 10))
        cb.set("- Brak -")
        cb.pack(pady=3, fill=tk.X)

        def on_keyrelease(event):
            # Игнорируем навигационные клавиши, чтобы не сбивать курсор и выбор
            if event.keysym in ('Up', 'Down', 'Left', 'Right', 'Return', 'Escape'):
                return

            search_text = cb.get().lower()

            if search_text == '':
                cb['values'] = HERO_NAMES
            else:
                # Незаметно фильтруем список под капотом
                filtered = [hero for hero in HERO_NAMES if search_text in hero.lower()]
                cb['values'] = filtered

        def on_focusin(event):
            # Удобная фишка: при клике стираем "- Brak -", чтобы сразу начать печатать
            if cb.get() == "- Brak -":
                cb.set("")
                cb['values'] = HERO_NAMES  # Возвращаем полный список

        def on_focusout(event):
            # Если ушли из поля и оставили его пустым - возвращаем надпись
            if cb.get().strip() == "":
                cb.set("- Brak -")

        cb.bind('<KeyRelease>', on_keyrelease)
        cb.bind('<FocusIn>', on_focusin)
        cb.bind('<FocusOut>', on_focusout)

        return cb

    def check_for_saved_models(self):
        if os.path.exists(MODEL_PATH):
            try:
                data = joblib.load(MODEL_PATH)
                self.xgb_model = data['xgb']
                self.mlp_model = data['mlp']
                self.feature_columns = data['features']

                self.lbl_status.config(text="✅ Wczytano model. Można przewidywać wyniki.", fg="green")
                self.btn_predict.config(state=tk.NORMAL)
            except:
                self.lbl_status.config(text="⚠️ Plik modelu jest uszkodzony. Uruchom trening ponownie.", fg="orange")

    def clean_hero_string(self, hero_str):
        return str(hero_str).replace('"', '').strip()

    def train_models(self):
        if not os.path.exists(CSV_PATH):
            messagebox.showerror("Błąd", "Nie znaleziono pliku CSV.")
            return

        self.progress['value'] = 0
        self.lbl_status.config(text="Wczytywanie danych z pominięciem błędnych wierszy…", fg="blue")
        self.root.update()

        try:
            # Защита от мусора в CSV
            df = pd.read_csv(CSV_PATH, on_bad_lines='skip')
            if 'team1_main_heroes' not in df.columns:
                df = pd.read_csv(CSV_PATH, sep=';', on_bad_lines='skip')
            if 'team1_main_heroes' not in df.columns:
                messagebox.showerror("Błąd", "Plik nie zawiera poprawnych nagłówków.")
                return

            all_heroes = set()
            for col in ['team0_main_heroes', 'team1_main_heroes']:
                for row in df[col].dropna():
                    heroes_list = self.clean_hero_string(row).split(';')
                    for h in heroes_list:
                        if h.strip():
                            hero_name = HEROES_DICT.get(h.strip(), f"Hero_{h.strip()}")
                            all_heroes.add(hero_name)

            self.feature_columns = sorted(list(all_heroes))

            X_list = []
            y_list = []

            for _, row in df.iterrows():
                t0_raw = self.clean_hero_string(row['team0_main_heroes']).split(';')
                t1_raw = self.clean_hero_string(row['team1_main_heroes']).split(';')

                t0 = set([HEROES_DICT.get(h.strip(), f"Hero_{h.strip()}") for h in t0_raw if h.strip()])
                t1 = set([HEROES_DICT.get(h.strip(), f"Hero_{h.strip()}") for h in t1_raw if h.strip()])

                if len(t0) != 6 or len(t1) != 6:
                    continue

                    # === ОРИГИНАЛЬНЫЙ МАТЧ ===
                line_original = {h: ((1 if h in t0 else 0) - (1 if h in t1 else 0)) for h in self.feature_columns}
                win_original = int(row['team0_win'])

                X_list.append(line_original)
                y_list.append(win_original)

                # === ЗЕРКАЛЬНЫЙ МАТЧ (Убиваем First Team Bias) ===
                # Меняем местами t1 и t0, а также переворачиваем результат (1 превращается в 0, а 0 в 1)
                line_mirrored = {h: ((1 if h in t1 else 0) - (1 if h in t0 else 0)) for h in self.feature_columns}
                win_mirrored = 1 - win_original

                X_list.append(line_mirrored)
                y_list.append(win_mirrored)

            if not X_list:
                messagebox.showerror("Błąd", "Po filtrowaniu nie zostały żadne poprawne mecze.")
                return

            X = pd.DataFrame(X_list)
            y = pd.Series(y_list)

            X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.15, random_state=42)

            self.progress['value'] = 30
            self.lbl_status.config(text="Trenowanie XGBoost…")
            self.root.update()

            self.xgb_model = XGBClassifier(n_estimators=250, max_depth=6, learning_rate=0.03, random_state=42)
            self.xgb_model.fit(X_train, y_train)

            self.progress['value'] = 60
            self.lbl_status.config(text="Trenowanie sieci MLP…")
            self.root.update()

            self.mlp_model = MLPClassifier(hidden_layer_sizes=(128, 64), max_iter=1000, random_state=42)
            self.mlp_model.fit(X_train, y_train)

            save_data = {
                'xgb': self.xgb_model,
                'mlp': self.mlp_model,
                'features': self.feature_columns
            }
            joblib.dump(save_data, MODEL_PATH)

            self.progress['value'] = 100
            acc_x = accuracy_score(y_test, self.xgb_model.predict(X_test))
            acc_m = accuracy_score(y_test, self.mlp_model.predict(X_test))

            self.lbl_status.config(text=f"✅ Gotowe. Dokładność XGBoost: {acc_x * 100:.1f}%, MLP {acc_m * 100:.1f}%",
                                   fg="green")
            self.btn_predict.config(state=tk.NORMAL)

        except Exception as e:
            messagebox.showerror("Błąd treningu", f"{str(e)}")
            self.lbl_status.config(text="Błąd!", fg="red")

    def predict_winner(self):
        t1 = [cb.get() for cb in self.t1_cb if cb.get() != "- Brak -"]
        t2 = [cb.get() for cb in self.t2_cb if cb.get() != "- Brak -"]

        # ПРАВИЛЬНАЯ ПРОВЕРКА ДУБЛИКАТОВ:
        # Проверяем на дубликаты только внутри Team 1 отдельно и Team 2 отдельно
        if len(set(t1)) != len(t1):
            messagebox.showwarning("Uwaga", "W drużynie 1 bohaterowie się powtarzają.")
            return
        if len(set(t2)) != len(t2):
            messagebox.showwarning("Uwaga", "W drużynie 2 bohaterowie się powtarzają.")
            return

        # Тот же расчет для зеркальных пиков, что и при обучении
        vec = {h: ((1 if h in t1 else 0) - (1 if h in t2 else 0)) for h in self.feature_columns}
        X_in = pd.DataFrame([vec])

        p_xgb = self.xgb_model.predict_proba(X_in)[0][1] * 100
        p_mlp = self.mlp_model.predict_proba(X_in)[0][1] * 100

        color_xgb = "blue" if p_xgb > 50 else "red"
        color_mlp = "blue" if p_mlp > 50 else "red"

        self.res_xgb.config(
            text=f"XGBoost: {'TEAM 1' if p_xgb > 50 else 'TEAM 2'} wygra ({p_xgb if p_xgb > 50 else 100 - p_xgb:.1f}%)",
            fg=color_xgb)
        self.res_mlp.config(
            text=f"MLP: {'TEAM 1' if p_mlp > 50 else 'TEAM 2'} wygra ({p_mlp if p_mlp > 50 else 100 - p_mlp:.1f}%)",
            fg=color_mlp)


if __name__ == "__main__":
    root = tk.Tk()
    app = MarvelPredictorApp(root)
    root.mainloop()