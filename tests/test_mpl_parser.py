import unittest
import tempfile
from pathlib import Path

from mpl_parser import MplFormatError, parse_mpl_text, to_dzn
from minizinc_runner import MiniZincError, _decode_result, run_minizinc


VALID_MPL = """\
10
2
6,4
2.5,4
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

    def test_writes_dzn_before_reporting_missing_model(self):
        data = parse_mpl_text(VALID_MPL)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(MiniZincError, "Proyecto.mzn"):
                run_minizinc(data, directory)

            generated = Path(directory) / "DatosProyecto.dzn"
            self.assertTrue(generated.is_file())
            self.assertIn("MaxMovs = 4;", generated.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
