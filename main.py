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
        self.page.title = "Tesla Charge Guard"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.bgcolor = "#0D0E12"
        self.page.padding = 18
        self.running = False
        self.mode = "idle"

        # Постоянное хранилище Android для сохранения Token и VIN
        storage_dir = os.environ.get("FLET_APP_STORAGE_DATA", ".")
        self.config_path = os.path.join(storage_dir, "tesla_profiles.json")
        self.config = self.load_config()

        last_vin = self.config.get("last_vin", "")
        profiles = self.config.get("profiles", {})
        last_token = profiles.get(last_vin, "")

        # Фирменная шапка в стиле Tesla с эмблемой T
        tesla_emblem = ft.Container(
            content=ft.Text("T", size=24, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE),
            width=44,
            height=44,
            bgcolor="#E82127",
            border_radius=12,
            alignment=ft.Alignment(0, 0),
        )
        header = ft.Row(
            controls=[
                tesla_emblem,
                ft.Column(
                    controls=[
                        ft.Text("T E S L A", size=19, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                        ft.Text("ЗАЩИТА ЗАРЯДКИ ПО НАПРЯЖЕНИЮ", size=11, color="#E82127", weight=ft.FontWeight.BOLD),
                    ],
                    spacing=1,
                ),
            ],
            spacing=12,
        )

        self.token_input = ft.TextField(
            label="Tessie Access Token",
            password=True,
            can_reveal_password=True,
            value=last_token,
            border_color="#2C2F38",
            focused_border_color="#E82127",
            bgcolor="#16181F",
            dense=True,
            expand=True,
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
            value=last_vin,
            border_color="#2C2F38",
            focused_border_color="#E82127",
            bgcolor="#16181F",
            dense=True,
            expand=True,
        )
        self.saved_menu = ft.PopupMenuButton(
            icon=ft.Icons.ARROW_DROP_DOWN,
            icon_color="#E82127",
            tooltip="Выбрать сохранённый VIN / Token",
            items=self.build_profile_menu_items(),
        )

        # Настройки порогов и шага (по умолчанию 20 секунд)
        self.min_v_input = ft.TextField(label="Мин. В", value=self.config.get("min_v", "208"), border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.max_v_input = ft.TextField(label="Макс. В", value=self.config.get("max_v", "210"), border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.max_a_input = ft.TextField(label="Макс. А", value=self.config.get("max_a", "32"), border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value=self.config.get("delay", "20"), border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)

        # Статус-бар аккумулятора с вписанными процентом, временем, напряжением и током
        self.battery_bar = ft.ProgressBar(
            value=0.0,
            height=44,
            color="#22C55E",
            bgcolor="#1E2028",
            border_radius=10,
        )
        self.battery_text = ft.Text(
            "Батарея: — %  |  Ост: —  |  — В • — А",
            size=13,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.WHITE,
        )
        self.battery_stack = ft.Stack(
            controls=[
                self.battery_bar,
                ft.Container(
                    content=self.battery_text,
                    alignment=ft.Alignment(0, 0),
                    height=44,
                ),
            ],
            height=44,
        )

        self.status_text = ft.Text("Статус: Защита отключена", size=14, weight=ft.FontWeight.BOLD, color="#9CA3AF")

        self.toggle_btn = ft.Button(
            content="ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ",
            icon=ft.Icons.SHIELD,
            bgcolor="#E82127",
            color=ft.Colors.WHITE,
            height=50,
            width=360,
            on_click=self.toggle_service,
        )

        self.log_view = ft.ListView(expand=True, spacing=4, auto_scroll=True)

        # Карточка настроек
        settings_card = ft.Container(
            content=ft.Column(
                controls=[
                    self.token_input,
                    ft.Row([self.vin_input, self.saved_menu], spacing=4),
                    ft.Row([self.min_v_input, self.max_v_input, self.max_a_input, self.delay_input], spacing=8),
                ],
                spacing=10,
            ),
            bgcolor="#16181F",
            border_radius=14,
            padding=12,
        )

        # Карточка телеметрии и кнопки
        control_card = ft.Container(
            content=ft.Column(
                controls=[
                    self.battery_stack,
                    self.status_text,
                    self.toggle_btn,
                ],
                spacing=10,
            ),
            bgcolor="#16181F",
            border_radius=14,
            padding=12,
        )

        self.page.add(
            header,
            settings_card,
            control_card,
            ft.Text("ЖУРНАЛ ТЕЛЕМЕТРИИ", size=11, weight=ft.FontWeight.BOLD, color="#9CA3AF"),
            ft.Container(content=self.log_view, bgcolor="#16181F", border_radius=14, padding=10, expand=True),
        )

    def load_config(self):
        try:
            if os.path.exists(self.config_path):
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {"last_vin": "", "profiles": {}, "min_v": "208", "max_v": "210", "max_a": "32", "delay": "20"}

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
                "delay": self.delay_input.value.strip() or "20",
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
                    on_click=lambda e, v=saved_vin, t=saved_token: self.select_profile(v, t),
                )
            )
        return items

    def select_profile(self, vin, token):
        self.vin_input.value = vin
        self.token_input.value = token
        self.add_log(f"Загружен профиль: {vin}")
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
            self.battery_bar.color = "#E82127"
        elif pct <= 30:
            self.battery_bar.color = "#F59E0B"
        else:
            self.battery_bar.color = "#22C55E"

        if status == "Charging":
            t_str = self.format_time(time_hours)
            self.battery_text.value = f"{pct}%  |  Ост: {t_str}  |  {voltage}В • {amps}А"
        else:
            self.battery_text.value = f"{pct}%  |  {status}  |  — В • — А"

    def add_log(self, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_view.controls.append(ft.Text(f"[{now}] {msg}", size=12, font_family="monospace", color="#E5E7EB"))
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
            self.toggle_btn.content = "ОТКЛЮЧИТЬ ЗАЩИТУ"
            self.toggle_btn.icon = ft.Icons.STOP
            self.toggle_btn.bgcolor = "#374151"
            self.status_text.value = f"Статус: Защита активна (шаг {delay_sec}с)"
            self.status_text.color = "#22C55E"
            self.page.update()
