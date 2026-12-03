import threading
import time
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

        self.token_input = ft.TextField(
            label="Tessie Access Token",
            password=True,
            can_reveal_password=True,
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
        )
        self.min_v_input = ft.TextField(label="Мин. В", value="208", expand=True)
        self.max_v_input = ft.TextField(label="Макс. В", value="210", expand=True)
        self.max_a_input = ft.TextField(label="Макс. А", value="32", expand=True)
        self.delay_input = ft.TextField(label="Шаг (с)", value="10", expand=True)

        # Статус-бар аккумулятора с вписанными данными
        self.battery_bar = ft.ProgressBar(
            value=0.0,
            height=42,
            color=ft.Colors.GREEN_600,
            bgcolor=ft.Colors.GREY_800,
            border_radius=8
        )
        self.battery_text = ft.Text(
            "Батарея: — % | Осталось: — | — В • — А",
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
            content="ЗАПУСТИТЬ БАЛАНСИРОВКУ",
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
            self.vin_input,
            ft.Row([self.min_v_input, self.max_v_input, self.max_a_input, self.delay_input], spacing=8),
            ft.Divider(),
            self.battery_stack,
            self.status_text,
            self.toggle_btn,
            ft.Text("Журнал работы:", size=14, color=ft.Colors.GREY_400),
            ft.Container(content=self.log_view, bgcolor=ft.Colors.GREY_900, border_radius=8, padding=10, expand=True)
        )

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
            self.toggle_btn.content = "ЗАПУСТИТЬ БАЛАНСИРОВКУ"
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
                    eff_max = min(max_a_limit, car_max)

                    self.update_battery_bar(bat_level, time_left, v, cur_a, status)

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
                            self.add_log(f"Макс. ток {eff_max}А, напряжение {v}В")

                    else:
                        self.add_log(f"Удержание: {v}В, ток {cur_a}А")

                self.page.update()
            except Exception as ex:
                self.add_log(f"Сбой: {str(ex)[:60]}")

            for _ in range(delay_sec):
                if not self.running:
                    break
                time.sleep(1)

ft.run(TeslaBalancerApp)
