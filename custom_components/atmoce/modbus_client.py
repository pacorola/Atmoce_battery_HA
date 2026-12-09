"""Modbus TCP client for Atmoce Gateway."""
from __future__ import annotations

import logging
import struct
from typing import Any

from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

from .const import (
    GRID_STATUS_MIN_PROTOCOL,
    MI_BLOCK_SIZE,
    MI_CHANNELS,
    MI_MAX_COUNT,
    MI_NOT_AVAILABLE,
    MI_NOT_AVAILABLE_I16,
    MI_OFF_AC_FREQUENCY,
    MI_OFF_AC_POWER,
    MI_OFF_AC_VOLTAGE,
    MI_OFF_CHANNELS,
    MI_OFF_ENERGY_DAILY,
    MI_OFF_ENERGY_TOTAL,
    MI_OFF_FW,
    MI_OFF_RATED_POWER,
    MI_OFF_SN,
    MI_OFF_TEMPERATURE,
    MODBUS_TIMEOUT,
    POWER_LIMIT_KEYS,
    POWER_LIMITS_MIN_PROTOCOL,
    REG_ACTIVE_POWER_PCT,
    REG_BATTERY_CHARGED_DAILY,
    REG_BATTERY_CHARGED_TOTAL,
    REG_BATTERY_DISCHARGED_DAILY,
    REG_BATTERY_DISCHARGED_TOTAL,
    REG_BATTERY_MAX_CHARGE,
    REG_BATTERY_MAX_DISCHARGE,
    REG_BATTERY_MODE,
    REG_BATTERY_POWER,
    REG_BATTERY_RATED_ENERGY,
    REG_BATTERY_REACTIVE_POWER,
    REG_BATTERY_RUNNING_STATUS,
    REG_BATTERY_SOC,
    REG_BATTERY_STATUS,
    REG_COMM_CONTROL_MODE,
    REG_DISPATCH_POWER,
    REG_ELECTRICITY_SALES_DAILY,
    REG_ELECTRICITY_SALES_TOTAL,
    REG_FORCED_CMD,
    REG_FORCED_DURATION,
    REG_FORCED_MODE,
    REG_FORCED_POWER,
    REG_FORCED_TARGET_SOC,
    REG_FW_VERSION,
    REG_GRID_CURRENT,
    REG_GRID_ENERGY_DAILY,
    REG_GRID_ENERGY_TOTAL,
    REG_GRID_PHASE_BC,
    REG_GRID_POWER,
    REG_GRID_STATUS,
    REG_GRID_VOLTAGE,
    REG_HW_VERSION,
    REG_POWER_LIMITS,
    REG_PROTOCOL_VERSION,
    REG_PV_ENERGY_DAILY,
    REG_PV_ENERGY_TOTAL,
    REG_PV_FIXED_POWER,
    REG_PV_POWER,
    REG_PV_RATED_POWER,
    REG_PV_REACTIVE_POWER,
    REG_RESET,
    REG_SN,
    REG_STATION_STATUS,
    REG_SYSTEM_TIME,
)

_LOGGER = logging.getLogger(__name__)


def _regs_to_uint32(regs: list[int]) -> int:
    """Combine two 16-bit Modbus registers into an unsigned 32-bit integer (big-endian)."""
    return (regs[0] << 16) | regs[1]


def _regs_to_int32(regs: list[int]) -> int:
    """Combine two 16-bit Modbus registers into a signed 32-bit integer (big-endian, two's complement)."""
    raw = (regs[0] << 16) | regs[1]
    return struct.unpack(">i", struct.pack(">I", raw))[0]


def _regs_to_uint64(regs: list[int]) -> int:
    """Combine four 16-bit Modbus registers into an unsigned 64-bit integer (big-endian)."""
    return (regs[0] << 48) | (regs[1] << 32) | (regs[2] << 16) | regs[3]


def _regs_to_str(regs: list[int]) -> str:
    """Decode Modbus registers as a packed ASCII string, stripping null bytes and whitespace."""
    raw = b"".join(struct.pack(">H", r) for r in regs)
    return raw.decode("ascii", errors="ignore").strip("\x00").strip()


def parse_microinverter(regs: list[int]) -> dict[str, Any] | None:
    """Decode one microinverter block (MI_BLOCK_SIZE registers).

    Returns None for an empty slot (no serial number).
    """
    if len(regs) < MI_BLOCK_SIZE:
        return None
    start, length = MI_OFF_SN
    serial = _regs_to_str(regs[start:start + length])
    if not serial:
        return None
    start, length = MI_OFF_FW
    firmware = _regs_to_str(regs[start:start + length])

    def u16(offset: int, factor: float = 1) -> float | int | None:
        raw = regs[offset]
        if raw == MI_NOT_AVAILABLE:
            return None
        return round(raw * factor, 3) if factor != 1 else raw

    def i16(offset: int, factor: float = 1) -> float | int | None:
        raw = regs[offset]
        if raw in (MI_NOT_AVAILABLE, MI_NOT_AVAILABLE_I16):
            return None
        value = struct.unpack(">h", struct.pack(">H", raw))[0]
        return round(value * factor, 3) if factor != 1 else value

    def u32(offset: int, factor: float = 1) -> float | int | None:
        raw = _regs_to_uint32(regs[offset:offset + 2])
        if raw == 0xFFFFFFFF:
            return None
        return round(raw * factor, 3) if factor != 1 else raw

    channel_count = u16(MI_OFF_CHANNELS) or 0
    channels = []
    for index, offsets in enumerate(MI_CHANNELS):
        if index >= channel_count:
            break
        channels.append({
            "power":        u32(offsets["power"]),
            "energy_total": u32(offsets["energy_total"], 0.01),
            "energy_daily": u32(offsets["energy_daily"], 0.01),
            "dc_voltage":   u16(offsets["dc_voltage"], 0.1),
            "dc_current":   u16(offsets["dc_current"], 0.01),
        })

    return {
        "serial_number":  serial,
        "firmware":       firmware,
        "rated_power":    u16(MI_OFF_RATED_POWER),
        "channel_count":  channel_count,
        "ac_power":       u32(MI_OFF_AC_POWER),
        "energy_total":   u32(MI_OFF_ENERGY_TOTAL, 0.01),
        "energy_daily":   u32(MI_OFF_ENERGY_DAILY, 0.01),
        "ac_voltage":     u16(MI_OFF_AC_VOLTAGE, 0.1),
        "ac_frequency":   u16(MI_OFF_AC_FREQUENCY, 0.01),
        "temperature":    i16(MI_OFF_TEMPERATURE, 0.1),
        "channels":       channels,
    }


class AtmoceModbusClient:
    """Async Modbus TCP client for the Atmoce Gateway."""

    def __init__(self, host: str, port: int, slave: int) -> None:
        self._host = host
        self._port = int(port)
        self._slave = int(slave)
        self._client: AsyncModbusTcpClient | None = None
        # Protocol version, read once per connection: it only changes with a
        # firmware update, and that reboots the gateway and forces a reconnect.
        self._protocol_version: int | None = None
        # Whether the grid has phases B and C, decided by the first read on each
        # connection: True once phase B or C shows a voltage, False when both
        # read zero or the read fails (older firmware may let an unknown address
        # time out, and that must not repeat on every poll).
        self._three_phase: bool | None = None
        # Registers some firmware may not have, by name: True once read on
        # this connection, False when the first read failed (not read again
        # until the next connection, for the same timeout reason as above).
        self._optional: dict[str, bool] = {}

    @property
    def three_phase(self) -> bool | None:
        """Whether the grid is three-phase (None until the first read)."""
        return self._three_phase

    # ── Connection ────────────────────────────────────────────────────────────
    async def async_connect(self) -> None:
        self._protocol_version = None
        self._three_phase = None
        self._optional = {}
        self._client = AsyncModbusTcpClient(
            self._host,
            port=self._port,
            timeout=MODBUS_TIMEOUT,
        )
        connected = await self._client.connect()
        if not connected:
            raise ConnectionError(f"Cannot connect to Atmoce gateway at {self._host}:{self._port}")

    async def async_close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.connected

    # ── Low-level read helpers ─────────────────────────────────────────────────
    async def _read_holding(self, address: int, count: int) -> list[int]:
        if not self.connected:
            raise ConnectionError("Not connected")
        result = await self._client.read_holding_registers(
            address, count=count, device_id=self._slave
        )
        if result.isError():
            raise ModbusException(f"Error reading register {address}: {result}")
        return result.registers

    async def _read_uint16(self, address: int) -> int:
        regs = await self._read_holding(address, 1)
        return regs[0]

    async def _read_int16(self, address: int) -> int:
        raw = await self._read_uint16(address)
        return struct.unpack(">h", struct.pack(">H", raw))[0]

    async def _read_uint32(self, address: int) -> int:
        regs = await self._read_holding(address, 2)
        return _regs_to_uint32(regs)

    async def _read_int32(self, address: int) -> int:
        regs = await self._read_holding(address, 2)
        return _regs_to_int32(regs)

    async def _read_uint64(self, address: int) -> int:
        regs = await self._read_holding(address, 4)
        return _regs_to_uint64(regs)

    async def _read_str(self, address: int, count: int) -> str:
        regs = await self._read_holding(address, count)
        return _regs_to_str(regs)

    # ── Low-level write helpers ────────────────────────────────────────────────
    async def _write_uint16(self, address: int, value: int) -> None:
        if not self.connected:
            raise ConnectionError("Not connected")
        result = await self._client.write_register(address, value, device_id=self._slave)
        if result.isError():
            raise ModbusException(f"Error writing register {address}: {result}")

    async def _write_uint32(self, address: int, value: int) -> None:
        high = (value >> 16) & 0xFFFF
        low = value & 0xFFFF
        if not self.connected:
            raise ConnectionError("Not connected")
        result = await self._client.write_registers(address, [high, low], device_id=self._slave)
        if result.isError():
            raise ModbusException(f"Error writing registers {address}: {result}")

    async def _write_int32(self, address: int, value: int) -> None:
        packed = struct.pack(">i", value)
        high, low = struct.unpack(">HH", packed)
        if not self.connected:
            raise ConnectionError("Not connected")
        result = await self._client.write_registers(address, [high, low], device_id=self._slave)
        if result.isError():
            raise ModbusException(f"Error writing registers {address}: {result}")

    # ── Device identity ────────────────────────────────────────────────────────
    async def async_read_serial_number(self) -> str:
        return await self._read_str(REG_SN[0], 10)

    async def async_read_firmware_version(self) -> str:
        return await self._read_str(REG_FW_VERSION[0], 15)

    async def async_read_hw_version(self) -> int:
        return await self._read_uint16(REG_HW_VERSION[0])

    # ── Full data poll ─────────────────────────────────────────────────────────
    async def async_fetch_all(self) -> dict[str, Any]:
        """Read all monitored registers and return a flat dict of scaled values."""
        data: dict[str, Any] = {}

        async def safe(key: str, coro):
            try:
                data[key] = await coro
            except (ModbusException, ConnectionError, OSError) as exc:
                _LOGGER.debug("Register read failed for %s: %s", key, exc)
                data[key] = None

        # Grid
        await safe("grid_voltage",      self._read_uint16(REG_GRID_VOLTAGE[0]))
        await safe("grid_current",      self._read_int16(REG_GRID_CURRENT[0]))
        await self._read_phases_b_c(data)
        await safe("grid_power",        self._read_int32(REG_GRID_POWER[0]))
        await safe("grid_energy_daily", self._read_uint32(REG_GRID_ENERGY_DAILY[0]))
        await safe("grid_energy_total", self._read_uint64(REG_GRID_ENERGY_TOTAL[0]))
        await safe("elec_sales_daily",  self._read_uint32(REG_ELECTRICITY_SALES_DAILY[0]))
        await safe("elec_sales_total",  self._read_uint64(REG_ELECTRICITY_SALES_TOTAL[0]))

        # PV
        await safe("pv_power",         self._read_uint32(REG_PV_POWER[0]))
        await safe("pv_energy_daily",  self._read_uint32(REG_PV_ENERGY_DAILY[0]))
        await safe("pv_energy_total",  self._read_uint64(REG_PV_ENERGY_TOTAL[0]))
        await safe("pv_rated_power",   self._read_uint32(REG_PV_RATED_POWER[0]))
        await self._optional_read(
            data, "pv_reactive_power", self._read_int32(REG_PV_REACTIVE_POWER[0])
        )

        # Battery
        await safe("battery_soc",               self._read_uint16(REG_BATTERY_SOC[0]))
        await safe("battery_power",             self._read_int32(REG_BATTERY_POWER[0]))
        await self._optional_read(
            data, "battery_reactive_power", self._read_int32(REG_BATTERY_REACTIVE_POWER[0])
        )
        await safe("battery_status",            self._read_uint16(REG_BATTERY_STATUS[0]))
        await safe("battery_mode",              self._read_uint16(REG_BATTERY_MODE[0]))
        await safe("battery_dispatch_power",    self._read_int32(REG_DISPATCH_POWER[0]))
        await safe("battery_charged_daily",     self._read_uint32(REG_BATTERY_CHARGED_DAILY[0]))
        await safe("battery_discharged_daily",  self._read_uint32(REG_BATTERY_DISCHARGED_DAILY[0]))
        await safe("battery_charged_total",     self._read_uint64(REG_BATTERY_CHARGED_TOTAL[0]))
        await safe("battery_discharged_total",  self._read_uint64(REG_BATTERY_DISCHARGED_TOTAL[0]))
        await safe("battery_max_charge",        self._read_uint32(REG_BATTERY_MAX_CHARGE[0]))
        await safe("battery_max_discharge",     self._read_uint32(REG_BATTERY_MAX_DISCHARGE[0]))
        await safe("battery_rated_energy",      self._read_uint32(REG_BATTERY_RATED_ENERGY[0]))

        # Control state readback
        await safe("comm_control_mode",  self._read_uint16(REG_COMM_CONTROL_MODE[0]))
        await safe("forced_cmd",         self._read_uint16(REG_FORCED_CMD[0]))
        await safe("forced_mode",        self._read_uint16(REG_FORCED_MODE[0]))
        await safe("forced_target_soc",  self._read_uint16(REG_FORCED_TARGET_SOC[0]))
        await safe("forced_duration",    self._read_uint16(REG_FORCED_DURATION[0]))
        await safe("forced_power",       self._read_uint32(REG_FORCED_POWER[0]))

        # System
        await safe("station_status",    self._read_uint16(REG_STATION_STATUS[0]))
        if self._protocol_version is None:
            await safe("protocol_version", self._read_uint16(REG_PROTOCOL_VERSION[0]))
            self._protocol_version = data["protocol_version"]
        else:
            data["protocol_version"] = self._protocol_version

        # Older firmware lets an unknown address time out, and the timeout is as long
        # as the poll interval, so grid status is only read where the protocol has it.
        if (data["protocol_version"] or 0) >= GRID_STATUS_MIN_PROTOCOL:
            await safe("grid_status", self._read_uint16(REG_GRID_STATUS[0]))
            await safe(
                "battery_running_status",
                self._read_uint16(REG_BATTERY_RUNNING_STATUS[0]),
            )
        else:
            data["grid_status"] = None
            data["battery_running_status"] = None

        if (data["protocol_version"] or 0) >= POWER_LIMITS_MIN_PROTOCOL:
            await self._optional_read(
                data, "gateway_time", self._read_uint32(REG_SYSTEM_TIME[0])
            )
            await self._optional_read(
                data, "pv_fixed_power", self._read_uint32(REG_PV_FIXED_POWER[0])
            )
            await self._read_power_limits(data)
        else:
            for key in ("gateway_time", "pv_fixed_power", *POWER_LIMIT_KEYS):
                data[key] = None

        # Apply scales
        def scale(key: str, factor: float) -> None:
            if data.get(key) is not None:
                data[key] = round(data[key] * factor, 3)

        scale("grid_voltage",             0.1)
        scale("grid_current",             0.01)
        scale("grid_voltage_b",           0.1)
        scale("grid_current_b",           0.01)
        scale("grid_voltage_c",           0.1)
        scale("grid_current_c",           0.01)
        scale("grid_energy_daily",        0.01)
        scale("grid_energy_total",        0.01)
        scale("elec_sales_daily",         0.01)
        scale("elec_sales_total",         0.01)
        scale("pv_energy_daily",          0.01)
        scale("pv_energy_total",          0.01)
        scale("pv_rated_power",           0.001)
        scale("battery_charged_daily",    0.01)
        scale("battery_discharged_daily", 0.01)
        scale("battery_charged_total",    0.01)
        scale("battery_discharged_total", 0.01)
        scale("battery_max_charge",       0.01)
        scale("battery_max_discharge",    0.01)
        scale("battery_rated_energy",     0.001)
        scale("forced_power",             0.001)

        return data

    # ── Microinverters (undocumented blocks, see const.MI_*) ───────────────────
    async def async_read_microinverters(self) -> list[dict[str, Any]]:
        """Read every microinverter block until the first empty slot."""
        result: list[dict[str, Any]] = []
        for index in range(MI_MAX_COUNT):
            regs = await self._read_holding(index * MI_BLOCK_SIZE, MI_BLOCK_SIZE)
            parsed = parse_microinverter(regs)
            if parsed is None:
                break
            parsed["index"] = index
            result.append(parsed)
        return result

    async def _optional_read(self, data: dict[str, Any], key: str, coro) -> None:
        """Read a register the firmware may lack into data[key], or None."""
        data[key] = None
        if self._optional.get(key) is False:
            coro.close()
            return
        try:
            data[key] = await coro
        except (ModbusException, ConnectionError, OSError) as exc:
            _LOGGER.debug("Register read failed for %s: %s", key, exc)
            self._optional.setdefault(key, False)
            return
        self._optional[key] = True

    async def _read_power_limits(self, data: dict[str, Any]) -> None:
        """Read the five V1.6 power limits as raw W (POWER_LIMIT_NONE = none)."""
        for key in POWER_LIMIT_KEYS:
            data[key] = None
        block: dict[str, Any] = {}
        await self._optional_read(
            block, "power_limits", self._read_holding(REG_POWER_LIMITS[0], 10)
        )
        regs = block["power_limits"]
        if regs is None:
            return
        for i, key in enumerate(POWER_LIMIT_KEYS):
            data[key] = _regs_to_uint32(regs[2 * i:2 * i + 2])

    async def _read_phases_b_c(self, data: dict[str, Any]) -> None:
        """Read phases B and C into data (raw values, scaled by the caller).

        Single-phase sites (and firmware without these registers) get None,
        and the registers are not read again until the next connection.
        """
        keys = ("grid_voltage_b", "grid_current_b", "grid_voltage_c", "grid_current_c")
        for key in keys:
            data[key] = None
        if self._three_phase is False:
            return
        try:
            regs = await self._read_holding(REG_GRID_PHASE_BC[0], 4)
        except (ModbusException, ConnectionError, OSError) as exc:
            _LOGGER.debug("Phase B/C read failed: %s", exc)
            if self._three_phase is None:
                self._three_phase = False
            return
        voltage_b, current_b, voltage_c, current_c = regs[:4]
        if self._three_phase is None:
            self._three_phase = bool(voltage_b or voltage_c)
            if not self._three_phase:
                return
        data["grid_voltage_b"] = voltage_b
        data["grid_current_b"] = struct.unpack(">h", struct.pack(">H", current_b))[0]
        data["grid_voltage_c"] = voltage_c
        data["grid_current_c"] = struct.unpack(">h", struct.pack(">H", current_c))[0]

    # ── Write commands ─────────────────────────────────────────────────────────
    async def async_set_remote_control(self, enabled: bool) -> None:
        await self._write_uint16(REG_COMM_CONTROL_MODE[0], 1 if enabled else 0)

    async def async_set_forced_command(self, cmd: int) -> None:
        """0=ForceCharge, 1=ForceDischarge, 2=Auto (Administrado por batería)."""
        await self._write_uint16(REG_FORCED_CMD[0], cmd)

    async def async_set_forced_mode(self, mode: int) -> None:
        """0=TargetSOC, 1=Duration, 2=Both."""
        await self._write_uint16(REG_FORCED_MODE[0], mode)

    async def async_set_forced_target_soc(self, soc: int) -> None:
        await self._write_uint16(REG_FORCED_TARGET_SOC[0], int(soc))

    async def async_set_forced_duration(self, minutes: int) -> None:
        await self._write_uint16(REG_FORCED_DURATION[0], int(minutes))

    async def async_set_forced_power(self, power_kw: float) -> None:
        """Write power in kW; register expects W (×1000)."""
        await self._write_uint32(REG_FORCED_POWER[0], int(power_kw * 1000))

    async def async_set_dispatch_power(self, power_w: int) -> None:
        """Signed watts: negative=charge, positive=discharge."""
        await self._write_int32(REG_DISPATCH_POWER[0], int(power_w))

    async def async_set_power_limit(self, key: str, watts: int) -> None:
        """Write one of POWER_LIMIT_KEYS in W (POWER_LIMIT_NONE lifts it)."""
        address = REG_POWER_LIMITS[0] + 2 * POWER_LIMIT_KEYS.index(key)
        await self._write_uint32(address, watts)

    async def async_set_pv_fixed_power(self, watts: int) -> None:
        await self._write_uint32(REG_PV_FIXED_POWER[0], watts)

    async def async_set_active_power_pct(self, pct: float) -> None:
        """0–100 %, register scale ×10."""
        await self._write_uint16(REG_COMM_CONTROL_MODE[0], 1)  # ensure remote
        await self._write_uint16(REG_ACTIVE_POWER_PCT[0], int(pct * 10))

    async def async_reset_gateway(self) -> None:
        await self._write_uint16(REG_RESET[0], 0)
