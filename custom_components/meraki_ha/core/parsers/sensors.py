"""Parsers for Meraki sensor data."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from ...core.models.device import MerakiDevice

_LOGGER = logging.getLogger(__name__)


def _handle_temperature(device: MerakiDevice, reading: dict[str, Any]) -> None:
    temp_data = reading.get("temperature")
    if isinstance(temp_data, dict):
        device.temperature = temp_data.get("celsius")


def _handle_humidity(device: MerakiDevice, reading: dict[str, Any]) -> None:
    hum_data = reading.get("humidity")
    if isinstance(hum_data, dict):
        device.humidity = hum_data.get("relativePercentage")


def _handle_co2(device: MerakiDevice, reading: dict[str, Any]) -> None:
    co2_data = reading.get("co2")
    if isinstance(co2_data, dict):
        device.co2 = co2_data.get("concentration")


def _handle_tvoc(device: MerakiDevice, reading: dict[str, Any]) -> None:
    tvoc_data = reading.get("tvoc")
    if isinstance(tvoc_data, dict):
        device.tvoc = tvoc_data.get("concentration")


def _handle_battery(device: MerakiDevice, reading: dict[str, Any]) -> None:
    bat_data = reading.get("battery")
    if isinstance(bat_data, dict):
        device.battery = bat_data.get("percentage")


def _handle_noise(device: MerakiDevice, reading: dict[str, Any]) -> None:
    noise_data = reading.get("noise") or {}
    ambient = noise_data.get("ambient") if isinstance(noise_data, dict) else None
    if isinstance(ambient, dict):
        device.ambient_noise = ambient.get("level")


def _handle_pm25(device: MerakiDevice, reading: dict[str, Any]) -> None:
    pm25_data = reading.get("pm25")
    if isinstance(pm25_data, dict):
        device.pm25 = pm25_data.get("concentration")


def _handle_power(device: MerakiDevice, reading: dict[str, Any]) -> None:
    power_data = reading.get("realPower") or reading.get("power")
    if isinstance(power_data, dict):
        val = power_data.get("realPower")
        if val is None:
            val = power_data.get("draw")
        device.real_power = val
    elif isinstance(power_data, (int, float)):
        device.real_power = float(power_data)


def _handle_apparent_power(device: MerakiDevice, reading: dict[str, Any]) -> None:
    ap_data = reading.get("apparentPower")
    if isinstance(ap_data, dict):
        val = ap_data.get("draw")
        if val is None:
            val = ap_data.get("apparentPower")
        device.apparent_power = val
    elif isinstance(ap_data, (int, float)):
        device.apparent_power = float(ap_data)


def _handle_power_factor(device: MerakiDevice, reading: dict[str, Any]) -> None:
    pf_data = reading.get("power_factor") or reading.get("powerFactor")
    if isinstance(pf_data, dict):
        val = pf_data.get("factor")
        if val is None:
            val = pf_data.get("percentage")
        device.power_factor = val


def _handle_frequency(device: MerakiDevice, reading: dict[str, Any]) -> None:
    freq_data = reading.get("frequency")
    if isinstance(freq_data, dict):
        device.frequency = freq_data.get("level")
    elif isinstance(freq_data, (int, float)):
        device.frequency = freq_data


def _handle_energy(device: MerakiDevice, reading: dict[str, Any]) -> None:
    energy_data = reading.get("energy") or reading.get("energyUsage")
    if isinstance(energy_data, dict):
        for key in ("kWh", "energyUsage", "draw", "value", "apparentPower"):
            if energy_data.get(key) is not None:
                device.energy = energy_data[key]
                return
    elif isinstance(energy_data, (int, float)):
        device.energy = energy_data


def _handle_current(device: MerakiDevice, reading: dict[str, Any]) -> None:
    cur_data = reading.get("current")
    if isinstance(cur_data, dict):
        device.current = cur_data.get("draw")


def _handle_voltage(device: MerakiDevice, reading: dict[str, Any]) -> None:
    volt_data = reading.get("voltage")
    if isinstance(volt_data, dict):
        device.voltage = volt_data.get("level")


def _handle_door(device: MerakiDevice, reading: dict[str, Any]) -> None:
    door_data = reading.get("door")
    if isinstance(door_data, dict):
        device.door_open = door_data.get("open")


def _handle_water(device: MerakiDevice, reading: dict[str, Any]) -> None:
    water_data = reading.get("water")
    if isinstance(water_data, dict):
        device.water_present = water_data.get("present")


def _handle_button(device: MerakiDevice, reading: dict[str, Any]) -> None:
    device.button_press = reading.get("button")


def _handle_downstream_power(device: MerakiDevice, reading: dict[str, Any]) -> None:
    if "downstreamPower" in reading:
        data = reading.get("downstreamPower")
        if isinstance(data, dict):
            device.outlet_status = data.get("enabled")
    elif "value" in reading:
        device.outlet_status = reading.get("value")


METRIC_HANDLERS: dict[str, Callable[[MerakiDevice, dict[str, Any]], None]] = {
    "temperature": _handle_temperature,
    "humidity": _handle_humidity,
    "co2": _handle_co2,
    "tvoc": _handle_tvoc,
    "battery": _handle_battery,
    "noise": _handle_noise,
    "pm25": _handle_pm25,
    "power": _handle_power,
    "realPower": _handle_power,
    "apparentPower": _handle_apparent_power,
    "power_factor": _handle_power_factor,
    "powerFactor": _handle_power_factor,
    "frequency": _handle_frequency,
    "energy": _handle_energy,
    "energyUsage": _handle_energy,
    "current": _handle_current,
    "voltage": _handle_voltage,
    "door": _handle_door,
    "water": _handle_water,
    "button": _handle_button,
    "downstreamPower": _handle_downstream_power,
    "downstream_power": _handle_downstream_power,
}


def _build_readings_map(
    readings: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Build a map of serial number to readings list."""
    return {
        reading["serial"]: reading.get("readings", [])
        for reading in readings
        if isinstance(reading, dict) and "serial" in reading
    }


def _merge_battery_readings(
    device_readings: list[dict[str, Any]],
    battery_readings: list[dict[str, Any]],
) -> None:
    """Merge battery readings into device readings if metric not present."""
    existing_metrics = {r["metric"] for r in device_readings if "metric" in r}
    for reading in battery_readings:
        if reading.get("metric") not in existing_metrics:
            device_readings.append(reading)


def _process_reading(device: MerakiDevice, reading: dict[str, Any]) -> None:
    """Process a single reading for a device."""
    metric = reading.get("metric")

    if metric and metric in METRIC_HANDLERS:
        METRIC_HANDLERS[metric](device, reading)


def _process_single_device(
    device: MerakiDevice,
    readings_map: dict[str, list[dict[str, Any]]],
    battery_map: dict[str, list[dict[str, Any]]],
) -> None:
    """Process readings for a single device."""
    if not device.serial:
        return

    device_readings = readings_map.get(device.serial, [])

    if battery_readings := battery_map.get(device.serial):
        _merge_battery_readings(device_readings, battery_readings)

    if not device_readings:
        return

    device.readings = device_readings
    for reading in device_readings:
        _process_reading(device, reading)


def _safe_list(data: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return data if data is not None else []


def parse_sensor_data(
    devices: list[MerakiDevice],
    sensor_readings: list[dict[str, Any]] | None,
    battery_readings: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Parse and merge sensor and battery readings into the device list."""
    sensor_list = _safe_list(sensor_readings)
    battery_list = _safe_list(battery_readings)

    readings_map = _build_readings_map(sensor_list)
    battery_map = _build_readings_map(battery_list)

    for device in devices:
        _process_single_device(device, readings_map, battery_map)

    return {"sensor_readings": readings_map}
