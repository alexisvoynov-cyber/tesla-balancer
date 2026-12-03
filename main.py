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

        # Поля ввода (сохраняются в память телефона)
        self.token_input = ft.TextField(
            label="Tessie Access Token",
            password=True,
            can_reveal_password=True,
            value=self.page.client_storage.get("token") or ""
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
            value=self.page.client_storage.get("vin") or ""
        )
        self.min_v_input = ft.TextField(label="Мин. В (<)", value="207", width=100)
        self.max_v_input = ft.TextField(label="Макс. В (>)", value="211", width=100)
        self.max_a_input = ft.TextField(label="Макс. ток (А)", value="32", width=110)

        self.status_text = ft.Text("Статус: Остановлено", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.RED_400)
        self.voltage_text = ft.Text("Напряжение: — В | Ток: — А", size=16)
        
        self.log_view = ft.ListView(expand=True, spacing=5, auto_scroll=True)
        
        self.toggle_btn = ft.ElevatedButton(
            text="ЗАПУСТИТЬ БАЛАНСИРОВКУ",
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
            ft.Row([self.min_v_input, self.max_v_input, self.max_a_input], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(),
            self.status_text,
            self.voltage_text,
            self.toggle_btn,
            ft.Text("Журнал работы:", size=14, color=ft.Colors.GREY_400),
            ft.Container(content=self.log_view, border=ft.border.all(1, ft.Colors.GREY_800), border_radius=8, padding=10, expand=True)
        )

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
            # Сохраняем данные на S24
            self.page.client_storage.set("token", self.token_input.value.strip())
            self.page.client_storage.set("vin", self.vin_input.value.strip())
            
            self.running = True
            self.toggle_btn.text = "ОСТАНОВИТЬ"
            self.toggle_btn.icon = ft.Icons.STOP
            self.toggle_btn.bgcolor = ft.Colors.RED_700
            self.status_text.value = "Статус: Работает (пауза 10с)"
            self.status_text.color = ft.Colors.GREEN_400
            self.page.update()
            
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.toggle_btn.text = "ЗАПУСТИТЬ БАЛАНСИРОВКУ"
            self.toggle_btn.icon = ft.Icons.PLAY_ARROW
            self.toggle_btn.bgcolor = ft.Colors.GREEN_700
            self.status_text.value = "Статус: Остановлено"
            self.status_text.color = ft.Colors.RED_400
            self.page.update()

    def worker_loop(self):
        token = self.token_input.value.strip()
        vin = self.vin_input.value.strip()
        min_v = int(self.min_v_input.value)
        max_v = int(self.max_v_input.value)
        max_a_limit = int(self.max_a_input.value)
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        while self.running:
            try:
                res = requests.get(f"https://tessie.com{vin}/state", headers=headers, timeout=10)
                res.raise_for_status()
                state = res.json().get("charge_state", {})
                status = state.get("charging_state")

                if status != "Charging":
                    self.voltage_text.value = f"Статус авто: {status}"
                    self.add_log(f"Ждем зарядку (сейчас: {status})...")
                else:
                    v = state.get("charger_voltage", 0)
                    cur_a = state.get("charge_current_request", 5)
                    car_max = state.get("charge_current_request_max", max_a_limit)
                    eff_max = min(max_a_limit, car_max)

                    self.voltage_text.value = f"Напряжение: {v} В | Ток: {cur_a} А"

                    if v > max_v and cur_a < eff_max:
                        new_a = cur_a + 1
                        requests.post(f"https://tessie.com{vin}/command/set_charging_amps", headers=headers, params={"amps": new_a}, timeout=10)
                        self.add_log(f"{v}В > {max_v}В -> Ток +1А ({new_a}А)")
                    elif v < min_v and cur_a > 5:
                        new_a = cur_a - 1
                        requests.post(f"https://tessie.com{vin}/command/set_charging_amps", headers=headers, params={"amps": new_a}, timeout=10)
                        self.add_log(f"{v}В < {min_v}В -> Ток -1А ({new_a}А)")
                    else:
                        self.add_log(f"Норма: {v}В, ток {cur_a}А")
                self.page.update()
            except Exception as ex:
                self.add_log(f"Сбой: {str(ex)[:40]}")

            # Пауза 10 секунд с проверкой кнопки стоп каждую секунду
            for _ in range(10):
                if not self.running:
                    break
                time.sleep(1)

ft.app(target=TeslaBalancerApp)
