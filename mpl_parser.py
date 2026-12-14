"""Parser and MiniZinc data-file writer for MinPol input files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math


class MplFormatError(ValueError):
    """Raised when an .mpl file does not match the MinPol input format."""


@dataclass(frozen=True)
class ProjectData:
    n: int
    m: int
    p: tuple[int, ...]
    v: tuple[float, ...]
    ce: tuple[float, ...]
    c: tuple[tuple[float, ...], ...]
    ct: float
    max_moves: int


def _parse_integer(value: str, line_number: int, field: str) -> int:
    try:
        return int(value.strip())
    except ValueError as exc:
        raise MplFormatError(
            f"Línea {line_number}: {field} debe ser un entero."
        ) from exc


def _parse_float(value: str, line_number: int, field: str) -> float:
    try:
        number = float(value.strip())
    except ValueError as exc:
        raise MplFormatError(
            f"Línea {line_number}: {field} debe ser un número."
        ) from exc
    if not math.isfinite(number):
        raise MplFormatError(
            f"Línea {line_number}: {field} debe ser un número finito."
        )
    return number


def _parse_csv(
    line: str,
    line_number: int,
    field: str,
    count: int,
    parser,
) -> tuple:
    parts = line.split(",")
    if len(parts) != count:
        raise MplFormatError(
            f"Línea {line_number}: se esperaban {count} valores para {field}; "
            f"se encontraron {len(parts)}."
        )
    return tuple(parser(part, line_number, field) for part in parts)


def parse_mpl_text(contents: str) -> ProjectData:
    """Parse the strict, line-oriented MinPol .mpl format."""
    lines = contents.splitlines()
    if len(lines) < 2:
        raise MplFormatError("El archivo debe contener al menos las líneas 1 y 2.")

    n = _parse_integer(lines[0], 1, "n")
    m = _parse_integer(lines[1], 2, "m")
    if n < 1:
        raise MplFormatError("Línea 1: n debe ser al menos 1.")
    if m < 1:
        raise MplFormatError("Línea 2: m debe ser al menos 1.")

    expected_lines = m + 7
    if len(lines) != expected_lines:
        raise MplFormatError(
            f"El formato requiere exactamente {expected_lines} líneas para m={m}; "
            f"se encontraron {len(lines)}."
        )

    p = _parse_csv(lines[2], 3, "p", m, _parse_integer)
    if any(value < 0 for value in p):
        raise MplFormatError("Línea 3: las poblaciones p_i no pueden ser negativas.")
    if sum(p) != n:
        raise MplFormatError(
            f"Línea 3: la suma de p_i ({sum(p)}) debe ser igual a n ({n})."
        )

    v = _parse_csv(lines[3], 4, "v", m, _parse_float)
    if any(value < 0 or value > 1 for value in v):
        raise MplFormatError("Línea 4: cada valor v_i debe estar en el rango [0, 1].")
    if any(left > right for left, right in zip(v, v[1:])):
        raise MplFormatError("Línea 4: los valores v_i deben estar ordenados.")

    ce = _parse_csv(lines[4], 5, "ce", m, _parse_float)
    if any(value < 0 for value in ce):
        raise MplFormatError("Línea 5: los costos ce_i no pueden ser negativos.")

    matrix = []
    for row_index in range(m):
        line_number = row_index + 6
        row = _parse_csv(
            lines[row_index + 5],
            line_number,
            f"fila {row_index + 1} de c",
            m,
            _parse_float,
        )
        if any(value < 0 for value in row):
            raise MplFormatError(
                f"Línea {line_number}: los costos c_ij no pueden ser negativos."
            )
        matrix.append(row)

    ct_line = m + 6
    ct = _parse_float(lines[m + 5], ct_line, "ct")
    if ct < 0:
        raise MplFormatError(f"Línea {ct_line}: ct no puede ser negativo.")

    max_moves_line = m + 7
    max_moves = _parse_integer(lines[m + 6], max_moves_line, "MaxMovs")
    if max_moves < 0:
        raise MplFormatError(
            f"Línea {max_moves_line}: MaxMovs no puede ser negativo."
        )

    return ProjectData(n, m, p, v, ce, tuple(matrix), ct, max_moves)


def read_mpl_file(path: str | Path) -> ProjectData:
    try:
        contents = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise MplFormatError(f"No se pudo leer el archivo: {exc}") from exc
    return parse_mpl_text(contents)


def _minizinc_float(value: float) -> str:
    text = format(value, ".17g")
    if "." not in text and "e" not in text.lower():
        text += ".0"
    return text


def to_dzn(data: ProjectData) -> str:
    """Convert validated input data to MiniZinc .dzn syntax."""
    vector_int = lambda values: "[" + ", ".join(map(str, values)) + "]"
    vector_float = lambda values: "[" + ", ".join(
        _minizinc_float(value) for value in values
    ) + "]"
    rows = " | ".join(vector_float(row)[1:-1] for row in data.c)
    matrix = "[| " + rows + " |]"
    return "\n".join(
        (
            f"n = {data.n};",
            f"m = {data.m};",
            f"p = {vector_int(data.p)};",
            f"v = {vector_float(data.v)};",
            f"ce = {vector_float(data.ce)};",
            f"c = {matrix};",
            f"ct = {_minizinc_float(data.ct)};",
            f"MaxMovs = {data.max_moves};",
            "",
        )
    )


def write_dzn(data: ProjectData, path: str | Path) -> Path:
    destination = Path(path)
    destination.write_text(to_dzn(data), encoding="utf-8")
    return destination
