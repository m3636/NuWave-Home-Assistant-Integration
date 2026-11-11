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
DP_POWER = "1"            # bool                                   (unverified)
DP_AIR_QUALITY = "2"      # int/enum, higher = worse               (unverified)
DP_MODE = "3"             # enum: auto | ultimate_clean | manual   (unverified)
DP_FAN_SPEED = "4"        # enum, see FAN_SPEEDS                   (id unverified)
DP_ODOR = "5"             # int/enum                               (unverified)
DP_TIMER = "6"            # enum, see TIMER_OPTIONS                (unverified)
DP_TURBO = "7"            # bool                                   (unverified)
DP_SLEEP = "8"            # bool                                   (unverified)
DP_ECO = "9"              # bool                                   (unverified)
DP_QUIET_ALARM = "10"     # bool                                   (unverified)
DP_FILTER_CLEAN = "11"    # int percent remaining                  (unverified)
DP_FILTER_REPLACE = "12"  # int percent remaining                  (unverified)
DP_RESET_CLEAN = "13"     # bool, write True to reset              (unverified)
DP_RESET_REPLACE = "14"   # bool, write True to reset              (unverified)

# --- value vocabularies ---------------------------------------------------
MODES = ["auto", "ultimate_clean", "manual"]
FAN_SPEEDS = ["low", "medium", "high"]  # ordered slowest -> fastest
TIMER_OPTIONS = ["off", "0.5h", "1h", "2h", "4h", "8h", "12h"]
# Preset modes exposed on the fan entity (subset of MODES).
PRESET_MODES = ["auto", "ultimate_clean"]


@dataclass(frozen=True)
class DpSpec:
    """Describes one data point and the entity metadata derived from it."""

    key: str
    dp: str
    verified: bool = False
    options: list[str] = field(default_factory=list)


SENSORS = [
    DpSpec("air_quality", DP_AIR_QUALITY),
    DpSpec("odor", DP_ODOR),
    DpSpec("filter_clean_remaining", DP_FILTER_CLEAN),
    DpSpec("filter_replace_remaining", DP_FILTER_REPLACE),
]
SWITCHES = [
    DpSpec("turbo", DP_TURBO),
    DpSpec("sleep", DP_SLEEP),
    DpSpec("eco", DP_ECO),
    DpSpec("quiet_alarm", DP_QUIET_ALARM),
]
BUTTONS = [
    DpSpec("reset_clean_filter", DP_RESET_CLEAN),
    DpSpec("reset_replace_filter", DP_RESET_REPLACE),
]
SELECTS = [DpSpec("timer", DP_TIMER, options=TIMER_OPTIONS)]


def speed_to_percentage(value: str | None) -> int | None:
    """Map a fan speed enum value to 1..100 using HA's ordered-list convention."""
    if value not in FAN_SPEEDS:
        return None
    return ordered_list_item_to_percentage(FAN_SPEEDS, value)


def percentage_to_speed(percentage: int) -> str:
    """Map 1..100 to the matching enum step."""
    return percentage_to_ordered_list_item(FAN_SPEEDS, percentage)
