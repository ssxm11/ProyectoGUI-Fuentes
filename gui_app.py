"""Interactive Pygame dashboard for MinPol."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, TclError

import pygame

from minizinc_runner import MiniZincError, OptimizationResult, run_minizinc
from mpl_parser import MplFormatError, ProjectData, read_mpl_file


WIDTH = 1280
HEIGHT = 720
COLOR_BG = (22, 23, 42)
COLOR_PANEL = (36, 34, 66)
COLOR_BORDER = (65, 60, 115)
COLOR_BTN = (123, 82, 185)
COLOR_BTN_HOVER = (100, 223, 223)
COLOR_TEXT = (230, 235, 255)
COLOR_MUTED = (154, 160, 190)
COLOR_ACCENT = (100, 223, 223)
COLOR_MAGENTA = (214, 90, 180)
COLOR_BLUE = (87, 154, 238)
COLOR_GRID = (54, 53, 89)
APP_DIRECTORY = Path(__file__).resolve().parent


@dataclass
class Button:
    rect: pygame.Rect
    label: str
    action: str


class MinPolApp:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("MinPol | Minimización de la Polarización")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("segoeui", 16)
        self.small_font = pygame.font.SysFont("segoeui", 13)
        self.heading_font = pygame.font.SysFont("segoeui", 23, bold=True)
        self.title_font = pygame.font.SysFont("segoeui", 26, bold=True)
        self.events: queue.Queue = queue.Queue()
        self.data: ProjectData | None = None
        self.result: OptimizationResult | None = None
        self.source_name = "Ningún archivo cargado"
        self.status = "Carga un archivo .mpl para comenzar."
        self.status_color = COLOR_MUTED
        self.loading = False
        self.solving = False
        self.running = True
        self.buttons = (
            Button(pygame.Rect(42, 166, 211, 46), "CARGAR ARCHIVO .MPL", "load"),
            Button(pygame.Rect(42, 224, 211, 46), "EJECUTAR MINIZINC", "solve"),
        )

    def run(self) -> None:
        while self.running:
            self._process_events()
            self._process_worker_events()
            self._draw()
            pygame.display.flip()
            self.clock.tick(60)
        pygame.quit()

    def _process_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for button in self.buttons:
                    if button.rect.collidepoint(event.pos):
                        if button.action == "load":
                            self._start_file_dialog()
                        elif button.action == "solve":
                            self._start_solver()

    def _process_worker_events(self) -> None:
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break

            if kind == "loaded":
                path, data = payload
                self.data = data
                self.result = None
                self.source_name = Path(path).name
                self.status = "Datos validados. Listo para ejecutar MiniZinc."
                self.status_color = COLOR_ACCENT
                self.loading = False
            elif kind == "load_error":
                self.status = payload
                self.status_color = COLOR_MAGENTA
                self.loading = False
            elif kind == "cancelled":
                self.status = "Selección cancelada."
                self.status_color = COLOR_MUTED
                self.loading = False
            elif kind == "solved":
                self.result, dzn_path = payload
                self.status = f"Solución recibida. Datos: {dzn_path.name}"
                self.status_color = COLOR_ACCENT
                self.solving = False
            elif kind == "solve_error":
                self.status = payload
                self.status_color = COLOR_MAGENTA
                self.solving = False

    def _start_file_dialog(self) -> None:
        if self.loading:
            return
        self.loading = True
        self.status = "Abriendo selector de archivo..."
        self.status_color = COLOR_ACCENT

        def choose_and_load() -> None:
            root = None
            try:
                root = tk.Tk()
                root.withdraw()
                path = filedialog.askopenfilename(
                    parent=root,
                    title="Seleccionar archivo de datos MinPol",
                    filetypes=(("Archivos MinPol", "*.mpl"), ("Todos los archivos", "*.*")),
                )
                if not path:
                    self.events.put(("cancelled", None))
                    return
                self._queue_mpl_load(path)
            except (OSError, TclError) as exc:
                self.events.put(("load_error", str(exc)))
            finally:
                if root is not None:
                    try:
                        root.destroy()
                    except TclError:
                        pass

        threading.Thread(target=choose_and_load, name="minpol-file-dialog", daemon=True).start()

    def _queue_mpl_load(self, path: str | Path) -> None:
        try:
            data = read_mpl_file(path)
        except (MplFormatError, OSError) as exc:
            self.events.put(("load_error", str(exc)))
        else:
            self.events.put(("loaded", (str(path), data)))

    def _start_solver(self) -> None:
        if self.data is None:
            self.status = "Primero debes cargar un archivo .mpl válido."
            self.status_color = COLOR_MAGENTA
            return
        if self.solving:
            return

        self.solving = True
        self.result = None
        self.status = "Calculando solución óptima..."
        self.status_color = COLOR_MAGENTA
        data = self.data

        def solve() -> None:
            try:
                result, dzn_path = run_minizinc(data, APP_DIRECTORY)
                self.events.put(("solved", (result, dzn_path)))
            except MiniZincError as exc:
                self.events.put(("solve_error", str(exc)))
            except OSError as exc:
                self.events.put(("solve_error", f"No se pudo escribir DatosProyecto.dzn: {exc}"))

        threading.Thread(target=solve, name="minpol-minizinc", daemon=True).start()

    def _draw(self) -> None:
        self.screen.fill(COLOR_BG)
        self._draw_header()
        self._draw_left_panel()
        self._draw_chart_panel()
        self._draw_results_panel()
        self._draw_movements_panel()

    def _draw_header(self) -> None:
        pygame.draw.rect(self.screen, COLOR_PANEL, pygame.Rect(24, 20, 1232, 76), border_radius=15)
        pygame.draw.rect(self.screen, COLOR_BORDER, pygame.Rect(24, 20, 1232, 76), 1, border_radius=15)
        self._text("MinPol", 46, 34, self.title_font, COLOR_TEXT)
        self._text(
            "Minimización de la Polarización",
            145,
            42,
            self.font,
            COLOR_MUTED,
        )
        self._text("OPTIMIZACIÓN POBLACIONAL", 1008, 48, self.small_font, COLOR_ACCENT)

    def _panel(self, rect: pygame.Rect, title: str, subtitle: str = "") -> None:
        pygame.draw.rect(self.screen, COLOR_PANEL, rect, border_radius=14)
        pygame.draw.rect(self.screen, COLOR_BORDER, rect, 1, border_radius=14)
        self._text(title, rect.x + 18, rect.y + 15, self.heading_font, COLOR_TEXT)
        if subtitle:
            self._text(subtitle, rect.x + 19, rect.y + 48, self.small_font, COLOR_MUTED)

    def _draw_left_panel(self) -> None:
        rect = pygame.Rect(24, 112, 250, 352)
        self._panel(rect, "Entrada y control", "Archivo de instancia")
        mouse = pygame.mouse.get_pos()
        for button in self.buttons:
            disabled = (button.action == "load" and self.loading) or (
                button.action == "solve" and self.solving
            )
            color = COLOR_BORDER if disabled else (
                COLOR_BTN_HOVER if button.rect.collidepoint(mouse) else COLOR_BTN
            )
            pygame.draw.rect(self.screen, color, button.rect, border_radius=10)
            label_color = COLOR_BG if color == COLOR_BTN_HOVER else COLOR_TEXT
            self._center_text(button.label, button.rect, self.font, label_color)

        self._text(self._ellipsize(self.source_name, 30), 42, 288, self.small_font, COLOR_MUTED)
        pygame.draw.line(self.screen, COLOR_BORDER, (42, 314), (255, 314), 1)
        rows = (
            ("Población total", str(self.data.n) if self.data else "—"),
            ("Número de opiniones", str(self.data.m) if self.data else "—"),
            ("Presupuesto máximo", self._number(self.data.ct) if self.data else "—"),
            ("Máximo de movimientos", str(self.data.max_moves) if self.data else "—"),
        )
        for index, (label, value) in enumerate(rows):
            y = 328 + index * 29
            self._text(label, 42, y, self.small_font, COLOR_MUTED)
            self._text(value, 224, y, self.small_font, COLOR_TEXT, right=True)

    def _draw_chart_panel(self) -> None:
        rect = pygame.Rect(290, 112, 600, 352)
        self._panel(rect, "Distribución por opinión", "Población inicial y final")
        chart = pygame.Rect(322, 190, 538, 190)
        pygame.draw.line(self.screen, COLOR_BORDER, (chart.left, chart.bottom), (chart.right, chart.bottom), 1)

        if self.data is None:
            self._center_text(
                "Carga datos para visualizar la población",
                pygame.Rect(320, 220, 540, 80),
                self.font,
                COLOR_MUTED,
            )
            self._draw_legend()
            self._draw_status()
            return

        initial = self.data.p
        final = self.result.p_final if self.result else tuple(0 for _ in initial)
        maximum = max(max(initial, default=0), max(final, default=0), 1)
        group_width = chart.width / self.data.m
        bar_width = max(2, min(22, int((group_width - 10) / 2)))
        for index, (start_value, end_value) in enumerate(zip(initial, final)):
            center = chart.left + group_width * (index + 0.5)
            start_height = (chart.height - 16) * start_value / maximum
            end_height = (chart.height - 16) * end_value / maximum
            x1 = int(center - bar_width - 2)
            x2 = int(center + 2)
            if start_value:
                pygame.draw.rect(
                    self.screen,
                    COLOR_BLUE,
                    pygame.Rect(x1, chart.bottom - start_height, bar_width, start_height),
                    border_radius=3,
                )
            if self.result and end_value:
                pygame.draw.rect(
                    self.screen,
                    COLOR_MAGENTA,
                    pygame.Rect(x2, chart.bottom - end_height, bar_width, end_height),
                    border_radius=3,
                )
            if self.data.m <= 18:
                label = str(index + 1)
                self._center_text(
                    label,
                    pygame.Rect(int(center - group_width / 2), chart.bottom + 5, int(group_width), 18),
                    self.small_font,
                    COLOR_MUTED,
                )

        self._text(f"Escala máx. {maximum}", 324, 171, self.small_font, COLOR_MUTED)
        self._draw_legend()
        self._draw_status()

    def _draw_status(self) -> None:
        message = self.status.replace("\r", " ").replace("\n", " ")
        self._text(
            self._ellipsize(message, 82),
            322,
            442,
            self.small_font,
            self.status_color,
        )

    def _draw_legend(self) -> None:
        y = 420
        pygame.draw.rect(self.screen, COLOR_BLUE, pygame.Rect(331, y + 3, 12, 12), border_radius=3)
        self._text("Inicial", 350, y, self.small_font, COLOR_MUTED)
        pygame.draw.rect(self.screen, COLOR_MAGENTA, pygame.Rect(420, y + 3, 12, 12), border_radius=3)
        self._text("Final", 439, y, self.small_font, COLOR_MUTED)
        if self.result is None and self.data is not None:
            self._text("La distribución final aparecerá al resolver.", 515, y, self.small_font, COLOR_MUTED)

    def _draw_results_panel(self) -> None:
        rect = pygame.Rect(906, 112, 350, 352)
        self._panel(rect, "Resultados", "Resumen de optimización")
        self._text("POLARIZACIÓN FINAL MÍNIMA", 928, 177, self.small_font, COLOR_ACCENT)

        if self.result:
            value = self._number(self.result.polarization_final)
        elif self.solving:
            value = "Calculando" + "." * (1 + int(time.time() * 3) % 3)
        else:
            value = "—"
        self._text(value, 928, 198, self.heading_font, COLOR_MAGENTA)
        pygame.draw.line(self.screen, COLOR_BORDER, (928, 244), (1234, 244), 1)

        max_budget = self.data.ct if self.data else None
        used = self.result.budget_used if self.result else None
        self._metric(
            "Presupuesto usado",
            "—" if used is None else self._number(used),
            f"de {self._number(max_budget)} máximo" if max_budget is not None else "máximo —",
            265,
        )
        total_moves = self.result.moves_total if self.result else None
        move_limit = self.data.max_moves if self.data else None
        self._metric(
            "Movimientos realizados",
            "—" if total_moves is None else str(total_moves),
            f"de {move_limit} máximo" if move_limit is not None else "máximo —",
            342,
        )

    def _metric(self, title: str, value: str, detail: str, y: int) -> None:
        self._text(title, 928, y, self.small_font, COLOR_MUTED)
        self._text(value, 928, y + 21, self.heading_font, COLOR_TEXT)
        self._text(detail, 1085, y + 27, self.small_font, COLOR_MUTED)

    def _draw_movements_panel(self) -> None:
        rect = pygame.Rect(24, 480, 1232, 216)
        self._panel(rect, "Matriz de movimientos xᵢⱼ", "Personas que cambian de la opinión i a la opinión j")
        if self.data is None:
            self._text("Carga un archivo .mpl para mostrar las opiniones.", 45, 561, self.font, COLOR_MUTED)
            return
        if self.result is None:
            self._text(
                "Ejecuta MiniZinc para obtener la matriz de movimientos.",
                45,
                561,
                self.font,
                COLOR_MUTED,
            )
            return

        limit = min(self.data.m, 10)
        table_left = 46
        table_top = 558
        label_width = 92
        cell_width = min(72, (1170 - label_width) // limit)
        row_height = min(15, 110 // (limit + 1))
        self._text("Origen \\ Destino", table_left, table_top - 2, self.small_font, COLOR_ACCENT)
        for col in range(limit):
            x = table_left + label_width + col * cell_width
            self._center_text(
                str(col + 1),
                pygame.Rect(x, table_top - 2, cell_width, 18),
                self.small_font,
                COLOR_ACCENT,
            )
        for row in range(limit):
            y = table_top + 22 + row * row_height
            self._text(f"Opinión {row + 1}", table_left, y, self.small_font, COLOR_MUTED)
            for col in range(limit):
                x = table_left + label_width + col * cell_width
                amount = self.result.movements[row][col]
                color = COLOR_ACCENT if row == col else COLOR_TEXT
                self._center_text(
                    str(amount),
                    pygame.Rect(x, y - 1, cell_width, 18),
                    self.small_font,
                    color,
                )
        if self.data.m > limit:
            self._text(
                f"Mostrando {limit} de {self.data.m} opiniones.",
                1000,
                663,
                self.small_font,
                COLOR_MUTED,
            )

    def _text(
        self,
        value: str,
        x: int,
        y: int,
        font: pygame.font.Font,
        color: tuple[int, int, int],
        right: bool = False,
    ) -> None:
        image = font.render(value, True, color)
        rect = image.get_rect()
        if right:
            rect.topright = (x, y)
        else:
            rect.topleft = (x, y)
        self.screen.blit(image, rect)

    def _center_text(
        self,
        value: str,
        rect: pygame.Rect,
        font: pygame.font.Font,
        color: tuple[int, int, int],
    ) -> None:
        image = font.render(value, True, color)
        self.screen.blit(image, image.get_rect(center=rect.center))

    @staticmethod
    def _number(value: float | int) -> str:
        return f"{value:,.3f}".rstrip("0").rstrip(".")

    def _ellipsize(self, value: str, max_chars: int) -> str:
        if len(value) <= max_chars:
            return value
        return value[: max_chars - 3] + "..."


if __name__ == "__main__":
    MinPolApp().run()
