import threading
import time
import requests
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

        # Фирменный логотип Tesla в шапке
        tesla_logo = ft.Container(
            content=ft.Text("T", size=26, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE),
            width=46,
            height=46,
            bgcolor="#E82127",
            border_radius=12,
            alignment=ft.Alignment(0, 0),
        )
        header = ft.Row(
            controls=[
                tesla_logo,
                ft.Column(
                    controls=[
                        ft.Text("T E S L A", size=20, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                        ft.Text("ЗАЩИТА ЗАРЯДКИ ПО ТОКУ", size=11, weight=ft.FontWeight.BOLD, color="#E82127"),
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
            border_color="#2C2F38",
            focused_border_color="#E82127",
            bgcolor="#16181F",
            dense=True,
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
            border_color="#2C2F38",
            focused_border_color="#E82127",
            bgcolor="#16181F",
            dense=True,
            expand=True,
        )

        # Кнопка явного сохранения Token, VIN и настроек
        self.save_btn = ft.IconButton(
            icon=ft.Icons.SAVE,
            icon_color="#E82127",
            tooltip="Сохранить настройки",
            on_click=self.on_save_click,
        )

        self.min_v_input = ft.TextField(label="Мин. В", value="208", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.start_a_input = ft.TextField(label="Старт А", value="13", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.max_a_input = ft.TextField(label="Макс. А", value="32", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value="10", border_color="#2C2F38", focused_border_color="#E82127", bgcolor="#16181F", dense=True, expand=True)

        self.status_text = ft.Text("Статус: Защита отключена", size=16, weight=ft.FontWeight.BOLD, color="#9CA3AF")
        self.voltage_text = ft.Text("Напряжение: — В  •  Ток: — А", size=15, weight=ft.FontWeight.BOLD, color="#38BDF8")
        
        self.log_view = ft.ListView(expand=True, spacing=4, auto_scroll=True)
        
        self.toggle_btn = ft.Button(
            content="ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ",
            icon=ft.Icons.SHIELD,
            bgcolor="#E82127",
            color=ft.Colors.WHITE,
            height=50,
            width=360,
            on_click=self.toggle_service,
        )

        # Карточка настроек
        settings_card = ft.Container(
            content=ft.Column(
                controls=[
                    self.token_input,
                    ft.Row([self.vin_input, self.save_btn], spacing=4),
                    ft.Row([self.min_v_input, self.start_a_input, self.max_a_input, self.delay_input], spacing=6),
                ],
                spacing=10,
            ),
            bgcolor="#16181F",
            border_radius=14,
            padding=12,
        )

        # Карточка управления и статуса
        control_card = ft.Container(
            content=ft.Column(
                controls=[
                    self.status_text,
                    self.voltage_text,
                    self.toggle_btn,
                ],
                spacing=8,
            ),
            bgcolor="#16181F",
            border_radius=14,
            padding=12,
        )

        self.page.add(
            header,
            settings_card,
            control_card,
            ft.Text("ЖУРНАЛ РАБОТЫ", size=11, weight=ft.FontWeight.BOLD, color="#9CA3AF"),
            ft.Container(content=self.log_view, bgcolor="#16181F", border_radius=14, padding=10, expand=True),
        )

        self.page.run_task(self.load_saved_data)

    async def load_saved_data(self):
        try:
            saved_token = await self.page.shared_preferences.get("tesla_token")
            saved_vin = await self.page.shared_preferences.get("tesla_vin")
            saved_min_v = await self.page.shared_preferences.get("tesla_min_v")
            saved_start_a = await self.page.shared_preferences.get("tesla_start_a")
            saved_max_a = await self.page.shared_preferences.get("tesla_max_a")
            saved_delay = await self.page.shared_preferences.get("tesla_delay")

            if saved_token:
                self.token_input.value = saved_token
            if saved_vin:
                self.vin_input.value = saved_vin
            if saved_min_v:
                self.min_v_input.value = saved_min_v
            if saved_start_a:
                self.start_a_input.value = saved_start_a
            if saved_max_a:
                self.max_a_input.value = saved_max_a
            if saved_delay:
                self.delay_input.value = saved_delay
            self.page.update()
        except Exception:
            pass

    async def save_data_async(self):
        try:
            await self.page.shared_preferences.set("tesla_token", self.token_input.value.strip())
            await self.page.shared_preferences.set("tesla_vin", self.vin_input.value.strip().upper())
            await self.page.shared_preferences.set("tesla_min_v", self.min_v_input.value.strip())
            await self.page.shared_preferences.set("tesla_start_a", self.start_a_input.value.strip())
            await self.page.shared_preferences.set("tesla_max_a", self.max_a_input.value.strip())
            await self.page.shared_preferences.set("tesla_delay", self.delay_input.value.strip())
        except Exception:
            pass

    def on_save_click(self, e):
        self.page.run_task(self.save_data_async)
        self.add_log("Настройки, Token и VIN сохранены!")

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
                delay_sec = 10
                self.delay_input.value = "10"

            self.page.run_task(self.save_data_async)

            self.running = True
            self.init_13a_done = False
            self.toggle_btn.content = "ОТКЛЮЧИТЬ ЗАЩИТУ"
            self.toggle_btn.icon = ft.Icons.STOP
            self.toggle_btn.bgcolor = "#374151"
            self.status_text.value = f"Статус: Защита активна (шаг {delay_sec}с)"
            self.status_text.color = "#22C55E"
            self.page.update()
            
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.init_13a_done = False
            self.toggle_btn.content = "ВКЛЮЧИТЬ ЗАЩИТУ ПО ТОКУ"
            self.toggle_btn.icon = ft.Icons.SHIELD
            self.toggle_btn.bgcolor = "#E82127"
            self.status_text.value = "Статус: Защита отключена"
            self.status_text.color = "#9CA3AF"
            self.page.update()

    def worker_loop(self):
        token = self.token_input.value.strip()
        vin = self.vin_input.value.strip().upper()
        target_min_v = int(self.min_v_input.value)
        start_amps = int(self.start_a_input.value)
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
                status = state.get("charging_state")

                if status != "Charging":
                    self.init_13a_done = False
                    self.voltage_text.value = f"Статус авто: {status}"
                    self.add_log(f"Ждем зарядку (сейчас: {status})...")
                else:
                    v = state.get("charger_voltage", 0)
                    cur_a = state.get("charge_current_request", 5)
                    car_max = state.get("charge_current_request_max", max_a_limit)
                    eff_max = min(max_a_limit, car_max)

                    self.voltage_text.value = f"Напряжение: {v} В  •  Ток: {cur_a} А"

                    if not self.init_13a_done:
                        init_a = min(start_amps, eff_max)
                        if cur_a != init_a:
                            requests.post(cmd_url, headers=headers, params={"amps": init_a}, timeout=10)
