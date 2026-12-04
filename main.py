import threading, time, json, os, tempfile, requests
from datetime import datetime
import flet as ft

class TeslaBalancerApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "Tesla Charge Guard"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.bgcolor = "#0D0E12"
        self.page.padding = ft.Padding.only(left=16, right=16, top=38, bottom=16)
        self.running = False
        self.init_13a_done = False
        self.profiles = {}

        app_dir = os.path.dirname(tempfile.gettempdir())
        self.db_file = os.path.join(app_dir, "tesla_profiles.json")

        logo = ft.Container(content=ft.Text("T", size=26, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE), width=46, height=46, bgcolor="#E82127", border_radius=12, alignment=ft.Alignment(0, 0))
        header = ft.Row([logo, ft.Column([ft.Text("T E S L A", size=20, weight=ft.FontWeight.BOLD), ft.Text("ЗАЩИТА ЗАРЯДКИ ПО ТОКУ", size=11, weight=ft.FontWeight.BOLD, color="#E82127")], spacing=1)], spacing=12)

        self.token_input = ft.TextField(label="Tessie Access Token", password=True, can_reveal_password=True, border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True)
        self.vin_input = ft.TextField(label="VIN автомобиля", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.menu_btn = ft.PopupMenuButton(icon=ft.Icons.ARROW_DROP_DOWN, icon_color="#E82127", tooltip="Выбрать сохранённые", items=[ft.PopupMenuItem(content="Нет сохранённых")])
        self.save_btn = ft.IconButton(icon=ft.Icons.SAVE, icon_color="#E82127", tooltip="Сохранить", on_click=self.on_save)

        self.min_v_input = ft.TextField(label="Мин. В", value="208", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.start_a_input = ft.TextField(label="Старт А", value="13", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.max_a_input = ft.TextField(label="Макс. А", value="32", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value="10", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)

        self.status_text = ft.Text("Статус: Защита отключена", size=16, weight=ft.FontWeight.BOLD, color="#9CA3AF")
        self.voltage_text = ft.Text("Напряжение: — В  •  Ток: — А", size=15, weight=ft.FontWeight.BOLD, color="#38BDF8")
        self.log_view = ft.ListView(expand=True, spacing=4, auto_scroll=True)
        self.toggle_btn = ft.Button(content="ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ", icon=ft.Icons.SHIELD, bgcolor="#E82127", color=ft.Colors.WHITE, height=50, width=360, on_click=self.toggle_service)

        card1 = ft.Container(content=ft.Column([self.token_input, ft.Row([self.vin_input, self.menu_btn, self.save_btn], spacing=2), ft.Row([self.min_v_input, self.start_a_input, self.max_a_input, self.delay_input], spacing=6)], spacing=10), bgcolor="#16181F", border_radius=14, padding=12)
        card2 = ft.Container(content=ft.Column([self.status_text, self.voltage_text, self.toggle_btn], spacing=8), bgcolor="#16181F", border_radius=14, padding=12)

        self.page.add(header, card1, card2, ft.Text("ЖУРНАЛ РАБОТЫ", size=11, weight=ft.FontWeight.BOLD, color="#9CA3AF"), ft.Container(content=self.log_view, bgcolor="#16181F", border_radius=14, padding=10, expand=True))
        self.load_from_disk()
    def refresh_menu(self):
        if not self.profiles:
            self.menu_btn.items = [ft.PopupMenuItem(content="Нет сохранённых")]
            return
        self.menu_btn.items = [
            ft.PopupMenuItem(content=f"{v} ({t[:5]}...)", on_click=lambda e, sv=v, st=t: self.pick_profile(sv, st))
            for v, t in self.profiles.items()
        ]

    def pick_profile(self, v, t):
        self.vin_input.value, self.token_input.value = v, t
        self.add_log(f"Загружен профиль: {v}")
        self.page.update()

    def load_from_disk(self):
        try:
            if os.path.exists(self.db_file):
                with open(self.db_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.profiles = data.get("profiles", {})
                self.refresh_menu()
                if data.get("t"): self.token_input.value = data["t"]
                if data.get("v"): self.vin_input.value = data["v"]
                if data.get("mv"): self.min_v_input.value = data["mv"]
                if data.get("sa"): self.start_a_input.value = data["sa"]
                if data.get("ma"): self.max_a_input.value = data["ma"]
                if data.get("dl"): self.delay_input.value = data["dl"]
                self.page.update()
        except Exception as ex:
            self.add_log(f"Чтение памяти: {str(ex)[:40]}")

    def save_to_disk(self, notify=False):
        try:
            t, v = self.token_input.value.strip(), self.vin_input.value.strip().upper()
            if t and v:
                self.profiles[v] = t
                self.refresh_menu()
            data = {
                "profiles": self.profiles, "t": t, "v": v,
                "mv": self.min_v_input.value.strip(), "sa": self.start_a_input.value.strip(),
                "ma": self.max_a_input.value.strip(), "dl": self.delay_input.value.strip(),
            }
            os.makedirs(os.path.dirname(self.db_file), exist_ok=True)
            with open(self.db_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            if notify:
                self.add_log(f"Сохранено в память ({len(self.profiles)} авто)")
            self.page.update()
        except Exception as ex:
            self.add_log(f"Ошибка записи: {str(ex)[:45]}")

    def on_save(self, e):
        if not self.token_input.value.strip() or not self.vin_input.value.strip():
            self.add_log("Введите Token и VIN перед сохранением!")
            return
        self.save_to_disk(notify=True)

    def add_log(self, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_view.controls.append(ft.Text(f"[{now}] {msg}", size=12, font_family="monospace", color="#E5E7EB"))
        if len(self.log_view.controls) > 100: self.log_view.controls.pop(0)
        self.page.update()

    def toggle_service(self, e):
        if not self.running:
            if not self.token_input.value or not self.vin_input.value:
                self.add_log("Ошибка: заполните Token и VIN!")
                return
            try: delay = max(3, int(self.delay_input.value))
            except ValueError: delay, self.delay_input.value = 10, "10"
            self.save_to_disk(notify=False)
            self.running, self.init_13a_done = True, False
            self.toggle_btn.content, self.toggle_btn.icon, self.toggle_btn.bgcolor = "ОТКЛЮЧИТЬ ЗАЩИТУ", ft.Icons.STOP, "#374151"
            self.status_text.value, self.status_text.color = f"Статус: Защита активна (шаг {delay}с)", "#22C55E"
            self.page.update()
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running, self.init_13a_done = False, False
            self.toggle_btn.content, self.toggle_btn.icon, self.toggle_btn.bgcolor = "ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ", ft.Icons.SHIELD, "#E82127"
            self.status_text.value, self.status_text.color = "Статус: Защита отключена", "#9CA3AF"
            self.page.update()

    def worker_loop(self):
        token, vin = self.token_input.value.strip(), self.vin_input.value.strip().upper()
        min_v, start_a, max_a = int(self.min_v_input.value), int(self.start_a_input.value), int(self.max_a_input.value)
        try: delay = max(3, int(self.delay_input.value))
        except ValueError: delay = 10
        host = "https://" + "api." + "tessie.com"
        s_url, c_url = f"{host}/{vin}/state", f"{host}/{vin}/command/set_charging_amps"
        hdr = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        while self.running:
            try:
                r = requests.get(s_url, headers=hdr, timeout=10)
                r.raise_for_status()
                st = r.json().get("charge_state", {})
                status = st.get("charging_state")
                if status != "Charging":
                    self.init_13a_done = False
                    self.voltage_text.value = f"Статус авто: {status}"
                    self.add_log(f"Ждем зарядку ({status})...")
                else:
                    v = st.get("charger_voltage", 0)
                    cur_a = st.get("charge_current_request", 5)
                    eff_max = min(max_a, st.get("charge_current_request_max", max_a))
                    self.voltage_text.value = f"Напряжение: {v} В  •  Ток: {cur_a} А"
                    if not self.init_13a_done:
                        ia = min(start_a, eff_max)
                        if cur_a != ia:
                            requests.post(c_url, headers=hdr, params={"amps": ia}, timeout=10)
                            self.add_log(f"Старт: ставим {ia}А (было {cur_a}А)...")
                        else: self.add_log(f"Старт на {ia}А ({v}В)")
                        self.init_13a_done = True
                    elif v >= min_v:
                        if cur_a < eff_max:
                            na = cur_a + 1
                            requests.post(c_url, headers=hdr, params={"amps": na}, timeout=10)
                            self.add_log(f"{v}В ≥ {min_v}В -> Ток +1А ({na}А)")
                        else: self.add_log(f"Макс. ток {eff_max}А ({v}В)")
                    elif v == min_v - 1:
                        self.add_log(f"Порог {v}В: рост остановлен ({cur_a}А)")
                    else:
                        if cur_a > 5:
                            na = cur_a - 1
                            requests.post(c_url, headers=hdr, params={"amps": na}, timeout=10)
                            self.add_log(f"Просадка {v}В -> Ток -1А ({na}А)")
                        else: self.add_log(f"Мин. ток 5А ({v}В)")
                self.page.update()
            except Exception as ex:
                self.add_log(f"Сбой: {str(ex)[:50]}")
            for _ in range(delay):
                if not self.running: break
                time.sleep(1)

ft.run(TeslaBalancerApp)
