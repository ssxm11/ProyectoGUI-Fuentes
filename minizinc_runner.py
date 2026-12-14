"""Background MiniZinc invocation and result decoding for the MinPol GUI."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import unicodedata

from mpl_parser import ProjectData, write_dzn


class MiniZincError(RuntimeError):
    """Raised when MiniZinc cannot produce a usable MinPol solution."""


@dataclass(frozen=True)
class OptimizationResult:
    polarization_final: float
    p_final: tuple[int, ...]
    movements: tuple[tuple[int, ...], ...]
    budget_used: float | None
    moves_total: int


_ALIASES = {
    "polarization": {
        "polarization_final",
        "polarizacion_final",
        "polarization",
        "polarizacion",
    },
    "p_final": {
        "p_final",
        "poblacion_final",
        "poblaciones_finales",
        "final_population",
        "final_populations",
    },
    "movements": {"x", "movimientos", "matriz_movimientos", "movement_matrix"},
    "budget_used": {
        "budget_used",
        "presupuesto_usado",
        "costo_usado",
        "costo_total_usado",
    },
    "moves_total": {
        "moves_total",
        "movimientos_totales",
        "total_movimientos",
        "total_moves",
    },
}


def _normalize_key(key: str) -> str:
    decomposed = unicodedata.normalize("NFKD", key.lower())
    ascii_key = "".join(char for char in decomposed if not unicodedata.combining(char))
    return ascii_key.replace("-", "_").replace(" ", "_")


def _json_values(value):
    """Yield candidate dictionaries from JSON stream and MiniZinc wrappers."""
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return
        yield from _json_values(decoded)
    elif isinstance(value, list):
        for item in value:
            yield from _json_values(item)
    elif isinstance(value, dict):
        yield value
        for key in ("json", "default", "output", "solution", "solutions"):
            if key in value:
                yield from _json_values(value[key])


def _find_value(payload: dict, aliases: set[str]):
    normalized = {_normalize_key(key): value for key, value in payload.items()}
    for alias in aliases:
        key = _normalize_key(alias)
        if key in normalized:
            return normalized[key]
    return None


def _as_finite_float(value, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise MiniZincError(f"El resultado {label} no es numérico.") from exc
    if not math.isfinite(number):
        raise MiniZincError(f"El resultado {label} no es finito.")
    return number


def _as_integer_vector(value, count: int, label: str) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != count:
        raise MiniZincError(f"El resultado {label} debe tener {count} elementos.")
    result = []
    for item in value:
        number = _as_finite_float(item, label)
        if number < 0 or not number.is_integer():
            raise MiniZincError(f"El resultado {label} debe contener enteros no negativos.")
        result.append(int(number))
    return tuple(result)


def _decode_result(stdout: str, data: ProjectData) -> OptimizationResult:
    candidates = []
    for line in stdout.splitlines():
        try:
            candidates.extend(_json_values(json.loads(line)))
        except json.JSONDecodeError:
            continue
    if not candidates:
        try:
            candidates.extend(_json_values(json.loads(stdout)))
        except json.JSONDecodeError:
            pass

    solver_statuses = [
        str(payload.get("status", ""))
        for payload in candidates
        if _normalize_key(str(payload.get("type", ""))) == "status"
    ]
    for payload in reversed(candidates):
        polarization = _find_value(payload, _ALIASES["polarization"])
        movements_value = _find_value(payload, _ALIASES["movements"])
        if polarization is None or movements_value is None:
            continue

        polarization_final = _as_finite_float(polarization, "polarization_final")
        if not isinstance(movements_value, (list, tuple)) or len(movements_value) != data.m:
            raise MiniZincError(
                f"La matriz x debe tener {data.m} filas en la salida del modelo."
            )
        movements = tuple(
            _as_integer_vector(row, data.m, "x[i,j]") for row in movements_value
        )

        final_population_value = _find_value(payload, _ALIASES["p_final"])
        if final_population_value is None:
            final_population = list(data.p)
            for origin in range(data.m):
                for destination in range(data.m):
                    amount = movements[origin][destination]
                    final_population[origin] -= amount
                    final_population[destination] += amount
        else:
            final_population = list(
                _as_integer_vector(final_population_value, data.m, "p_final")
            )
        if any(value < 0 for value in final_population):
            raise MiniZincError("La población final no puede contener valores negativos.")
        if sum(final_population) != data.n:
            raise MiniZincError(
                "La suma de p_final no coincide con la población total n."
            )

        budget_value = _find_value(payload, _ALIASES["budget_used"])
        if budget_value is None:
            raise MiniZincError(
                "La salida de Proyecto.mzn debe incluir budget_used para mostrar "
                "el presupuesto consumido."
            )
        budget_used = _as_finite_float(budget_value, "budget_used")
        moves_value = _find_value(payload, _ALIASES["moves_total"])
        if moves_value is None:
            moves_total = sum(
                movements[i][j]
                for i in range(data.m)
                for j in range(data.m)
                if i != j
            )
        else:
            total = _as_finite_float(moves_value, "moves_total")
            if total < 0 or not total.is_integer():
                raise MiniZincError("El resultado moves_total debe ser un entero no negativo.")
            moves_total = int(total)
        return OptimizationResult(
            polarization_final,
            tuple(final_population),
            movements,
            budget_used,
            moves_total,
        )

    if "UNSATISFIABLE" in solver_statuses:
        raise MiniZincError("MiniZinc no encontró una solución que cumpla las restricciones.")
    raise MiniZincError(
        "MiniZinc terminó, pero no se encontró una solución JSON utilizable. "
        "El output de Proyecto.mzn debe incluir polarization_final, la matriz x "
        "y budget_used; también puede incluir p_final y moves_total."
    )


def _find_minizinc() -> str:
    configured = os.environ.get("MINIZINC_BIN", "minizinc")
    executable = shutil.which(configured)
    if executable:
        return executable
    if Path(configured).is_file():
        return str(Path(configured))
    raise MiniZincError(
        "No se encontró MiniZinc. Instálalo y agrega minizinc al PATH, "
        "o define MINIZINC_BIN con la ruta del ejecutable."
    )


def run_minizinc(
    data: ProjectData,
    app_directory: str | Path,
) -> tuple[OptimizationResult, Path]:
    directory = Path(app_directory)
    model_path = directory / "Proyecto.mzn"
    dzn_path = write_dzn(data, directory / "DatosProyecto.dzn")
    if not model_path.is_file():
        raise MiniZincError(
            f"No se encontró el modelo requerido: {model_path}. "
            "Coloca Proyecto.mzn en la carpeta de la aplicación."
        )

    command = [
        _find_minizinc(),
        "--solver",
        "gecode",
        "--json-stream",
        str(model_path),
        str(dzn_path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise MiniZincError(f"No se pudo iniciar MiniZinc: {exc}") from exc

    if completed.returncode != 0:
        details = (completed.stderr or completed.stdout).strip()
        if len(details) > 2500:
            details = details[-2500:]
        raise MiniZincError(
            f"MiniZinc terminó con código {completed.returncode}."
            + (f"\n{details}" if details else "")
        )
    return _decode_result(completed.stdout, data), dzn_path
