import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from gui_app import COLOR_ACCENT, COLOR_MAGENTA, MinPolApp
from minizinc_runner import OptimizationResult, TIMEOUT_STATUS_MESSAGE, run_minizinc
from mpl_parser import ProjectData, read_mpl_file, to_dzn, write_dzn


GUI_DIRECTORY = Path(__file__).resolve().parents[1]
PROJECT_DIRECTORY = GUI_DIRECTORY.parent
MODEL_PATH = PROJECT_DIRECTORY / "Proyecto.mzn"
OFFICIAL_EXAMPLE = GUI_DIRECTORY / "DatosProyecto" / "ejemplo_enunciado.mpl"
INSTANCES_DIRECTORY = PROJECT_DIRECTORY / "MisInstancias"
INSTANCE_SOLVE_TIME_LIMIT_MS = 15_000


class MinPolIntegrationTests(unittest.TestCase):
    def _temporary_project(self, directory: str) -> Path:
        project = Path(directory)
        shutil.copy2(MODEL_PATH, project / "Proyecto.mzn")
        (project / "ProyectoGUIFuentes").mkdir()
        return project / "ProyectoGUIFuentes"

    def _matrix_app(self, count: int) -> MinPolApp:
        app = MinPolApp()
        populations = tuple(1 for _ in range(count))
        app.data = ProjectData(
            count,
            count,
            populations,
            tuple(index / max(1, count - 1) for index in range(count)),
            tuple(1.0 for _ in range(count)),
            tuple(tuple(0.0 for _ in range(count)) for _ in range(count)),
            1000.0,
            1000,
        )
        movements = [[0 for _ in range(count)] for _ in range(count)]
        movements[-1][-1] = 5
        app.result = OptimizationResult(
            0.0,
            populations,
            tuple(tuple(row) for row in movements),
            0.0,
            0,
        )
        return app

    def test_official_example_generates_valid_dzn_and_expected_solution(self):
        data = read_mpl_file(OFFICIAL_EXAMPLE)
        self.assertEqual((data.n, data.m), (20, 5))

        with tempfile.TemporaryDirectory() as directory:
            app_directory = self._temporary_project(directory)
            dzn_path = write_dzn(data, Path(directory) / "DatosProyecto.dzn")
            dzn_contents = dzn_path.read_text(encoding="utf-8")
            self.assertIn("n = 20;", dzn_contents)
            self.assertIn("MaxMovs = 18;", dzn_contents)
            self.assertEqual(dzn_contents, to_dzn(data))

            result, _ = run_minizinc(data, app_directory)

        self.assertAlmostEqual(result.polarization_final, 0.5000, places=4)
        self.assertAlmostEqual(result.budget_used, 19.20, places=2)
        self.assertEqual(result.moves_total, 14)
        self.assertEqual(result.p_final, (18, 2, 0, 0, 0))

        threshold = (data.n + 1) // 2
        median = next(
            data.v[index]
            for index in range(data.m)
            if sum(result.p_final[: index + 1]) >= threshold
            and sum(result.p_final[index:]) >= threshold
        )
        self.assertEqual(median, 0.0)

    def test_corrupt_mpl_shows_error_without_crashing_gui(self):
        app = MinPolApp()
        try:
            with tempfile.TemporaryDirectory() as directory:
                corrupt_file = Path(directory) / "corrupt.mpl"
                corrupt_file.write_text(
                    "10\n2\n6\n0.25,1\n1,1.5\n0,2\n3,0\n12.5\n4\n",
                    encoding="utf-8",
                )

                app.loading = True
                app._queue_mpl_load(corrupt_file)
                app._process_worker_events()
                app._draw()

            self.assertFalse(app.loading)
            self.assertIn("Línea 3", app.status)
            self.assertEqual(app.status_color, COLOR_MAGENTA)
        finally:
            pygame.quit()

    def test_chart_uses_rounded_y_scale_for_large_populations(self):
        app = MinPolApp()
        app.data = ProjectData(
            500,
            2,
            (380, 120),
            (0.0, 1.0),
            (1.0, 1.0),
            ((0.0, 0.0), (0.0, 0.0)),
            0.0,
            0,
        )
        try:
            with patch.object(app, "_text", wraps=app._text) as draw_text:
                app._draw_chart_panel()

            rendered_text = [call.args[0] for call in draw_text.call_args_list]
            self.assertIn("Población (personas)", rendered_text)
            self.assertTrue(
                all(str(tick) in rendered_text for tick in (0, 80, 160, 240, 320, 400))
            )
        finally:
            pygame.quit()

    def test_chart_maximum_rounds_up_to_a_readable_value(self):
        self.assertEqual(MinPolApp._chart_maximum(380), 400)
        self.assertEqual(MinPolApp._chart_maximum(18), 20)
        self.assertEqual(MinPolApp._chart_maximum(500), 500)

    def test_timeout_solution_is_reported_as_feasible_not_as_error(self):
        app = MinPolApp()
        result = OptimizationResult(1.25, (5, 5), ((0, 2), (1, 0)), 8.5, 3, True)
        try:
            app.solving = True
            app.events.put(("solved", (result, Path("DatosProyecto.dzn"))))
            app._process_worker_events()

            self.assertIs(app.result, result)
            self.assertEqual(app.status, TIMEOUT_STATUS_MESSAGE)
            self.assertEqual(app.status_color, COLOR_ACCENT)
            self.assertFalse(app.solving)
            with patch.object(app, "_text", wraps=app._text) as draw_text:
                app._draw_results_panel()
            self.assertIn(
                "Solución Factible (Timeout 2 min)",
                [call.args[0] for call in draw_text.call_args_list],
            )
        finally:
            pygame.quit()

    def test_movement_matrix_shows_all_opinions_with_sticky_headers_and_hover(self):
        app = self._matrix_app(15)
        viewport = app._movement_table_viewport()
        self.assertEqual(app._movement_cell_size(), 36)
        try:
            app._scroll_movement_table(0, 10_000)
            app.mouse_position = (
                viewport.x + 14 * app._movement_cell_size() + 10,
                viewport.y
                + 14 * app._movement_cell_size()
                - app.matrix_scroll_y
                + 10,
            )
            with patch.object(
                app, "_center_matrix_text", wraps=app._center_matrix_text
            ) as draw_centered, patch.object(
                app, "_draw_matrix_tooltip", wraps=app._draw_matrix_tooltip
            ) as draw_tooltip:
                app._draw_movements_panel()

            labels = [call.args[0] for call in draw_centered.call_args_list]
            self.assertTrue(all(f"Op {index}" in labels for index in range(1, 16)))
            draw_tooltip.assert_called_once_with(
                "Op 15 -> Op 15: 5 personas", *app.mouse_position
            )
            self.assertGreater(app.matrix_scroll_y, 0)
        finally:
            pygame.quit()

    def test_movement_matrix_mouse_wheel_scrolls_both_axes(self):
        app = self._matrix_app(80)
        viewport = app._movement_table_viewport()
        try:
            pygame.event.clear()
            pygame.event.post(
                pygame.event.Event(
                    pygame.MOUSEWHEEL,
                    {
                        "x": 0,
                        "y": -1,
                        "mod": pygame.KMOD_SHIFT,
                        "pos": viewport.center,
                    },
                )
            )
            app._process_events()

            self.assertGreater(app.matrix_scroll_x, 0)
            self.assertEqual(app.matrix_scroll_y, 0)

            pygame.event.post(
                pygame.event.Event(
                    pygame.MOUSEWHEEL,
                    {"x": 0, "y": -1, "mod": 0, "pos": viewport.center},
                )
            )
            app._process_events()
            self.assertGreater(app.matrix_scroll_y, 0)

            previous_scroll = app.matrix_scroll_y
            pygame.event.post(
                pygame.event.Event(
                    pygame.MOUSEBUTTONDOWN,
                    {"button": 5, "pos": viewport.center},
                )
            )
            app._process_events()
            self.assertGreater(app.matrix_scroll_y, previous_scroll)
        finally:
            pygame.quit()

    def test_solves_all_five_bundled_instances_and_prints_summary(self):
        instance_paths = sorted(INSTANCES_DIRECTORY.glob("instancia*.mpl"))
        self.assertEqual([path.name for path in instance_paths], [
            "instancia1.mpl",
            "instancia2.mpl",
            "instancia3.mpl",
            "instancia4.mpl",
            "instancia5.mpl",
        ])

        print("\nArchivo       Tiempo(s)  Polarización  Costo      Movimientos")
        with tempfile.TemporaryDirectory() as directory:
            app_directory = self._temporary_project(directory)
            for instance_path in instance_paths:
                with self.subTest(instance=instance_path.name):
                    data = read_mpl_file(instance_path)
                    started = time.perf_counter()
                    result, _ = run_minizinc(
                        data,
                        app_directory,
                        time_limit_ms=INSTANCE_SOLVE_TIME_LIMIT_MS,
                    )
                    elapsed = time.perf_counter() - started

                    self.assertEqual(sum(result.p_final), data.n)
                    self.assertLessEqual(result.budget_used, data.ct + 1e-8)
                    self.assertLessEqual(result.moves_total, data.max_moves)
                    self.assertEqual(
                        tuple(sum(row[col] for row in result.movements) for col in range(data.m)),
                        result.p_final,
                    )
                    self.assertEqual(
                        sum(
                            result.movements[row][col] * abs(row - col)
                            for row in range(data.m)
                            for col in range(data.m)
                        ),
                        result.moves_total,
                    )
                    self.assertEqual(
                        tuple(map(sum, result.movements)),
                        data.p,
                    )
                    print(
                        f"{instance_path.name:<14} {elapsed:>8.3f}  "
                        f"{result.polarization_final:>12.4f}  "
                        f"{result.budget_used:>8.2f}  {result.moves_total:>11}"
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
