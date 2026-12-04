import threading, time, json, os, tempfile, requests
from datetime import datetime
import flet as ft

class TeslaBalancerApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "Tesla Charge Guard"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.bgcolor = "#0D0E12"
        self.page.padding = ft.Padding.only(left=14, right=14, top=36, bottom=12)
        self.running = False
        self.no_sleep = False
        self.profiles = {}
        self.show_kwh = False
        self.last_bat_pct = 0
        self.last_bat_kwh = 0.0
        self.last_time_left = 0.0
        self.last_status = "—"
        self.live_v = None
        self.live_a = None

        self.v_min, self.v_max, self.v_step = 200, 230, 2
        self.a_min, self.a_max = 5, 40
        self.active_chart_name = "Стандарт"
        self.saved_charts = {"Стандарт": self.default_curve()}
        self.curve = dict(self.saved_charts["Стандарт"])

        app_dir = os.path.dirname(tempfile.gettempdir())
        self.db_file = os.path.join(app_dir, "tesla_profiles.json")

        logo = ft.Container(content=ft.Text("T", size=24, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE), width=42, height=42, bgcolor="#E82127", border_radius=10, alignment=ft.Alignment(0, 0))
        exit_btn = ft.IconButton(icon=ft.Icons.EXIT_TO_APP, icon_color="#9CA3AF", tooltip="Выход", on_click=self.exit_app)
        header = ft.Row([logo, ft.Column([ft.Text("T E S L A", size=18, weight=ft.FontWeight.BOLD), ft.Text("ЗАЩИТА ЗАРЯДКИ ПО ТОКУ", size=10, weight=ft.FontWeight.BOLD, color="#E82127")], spacing=1, expand=True), exit_btn], spacing=10)

        self.token_input = ft.TextField(label="Tessie Access Token", password=True, can_reveal_password=True, border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True)
        self.vin_input = ft.TextField(label="VIN авто", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True)
        self.save_btn = ft.IconButton(icon=ft.Icons.SAVE, icon_color="#E82127", tooltip="Сохранить", on_click=self.on_save)
        self.menu_btn = ft.PopupMenuButton(icon=ft.Icons.ARROW_DROP_DOWN, icon_color="#E82127", tooltip="Выбрать сохранённые", items=[ft.PopupMenuItem(content="Нет сохранённых")])

        self.max_a_input = ft.TextField(label="Макс. А", value="40", width=76, border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value="10", width=76, border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True)

        left_inputs = ft.Column([self.token_input, self.vin_input], spacing=8, expand=True)
        mid_actions = ft.Column([self.save_btn, self.menu_btn], spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        right_params = ft.Column([self.max_a_input, self.delay_input], spacing=8)
        card1 = ft.Container(content=ft.Row([left_inputs, mid_actions, right_params], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER), bgcolor="#16181F", border_radius=12, padding=10)

        self.bat_bar = ft.ProgressBar(value=0.0, height=36, color="#22C55E", bgcolor="#252832", border_radius=8)
        self.bat_text = ft.Text("Батарея: — % (нажмите для кВт)", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)
        self.bat_box = ft.Container(content=ft.Stack([self.bat_bar, ft.Container(content=self.bat_text, alignment=ft.Alignment(0, 0), height=36)], height=36), on_click=self.toggle_bat_unit, border_radius=8)

        self.status_text = ft.Text("Статус: Защита отключена", size=14, weight=ft.FontWeight.BOLD, color="#9CA3AF")
        self.voltage_text = ft.Text("Напряжение: — В  •  Ток: — А", size=14, weight=ft.FontWeight.BOLD, color="#38BDF8")
        self.log_view = ft.ListView(expand=True, spacing=4, auto_scroll=True)

        self.toggle_btn = ft.Button(content="ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ", icon=ft.Icons.SHIELD, bgcolor="#E82127", color=ft.Colors.WHITE, height=46, width=360, on_click=self.toggle_service)
        self.chart_open_btn = ft.Button(content="ГРАФИК: Стандарт", icon=ft.Icons.SHOW_CHART, bgcolor="#252832", color="#F3F4F6", height=40, expand=True, on_click=self.open_chart_dialog)
        self.nosleep_btn = ft.Button(content="НЕ ЗАСЫПАТЬ: ВЫКЛ", icon=ft.Icons.BEDTIME_OFF, bgcolor="#252832", color="#9CA3AF", height=40, expand=True, on_click=self.toggle_nosleep)

        # Увеличенное окно графика (330 x 290)
        self.chart_w, self.chart_h = 330, 290
        self.chart_layers = ft.Stack(width=self.chart_w, height=self.chart_h)
        self.chart_info = ft.Text("Рисуйте пальцем (200–228 В → 5–40 А)", size=12, color="#9CA3AF")
        self.chart_name_input = ft.TextField(label="Имя графика", value="Стандарт", dense=True, expand=True, border_color="#2C2F38", focused_border_color="#E82127")
        self.charts_menu = ft.PopupMenuButton(icon=ft.Icons.FOLDER_OPEN, icon_color="#E82127", tooltip="Выбрать график", items=[])
        self.chart_gesture = ft.GestureDetector(
            content=ft.Container(content=self.chart_layers, width=self.chart_w, height=self.chart_h, bgcolor="#101218", border_radius=10, border=ft.Border.all(1, "#2C2F38")),
            on_pan_start=self.on_draw, on_pan_update=self.on_draw, on_tap_down=self.on_draw,
        )
        self.chart_dialog = ft.AlertDialog(
            inset_padding=ft.Padding.all(8),
            title=ft.Text("График тока от напряжения", size=16, weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Row([self.chart_name_input, self.charts_menu, ft.IconButton(icon=ft.Icons.SAVE, icon_color="#E82127", tooltip="Сохранить график", on_click=self.save_named_chart)], spacing=4),
                self.chart_info,
                self.chart_gesture,
            ], tight=True, spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            actions=[
                ft.TextButton("Сброс", on_click=self.reset_curve),
                ft.TextButton("Готово", on_click=self.close_chart_dialog),
            ],
        )

        card2 = ft.Container(content=ft.Column([self.bat_box, self.status_text, self.voltage_text, self.toggle_btn, ft.Row([self.chart_open_btn, self.nosleep_btn], spacing=6)], spacing=8), bgcolor="#16181F", border_radius=12, padding=10)

        self.page.add(header, card1, card2, ft.Text("ЖУРНАЛ РАБОТЫ", size=11, weight=ft.FontWeight.BOLD, color="#9CA3AF"), ft.Container(content=self.log_view, bgcolor="#16181F", border_radius=12, padding=10, expand=True))
        self.load_from_disk()
        self.refresh_charts_menu()
    def default_curve(self):
        c = {}
        for v in range(self.v_min, self.v_max + 1, self.v_step):
            if v <= 200: c[str(v)] = 5
            elif v <= 206: c[str(v)] = 10
            elif v == 208: c[str(v)] = 16
            else: c[str(v)] = min(40, 16 + (v - 208) * 2)
        return c

    def open_chart_dialog(self, e):
        self.render_chart()
        self.refresh_charts_menu()
        self.page.open(self.chart_dialog) if hasattr(self.page, "open") else setattr(self.chart_dialog, "open", True)
        if self.chart_dialog not in self.page.overlay:
            self.page.overlay.append(self.chart_dialog)
        self.chart_dialog.open = True
        self.page.update()

    def close_chart_dialog(self, e):
        self.chart_dialog.open = False
        self.save_to_disk(notify=False)
        self.page.update()

    def refresh_charts_menu(self):
        self.charts_menu.items = [
            ft.PopupMenuItem(content=name, on_click=lambda e, n=name: self.select_chart(n))
            for name in self.saved_charts.keys()
        ]

    def select_chart(self, name):
        if name in self.saved_charts:
            self.active_chart_name = name
            self.curve = dict(self.saved_charts[name])
            self.chart_name_input.value = name
            self.chart_open_btn.content = f"ГРАФИК: {name[:10]}"
            self.render_chart()
            self.save_to_disk(notify=False)
            self.add_log(f"Выбран график: {name}")
            self.page.update()

    def save_named_chart(self, e):
        name = self.chart_name_input.value.strip() or "Мой график"
        self.active_chart_name = name
        self.saved_charts[name] = dict(self.curve)
        self.chart_open_btn.content = f"ГРАФИК: {name[:10]}"
        self.refresh_charts_menu()
        self.save_to_disk(notify=False)
        self.chart_info.value = f"График «{name}» сохранён!"
        self.page.update()

    def reset_curve(self, e):
        self.curve = self.default_curve()
        self.render_chart()
        self.chart_info.value = "График сброшен (200–228 В → 5–40 А)"
        self.page.update()

    def get_target_amps_from_curve(self, v):
        v_clamped = max(self.v_min, min(self.v_max, int(v)))
        if str(v_clamped) in self.curve:
            return int(self.curve[str(v_clamped)])
        v_low = v_clamped - (v_clamped % self.v_step)
        v_high = min(self.v_max, v_low + self.v_step)
        a_low = int(self.curve.get(str(v_low), 10))
        a_high = int(self.curve.get(str(v_high), 16))
        return int(round((a_low + a_high) / 2))

    def on_draw(self, e):
        try:
            lx = e.local_position.x if hasattr(e, "local_position") else e.local_x
            ly = e.local_position.y if hasattr(e, "local_position") else e.local_y
            pad_l, pad_r, pad_t, pad_b = 26, 12, 10, 20
            usable_w = self.chart_w - pad_l - pad_r
            usable_h = self.chart_h - pad_t - pad_b
            x = max(0.0, min(float(usable_w), float(lx) - pad_l))
            y = max(0.0, min(float(usable_h), float(ly) - pad_t))
            raw_v = self.v_min + (x / usable_w) * (self.v_max - self.v_min)
            v = max(self.v_min, min(self.v_max, int(round(raw_v / self.v_step) * self.v_step)))
            a = max(self.a_min, min(self.a_max, int(round(self.a_max - (y / usable_h) * (self.a_max - self.a_min)))))
            self.curve[str(v)] = a
            self.chart_info.value = f"Выбрано: {v} В  →  {a} А"
            self.render_chart()
            self.page.update()
        except Exception:
            pass

    def render_chart(self):
        controls = []
        pad_l, pad_r, pad_t, pad_b = 26, 12, 10, 20
        usable_w = self.chart_w - pad_l - pad_r
        usable_h = self.chart_h - pad_t - pad_b
        v_labels = (200, 204, 208, 212, 216, 220, 224, 228)
        a_labels = (5, 10, 13, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40)

        # Вертикальные линии сетки (шаг 2В) и подписи 200, 204, 208, 212, 216, 220, 224, 228В
        for v in range(self.v_min, self.v_max + 1, self.v_step):
            px = pad_l + ((v - self.v_min) / (self.v_max - self.v_min)) * usable_w
            controls.append(ft.Container(left=px, top=pad_t, width=1, height=usable_h, bgcolor="#232734"))
            if v in v_labels:
                txt = f"{v}В" if v == 228 else str(v)
                controls.append(ft.Text(txt, left=px - 10, top=self.chart_h - 16, size=8, color="#9CA3AF"))

        # Горизонтальные линии сетки и подписи 5..40А
        for a in a_labels:
            py = pad_t + usable_h - ((a - self.a_min) / (self.a_max - self.a_min)) * usable_h
            controls.append(ft.Container(left=pad_l, top=py, width=usable_w, height=1, bgcolor="#1E222D"))
            controls.append(ft.Text(f"{a}А", left=2, top=py - 6, size=8, color="#9CA3AF"))

        # Красные точки кривой пользователя
        for v in range(self.v_min, self.v_max + 1, self.v_step):
            a = int(self.curve.get(str(v), 16))
            px = pad_l + ((v - self.v_min) / (self.v_max - self.v_min)) * usable_w
            py = pad_t + usable_h - ((a - self.a_min) / (self.a_max - self.a_min)) * usable_h
            controls.append(ft.Container(left=px - 4, top=py - 4, width=8, height=8, bgcolor="#E82127", border_radius=4))

        # Живая голубая точка текущей зарядки авто
        if self.live_v and self.live_a:
            lv = max(self.v_min, min(self.v_max, self.live_v))
            la = max(self.a_min, min(self.a_max, self.live_a))
            lx = pad_l + ((lv - self.v_min) / (self.v_max - self.v_min)) * usable_w
            ly = pad_t + usable_h - ((la - self.a_min) / (self.a_max - self.a_min)) * usable_h
            controls.append(ft.Container(left=lx - 6, top=ly - 6, width=12, height=12, bgcolor="#38BDF8", border_radius=6))

        self.chart_layers.controls = controls
    def exit_app(self, e):
        self.running = False
        self.apply_nosleep(False)
        try: self.page.window.close()
        except Exception: pass
        os._exit(0)

    def apply_nosleep(self, enable):
        self.no_sleep = enable
        try:
            self.page.window.prevent_close = enable
            if hasattr(self.page, "keep_screen_on"): self.page.keep_screen_on = enable
        except Exception: pass
        if enable:
            self.nosleep_btn.content, self.nosleep_btn.icon, self.nosleep_btn.bgcolor, self.nosleep_btn.color, self.page.bgcolor = "НЕ ЗАСЫПАТЬ: ВКЛ", ft.Icons.VISIBILITY, "#1E3A8A", "#93C5FD", "#050507"
        else:
            self.nosleep_btn.content, self.nosleep_btn.icon, self.nosleep_btn.bgcolor, self.nosleep_btn.color, self.page.bgcolor = "НЕ ЗАСЫПАТЬ: ВЫКЛ", ft.Icons.BEDTIME_OFF, "#252832", "#9CA3AF", "#0D0E12"

    def toggle_nosleep(self, e):
        self.apply_nosleep(not self.no_sleep)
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
                with open(self.db_file, "r", encoding="utf-8") as f: data = json.load(f)
                self.profiles = data.get("profiles", {})
                if data.get("saved_charts"): self.saved_charts = data["saved_charts"]
                if data.get("active_chart") and data["active_chart"] in self.saved_charts:
                    self.active_chart_name = data["active_chart"]
                    self.curve = dict(self.saved_charts[self.active_chart_name])
                    self.chart_name_input.value = self.active_chart_name
                    self.chart_open_btn.content = f"ГРАФИК: {self.active_chart_name[:10]}"
                self.refresh_menu()
                for k, fld in [("t", self.token_input), ("v", self.vin_input), ("ma", self.max_a_input), ("dl", self.delay_input)]:
                    if data.get(k): fld.value = data[k]
                self.page.update()
        except Exception: pass

    def save_to_disk(self, notify=False):
        try:
            t, v = self.token_input.value.strip(), self.vin_input.value.strip().upper()
            if t and v:
                self.profiles[v] = t
                self.refresh_menu()
            self.saved_charts[self.active_chart_name] = dict(self.curve)
            data = {"profiles": self.profiles, "saved_charts": self.saved_charts, "active_chart": self.active_chart_name, "t": t, "v": v, "ma": self.max_a_input.value.strip(), "dl": self.delay_input.value.strip()}
            os.makedirs(os.path.dirname(self.db_file), exist_ok=True)
            with open(self.db_file, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False)
            if notify: self.add_log(f"Сохранено ({len(self.profiles)} авто, {len(self.saved_charts)} графиков)")
            self.page.update()
        except Exception as ex:
            self.add_log(f"Ошибка записи: {str(ex)[:40]}")

    def on_save(self, e):
        self.save_to_disk(notify=True)

    def add_log(self, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_view.controls.append(ft.Text(f"[{now}] {msg}", size=11, font_family="monospace", color="#E5E7EB"))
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
            self.status_text.value, self.status_text.color = f"Статус: График «{self.active_chart_name}» ({delay}с)", "#22C55E"
            self.page.update()
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.toggle_btn.content, self.toggle_btn.icon, self.toggle_btn.bgcolor = "ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ", ft.Icons.SHIELD, "#E82127"
            self.status_text.value, self.status_text.color = "Статус: Защита отключена", "#9CA3AF"
            self.page.update()

    def worker_loop(self):
        token, vin = self.token_input.value.strip(), self.vin_input.value.strip().upper()
        max_a = int(self.max_a_input.value or 40)
        try: delay = max(3, int(self.delay_input.value))
        except ValueError: delay = 10
        host = "https://" + "api." + "tessie.com"
        s_url, c_url = f"{host}/{vin}/state", f"{host}/{vin}/command/set_charging_amps"
        hdr = {"Authorization": f"Bearer {token}", "Accept": "application/json", "Connection": "keep-alive"}
        session = requests.Session()

        while self.running:
            try:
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
                    self.live_v, self.live_a = None, None
                    self.voltage_text.value = f"Статус авто: {status}"
                    self.add_log(f"Ждем зарядку ({status})...")
                else:
                    v = int(st.get("charger_voltage", 0))
                    cur_a = int(st.get("charge_current_request", 5))
                    eff_max = min(max_a, int(st.get("charge_current_request_max", max_a)))
                    self.live_v, self.live_a = v, cur_a
                    self.voltage_text.value = f"Напряжение: {v} В  •  Ток: {cur_a} А"

                    raw_target = self.get_target_amps_from_curve(v)
                    target_a = max(5, min(eff_max, raw_target))

                    if cur_a != target_a:
                        session.post(c_url, headers=hdr, params={"amps": target_a}, timeout=10)
                        self.add_log(f"[{self.active_chart_name}] {v}В → {target_a}А (было {cur_a}А)")
                    else:
                        self.add_log(f"[{self.active_chart_name}] {v}В = {cur_a}А")

                if self.chart_dialog.open:
                    self.render_chart()
                self.page.update()
            except Exception as ex:
                session = requests.Session()
                self.add_log(f"Переподключение: {str(ex)[:40]}")
            for _ in range(delay):
                if not self.running: break
                time.sleep(1)

ft.run(TeslaBalancerApp)
