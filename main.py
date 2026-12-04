import threading
import time
import json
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
        self.init_13a_done = False

        self.token_input = ft.TextField(
            label="Tessie Access Token",
            password=True,
            can_reveal_password=True,
        )
        self.vin_input = ft.TextField(
            label="VIN автомобиля",
        )
        self.min_v_input = ft.TextField(label="Мин. В (≥)", value="208", width=100)
        self.start_a_input = ft.TextField(label="Старт (А)", value="13", width=100)
        self.max_a_input = ft.TextField(label="Макс. ток (А)", value="32", width=110)

        self.status_text = ft.Text("Статус: Остановлено", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.RED_400)
        self.voltage_text = ft.Text("Напряжение: — В | Ток: — А", size=16)
        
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
            ft.Row([self.min_v_input, self.start_a_input, self.max_a_input], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(),
            self.status_text,
            self.voltage_text,
            self.toggle_btn,
            ft.Text("Журнал работы (интервал 10с):", size=14, color=ft.Colors.GREY_400),
            ft.Container(content=self.log_view, bgcolor=ft.Colors.GREY_900, border_radius=8, padding=10, expand=True)
        )

        self.load_saved_data()

    def load_saved_data(self):
        try:
            with open("/data/user/0/com.flet.tesla_balancer/files/cfg.json", "r") as f:
                data = json.load(f)
                self.token_input.value = data.get("token", "")
                self.vin_input.value = data.get("vin", "")
                self.min_v_input.value = data.get("min_v", "208")
                self.start_a_input.value = data.get("start_a", "13")
                self.max_a_input.value = data.get("max_a", "32")
                self.page.update()
        except Exception:
            pass

    def save_data(self):
        try:
            data = {
                "token": self.token_input.value.strip(),
                "vin": self.vin_input.value.strip().upper(),
                "min_v": self.min_v_input.value.strip(),
                "start_a": self.start_a_input.value.strip(),
                "max_a": self.max_a_input.value.strip(),
            }
            with open("/data/user/0/com.flet.tesla_balancer/files/cfg.json", "w") as f:
                json.dump(data, f)
        except Exception:
            pass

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
            
            self.save_data()
            self.running = True
            self.init_13a_done = False
            self.toggle_btn.content = "ОСТАНОВИТЬ"
            self.toggle_btn.icon = ft.Icons.STOP
            self.toggle_btn.bgcolor = ft.Colors.RED_700
            self.status_text.value = "Статус: Работает (пауза 10с)"
            self.status_text.color = ft.Colors.GREEN_400
            self.page.update()
            
            threading.Thread(target=self.worker_loop, daemon=True).start()
        else:
            self.running = False
            self.init_13a_done = False
            self.toggle_btn.content = "ЗАПУСТИТЬ БАЛАНСИРОВКУ"
            self.toggle_btn.icon = ft.Icons.PLAY_ARROW
            self.toggle_btn.bgcolor = ft.Colors.GREEN_700
            self.status_text.value = "Статус: Остановлено"
            self.status_text.color = ft.Colors.RED_400
            self.page.update()

    def worker_loop(self):
        token = self.token_input.value.strip()
        vin = self.vin_input.value.strip().upper()
        target_min_v = int(self.min_v_input.value)
        start_amps = int(self.start_a_input.value)
        max_a_limit = int(self.max_a_input.value)
        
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

                    self.voltage_text.value = f"Напряжение: {v} В | Ток: {cur_a} А"

                    if not self.init_13a_done:
                        init_a = min(start_amps, eff_max)
                        if cur_a != init_a:
                            requests.post(cmd_url, headers=headers, params={"amps": init_a}, timeout=10)
                            self.add_log(f"Старт: ставим начальный ток {init_a}А (было {cur_a}А)...")
                        else:
                            self.add_log(f"Старт на {init_a}А, напряжение {v}В")
                        self.init_13a_done = True

                    elif v >= target_min_v:
                        if cur_a < eff_max:
                            new_a = cur_a + 1
                            requests.post(cmd_url, headers=headers, params={"amps": new_a}, timeout=10)
                            self.add_log(f"{v}В ≥ {target_min_v}В -> Ток +1А ({new_a}А)")
                        else:
                            self.add_log(f"Достигнут макс. ток {eff_max}А ({v}В)")

                    elif v == target_min_v - 1:
                        self.add_log(f"Порог {v}В: рост остановлен, держим {cur_a}А")

                    else:
                        if cur_a > 5:
                            new_a = cur_a - 1
                            requests.post(cmd_url, headers=headers, params={"amps": new_a}, timeout=10)
                            self.add_log(f"Просадка {v}В < 207В -> Ток -1А ({new_a}А)")
                        else:
                            self.add_log(f"Мин. ток 5А, напряжение {v}В")

                self.page.update()
            except Exception as ex:
                self.add_log(f"Сбой: {str(ex)[:60]}")

            for _ in range(10):
                if not self.running:
                    break
                time.sleep(1)

ft.run(TeslaBalancerApp)
