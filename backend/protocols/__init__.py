"""
Registro de protocolos.

Anadir uno es escribir su clase y ponerla aqui. Ni el motor, ni el centro de
control, ni el frontend cambian: todos hablan con la interfaz `BaseLink`, y
la consola pinta los campos que cada protocolo declara.
"""

from __future__ import annotations

from collections.abc import Callable

from contracts import ProtocolInfo
from settings import settings

from .base import BaseLink
from .dnp3_link import Dnp3Link
from .iec104_link import Iec104Link
from .modbus_link import ModbusLink
from .mqtt_link import MqttLink, default_suffix, expected_base

# Puerto base para los servidores Modbus, uno por partida.
MODBUS_PORT_BASE = 15020


def _build(key: str, session_code: str, period: float, slot: int) -> BaseLink:
    if key == "mqtt":
        return MqttLink(
            session_code, period, settings.mqtt_host, settings.mqtt_port,
            settings.mqtt_user, settings.mqtt_password,
        )
    if key == "modbus":
        return ModbusLink(session_code, period, MODBUS_PORT_BASE + slot)
    if key == "dnp3":
        return Dnp3Link(session_code, period)
    if key == "iec104":
        return Iec104Link(session_code, period)
    raise ValueError(f"Protocolo desconocido: {key}")


PROTOCOLS: dict[str, type[BaseLink]] = {
    MqttLink.key: MqttLink,
    ModbusLink.key: ModbusLink,
    Dnp3Link.key: Dnp3Link,
    Iec104Link.key: Iec104Link,
}

DEFAULT_PROTOCOL = MqttLink.key


def catalogue() -> list[ProtocolInfo]:
    return [
        ProtocolInfo(
            key=cls.key,
            name=cls.name,
            transport=cls.transport,  # type: ignore[arg-type]
            summary=cls.summary,
        )
        for cls in PROTOCOLS.values()
    ]


def create(key: str, session_code: str, period: float, slot: int = 0) -> BaseLink:
    return _build(key, session_code, period, slot)


__all__ = [
    "DEFAULT_PROTOCOL",
    "PROTOCOLS",
    "BaseLink",
    "catalogue",
    "create",
    "default_suffix",
    "expected_base",
]
