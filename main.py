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
        self.no_sleep = False
        self.profiles = {}
        self.show_kwh = False
        self.last_bat_pct = 0
        self.last_bat_kwh = 0.0
        self.last_time_left = 0.0
        self.last_status = "—"

        app_dir = os.path.dirname(tempfile.gettempdir())
        self.db_file = os.path.join(app_dir, "tesla_profiles.json")

        logo = ft.Container(content=ft.Text("T", size=26, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE), width=46, height=46, bgcolor="#E82127", border_radius=12, alignment=ft.Alignment(0, 0))
        exit_btn = ft.IconButton(icon=ft.Icons.EXIT_TO_APP, icon_color="#9CA3AF", tooltip="Выход из приложения", on_click=self.exit_app)
        header = ft.Row([logo, ft.Column([ft.Text("T E S L A", size=20, weight=ft.FontWeight.BOLD), ft.Text("ЗАЩИТА ЗАРЯДКИ ПО ТОКУ", size=11, weight=ft.FontWeight.BOLD, color="#E82127")], spacing=1, expand=True), exit_btn], spacing=12)

        self.token_input = ft.TextField(label="Tessie Access Token", password=True, can_reveal_password=True, border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True)
        self.vin_input = ft.TextField(label="VIN автомобиля", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.menu_btn = ft.PopupMenuButton(icon=ft.Icons.ARROW_DROP_DOWN, icon_color="#E82127", tooltip="Выбрать сохранённые", items=[ft.PopupMenuItem(content="Нет сохранённых")])
        self.save_btn = ft.IconButton(icon=ft.Icons.SAVE, icon_color="#E82127", tooltip="Сохранить", on_click=self.on_save)

        self.min_v_input = ft.TextField(label="Мин. В", value="208", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.start_a_input = ft.TextField(label="База А", value="16", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.max_a_input = ft.TextField(label="Макс. А", value="32", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value="10", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)

        self.bat_bar = ft.ProgressBar(value=0.0, height=38, color="#22C55E", bgcolor="#252832", border_radius=10)
        self.bat_text = ft.Text("Батарея: — % (нажмите для кВт)", size=13, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)
        self.bat_box = ft.Container(
            content=ft.Stack([self.bat_bar, ft.Container(content=self.bat_text, alignment=ft.Alignment(0, 0), height=38)], height=38),
            on_click=self.toggle_bat_unit,
            border_radius=10,
        )

        self.status_text = ft.Text("Статус: Защита отключена", size=15, weight=ft.FontWeight.BOLD, color="#9CA3AF")
        self.voltage_text = ft.Text("Напряжение: — В  •  Ток: — А", size=15, weight=ft.FontWeight.BOLD, color="#38BDF8")
        self.log_view = ft.ListView(expand=True, spacing=4, auto_scroll=True)

        self.toggle_btn = ft.Button(content="ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ", icon=ft.Icons.SHIELD, bgcolor="#E82127", color=ft.Colors.WHITE, height=48, width=360, on_click=self.toggle_service)
        self.nosleep_btn = ft.Button(content="НЕ ЗАСЫПАТЬ: ВЫКЛ", icon=ft.Icons.BEDTIME_OFF, bgcolor="#252832", color="#9CA3AF", height=42, width=360, on_click=self.toggle_nosleep)

        card1 = ft.Container(content=ft.Column([self.token_input, ft.Row([self.vin_input, self.menu_btn, self.save_btn], spacing=2), ft.Row([self.min_v_input, self.start_a_input, self.max_a_input, self.delay_input], spacing=6)], spacing=8), bgcolor="#16181F", border_radius=14, padding=12)
        card2 = ft.Container(content=ft.Column([self.bat_box, self.status_text, self.voltage_text, self.toggle_btn, self.nosleep_btn], spacing=8), bgcolor="#16181F", border_radius=14, padding=12)

        self.page.add(header, card1, card2, ft.Text("ЖУРНАЛ РАБОТЫ", size=11, weight=ft.FontWeight.BOLD, color="#9CA3AF"), ft.Container(content=self.log_view, bgcolor="#16181F", border_radius=14, padding=10, expand=True))
        self.load_from_disk()
    def exit_app(self, e):
        self.running = False
        self.apply_nosleep(False)
        try:
            self.page.window.close()
        except Exception:
            pass
        os._exit(0)

    def apply_nosleep(self, enable):
        self.no_sleep = enable
        try:
            self.page.window.prevent_close = enable
            if hasattr(self.page, "keep_screen_on"):
                self.page.keep_screen_on = enable
        except Exception:
            pass
        if enable:
            self.nosleep_btn.content = "НЕ ЗАСЫПАТЬ: ВКЛ (ЭКРАН АКТИВЕН)"
            self.nosleep_btn.icon = ft.Icons.VISIBILITY
            self.nosleep_btn.bgcolor = "#1E3A8A"
            self.nosleep_btn.color = "#93C5FD"
            self.page.bgcolor = "#050507"
        else:
            self.nosleep_btn.content = "НЕ ЗАСЫПАТЬ: ВЫКЛ"
            self.nosleep_btn.icon = ft.Icons.BEDTIME_OFF
            self.nosleep_btn.bgcolor = "#252832"
            self.nosleep_btn.color = "#9CA3AF"
            self.page.bgcolor = "#0D0E12"

    def toggle_nosleep(self, e):
        new_state = not self.no_sleep
        self.apply_nosleep(new_state)
        self.add_log("Режим «Не засыпать» ВКЛЮЧЕН" if new_state else "Режим «Не засыпать» ВЫКЛЮЧЕН")
        self.page.update()

    def toggle_bat_unit(self, e):
        self.show_kwh = not self.show_kwh
        self.render_bat_bar()
        self.page.update()

    def render_bat_bar(self):
        pct = max(0, min(100, int(self.last_bat_pct)))
        self.bat_bar.value = pct / 100.0
        self.bat_bar.color = "#E82127" if pct <= 15 else ("#F59E0B" if pct <= 30 else "#22C55E")
        val_str = f"{self.last_bat_kwh:.1f} кВт·ч" if self.show_kwh else f"{pct} %"
        if self.last_status == "Charging" and self.last_time_left > 0:
            mins = int(round(self.last_time_left * 60))
            t_str = f"{mins // 60}ч {mins % 60}м" if mins >= 60 else f"{mins}м"
            self.bat_text.value = f"Батарея: {val_str}  |  Ост: {t_str}"
        else:
            self.bat_text.value = f"Батарея: {val_str}  |  {self.last_status}"

    def refresh_menu(self):
        if not self.profiles:
            self.menu_btn.items = [ft.PopupMenuItem(content="Нет сохранённых")]
            return
        self.menu_btn.items = [ft.PopupMenuItem(content=f"{v} ({t[:5]}...)", on_click=lambda e, sv=v, st=t: self.pick_profile(sv, st)) for v, t in self.profiles.items()]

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
                for k, fld in [("t", self.token_input), ("v", self.vin_input), ("mv", self.min_v_input), ("sa", self.start_a_input), ("ma", self.max_a_input), ("dl", self.delay_input)]:
                    if data.get(k): fld.value = data[k]
                self.page.update()
        except Exception as ex:
            self.add_log(f"Чтение памяти: {str(ex)[:40]}")

    def save_to_disk(self, notify=False):
        try:
            t, v = self.token_input.value.strip(), self.vin_input.value.strip().upper()
            if t and v:
                self.profiles[v] = t
                self.refresh_menu()
            data = {"profiles": self.profiles, "t": t, "v": v, "mv": self.min_v_input.value.strip(), "sa": self.start_a_input.value.strip(), "ma": self.max_a_input.value.strip(), "dl": self.delay_input.value.strip()}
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
            self.running = True
            self.toggle_btn.content, self.toggle_btn.icon, self.toggle_btn.bgcolor = "ОТКЛЮЧИТЬ ЗАЩИТУ", ft.Icons.STOP, "#374151"
            self.status_text.value, self.status_text.color = f"Статус: Защита активна (шаг {delay}с)", "#22C55E"
            self.page.update()
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.toggle_btn.content, self.toggle_btn.icon, self.toggle_btn.bgcolor = "ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ", ft.Icons.SHIELD, "#E82127"
            self.status_text.value, self.status_text.color = "Статус: Защита отключена", "#9CA3AF"
            self.page.update()

    def set_amps(self, url, hdr, amps, reason):
        requests.post(url, headers=hdr, params={"amps": amps}, timeout=10)
        self.add_log(f"{reason} -> Ток {amps}А")

    def worker_loop(self):
        token, vin = self.token_input.value.strip(), self.vin_input.value.strip().upper()
        min_v, base_a, max_a = int(self.min_v_input.value), int(self.start_a_input.value), int(self.max_a_input.value)
        try: delay = max(3, int(self.delay_input.value))
        except ValueError: delay = 10
        host = "https://" + "api." + "tessie.com"
        s_url, c_url = f"{host}/{vin}/state", f"{host}/{vin}/command/set_charging_amps"
        hdr = {"Authorization": f"Bearer {token}", "Accept": "application/json", "Connection": "keep-alive"}
        session = requests.Session()

        while self.running:
            try:
                self.page.update()
                r = session.get(s_url, headers=hdr, timeout=10)
                r.raise_for_status()
                st = r.json().get("charge_state", {})
                status = st.get("charging_state", "Unknown")
                self.last_status = status
                self.last_bat_pct = st.get("battery_level", 0)
                self.last_time_left = st.get("time_to_full_charge", 0)
                self.last_bat_kwh = st.get("energy_remaining") or (self.last_bat_pct * 0.75)
                self.render_bat_bar()

                if status != "Charging":
                    self.voltage_text.value = f"Статус авто: {status}"
                    self.add_log(f"Ждем зарядку ({status})...")
                else:
                    v = st.get("charger_voltage", 0)
                    cur_a = st.get("charge_current_request", 5)
                    eff_max = min(max_a, st.get("charge_current_request_max", max_a))
                    hold_a = min(base_a, eff_max)
                    self.voltage_text.value = f"Напряжение: {v} В  •  Ток: {cur_a} А"

                    if v <= 200:
                        if cur_a != 5:
                            self.set_amps(c_url, hdr, 5, f"Критично {v}В ≤ 200В")
                        else:
                            self.add_log(f"Критично {v}В: держим минимум 5А")
                    elif v <= 206:
                        target = min(10, eff_max)
                        if cur_a != target:
                            self.set_amps(c_url, hdr, target, f"Просадка {v}В (201-206В)")
                        else:
                            self.add_log(f"Просадка {v}В: держим {target}А")
                    elif v == min_v - 1:
                        if cur_a < hold_a:
                            self.set_amps(c_url, hdr, hold_a, f"Порог {v}В: подъем до базы")
                        elif cur_a > hold_a:
                            self.set_amps(c_url, hdr, cur_a - 1, f"Порог {v}В: шаг вниз")
                        else:
                            self.add_log(f"Граница {v}В: удерживаем {hold_a}А")
                    else:
                        if cur_a < hold_a:
                            self.set_amps(c_url, hdr, hold_a, f"{v}В ≥ {min_v}В: старт с базы")
                        elif cur_a < eff_max:
                            self.set_amps(c_url, hdr, cur_a + 1, f"{v}В ≥ {min_v}В: шаг +1А")
                        else:
                            self.add_log(f"Максимум {eff_max}А при {v}В")

                self.page.update()
            except Exception as ex:
                session = requests.Session()
                self.add_log(f"Переподключение: {str(ex)[:40]}")
            for _ in range(delay):
                if not self.running: break
                time.sleep(1)

ft.run(TeslaBalancerApp)
