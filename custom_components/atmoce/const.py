"""Constants for the Atmoce Battery integration."""

DOMAIN = "atmoce"
DEFAULT_PORT = 502
DEFAULT_SLAVE = 1
DEFAULT_SCAN_INTERVAL = 10  # seconds
MODBUS_TIMEOUT = 10
MODBUS_RETRY_COUNT = 3       # consecutive failures before Cloud fallback
# The Open API serves data that is already up to 15 minutes old, so asking it
# again on the Modbus cadence would only add load to someone else's service.
# Modbus keeps being retried every DEFAULT_SCAN_INTERVAL regardless, so the
# gateway coming back is still noticed within seconds.
CLOUD_FETCH_INTERVAL = 15 * 60  # seconds
CLOUD_BASE_URL = "https://www.atmocecloud.com/openapi/v1"

# ── Battery model catalogue ──────────────────────────────────────────────────
# Keys are shown in the config flow selector.
# charge_kw  : max continuous charge power (kW)
# discharge_kw: max continuous discharge power (kW)
# peak_kw    : max peak discharge power (kW)
# capacity_kwh: usable battery capacity (kWh)
BATTERY_MODELS: dict[str, dict] = {
    "MS-7K-U": {
        "label": "Atmoce MS-7K-U (7 kWh)",
        "capacity_kwh": 7.0,
        "charge_kw": 3.75,
        "discharge_kw": 4.5,
        "peak_kw": 5.0,
    },
    "MS-14K-U": {
        "label": "Atmoce MS-14K-U (14 kWh — 2×MS-7K-U)",
        "capacity_kwh": 14.0,
        "charge_kw": 7.5,
        "discharge_kw": 9.0,
        "peak_kw": 10.0,
    },
    "manual": {
        "label": "Manual — enter battery specs",
        "capacity_kwh": None,
        "charge_kw": None,
        "discharge_kw": None,
        "peak_kw": None,
    },
}

# ── Modbus register map ──────────────────────────────────────────────────────
# (address, data_type, scale, unit, description)
# data_type: "uint16" | "int16" | "uint32" | "int32" | "uint64"
REG_SN                        = (60000, "str10", 1,      None,  "Serial number")
REG_HW_VERSION                = (60010, "uint16", 1,     None,  "Hardware version")
REG_FW_VERSION                = (60011, "str15", 1,      None,  "Firmware version")
REG_PROTOCOL_VERSION          = (60026, "uint16", 1,     None,  "Protocol version 0x0105=V1.5")
REG_PV_RATED_POWER            = (60027, "uint32", 0.001, "kW",  "Rated PV power (all MIs)")
REG_BATTERY_RATED_POWER       = (60029, "uint32", 0.001, "kW",  "Rated battery power")
REG_BATTERY_RATED_ENERGY      = (60031, "uint32", 0.001, "kWh", "Rated battery energy")
# Clock (fw ≥ 01.01.00.28). 60062 is the UTC offset with the sign reversed: a
# gateway in Spain (UTC+1) reads -3600, and 60064 = 60060 + 3600 there.
REG_SYSTEM_TIME               = (60060, "uint32", 1,     "s",   "UTC time, Unix seconds")
REG_STATION_STATUS            = (60066, "uint16", 1,     None,  "Power station status 0=Normal 1=Fault")
REG_BATTERY_STATUS            = (60067, "uint16", 1,     None,  "Battery status 1=Chg 2=Dischg 99=Idle")
REG_BATTERY_MODE              = (60068, "uint16", 1,     None,  "Operating mode 1=SelfUse 2=TOU 10=Remote")
REG_PV_POWER                  = (60069, "uint32", 1,     "W",   "PV generation power")
REG_BATTERY_POWER             = (60071, "int32",  1,     "W",   "Battery charge/discharge power")
REG_GRID_POWER                = (60073, "int32",  1,     "W",   "Grid active power")
REG_PV_REACTIVE_POWER         = (60075, "int32",  1,     "var", "PV reactive power")
REG_BATTERY_REACTIVE_POWER    = (60077, "int32",  1,     "var", "Battery reactive power")
REG_GRID_VOLTAGE              = (60089, "uint16", 0.1,   "V",   "Grid voltage (single-phase) / phase A")
REG_GRID_CURRENT              = (60090, "int16",  0.01,  "A",   "Grid current (single-phase) / phase A")
# Phases B and C (three-phase sites, e.g. MC100-T): 60091 voltage B, 60092
# current B, 60093 voltage C, 60094 current C, same types and scales as phase A.
# A single-phase gateway reads them back as zeros (checked on an MC100,
# firmware 01.01.00.30.06), so they are read as one block of four.
REG_GRID_PHASE_BC             = (60091, "block4", 1,     None,  "Grid voltage/current, phases B and C")
REG_BATTERY_SOC               = (60095, "uint16", 1,     "%",   "Battery SOC")
REG_GRID_STATUS               = (60096, "uint16", 1,     None,  "Grid status 0=OnGrid 1=OffGrid (protocol V1.5+)")
# Added in the same revision as 60096 (gateway firmware 01.01.00.25+), so it is
# gated on the same protocol version. Unlike 60067 it also reports batteries
# that are shut down or have an active alarm.
REG_BATTERY_RUNNING_STATUS    = (60098, "uint16", 1,     None,  "0=Idle 1=Charging 2=Discharging 3=Shutdown 4=Faulty (protocol V1.5+)")
REG_PV_ENERGY_TOTAL           = (60160, "uint64", 0.01,  "kWh", "Cumulative PV generation")
REG_PV_ENERGY_DAILY           = (60164, "uint32", 0.01,  "kWh", "Daily PV generation")
REG_BATTERY_CHARGED_TOTAL     = (60166, "uint64", 0.01,  "kWh", "Cumulative battery charged")
REG_BATTERY_CHARGED_DAILY     = (60170, "uint32", 0.01,  "kWh", "Daily battery charged")
REG_BATTERY_DISCHARGED_TOTAL  = (60172, "uint64", 0.01,  "kWh", "Cumulative battery discharged")
REG_BATTERY_DISCHARGED_DAILY  = (60176, "uint32", 0.01,  "kWh", "Daily battery discharged")
REG_ELECTRICITY_SALES_TOTAL   = (60178, "uint64", 0.01,  "kWh", "Cumulative electricity sold")
REG_ELECTRICITY_SALES_DAILY   = (60182, "uint32", 0.01,  "kWh", "Daily electricity sold")
REG_GRID_ENERGY_TOTAL         = (60184, "uint64", 0.01,  "kWh", "Cumulative grid purchase")
REG_GRID_ENERGY_DAILY         = (60188, "uint32", 0.01,  "kWh", "Daily grid purchase")
REG_BATTERY_MAX_CHARGE        = (60200, "uint32", 0.01,  "kW",  "Max charging power limit")
REG_BATTERY_MAX_DISCHARGE     = (60202, "uint32", 0.01,  "kW",  "Max discharging power limit")

# ── Microinverter blocks (undocumented) ──────────────────────────────────────
# Not in the Gateway Modbus Protocol Interface V1.2, found by reading the
# gateway: each microinverter the gateway manages has a block of
# MI_BLOCK_SIZE holding registers, the first at address 0, the next at 100, and
# so on. An empty slot reads back as zeros (it does not time out), so the scan
# stops at the first block without a serial number. Reads of more than 100
# registers time out on the gateway, hence one read per block.
# Offsets are relative to the start of the block. Counters are U32
# (high word first) even where the high word is always 0 so far.
# Verified on 2-in-1 microinverters (two panels each), firmware 01.02.00.00.13/17:
# the per-channel powers add up to the microinverter AC power, the AC powers to
# REG_PV_POWER, the lifetime counters to REG_PV_ENERGY_TOTAL and the daily
# counters to REG_PV_ENERGY_DAILY.
MI_BLOCK_SIZE    = 100
MI_MAX_COUNT     = 50            # safety cap on the scan
MI_SCAN_INTERVAL = 60            # seconds; the gateway refreshes these slowly
# A gateway without these blocks may not answer at all, and every read would
# then hold the poll for the Modbus timeout. After MI_MAX_FAILURES failed
# reads in a row they are only retried every MI_RETRY_AFTER seconds, but only
# while they have never been read since start-up: a gateway that has them and
# drops out for a while (reboot, Wi-Fi) keeps being retried every minute.
MI_MAX_FAILURES  = 3
MI_RETRY_AFTER   = 3600          # seconds
# Values that describe this moment rather than a total. A failed read blanks
# them instead of showing the last ones as if they were current.
MI_LIVE_KEYS         = ("ac_power", "ac_voltage", "ac_frequency", "temperature")
MI_CHANNEL_LIVE_KEYS = ("power", "dc_voltage", "dc_current")
# A lifetime counter rising faster than the rated power allows (with this
# margin) is held until the next read confirms it, so a single corrupted high
# reading cannot become the new floor of a total_increasing counter.
MI_JUMP_MARGIN   = 1.5
MI_OFF_SN        = (1, 6)        # STR, 12 chars, e.g. "ES26721C4D3"
MI_OFF_FW        = (12, 7)       # STR, e.g. "01.02.00.00.17"
MI_OFF_RATED_POWER = 28          # U16, W
MI_OFF_CHANNELS  = 29            # U16, number of PV inputs (panels)
MI_OFF_AC_POWER  = 40            # U32, W
MI_OFF_ENERGY_TOTAL = 70         # U32, 0.01 kWh
MI_OFF_ENERGY_DAILY = 72         # U32, 0.01 kWh
MI_OFF_AC_VOLTAGE   = 80         # U16, 0.1 V
MI_OFF_AC_FREQUENCY = 81         # U16, 0.01 Hz
MI_OFF_TEMPERATURE  = 82         # I16, 0.1 °C (inferred: 22-29 °C on a sunny November noon;
                                 # read as signed so that a sub-zero reading stays negative)
# Per PV input (channel): U32 power (W), U32 lifetime energy, U32 daily energy
# (both 0.01 kWh), then DC voltage (0.1 V) and DC current (0.01 A).
MI_CHANNELS = (
    {"power": 47, "energy_total": 49, "energy_daily": 51, "dc_voltage": 78, "dc_current": 79},
    {"power": 57, "energy_total": 59, "energy_daily": 61, "dc_voltage": 85, "dc_current": 86},
)
MI_NOT_AVAILABLE = 0xFFFF        # unused inputs read back as 65535
# Signed values (temperature) read back as 0x7FFF at night, while the
# microinverter is asleep (3276.7 °C once scaled).
MI_NOT_AVAILABLE_I16 = 0x7FFF

# REG_GRID_STATUS exists from this REG_PROTOCOL_VERSION on (V1.5)
GRID_STATUS_MIN_PROTOCOL = 0x0105
# The power limits (60318-60326), PV setpoint (60330) and system time (60060)
# are read from V1.6 on. The spec gates them on firmware 01.01.00.28/29, which a
# V1.6 gateway already has; a gateway that still fails the read gets None.
POWER_LIMITS_MIN_PROTOCOL = 0x0106

# Writable registers
REG_COMM_CONTROL_MODE         = (60301, "uint16", 1,     None,  "0=Local 1=Remote")
REG_ACTIVE_POWER_FIXED        = (60302, "uint32", 0.001, "kW",  "Active power fixed setpoint")
REG_ACTIVE_POWER_PCT          = (60304, "uint16", 0.1,   "%",   "Active power percentage [0,100]")
REG_FORCED_CMD                = (60310, "uint16", 1,     None,  "0=ForceCharge 1=ForceDischarge 2=Exit 4=SelfConsumption 99=Standby")
REG_FORCED_MODE               = (60311, "uint16", 1,     None,  "0=TargetSOC 1=Duration 2=Either 3=Neither")
REG_FORCED_TARGET_SOC         = (60312, "uint16", 1,     "%",   "Forced charge/discharge target SOC")
REG_FORCED_DURATION           = (60313, "uint16", 1,     "min", "Forced charge/discharge duration [0,1440]")
REG_FORCED_POWER              = (60314, "uint32", 0.001, "kW",  "Forced charge/discharge power")
REG_DISPATCH_POWER            = (60316, "int32",  1,     "W",   "<0=charge >0=discharge")
# Five U32 limits in W, 0xFFFFFFFF = no limit (V1.6). Writable only while
# 60301 is 1 or 60310 is not 2, i.e. while the battery is not self-managed.
REG_POWER_LIMITS              = (60318, "block10", 1,    "W",   "Charge/discharge/PV/export/import limits")
# PV active power setpoint (V1.6, needs 60301 = 1). 60332 is not used: the spec
# says it is the same as 60316, which the dispatch power number already drives.
REG_PV_FIXED_POWER            = (60330, "uint32", 1,     "W",   "PV active power setpoint")
REG_RESET                     = (60400, "uint16", 1,     None,  "Write 0 to reset gateway")

# ── Battery SOC limits (web portal / private API) ────────────────────────────
# These battery SOC limits are not exposed over Modbus (60200/60202 are
# read-only power limits and there is no reserved-SOC register). They are the
# charge / discharge / backup-reserve limits editable in the ATMOZEN app, and are
# read/written through the same private API the web portal uses, authenticated
# with the owner's normal login (email + password) — not the partner Open API.
#
# Field names in the storageModel object (POST .../web/storageModel/changeModel):
WEB_FIELD_CHARGE_CUTOFF_SOC    = "storageChargeCutoffSoc"     # charge limit
WEB_FIELD_DISCHARGE_CUTOFF_SOC = "storageDischargeCutoffSoc"  # discharge limit
WEB_FIELD_BACKUP_SOC           = "backupSoc"                  # safety/backup reserve

# Coordinator data keys for the SOC limits
KEY_END_OF_CHARGE_SOC    = "end_of_charge_soc"
KEY_END_OF_DISCHARGE_SOC = "end_of_discharge_soc"
KEY_BATTERY_RESERVED_SOC = "battery_reserved_soc"

# SOC ranges (charge/discharge per the Modbus/Cloud docs; reserve is dynamic)
END_OF_CHARGE_SOC_MIN    = 80
END_OF_CHARGE_SOC_MAX    = 100
END_OF_DISCHARGE_SOC_MIN = 0
END_OF_DISCHARGE_SOC_MAX = 30

# ── Standing policy, also from the web portal ────────────────────────────────
# What the battery does when nobody is commanding it — the counterpart to the
# Modbus forced commands, which are momentary and need remote control. These
# settings persist in the portal and survive restarts of anything.
WEB_FIELD_WORK_MODEL             = "workModel"
WEB_FIELD_GRID_CHARGE            = "gridCharge"
WEB_FIELD_GRID_CHARGE_POWER      = "gridChargeMaxPower"
WEB_FIELD_GRID_CHARGE_CUTOFF_SOC = "storageGridChargeCutoffSoc"
WEB_FIELD_SELL_TO_GRID           = "storageSellToGridStatus"
WEB_FIELD_SELL_TO_GRID_POWER     = "storageSellToGridMaxPower"
WEB_FIELD_SELL_TO_GRID_UP_SOC    = "storageSellToGridUpSOC"
# Server-imposed ceilings for the two power fields, read-only.
WEB_FIELD_GRID_CHARGE_POWER_MAX  = "gridChargeMaxPowerLimitUp"
WEB_FIELD_SELL_TO_GRID_POWER_MAX = "storageSellToGridMaxPowerLimitUp"

KEY_WORK_MODE               = "work_mode"
KEY_GRID_CHARGE             = "grid_charge"
KEY_GRID_CHARGE_POWER       = "grid_charge_max_power"
KEY_GRID_CHARGE_CUTOFF_SOC  = "grid_charge_cutoff_soc"
KEY_SELL_TO_GRID            = "sell_to_grid"
KEY_SELL_TO_GRID_POWER      = "sell_to_grid_max_power"
KEY_SELL_TO_GRID_UP_SOC     = "sell_to_grid_up_soc"
KEY_GRID_CHARGE_POWER_MAX   = "grid_charge_max_power_limit"
KEY_SELL_TO_GRID_POWER_MAX  = "sell_to_grid_max_power_limit"

# workModel values. Inferred from a station reading 1 while the Modbus
# battery_mode register also read 1 (self_consumption); TOU is the only other
# mode the portal offers. Not seen written down in any Atmoce document.
WORK_MODE_SELF_POWERED = 1
WORK_MODE_TOU          = 2

# How often to re-read the portal. Settings can be changed from the ATMOZEN app
# and nothing tells us when that happens, so it has to be polled — but slowly:
# this is an undocumented API and the Modbus loop already runs every few seconds.
WEB_REFRESH_SECONDS = 15 * 60

# ── Forced command option values ─────────────────────────────────────────────
FORCED_CMD_CHARGE    = 0
FORCED_CMD_DISCHARGE = 1
FORCED_CMD_AUTO      = 2   # "Administrado por batería"
# Added to 60310 in protocol V1.6. A Modbus command, so it holds only under
# remote control, unlike FORCED_CMD_AUTO, which hands control back.
FORCED_CMD_STANDBY = 99   # neither charges nor discharges
# V1.6 also lists 4 (self-consumption), but it is not offered: on a real MC100
# (firmware 01.01.00.30.06, self-consumption mode) writing 4 made the gateway
# drop remote control and reset 60310 to 2 by itself, i.e. "battery managed".

# Power limits, in register order from REG_POWER_LIMITS. Battery ones first.
POWER_LIMIT_KEYS = (
    "battery_charge_limit",
    "battery_discharge_limit",
    "pv_power_limit",
    "grid_export_limit",
    "grid_import_limit",
)
POWER_LIMIT_NONE = 0xFFFFFFFF
# The grid limits have no rated power to top out at, so their number entities
# stop here, and this value, like each rated maximum, means "no limit".
GRID_LIMIT_MAX_KW = 50.0

FORCED_MODE_SOC      = 0
FORCED_MODE_DURATION = 1
FORCED_MODE_BOTH     = 2
FORCED_MODE_NONE     = 3   # V1.6: ignore target SOC and duration, run until exited

# ── Config entry keys ────────────────────────────────────────────────────────
CONF_HOST             = "host"
CONF_PORT             = "port"
CONF_SLAVE            = "slave"
CONF_BATTERY_MODEL    = "battery_model"
CONF_BATTERY_COUNT    = "battery_count"   # stacked units of the same model
CONF_CAPACITY_KWH     = "capacity_kwh"
CONF_CHARGE_KW        = "charge_kw"
CONF_DISCHARGE_KW     = "discharge_kw"
CONF_CLOUD_ENABLED    = "cloud_enabled"
CONF_CLOUD_APP_KEY    = "cloud_app_key"
CONF_CLOUD_APP_SECRET = "cloud_app_secret"
CONF_CLOUD_WEB_EMAIL    = "cloud_web_email"     # atmocecloud.com login (for SOC limits)
CONF_CLOUD_WEB_PASSWORD = "cloud_web_password"
CONF_RETRY_COUNT      = "modbus_retry_count"

# Stacked batteries of the same model. Capacity adds up unit by unit; the power
# figures are multiplied too, which assumes the gateway is not the limiting
# factor. Anyone whose inverter caps total power can enter the real totals with
# the manual battery option instead.
DEFAULT_BATTERY_COUNT = 1
MAX_BATTERY_COUNT     = 16

# A count of zero is a gateway with no Atmoce battery behind it (MC100 with only
# microinverters). The device is then named after the gateway, and only the
# grid, solar and system entities are created.
NO_BATTERY_MODEL      = "MC100"

# The only battery Atmoce actually ships as a unit. MS-14K-U is two of these in
# one box, so setup asks for a count instead of a model. The catalogue keeps
# both: entries created before the count existed still carry "MS-14K-U", and
# that string is the device model shown in Home Assistant.
UNIT_BATTERY_MODEL = "MS-7K-U"

# Routing flag on the battery step — never stored in the config entry.
CONF_MANUAL_SPECS = "manual_specs"

# Credentials live in entry.data only. The options flow edits them in place there
# instead of writing a second copy into entry.options, so a secret is never
# persisted twice on disk.
CREDENTIAL_KEYS = (
    CONF_CLOUD_APP_KEY,
    CONF_CLOUD_APP_SECRET,
    CONF_CLOUD_WEB_EMAIL,
    CONF_CLOUD_WEB_PASSWORD,
)

# Base host for the private web-portal API (login + storageModel)
CLOUD_WEB_BASE_URL = "https://www.atmocecloud.com"

# ── Active data source ───────────────────────────────────────────────────────
SOURCE_MODBUS = "Modbus"
SOURCE_CLOUD  = "Cloud"
