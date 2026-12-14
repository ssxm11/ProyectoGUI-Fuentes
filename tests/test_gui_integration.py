import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from gui_app import COLOR_MAGENTA, MinPolApp
from minizinc_runner import run_minizinc
from mpl_parser import read_mpl_file, to_dzn, write_dzn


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
