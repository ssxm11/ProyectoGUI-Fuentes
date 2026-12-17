import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mpl_parser import MplFormatError, parse_mpl_text, to_dzn
from minizinc_runner import (
    MiniZincError,
    _decode_result,
    _find_minizinc,
    run_minizinc,
)


VALID_MPL = """\
10
2
6,4
0.25,1
1,1.5
0,2
3,0
12.5
4
"""


class MplParserTests(unittest.TestCase):
    def test_parses_valid_file_and_generates_minizinc_data(self):
        data = parse_mpl_text(VALID_MPL)

        self.assertEqual((data.n, data.m, data.p), (10, 2, (6, 4)))
        self.assertIn("c = [| 0.0, 2.0 | 3.0, 0.0 |];", to_dzn(data))
        self.assertIn("MaxMovs = 4;", to_dzn(data))

    def test_rejects_population_sum_mismatch(self):
        contents = VALID_MPL.replace("6,4", "5,4")

        with self.assertRaisesRegex(MplFormatError, "suma de p_i"):
            parse_mpl_text(contents)

    def test_rejects_opinions_out_of_range_or_unordered(self):
        with self.assertRaisesRegex(MplFormatError, r"rango \[0, 1\]"):
            parse_mpl_text(VALID_MPL.replace("0.25,1", "0.25,1.1"))
        with self.assertRaisesRegex(MplFormatError, "deben estar ordenados"):
            parse_mpl_text(VALID_MPL.replace("0.25,1", "1,0.25"))

    def test_rejects_empty_population(self):
        with self.assertRaisesRegex(MplFormatError, "n debe ser al menos 1"):
            parse_mpl_text(VALID_MPL.replace("10\n", "0\n", 1))

    def test_rejects_missing_or_extra_lines(self):
        with self.assertRaisesRegex(MplFormatError, "exactamente 9 líneas"):
            parse_mpl_text(VALID_MPL + "\n")


class SolverOutputTests(unittest.TestCase):
    def test_decodes_solution_and_derives_population_from_movements(self):
        data = parse_mpl_text(VALID_MPL)
        output = (
            '{"type":"solution","output":{"json":'
            '{"polarization_final":1.25,"x":[[0,2],[1,0]],'
            '"budget_used":8.5,"moves_total":3}}}\n'
            '{"type":"status","status":"OPTIMAL_SOLUTION"}'
        )

        result = _decode_result(output, data)

        self.assertEqual(result.p_final, (5, 5))
        self.assertEqual(result.moves_total, 3)
        self.assertEqual(result.budget_used, 8.5)

    def test_unknown_solver_status_marks_the_available_solution_as_timed_out(self):
        data = parse_mpl_text(VALID_MPL)
        output = (
            '{"type":"solution","output":{"json":'
            '{"polarization_final":1.25,"x":[[0,2],[1,0]],'
            '"budget_used":8.5,"moves_total":3}}}\n'
            '{"type":"status","status":"UNKNOWN"}'
        )

        result = _decode_result(output, data)

        self.assertTrue(result.timed_out)

    def test_derives_distance_weighted_move_count(self):
        data = parse_mpl_text(
            """\
6
3
2,2,2
0,0.5,1
0,0,0
0,0,0
0,0,0
0,0,0
10
4
"""
        )
        output = (
            '{"polarization_final":0.5,"x":'
            '[[1,0,1],[0,2,0],[0,0,2]],"budget_used":0}'
        )

        result = _decode_result(output, data)

        self.assertEqual(result.moves_total, 2)

    def test_decodes_minizinc_text_output(self):
        data = parse_mpl_text(VALID_MPL)
        output = (
            '{"type":"solution","output":{"default":'
            '"=== RESULTADOS MINPOL ===\\n'
            'Polarizacion Minima (pol): 1.25\\n'
            'Mediana (med): 0.5 (Opinion 2)\\n'
            'Poblacion Final (pf): [5, 5]\\n'
            'Movimientos Totales: 3 / 4\\n'
            'Costo Total Consumido: 8.5 / 12.5\\n\\n'
            'Matriz de Movimientos x[i,j]:\\n'
            '4\\t2\\n'
            '1\\t3\\n"}}\n'
            '{"type":"status","status":"OPTIMAL_SOLUTION"}'
        )

        result = _decode_result(output, data)

        self.assertEqual(result.p_final, (5, 5))
        self.assertEqual(result.movements, ((4, 2), (1, 3)))
        self.assertEqual(result.moves_total, 3)
        self.assertEqual(result.budget_used, 8.5)

    def test_rejects_invalid_movement_matrix(self):
        data = parse_mpl_text(VALID_MPL)
        output = '{"polarization_final":1,"x":[[0,1]]}'

        with self.assertRaisesRegex(MiniZincError, "matriz x"):
            _decode_result(output, data)

    def test_requires_used_budget_for_results_dashboard(self):
        data = parse_mpl_text(VALID_MPL)
        output = '{"polarization_final":1,"x":[[0,1],[0,0]]}'

        with self.assertRaisesRegex(MiniZincError, "budget_used"):
            _decode_result(output, data)

    def test_reports_error_when_model_is_missing(self):
        data = parse_mpl_text(VALID_MPL)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(MiniZincError, "Proyecto.mzn"):
                run_minizinc(data, directory)

    def test_finds_executable_next_to_bin_directory_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            install_directory = Path(directory)
            bin_directory = install_directory / "bin"
            bin_directory.mkdir()
            executable = install_directory / "minizinc.exe"
            executable.touch()

            with patch.dict(
                os.environ,
                {"PATH": str(bin_directory), "MINIZINC_BIN": "minizinc"},
            ), patch("minizinc_runner.shutil.which", return_value=None):
                self.assertEqual(_find_minizinc(), str(executable))

    def test_finds_model_and_writes_dzn_in_parent_folder(self):
        data = parse_mpl_text(VALID_MPL)
        with tempfile.TemporaryDirectory() as directory:
            project_root = Path(directory)
            gui_directory = project_root / "ProyectoGUIFuentes"
            gui_directory.mkdir()
            (project_root / "Proyecto.mzn").write_text("% model", encoding="utf-8")
            output = (
                '{"type":"solution","output":{"json":'
                '{"polarization_final":1.25,"x":[[0,2],[1,0]],'
                '"budget_used":8.5,"moves_total":3}}}'
            )
            completed = SimpleNamespace(returncode=0, stdout=output, stderr="")

            with patch("minizinc_runner._find_minizinc", return_value="minizinc"), patch(
                "minizinc_runner.subprocess.run", return_value=completed
            ) as subprocess_run:
                result, dzn_path = run_minizinc(data, gui_directory)

            self.assertEqual(result.p_final, (5, 5))
            self.assertEqual(dzn_path, project_root / "DatosProyecto.dzn")
            self.assertTrue(dzn_path.is_file())
            self.assertEqual(subprocess_run.call_args.kwargs["cwd"], project_root)
            self.assertEqual(
                subprocess_run.call_args.args[0][-2:],
                [str(project_root / "Proyecto.mzn"), str(dzn_path)],
            )
            command = subprocess_run.call_args.args[0]
            self.assertEqual(
                command[command.index("--time-limit") : command.index("--time-limit") + 2],
                ["--time-limit", "120000"],
            )
            self.assertEqual(subprocess_run.call_args.kwargs["timeout"], 125)

    def test_timeout_returns_last_feasible_solution_from_partial_output(self):
        data = parse_mpl_text(VALID_MPL)
        output = (
            '{"type":"solution","output":{"json":'
            '{"polarization_final":1.25,"x":[[0,2],[1,0]],'
            '"budget_used":8.5,"moves_total":3}}}\n'
            '{"type":"status","status":"UNKNOWN"}'
        )
        timeout = subprocess.TimeoutExpired(
            "minizinc", 125, output=output.encode("utf-8")
        )

        with tempfile.TemporaryDirectory() as directory:
            project_root = Path(directory)
            gui_directory = project_root / "ProyectoGUIFuentes"
            gui_directory.mkdir()
            (project_root / "Proyecto.mzn").write_text("% model", encoding="utf-8")

            with patch("minizinc_runner._find_minizinc", return_value="minizinc"), patch(
                "minizinc_runner.subprocess.run", side_effect=timeout
            ) as subprocess_run:
                result, _ = run_minizinc(data, gui_directory)

        self.assertTrue(result.timed_out)
        self.assertEqual(result.p_final, (5, 5))
        self.assertEqual(subprocess_run.call_args.kwargs["timeout"], 125)

    def test_timeout_without_partial_solution_is_reported_as_error(self):
        data = parse_mpl_text(VALID_MPL)
        timeout = subprocess.TimeoutExpired("minizinc", 125, output=b"")

        with tempfile.TemporaryDirectory() as directory:
            project_root = Path(directory)
            gui_directory = project_root / "ProyectoGUIFuentes"
            gui_directory.mkdir()
            (project_root / "Proyecto.mzn").write_text("% model", encoding="utf-8")

            with patch("minizinc_runner._find_minizinc", return_value="minizinc"), patch(
                "minizinc_runner.subprocess.run", side_effect=timeout
            ):
                with self.assertRaisesRegex(
                    MiniZincError, "sin una solución factible utilizable"
                ):
                    run_minizinc(data, gui_directory)


if __name__ == "__main__":
    unittest.main()
