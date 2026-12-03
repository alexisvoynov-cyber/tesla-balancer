import threading
import time
import json
import os
import requests
from datetime import datetime
import flet as ft

class TeslaBalancerApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "Tesla Voltage Balancer"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.padding = 20
        self.running = False
        self.mode = "idle"  # idle, rising (рост до 208В), lowering (сброс до 210В)

        # Путь в постоянное хранилище Android (сохраняется между запусками)
        storage_dir = os.environ.get("FLET_APP_STORAGE_DATA", ".")
        self.config_path = os.path.join(storage_dir, "tesla_profiles.json")
        self.config = self.load_config()

        last_vin = self.config.get("last_vin", "")
        profiles = self.config.get("profiles", {})
        last_token = profiles.get(last_vin, "")

        self.token_input = ft.TextField(
            label="Tessie Access Token",
            password=True,
            can_reveal_password=True,
            value=last_token,
            expand=True
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
            value=last_vin,
            expand=True
        )

        # Кнопка выбора ранее сохранённых VIN и Token
        self.saved_menu = ft.PopupMenuButton(
            icon=ft.Icons.ARROW_DROP_DOWN,
            tooltip="Выбрать сохранённый VIN / Token",
            items=self.build_profile_menu_items()
        )

        self.min_v_input = ft.TextField(label="Мин. В", value=self.config.get("min_v", "208"), expand=True)
        self.max_v_input = ft.TextField(label="Макс. В", value=self.config.get("max_v", "210"), expand=True)
        self.max_a_input = ft.TextField(label="Макс. А", value=self.config.get("max_a", "32"), expand=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value=self.config.get("delay", "10"), expand=True)

        # Статус-бар аккумулятора с вписанными процентом, временем, напряжением и током
        self.battery_bar = ft.ProgressBar(
            value=0.0,
            height=42,
            color=ft.Colors.GREEN_600,
            bgcolor=ft.Colors.GREY_800,
            border_radius=8
        )
        self.battery_text = ft.Text(
            "Батарея: — % | Ост: — | — В • — А",
            size=13,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.WHITE
        )
        self.battery_stack = ft.Stack(
            controls=[
                self.battery_bar,
                ft.Container(
                    content=self.battery_text,
                    alignment=ft.Alignment(0, 0),
                    height=42
                )
            ],
            height=42
        )

        self.status_text = ft.Text("Статус: Остановлено", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.RED_400)
        
        self.log_view = ft.ListView(expand=True, spacing=5, auto_scroll=True)
        
        self.toggle_btn = ft.Button(
            content="ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ",
            icon=ft.Icons.PLAY_ARROW,
            bgcolor=ft.Colors.GREEN_700,
            color=ft.Colors.WHITE,
            height=50,
            width=350,
            on_click=self.toggle_service
        )

        self.page.add(
            ft.Text("Tesla Балансировщик (S24)", size=22, weight=ft.FontWeight.BOLD),
            self.token_input,
            ft.Row([self.vin_input, self.saved_menu], spacing=4),
            ft.Row([self.min_v_input, self.max_v_input, self.max_a_input, self.delay_input], spacing=8),
            ft.Divider(),
            self.battery_stack,
            self.status_text,
            self.toggle_btn,
            ft.Text("Журнал работы:", size=14, color=ft.Colors.GREY_400),
            ft.Container(content=self.log_view, bgcolor=ft.Colors.GREY_900, border_radius=8, padding=10, expand=True)
        )

    def load_config(self):
        try:
            if os.path.exists(self.config_path):
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {"last_vin": "", "profiles": {}, "min_v": "208", "max_v": "210", "max_a": "32", "delay": "10"}

    def save_config(self):
        try:
            vin = self.vin_input.value.strip().upper()
            token = self.token_input.value.strip()
            profiles = self.config.get("profiles", {})
            if vin and token:
                profiles[vin] = token
            self.config = {
                "last_vin": vin,
                "profiles": profiles,
                "min_v": self.min_v_input.value.strip() or "208",
                "max_v": self.max_v_input.value.strip() or "210",
                "max_a": self.max_a_input.value.strip() or "32",
                "delay": self.delay_input.value.strip() or "10",
            }
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False)
            self.saved_menu.items = self.build_profile_menu_items()
        except Exception:
            pass

    def build_profile_menu_items(self):
        profiles = self.config.get("profiles", {})
        if not profiles:
            return [ft.PopupMenuItem(content="Нет сохранённых авто")]
        items = []
        for saved_vin, saved_token in profiles.items():
            short_tok = saved_token[:6] + "..." if len(saved_token) > 6 else "***"
            items.append(
                ft.PopupMenuItem(
                    content=f"{saved_vin} ({short_tok})",
                    on_click=lambda e, v=saved_vin, t=saved_token: self.select_profile(v, t)
                )
            )
        return items

    def select_profile(self, vin, token):
        self.vin_input.value = vin
        self.token_input.value = token
        self.add_log(f"Выбран сохранённый профиль: {vin}")
        self.page.update()

    def format_time(self, hours_float):
        if not hours_float or hours_float <= 0:
            return "—"
        mins = int(round(hours_float * 60))
        h = mins // 60
        m = mins % 60
        return f"{h}ч {m}м" if h > 0 else f"{m}м"

    def update_battery_bar(self, level, time_hours, voltage, amps, status):
        pct = max(0, min(100, int(level or 0)))
        self.battery_bar.value = pct / 100.0
        
        if pct <= 15:
            self.battery_bar.color = ft.Colors.RED_600
        elif pct <= 30:
            self.battery_bar.color = ft.Colors.AMBER_700
        else:
            self.battery_bar.color = ft.Colors.GREEN_600

        if status == "Charging":
            t_str = self.format_time(time_hours)
            self.battery_text.value = f"{pct}% | Ост: {t_str} | {voltage}В • {amps}А"
        else:
            self.battery_text.value = f"{pct}% | {status} | — В • — А"

    def add_log(self, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_view.controls.append(ft.Text(f"[{now}] {msg}", size=13, font_family="monospace"))
        if len(self.log_view.controls) > 100:
            self.log_view.controls.pop(0)
        self.page.update()

    def toggle_service(self, e):
        if not self.running:
            if not self.token_input.value or not self.vin_input.value:
                self.add_log("Ошибка: заполните Token и VIN!")
                return
            
            try:
                delay_sec = max(3, int(self.delay_input.value))
            except ValueError:
                delay_sec = 10
                self.delay_input.value = "10"

            self.save_config()
            self.running = True
            self.mode = "idle"
            self.toggle_btn.content = "ОСТАНОВИТЬ"
            self.toggle_btn.icon = ft.Icons.STOP
            self.toggle_btn.bgcolor = ft.Colors.RED_700
            self.status_text.value = f"Статус: Работает (шаг {delay_sec}с)"
            self.status_text.color = ft.Colors.GREEN_400
            self.page.update()
            
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.mode = "idle"
            self.toggle_btn.content = "ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ"
            self.toggle_btn.icon = ft.Icons.PLAY_ARROW
            self.toggle_btn.bgcolor = ft.Colors.GREEN_700
            self.status_text.value = "Статус: Остановлено"
            self.status_text.color = ft.Colors.RED_400
            self.page.update()

    def worker_loop(self):
        token = self.token_input.value.strip()
        vin = self.vin_input.value.strip().upper()
        low_v = int(self.min_v_input.value)   # 208 В
        high_v = int(self.max_v_input.value)  # 210 В
        max_a_limit = int(self.max_a_input.value)
        
        try:
            delay_sec = max(3, int(self.delay_input.value))
        except ValueError:
            delay_sec = 10
        
        host = "https://" + "api." + "tessie.com"
        state_url = f"{host}/{vin}/state"
        cmd_url = f"{host}/{vin}/command/set_charging_amps"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        while self.running:
            try:
                res = requests.get(state_url, headers=headers, timeout=10)
                res.raise_for_status()
                state = res.json().get("charge_state", {})
                status = state.get("charging_state", "Unknown")
                bat_level = state.get("battery_level", 0)
                time_left = state.get("time_to_full_charge", 0)

                if status != "Charging":
                    self.mode = "idle"
                    self.update_battery_bar(bat_level, time_left, 0, 0, status)
                    self.add_log(f"Ждем зарядку (сейчас: {status})...")
                else:
                    v = state.get("charger_voltage", 0)
                    cur_a = state.get("charge_current_request", 5)
                    car_max = state.get("charge_current_request_max", max_a_limit)
