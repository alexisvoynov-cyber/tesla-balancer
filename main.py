import threading
import time
import json
import os
import requests
from datetime import datetime
import flet as ft

CONFIG_FILE = "tesla_config.json"

class TeslaBalancerApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "Tesla Voltage Balancer"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.padding = 16
        self.running = False
        self.mode = "idle"

        saved = self.load_config()

        self.token_input = ft.TextField(
            label="Tessie Access Token",
            password=True,
            can_reveal_password=True,
            value=saved.get("token", ""),
            dense=True
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
            value=saved.get("vin", ""),
            dense=True
        )
        self.min_v_input = ft.TextField(label="Мин. В", value=saved.get("min_v", "208"), expand=True, dense=True)
        self.max_v_input = ft.TextField(label="Макс. В", value=saved.get("max_v", "210"), expand=True, dense=True)
        self.max_a_input = ft.TextField(label="Макс. А", value=saved.get("max_a", "32"), expand=True, dense=True)
        self.delay_input = ft.TextField(label="Пауза (с)", value=saved.get("delay", "20"), expand=True, dense=True)

        # Визуальный статус-бар аккумулятора
        self.battery_bar = ft.ProgressBar(
            value=0.0,
            height=34,
            color=ft.Colors.GREEN_600,
            bgcolor=ft.Colors.GREY_800,
            border_radius=8
        )
        self.battery_overlay_text = ft.Text(
            "Батарея: — %   |   Осталось: —",
            size=14,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.WHITE
        )
        self.battery_stack = ft.Stack(
            controls=[
                self.battery_bar,
                ft.Container(
                    content=self.battery_overlay_text,
                    alignment=ft.Alignment(0, 0),
                    height=34
                )
            ],
            height=34
        )

        self.voltage_text = ft.Text(
            "Напряжение: — В   |   Ток: — А",
            size=17,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.CYAN_300
        )
        self.status_text = ft.Text("Статус: Остановлено", size=14, color=ft.Colors.RED_400)
        
        self.log_view = ft.ListView(expand=True, spacing=4, auto_scroll=True)
        
        self.toggle_btn = ft.Button(
            content="ЗАПУСТИТЬ БАЛАНСИРОВКУ",
            icon=ft.Icons.PLAY_ARROW,
            bgcolor=ft.Colors.GREEN_700,
            color=ft.Colors.WHITE,
            height=48,
            width=360,
            on_click=self.toggle_service
        )

        self.page.add(
            ft.Text("Tesla Балансировщик (S24)", size=20, weight=ft.FontWeight.BOLD),
            self.token_input,
            self.vin_input,
            ft.Row(
                [self.min_v_input, self.max_v_input, self.max_a_input, self.delay_input],
                spacing=8
            ),
            ft.Divider(height=8),
            self.battery_stack,
            self.voltage_text,
            self.status_text,
            self.toggle_btn,
            ft.Text("Журнал работы:", size=13, color=ft.Colors.GREY_400),
            ft.Container(content=self.log_view, bgcolor=ft.Colors.GREY_900, border_radius=8, padding=10, expand=True)
        )

    def format_time_left(self, hours_float):
        if not hours_float or hours_float <= 0:
            return "—"
        total_minutes = int(round(hours_float * 60))
        h = total_minutes // 60
        m = total_minutes % 60
        if h > 0:
            return f"{h}ч {m}м"
        return f"{m}м"

    def update_battery_ui(self, level, time_hours, status):
        pct = max(0, min(100, int(level or 0)))
        self.battery_bar.value = pct / 100.0
        
        if pct <= 15:
            self.battery_bar.color = ft.Colors.RED_600
        elif pct <= 30:
            self.battery_bar.color = ft.Colors.AMBER_700
        else:
            self.battery_bar.color = ft.Colors.GREEN_600

        if status == "Charging":
            time_str = self.format_time_left(time_hours)
            self.battery_overlay_text.value = f"Заряд: {pct}%   |   Осталось: {time_str}"
        else:
            self.battery_overlay_text.value = f"Заряд: {pct}%   |   {status}"

    def load_config(self):
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, "r") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def save_config(self):
        try:
            data = {
                "token": self.token_input.value.strip(),
                "vin": self.vin_input.value.strip().upper(),
                "min_v": self.min_v_input.value.strip(),
                "max_v": self.max_v_input.value.strip(),
                "max_a": self.max_a_input.value.strip(),
                "delay": self.delay_input.value.strip(),
            }
            with open(CONFIG_FILE, "w") as f:
                json.dump(data, f)
        except Exception:
            pass

    def add_log(self, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_view.controls.append(ft.Text(f"[{now}] {msg}", size=12, font_family="monospace"))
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
                delay_sec = 20
                self.delay_input.value = "20"

            self.save_config()
            self.running = True
            self.mode = "idle"
            self.toggle_btn.content = "ОСТАНОВИТЬ"
            self.toggle_btn.icon = ft.Icons.STOP
            self.toggle_btn.bgcolor = ft.Colors.RED_700
            self.status_text.value = f"Статус: Работает (пауза {delay_sec}с)"
            self.status_text.color = ft.Colors.GREEN_400
            self.page.update()
            
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.mode = "idle"
            self.toggle_btn.content = "ЗАПУСТИТЬ БАЛАНСИРОВКУ"
            self.toggle_btn.icon = ft.Icons.PLAY_ARROW
            self.toggle_btn.bgcolor = ft.Colors.GREEN_700
            self.status_text.value = "Статус: Остановлено"
            self.status_text.color = ft.Colors.RED_400
            self.page.update()

    def worker_loop(self):
        token = self.token_input.value.strip()
        vin = self.vin_input.value.strip().upper()
        low_v = int(self.min_v_input.value)
        high_v = int(self.max_v_input.value)
        max_a_limit = int(self.max_a_input.value)
        
        try:
            delay_sec = max(3, int(self.delay_input.value))
        except ValueError:
            delay_sec = 20
        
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

                self.update_battery_ui(bat_level, time_left, status)

                if status != "Charging":
                    self.mode = "idle"
                    self.voltage_text.value = "Напряжение: — В   |   Ток: — А"
                    self.add_log(f"Ждем зарядку (сейчас: {status})...")
                else:
                    v = state.get("charger_voltage", 0)
                    cur_a = state.get("charge_current_request", 5)
                    car_max = state.get("charge_current_request_max", max_a_limit)
                    eff_max = min(max_a_limit, car_max)
                    kw = round((v * cur_a) / 1000, 1)

                    self.voltage_text.value = f"{v} В   •   {cur_a} А   ({kw} кВт)"

                    if v < low_v:
                        self.mode = "lowering"
                    elif v >= high_v and self.mode != "lowering":
                        self.mode = "rising"

                    if self.mode == "lowering":
                        if v >= high_v:
                            self.mode = "idle"
                            self.add_log(f"Цель {high_v}В достигнута ({v}В). Держим {cur_a}А")
                        elif cur_a > 5:
                            new_a = cur_a - 1
                            requests.post(cmd_url, headers=headers, params={"amps": new_a}, timeout=10)
                            self.add_log(f"{v}В < {high_v}В (сброс) -> Ток -1А ({new_a}А)")
                        else:
                            self.add_log(f"Мин. ток 5А, напряжение {v}В")

                    elif self.mode == "rising":
                        if v <= low_v:
                            self.mode = "idle"
                            self.add_log(f"Достигнут порог {low_v}В ({v}В). Держим {cur_a}А")
                        elif cur_a < eff_max:
                            new_a = cur_a + 1
                            requests.post(cmd_url, headers=headers, params={"amps": new_a}, timeout=10)
                            self.add_log(f"{v}В > {low_v}В (рост) -> Ток +1А ({new_a}А)")
                        else:
                            self.mode = "idle"
