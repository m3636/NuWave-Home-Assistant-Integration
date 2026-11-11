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
# Source: one live status snapshot + one write test on a real OxyPure 47010
# (Tuya LAN v3.5). NuWave uses custom ids 101-110, not the standard Tuya
# purifier ids. VERIFIED = confirmed by toggling on hardware.
DP_POWER = "1"            # bool, high confidence (unverified)
DP_AIR_QUALITY = "2"      # numeric value (unverified)
DP_MODE = "3"             # enum "Manual" | "Auto" (maybe "Sleep") (unverified)
DP_FAN_SPEED = "4"        # enum "1".."3" (maybe up to "5"): VERIFIED, writable
DP_TIMER = "19"           # enum, hours setpoint (unverified, options unknown)
DP_RAW_20 = "20"          # numeric: countdown remaining or filter hours (unknown)
DP_RAW_21 = "21"          # numeric: countdown remaining or filter hours (unknown)
DP_ULTIMATE_CLEAN = "101"  # bool (low confidence)
DP_TURBO = "102"          # bool (low confidence)
DP_SLEEP = "104"          # bool (low confidence)
DP_ECO = "106"            # bool (low confidence; 106-110 assignments unclear)
DP_QUIET_ALARM = "110"    # bool (low confidence)
# Unassigned so far: 103 (enum, turbo duration/timer?), 105 (enum, eco level?),
# 107/108/109 (bool: filter resets / indicators). Odor sensor not identified yet.

# --- value vocabularies ---------------------------------------------------
MODE_VALUES = {"auto": "Auto", "manual": "Manual"}  # HA preset -> device value
FAN_SPEEDS = ["1", "2", "3"]  # ordered slowest -> fastest
PRESET_MODES = ["auto"]


@dataclass(frozen=True)
class DpSpec:
    """One data point and the entity metadata derived from it."""

    key: str
    dp: str
    verified: bool = False
    options: list[str] = field(default_factory=list)
    # Unverified writes could do the wrong thing, so such entities start disabled.
    enabled_default: bool = False


SENSORS = [
    DpSpec("air_quality", DP_AIR_QUALITY, enabled_default=True),
    DpSpec("raw_dp_20", DP_RAW_20),
    DpSpec("raw_dp_21", DP_RAW_21),
]
SWITCHES = [
    DpSpec("ultimate_clean", DP_ULTIMATE_CLEAN),
    DpSpec("turbo", DP_TURBO),
    DpSpec("sleep", DP_SLEEP),
    DpSpec("eco", DP_ECO),
    DpSpec("quiet_alarm", DP_QUIET_ALARM),
]
BUTTONS: list[DpSpec] = []  # filter reset DPs not identified yet
SELECTS: list[DpSpec] = []  # timer (DP19) options not identified yet


def speed_to_percentage(value: str | None) -> int | None:
    """Map a fan speed enum value to 1..100 using HA's ordered-list convention."""
    if value not in FAN_SPEEDS:
        return None
    return ordered_list_item_to_percentage(FAN_SPEEDS, value)


def percentage_to_speed(percentage: int) -> str:
    """Map 1..100 to the matching enum step."""
    return percentage_to_ordered_list_item(FAN_SPEEDS, percentage)
