"""Tests for the undocumented microinverter register blocks."""
import pytest
from pymodbus.exceptions import ModbusException

from custom_components.atmoce.const import MI_BLOCK_SIZE
from custom_components.atmoce.modbus_client import (
    AtmoceModbusClient,
    parse_microinverter,
)


def _ascii(text: str, registers: int) -> list[int]:
    raw = text.encode().ljust(registers * 2, b"\x00")
    return [(raw[i] << 8) | raw[i + 1] for i in range(0, registers * 2, 2)]


# A block read from a real 2-in-1 microinverter (serial number replaced).
_REAL = {11: 1, 28: 1000, 29: 2, 41: 121, 42: 1, 48: 47, 50: 3012, 52: 13,
         54: 1436, 56: 3012, 58: 74, 60: 2121, 62: 14, 64: 1161, 66: 2121,
         71: 5133, 73: 27, 75: 2597, 77: 5133, 78: 372, 79: 137, 80: 2288,
         81: 5001, 82: 292, 83: 65535, 84: 65535, 85: 372, 86: 207,
         87: 65535, 88: 65535, 89: 65535, 90: 65535, 92: 43}


def _block(serial: str = "ES267000001", values: dict[int, int] | None = None) -> list[int]:
    regs = [0] * MI_BLOCK_SIZE
    regs[1:7] = _ascii(serial, 6)
    regs[12:19] = _ascii("01.02.00.00.17", 7)
    for offset, value in (values if values is not None else _REAL).items():
        regs[offset] = value
    return regs


class TestParseMicroinverter:
    def test_real_block(self):
        mi = parse_microinverter(_block())
        assert mi["serial_number"] == "ES267000001"
        assert mi["firmware"] == "01.02.00.00.17"
        assert mi["rated_power"] == 1000
        assert mi["channel_count"] == 2
        assert mi["ac_power"] == 121
        assert mi["energy_total"] == pytest.approx(51.33)
        assert mi["energy_daily"] == pytest.approx(0.27)
        assert mi["ac_voltage"] == pytest.approx(228.8)
        assert mi["ac_frequency"] == pytest.approx(50.01)
        assert mi["temperature"] == pytest.approx(29.2)
        assert len(mi["channels"]) == 2
        one, two = mi["channels"]
        assert (one["power"], two["power"]) == (47, 74)
        assert one["energy_total"] == pytest.approx(30.12)
        assert two["energy_daily"] == pytest.approx(0.14)
        assert one["dc_voltage"] == pytest.approx(37.2)
        assert two["dc_current"] == pytest.approx(2.07)

    def test_channels_add_up(self):
        mi = parse_microinverter(_block())
        one, two = mi["channels"]
        assert one["power"] + two["power"] == mi["ac_power"]
        assert one["energy_total"] + two["energy_total"] == pytest.approx(mi["energy_total"])
        assert one["energy_daily"] + two["energy_daily"] == pytest.approx(mi["energy_daily"])

    def test_empty_slot(self):
        assert parse_microinverter([0] * MI_BLOCK_SIZE) is None

    def test_short_read(self):
        assert parse_microinverter(_block()[:50]) is None

    def test_single_input_has_one_channel(self):
        mi = parse_microinverter(_block(values={**_REAL, 29: 1}))
        assert len(mi["channels"]) == 1

    def test_not_available_reads_as_none(self):
        mi = parse_microinverter(_block(values={**_REAL, 82: 0xFFFF}))
        assert mi["temperature"] is None

    def test_temperature_below_zero(self):
        # -2.5 °C as a signed 16-bit value
        mi = parse_microinverter(_block(values={**_REAL, 82: 0x10000 - 25}))
        assert mi["temperature"] == pytest.approx(-2.5)

    def test_temperature_not_available_at_night(self):
        # Seen on a real gateway: 0x7FFF all night, while the microinverter
        # sleeps; it must not show up as 3276.7 °C
        mi = parse_microinverter(_block(values={**_REAL, 82: 0x7FFF}))
        assert mi["temperature"] is None


class _FakeBlocks:
    def __init__(self, blocks: list[list[int]], fail_at: int | None = None):
        self.blocks = blocks
        self.fail_at = fail_at
        self.reads: list[tuple[int, int]] = []

    async def read_holding(self, address: int, count: int) -> list[int]:
        self.reads.append((address, count))
        index = address // MI_BLOCK_SIZE
        if index == self.fail_at:
            raise ModbusException("timeout")
        return self.blocks[index] if index < len(self.blocks) else [0] * count


def _client(fake: _FakeBlocks) -> AtmoceModbusClient:
    client = AtmoceModbusClient("host", 502, 1)
    client._read_holding = fake.read_holding
    return client


class TestReadMicroinverters:
    @pytest.mark.asyncio
    async def test_stops_at_first_empty_slot(self):
        fake = _FakeBlocks([_block("ES267000001"), _block("ES267000002")])
        mis = await _client(fake).async_read_microinverters()
        assert [m["serial_number"] for m in mis] == ["ES267000001", "ES267000002"]
        assert [m["index"] for m in mis] == [0, 1]
        # two blocks plus the empty third one, never more than 100 registers
        assert fake.reads == [(0, 100), (100, 100), (200, 100)]

    @pytest.mark.asyncio
    async def test_no_microinverter(self):
        assert await _client(_FakeBlocks([])).async_read_microinverters() == []

    @pytest.mark.asyncio
    async def test_read_error_propagates(self):
        fake = _FakeBlocks([_block()], fail_at=0)
        with pytest.raises(ModbusException):
            await _client(fake).async_read_microinverters()


class TestCoordinatorRefresh:
    """The coordinator reads the blocks at most every MI_SCAN_INTERVAL."""

    @pytest.mark.asyncio
    async def test_throttled_and_kept_on_failure(self, coordinator):
        from unittest.mock import AsyncMock

        from custom_components.atmoce.const import MI_SCAN_INTERVAL

        clock = iter([0.0, 10.0, MI_SCAN_INTERVAL + 1, 2 * MI_SCAN_INTERVAL + 2])
        coordinator.hass.loop.time = lambda: next(clock)
        coordinator.firmware_version = "01.02.00.01.17"  # skip identity reads
        coordinator._modbus.async_fetch_all = AsyncMock(return_value={})
        first = [parse_microinverter(_block())]
        coordinator._modbus.async_read_microinverters = AsyncMock(return_value=first)

        data = await coordinator._async_update_data()
        assert data["microinverters"] == first
        await coordinator._async_update_data()          # 10 s later: not re-read
        assert coordinator._modbus.async_read_microinverters.await_count == 1

        coordinator._modbus.async_read_microinverters = AsyncMock(
            side_effect=ModbusException("timeout"))
        data = await coordinator._async_update_data()   # due, but fails
        kept = data["microinverters"][0]
        assert kept["serial_number"] == first[0]["serial_number"]
        assert kept["energy_total"] == first[0]["energy_total"]  # counters kept
        assert kept["ac_power"] is None                  # live values blanked
        assert data["active_source"] == "Modbus"         # main poll unaffected

    @pytest.mark.asyncio
    async def test_failure_blanks_live_values_and_keeps_counters(self, coordinator):
        from unittest.mock import AsyncMock

        from custom_components.atmoce.const import MI_SCAN_INTERVAL

        now = [0.0]
        coordinator.hass.loop.time = lambda: now[0]
        coordinator.firmware_version = "01.02.00.01.17"  # skip identity reads
        coordinator._modbus.async_fetch_all = AsyncMock(return_value={})
        coordinator._modbus.async_read_microinverters = AsyncMock(
            return_value=[parse_microinverter(_block())])
        await coordinator._async_update_data()

        now[0] += MI_SCAN_INTERVAL + 1
        coordinator._modbus.async_read_microinverters = AsyncMock(
            side_effect=TimeoutError())
        mi = (await coordinator._async_update_data())["microinverters"][0]
        assert mi["ac_power"] is None
        assert mi["temperature"] is None
        assert mi["channels"][0]["power"] is None
        assert mi["energy_total"] == pytest.approx(51.33)
        assert mi["channels"][0]["energy_total"] == pytest.approx(30.12)
        assert mi["energy_daily"] == pytest.approx(0.27)

    @pytest.mark.asyncio
    async def test_no_pause_once_the_blocks_have_been_read(self, coordinator):
        """A gateway reboot must not freeze the microinverters for an hour."""
        from unittest.mock import AsyncMock

        from custom_components.atmoce.const import MI_MAX_FAILURES, MI_SCAN_INTERVAL

        now = [0.0]
        coordinator.hass.loop.time = lambda: now[0]
        coordinator.firmware_version = "01.02.00.01.17"  # skip identity reads
        coordinator._modbus.async_fetch_all = AsyncMock(return_value={})
        read = AsyncMock(return_value=[parse_microinverter(_block())])
        coordinator._modbus.async_read_microinverters = read
        await coordinator._async_update_data()

        read.side_effect = TimeoutError()
        for _ in range(MI_MAX_FAILURES + 2):
            now[0] += MI_SCAN_INTERVAL + 1
            await coordinator._async_update_data()
        assert read.await_count == 1 + MI_MAX_FAILURES + 2

    @pytest.mark.asyncio
    async def test_paused_after_repeated_failures(self, coordinator):
        from unittest.mock import AsyncMock

        from custom_components.atmoce.const import (
            MI_MAX_FAILURES,
            MI_RETRY_AFTER,
            MI_SCAN_INTERVAL,
        )

        now = [0.0]
        coordinator.hass.loop.time = lambda: now[0]
        coordinator.firmware_version = "01.02.00.01.17"  # skip identity reads
        coordinator._modbus.async_fetch_all = AsyncMock(return_value={})
        read = AsyncMock(side_effect=TimeoutError())
        coordinator._modbus.async_read_microinverters = read

        for _ in range(MI_MAX_FAILURES):
            await coordinator._async_update_data()
            now[0] += MI_SCAN_INTERVAL + 1
        assert read.await_count == MI_MAX_FAILURES

        # paused: a normal interval later it is not read again
        await coordinator._async_update_data()
        assert read.await_count == MI_MAX_FAILURES

        # retried after MI_RETRY_AFTER, and back to normal once it works
        now[0] += MI_RETRY_AFTER
        read.side_effect = None
        read.return_value = [parse_microinverter(_block())]
        data = await coordinator._async_update_data()
        assert read.await_count == MI_MAX_FAILURES + 1
        assert len(data["microinverters"]) == 1
        assert coordinator._mi_failures == 0


class TestHoldLifetimeCounters:
    def test_lower_or_missing_lifetime_values_are_held(self):
        from custom_components.atmoce.coordinator import _hold_lifetime_counters

        old = parse_microinverter(_block())
        glitched = parse_microinverter(_block(values={**_REAL, 71: 0, 50: 0}))
        glitched["channels"][1]["energy_total"] = None

        held = _hold_lifetime_counters([glitched], [old])[0]
        assert held["energy_total"] == pytest.approx(old["energy_total"])
        assert held["channels"][0]["energy_total"] == pytest.approx(30.12)
        assert held["channels"][1]["energy_total"] == pytest.approx(21.21)
        # daily counters reset every night and are left alone
        assert held["energy_daily"] == pytest.approx(0.27)

    def test_higher_values_and_new_serials_pass_through(self):
        from custom_components.atmoce.coordinator import _hold_lifetime_counters

        old = parse_microinverter(_block())
        newer = parse_microinverter(_block(values={**_REAL, 71: 6000}))
        other = parse_microinverter(_block("ES267000002", values={**_REAL, 71: 5}))

        held = _hold_lifetime_counters([newer, other], [old])
        assert held[0]["energy_total"] == pytest.approx(60.0)
        assert held[1]["energy_total"] == pytest.approx(0.05)


class TestLifetimeJumps:
    """A rise beyond the rated power needs a second read to be believed."""

    @staticmethod
    def _with_total(value: int):
        return parse_microinverter(_block(values={**_REAL, 71: value}))

    def test_a_plausible_rise_passes(self):
        from custom_components.atmoce.coordinator import _hold_lifetime_counters

        # 1000 W rated, 60 s: up to 0.025 kWh with the margin; this is 0.01
        held = _hold_lifetime_counters([self._with_total(5134)], [self._with_total(5133)], 60, {})
        assert held[0]["energy_total"] == pytest.approx(51.34)

    def test_a_one_off_spike_is_dropped(self):
        from custom_components.atmoce.coordinator import _hold_lifetime_counters

        pending: dict = {}
        old = self._with_total(5133)
        spike = _hold_lifetime_counters([self._with_total(900000)], [old], 60, pending)[0]
        assert spike["energy_total"] == pytest.approx(51.33)
        after = _hold_lifetime_counters([self._with_total(5134)], [spike], 60, pending)[0]
        assert after["energy_total"] == pytest.approx(51.34)
        assert pending == {}

    def test_a_real_jump_is_confirmed_by_the_next_read(self):
        from custom_components.atmoce.coordinator import _hold_lifetime_counters

        # e.g. the gateway came back after hours offline in daylight
        pending: dict = {}
        old = self._with_total(5133)
        first = _hold_lifetime_counters([self._with_total(5500)], [old], 60, pending)[0]
        assert first["energy_total"] == pytest.approx(51.33)
        second = _hold_lifetime_counters([self._with_total(5501)], [first], 60, pending)[0]
        assert second["energy_total"] == pytest.approx(55.01)

    def test_without_rated_power_any_rise_passes(self):
        from custom_components.atmoce.coordinator import _hold_lifetime_counters

        old = parse_microinverter(_block(values={**_REAL, 28: 0xFFFF}))
        new = parse_microinverter(_block(values={**_REAL, 28: 0xFFFF, 71: 900000}))
        held = _hold_lifetime_counters([new], [old], 60, {})
        assert held[0]["energy_total"] == pytest.approx(9000.0)
