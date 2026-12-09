"""Number platform for Atmoce Battery."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, POWER_LIMIT_KEYS
from .controls import (
    AtmoceBatteryReservedSOC,
    AtmoceDispatchPower,
    AtmoceEndOfChargeSOC,
    AtmoceEndOfDischargeSOC,
    AtmoceForcedDuration,
    AtmoceForcedPower,
    AtmoceGridChargeCutoffSOC,
    AtmoceGridChargePower,
    AtmocePowerLimit,
    AtmocePVFixedPower,
    AtmoceSellToGridPower,
    AtmoceSellToGridUpSOC,
    AtmoceTargetSOC,
)
from .coordinator import AtmoceCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: AtmoceCoordinator = hass.data[DOMAIN][entry.entry_id]
    # Protocol V1.6 controls. The grid and PV ones work without a battery.
    if coordinator.has_v16_controls:
        async_add_entities(
            [
                AtmocePowerLimit(coordinator, key)
                for key in POWER_LIMIT_KEYS
                if coordinator.has_battery or not key.startswith("battery_")
            ]
            + [AtmocePVFixedPower(coordinator)]
        )
    # Every control below drives the battery; a gateway without one gets none.
    if not coordinator.has_battery:
        return
    async_add_entities([
        AtmoceTargetSOC(coordinator),
        AtmoceForcedDuration(coordinator),
        AtmoceForcedPower(coordinator),
        AtmoceDispatchPower(coordinator),
        # Web-portal SOC limits (charge / discharge / backup reserve)
        AtmoceEndOfChargeSOC(coordinator),
        AtmoceEndOfDischargeSOC(coordinator),
        AtmoceBatteryReservedSOC(coordinator),
        # Bounds for the two opt-in behaviours, each nested under its switch
        AtmoceGridChargePower(coordinator),
        AtmoceGridChargeCutoffSOC(coordinator),
        AtmoceSellToGridPower(coordinator),
        AtmoceSellToGridUpSOC(coordinator),
    ])
