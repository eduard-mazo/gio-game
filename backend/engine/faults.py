"""
Inyeccion de fallos.

Los fallos **no van dentro de `step`**. El modelo sigue siendo puro: se le
da un estado y unas entradas y devuelve el siguiente estado, sin saber que
alguien le ha averiado un transmisor. Los fallos actuan en el muestreo, que
es donde actua una averia de instrumentacion de verdad — el proceso hace lo
que hace; lo que cambia es lo que se lee de el.

Esa separacion es la que permite repetir una partida: la fisica es
determinista y los fallos van en la cinta con su tick, asi que aplicarlos
otra vez en el mismo momento reproduce exactamente lo que paso.

Todos los fallos entran por el mismo sitio (`FaultBook.inject`). Uno de
guion y uno improvisado por el instructor son indistinguibles para quien lo
sufre, que es como debe ser.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

FaultKind = Literal[
    "sensor_drift",
    "sensor_stuck",
    "sensor_bad",
    "actuator_stuck",
    "link_down",
    "link_latency",
]

# Que hace cada fallo y —lo que importa— con que sintoma se presenta.
FAULT_CATALOGUE: dict[str, dict[str, str]] = {
    "sensor_drift": {
        "name": "Deriva de transmisor",
        "target": "senal",
        "symptom": (
            "La lectura se separa poco a poco del valor real. La calidad sigue "
            "siendo buena: hay que cruzarla con otra senal para verlo."
        ),
    },
    "sensor_stuck": {
        "name": "Transmisor congelado",
        "target": "senal",
        "symptom": (
            "El valor se queda clavado. Parece un proceso muy estable, y por eso "
            "cuesta tanto detectarlo."
        ),
    },
    "sensor_bad": {
        "name": "Transmisor averiado",
        "target": "senal",
        "symptom": "El campo marca la calidad como mala: llega un hueco, no un numero.",
    },
    "actuator_stuck": {
        "name": "Actuador agarrotado",
        "target": "mando",
        "symptom": (
            "Acepta la orden y no se mueve. La senalizacion de retorno no sigue "
            "al mando, que es la unica pista."
        ),
    },
    "link_down": {
        "name": "Caida del enlace",
        "target": "enlace",
        "symptom": "Deja de llegar todo. El centro de control ve los datos envejecer.",
    },
    "link_latency": {
        "name": "Retardo del enlace",
        "target": "enlace",
        "symptom": (
            "Los datos llegan tarde y con su sello original: se entregan marcados "
            "como obsoletos en vez de aparentar frescura."
        ),
    },
}


@dataclass(frozen=True, slots=True)
class Fault:
    """Un fallo activo."""

    kind: FaultKind
    # Etiqueta ISA de la senal o clave del actuador. Vacio para los de enlace.
    target: str = ""
    # Deriva por minuto, segundos de retardo… segun el tipo.
    magnitude: float = 0.0
    note: str = ""


@dataclass(slots=True)
class FaultBook:
    """
    Los fallos activos de un proceso y el efecto que tienen al muestrear.

    Guarda tambien cuanto lleva activo cada uno, porque una deriva crece con
    el tiempo: si se reiniciara el contador al repetir la partida, la
    repeticion no coincidiria.
    """

    faults: dict[str, Fault] = field(default_factory=dict)
    elapsed: dict[str, float] = field(default_factory=dict)
    frozen: dict[str, float] = field(default_factory=dict)

    def inject(self, fault: Fault) -> None:
        key = _key(fault)
        self.faults[key] = fault
        self.elapsed.setdefault(key, 0.0)

    def clear(self, kind: str, target: str = "") -> bool:
        key = f"{kind}:{target}"
        self.elapsed.pop(key, None)
        self.frozen.pop(key, None)
        return self.faults.pop(key, None) is not None

    def clear_all(self) -> None:
        self.faults.clear()
        self.elapsed.clear()
        self.frozen.clear()

    def advance(self, dt: float) -> None:
        for key in self.faults:
            self.elapsed[key] = self.elapsed.get(key, 0.0) + dt

    # --- Efectos ----------------------------------------------------------

    def apply_to_reading(self, tag: str, value: float) -> tuple[float, bool]:
        """
        Transforma una lectura. Devuelve (valor, calidad_buena).

        Se aplica **despues** de la fisica y antes del ruido de medida, que
        es exactamente donde se cuela una averia de instrumentacion.
        """
        good = True

        if (bad := self.faults.get(f"sensor_bad:{tag}")) is not None:
            return value, False

        if (stuck := self.faults.get(f"sensor_stuck:{tag}")) is not None:
            key = f"sensor_stuck:{tag}"
            # El primer valor tras congelarse es el que se queda.
            frozen = self.frozen.setdefault(key, value)
            return frozen, good

        if (drift := self.faults.get(f"sensor_drift:{tag}")) is not None:
            # La deriva crece con el tiempo: es lo que la hace dificil de ver
            # al principio e inconfundible al cabo de un rato.
            minutes = self.elapsed.get(f"sensor_drift:{tag}", 0.0) / 60.0
            return value + drift.magnitude * minutes, good

        return value, good

    def actuator_blocked(self, key: str) -> Fault | None:
        return self.faults.get(f"actuator_stuck:{key}")

    def link_fault(self, kind: str) -> Fault | None:
        return self.faults.get(f"{kind}:")

    def active(self) -> list[Fault]:
        return list(self.faults.values())


def _key(fault: Fault) -> str:
    return f"{fault.kind}:{fault.target}"
