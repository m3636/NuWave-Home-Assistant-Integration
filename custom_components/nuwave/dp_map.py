"""Single source of truth for the OxyPure 47010 Tuya data point (DP) map.

Only the fan speed DP was confirmed against real hardware at the time of
writing. Every other entry is a DRAFT based on the NuWave Connect app's UI and
Tuya's standard air purifier schema and is flagged ``verified=False``.
Correct them here; nothing else in the integration hard-codes a DP id.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.util.percentage import (
    ordered_list_item_to_percentage,
    percentage_to_ordered_list_item,
)

# --- DP ids ---------------------------------------------------------------
# Confirmed on a real OxyPure 47010 (Tuya LAN v3.5) by toggle-and-diff, except
# where marked unverified. NuWave uses custom ids (101+), not Tuya standard ids.
DP_POWER = "1"             # bool (device cycles power itself while Eco is on)
DP_AIR_QUALITY = "2"       # numeric, live, ~1..33
DP_MODE = "3"              # enum "Manual" | "Auto"
DP_FAN_SPEED = "4"         # enum "1" (Low) .. "6" (High); reads "cancel" when off
DP_TIMER = "19"            # enum, see TIMER_OPTIONS
DP_TIMER_REMAINING = "20"  # numeric minutes remaining (30..720 seen)
DP_ODOR = "105"            # enum "1".."3" odor level (confirmed against app bars)
DP_FILTER_CLEAN_A = "101"  # bool clean-filter indicator (read-only, cleared by app reset)
DP_TURBO = "103"           # enum, see TURBO_OPTIONS
DP_ULTIMATE_CLEAN = "104"  # bool
DP_SLEEP = "106"           # bool
DP_ECO = "107"             # bool
DP_FILTER_CLEAN_B = "109"  # bool clean-filter indicator (read-only, mirrors 101)
# DP110: possible replace-filter indicator, UNVERIFIED (light was off) -> exposed disabled.
DP_FILTER_REPLACE = "110"
# Quiet Alarm (mute) is app-only and does nothing on the device: not exposed.
# DP21 is unidentified (NOT odor); DP5-18, 22+, 102, 108 unused.

# --- value vocabularies ---------------------------------------------------
MODE_VALUES = {"auto": "Auto", "manual": "Manual"}  # HA preset -> device value
FAN_SPEEDS = ["1", "2", "3", "4", "5", "6"]  # ordered slowest -> fastest
PRESET_MODES = ["auto"]
# select option -> device value (confirmed)
TIMER_OPTIONS = {"0.5h": "0", "1h": "1", "2h": "2", "4h": "3", "8h": "4", "12h": "5", "off": "6"}
TURBO_OPTIONS = {"0.5h": "1", "1h": "2", "2h": "3", "off": "4"}


@dataclass(frozen=True)
class DpSpec:
    """One data point and the entity metadata derived from it."""

    key: str
    dp: str
    verified: bool = True
    options: dict[str, str] = field(default_factory=dict)
    enabled_default: bool = True


SENSORS = [
    DpSpec("air_quality", DP_AIR_QUALITY),
    DpSpec("odor", DP_ODOR),
    DpSpec("timer_remaining", DP_TIMER_REMAINING),
]
BINARY_SENSORS = [
    DpSpec("clean_filter", DP_FILTER_CLEAN_A),
    DpSpec("clean_filter_b", DP_FILTER_CLEAN_B, enabled_default=False),
    DpSpec("replace_filter", DP_FILTER_REPLACE, verified=False, enabled_default=False),
]
SWITCHES = [
    DpSpec("ultimate_clean", DP_ULTIMATE_CLEAN),
    DpSpec("sleep", DP_SLEEP),
    DpSpec("eco", DP_ECO),
]
BUTTONS: list[DpSpec] = []  # filter reset write path not identified yet
SELECTS = [
    DpSpec("timer", DP_TIMER, options=TIMER_OPTIONS),
    DpSpec("turbo", DP_TURBO, options=TURBO_OPTIONS),
]


def speed_to_percentage(value: str | None) -> int | None:
    """Map a fan speed enum value to 1..100 using HA's ordered-list convention."""
    if value not in FAN_SPEEDS:
        return None
    return ordered_list_item_to_percentage(FAN_SPEEDS, value)


def percentage_to_speed(percentage: int) -> str:
    """Map 1..100 to the matching enum step."""
    return percentage_to_ordered_list_item(FAN_SPEEDS, percentage)
