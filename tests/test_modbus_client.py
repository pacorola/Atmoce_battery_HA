"""Tests for Modbus register parsing helpers and the fetch-all grid status gating."""
import struct
from unittest.mock import AsyncMock, patch

import pytest
from pymodbus.exceptions import ModbusException

from custom_components.atmoce.modbus_client import (
    AtmoceModbusClient,
    _regs_to_int32,
    _regs_to_str,
    _regs_to_uint32,
    _regs_to_uint64,
)


class TestRegsToUint32:
    def test_zero(self):
        assert _regs_to_uint32([0x0000, 0x0000]) == 0

    def test_max(self):
        assert _regs_to_uint32([0xFFFF, 0xFFFF]) == 0xFFFFFFFF

    def test_typical_power_value(self):
        # 3500 W → 0x00000DAC
        assert _regs_to_uint32([0x0000, 0x0DAC]) == 3500

    def test_high_word(self):
        # Value entirely in the high register
        assert _regs_to_uint32([0x0001, 0x0000]) == 65536

    def test_split_value(self):
        assert _regs_to_uint32([0x0001, 0x0001]) == 65537


class TestRegsToInt32:
    def test_zero(self):
        assert _regs_to_int32([0x0000, 0x0000]) == 0

    def test_positive(self):
        # 3500 W charging
        assert _regs_to_int32([0x0000, 0x0DAC]) == 3500

    def test_negative(self):
        # -3500 W discharging (two's complement)
        raw = struct.unpack(">HH", struct.pack(">i", -3500))
        assert _regs_to_int32(list(raw)) == -3500

    def test_minus_one(self):
        assert _regs_to_int32([0xFFFF, 0xFFFF]) == -1

    def test_min_int32(self):
        # -2147483648
        assert _regs_to_int32([0x8000, 0x0000]) == -2147483648

    def test_max_int32(self):
        # 2147483647
        assert _regs_to_int32([0x7FFF, 0xFFFF]) == 2147483647


class TestRegsToUint64:
    def test_zero(self):
        assert _regs_to_uint64([0, 0, 0, 0]) == 0

    def test_small_value(self):
        # 1 in the lowest register
        assert _regs_to_uint64([0, 0, 0, 1]) == 1

    def test_typical_energy(self):
        # 10000 kWh total (stored as 1000000 with scale 0.01) → 0xF4240
        assert _regs_to_uint64([0x0000, 0x0000, 0x000F, 0x4240]) == 1000000

    def test_high_registers(self):
        # Value in the highest register
        assert _regs_to_uint64([0x0001, 0x0000, 0x0000, 0x0000]) == 2**48


class TestRegsToStr:
    def test_simple_ascii(self):
        # "AB" → 0x4142
        assert _regs_to_str([0x4142]) == "AB"

    def test_serial_number(self):
        # "SN001" packed as registers
        raw = "SN001\x00\x00\x00\x00\x00"
        regs = [struct.unpack(">H", raw[i:i+2].encode("ascii"))[0] for i in range(0, len(raw), 2)]
        assert _regs_to_str(regs) == "SN001"

    def test_strips_null_bytes(self):
        # String with trailing nulls
        assert _regs_to_str([0x4100, 0x0000]) == "A"

    def test_strips_whitespace(self):
        # String with trailing spaces
        assert _regs_to_str([0x4120]) == "A"

    def test_empty(self):
        assert _regs_to_str([0x0000, 0x0000]) == ""


class _FakeRegisters:
    """Serves registers from a dict, records reads, fails on unknown addresses."""

    def __init__(self, regs: dict[int, int]):
        self.regs = regs
        self.reads: list[int] = []

    async def read_holding(self, address: int, count: int) -> list[int]:
        self.reads.append(address)
        if address not in self.regs:
            raise ModbusException(f"unknown address {address}")
        return [self.regs[address]] + [
            self.regs.get(address + i, 0) for i in range(1, count)
        ]


def _client(regs: dict[int, int]):
    client = AtmoceModbusClient("host", 502, 1)
    fake = _FakeRegisters(regs)
    client._read_holding = fake.read_holding
    return client, fake


# Station status, to show the other reads survive a failed grid status read
_BASE = {60066: 0}


class TestGridStatusGating:
    @pytest.mark.asyncio
    async def test_old_protocol_never_reads_grid_status(self):
        client, fake = _client({**_BASE, 60026: 0x0104, 60096: 1})
        data = await client.async_fetch_all()
        assert 60096 not in fake.reads
        assert data["grid_status"] is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("protocol", [0x0105, 0x0106])
    async def test_new_protocol_reads_grid_status(self, protocol):
        client, _ = _client({**_BASE, 60026: protocol, 60096: 1})
        data = await client.async_fetch_all()
        assert data["grid_status"] == 1

    @pytest.mark.asyncio
    async def test_failed_grid_status_read_keeps_the_rest(self):
        client, _ = _client({**_BASE, 60026: 0x0106})
        data = await client.async_fetch_all()
        assert data["grid_status"] is None
        assert data["station_status"] == 0

    @pytest.mark.asyncio
    async def test_protocol_version_is_in_the_data(self):
        client, _ = _client({**_BASE, 60026: 0x0106, 60096: 0})
        data = await client.async_fetch_all()
        assert data["protocol_version"] == 0x0106

    @pytest.mark.asyncio
    async def test_failed_protocol_read_skips_grid_status(self):
        client, fake = _client(_BASE)
        data = await client.async_fetch_all()
        assert data["protocol_version"] is None
        assert data["grid_status"] is None
        assert 60096 not in fake.reads


class TestProtocolVersionCache:
    @pytest.mark.asyncio
    async def test_read_once_per_connection(self):
        client, fake = _client({**_BASE, 60026: 0x0106, 60096: 0})
        await client.async_fetch_all()
        data = await client.async_fetch_all()
        assert fake.reads.count(60026) == 1
        assert data["protocol_version"] == 0x0106
        assert data["grid_status"] == 0

    @pytest.mark.asyncio
    async def test_failed_read_is_retried_next_poll(self):
        client, fake = _client(_BASE)
        await client.async_fetch_all()
        fake.regs[60026] = 0x0105
        fake.regs[60096] = 1
        data = await client.async_fetch_all()
        assert fake.reads.count(60026) == 2
        assert data["grid_status"] == 1


class TestPhasesBC:
    """Phases B and C (60091-60094) are read only on three-phase grids."""

    @pytest.mark.asyncio
    async def test_three_phase_values_are_scaled_and_signed(self):
        # 231.2 V / -5.16 A on B, 229.8 V / 3.07 A on C
        client, _ = _client({**_BASE, 60091: 2312, 60092: 0x10000 - 516,
                             60093: 2298, 60094: 307})
        data = await client.async_fetch_all()
        assert client.three_phase is True
        assert data["grid_voltage_b"] == pytest.approx(231.2)
        assert data["grid_current_b"] == pytest.approx(-5.16)
        assert data["grid_voltage_c"] == pytest.approx(229.8)
        assert data["grid_current_c"] == pytest.approx(3.07)

    @pytest.mark.asyncio
    async def test_single_phase_reads_zero_once_then_stops(self):
        # What a real single-phase MC100 (firmware 01.01.00.30.06) returns
        client, fake = _client({**_BASE, 60089: 2277, 60090: 516, 60091: 0})
        data = await client.async_fetch_all()
        await client.async_fetch_all()
        assert client.three_phase is False
        assert fake.reads.count(60091) == 1
        assert data["grid_voltage_b"] is None
        assert data["grid_current_c"] is None
        assert data["grid_voltage"] == pytest.approx(227.7)   # phase A untouched

    @pytest.mark.asyncio
    async def test_failed_first_read_counts_as_single_phase(self):
        client, fake = _client(_BASE)          # 60091 unknown: read fails
        data = await client.async_fetch_all()
        await client.async_fetch_all()
        assert client.three_phase is False
        assert fake.reads.count(60091) == 1
        assert data["grid_voltage_b"] is None
        assert data["station_status"] == 0   # the rest still read

    @pytest.mark.asyncio
    async def test_three_phase_keeps_reading_and_survives_a_failure(self):
        client, fake = _client({**_BASE, 60091: 2312, 60093: 2298})
        await client.async_fetch_all()
        del fake.regs[60091]
        data = await client.async_fetch_all()
        assert client.three_phase is True
        assert fake.reads.count(60091) == 2
        assert data["grid_voltage_b"] is None

    @pytest.mark.asyncio
    async def test_reconnect_decides_again(self):
        client, fake = _client({**_BASE, 60091: 0})
        await client.async_fetch_all()
        assert client.three_phase is False
        with patch(
            "custom_components.atmoce.modbus_client.AsyncModbusTcpClient"
        ) as mock_cls:
            mock_cls.return_value.connect = AsyncMock(return_value=True)
            await client.async_connect()
        client._read_holding = fake.read_holding
        assert client.three_phase is None


class TestBatteryRunningStatus:
    """60098 shares 60096's protocol gate (both added in V1.5)."""

    @pytest.mark.asyncio
    async def test_read_on_new_protocol(self):
        # A real MC100 (protocol 0x0106) discharging reads 2 here
        client, _ = _client({**_BASE, 60026: 0x0106, 60096: 0, 60098: 2})
        data = await client.async_fetch_all()
        assert data["battery_running_status"] == 2

    @pytest.mark.asyncio
    async def test_old_protocol_never_reads_it(self):
        client, fake = _client({**_BASE, 60026: 0x0104, 60098: 2})
        data = await client.async_fetch_all()
        assert 60098 not in fake.reads
        assert data["battery_running_status"] is None

    @pytest.mark.asyncio
    async def test_failed_read_keeps_grid_status(self):
        client, _ = _client({**_BASE, 60026: 0x0106, 60096: 1})
        data = await client.async_fetch_all()
        assert data["battery_running_status"] is None
        assert data["grid_status"] == 1



class TestV16Registers:
    """Power limits, PV setpoint and clock: protocol V1.6 only."""

    _LIMITS = {
        # charge 3000 W, discharge no limit, PV no limit, export 0, import 6000 W
        60318: 0, 60319: 3000,
        60320: 0xFFFF, 60321: 0xFFFF,
        60322: 0xFFFF, 60323: 0xFFFF,
        60324: 0, 60325: 0,
        60326: 0, 60327: 6000,
    }

    @pytest.mark.asyncio
    async def test_limits_setpoint_and_clock_are_read(self):
        client, _ = _client({
            **_BASE, 60026: 0x0106, **self._LIMITS,
            60060: 0x6B15, 60061: 0x5BA1, 60330: 0x0098, 60331: 0x9680,
        })
        data = await client.async_fetch_all()
        assert data["battery_charge_limit"] == 3000
        assert data["battery_discharge_limit"] == 0xFFFFFFFF
        assert data["pv_power_limit"] == 0xFFFFFFFF
        assert data["grid_export_limit"] == 0
        assert data["grid_import_limit"] == 6000
        assert data["gateway_time"] == 0x6B155BA1
        assert data["pv_fixed_power"] == 10_000_000

    @pytest.mark.asyncio
    async def test_older_protocol_never_reads_them(self):
        client, fake = _client({**_BASE, 60026: 0x0105, **self._LIMITS})
        data = await client.async_fetch_all()
        assert {60318, 60330, 60060}.isdisjoint(fake.reads)
        assert data["grid_import_limit"] is None
        assert data["gateway_time"] is None

    @pytest.mark.asyncio
    async def test_a_failed_first_read_is_not_repeated(self):
        client, fake = _client({**_BASE, 60026: 0x0106})
        await client.async_fetch_all()
        data = await client.async_fetch_all()
        assert fake.reads.count(60318) == 1
        assert fake.reads.count(60330) == 1
        assert data["grid_export_limit"] is None
        assert data["station_status"] == 0

    @pytest.mark.asyncio
    async def test_reactive_power_is_signed(self):
        client, _ = _client({
            **_BASE, 60075: 0, 60076: 191, 60077: 0xFFFF, 60078: 0x10000 - 322,
        })
        data = await client.async_fetch_all()
        assert data["pv_reactive_power"] == 191
        assert data["battery_reactive_power"] == -322

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("key", "address"),
        [
            ("battery_charge_limit", 60318),
            ("battery_discharge_limit", 60320),
            ("pv_power_limit", 60322),
            ("grid_export_limit", 60324),
            ("grid_import_limit", 60326),
        ],
    )
    async def test_each_limit_writes_its_own_register(self, key, address):
        client = AtmoceModbusClient("host", 502, 1)
        client._write_uint32 = AsyncMock()
        await client.async_set_power_limit(key, 0xFFFFFFFF)
        client._write_uint32.assert_awaited_once_with(address, 0xFFFFFFFF)
