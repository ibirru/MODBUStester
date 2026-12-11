"""TSS Probe Version 1.2 register definitions and display helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


INPUT_BASE = 30001
HOLDING_BASE = 40001
DEFAULT_BAUDRATE = 9600
DEFAULT_SLAVE_ID = 1


@dataclass(frozen=True)
class RegisterBlock:
    start: int
    count: int


INPUT_BLOCKS = (
    RegisterBlock(30001, 38),
    RegisterBlock(30101, 48),
)
HOLDING_BLOCKS = (RegisterBlock(40001, 25),)

REMOTE_COMMAND = 40012
RESET_REMOTE_CALIBRATION = 40013
CALIBRATION_GAS_VALUE = 40009

INPUT_REGISTER_DESCRIPTIONS = {
    30001: "RTC day",
    30002: "RTC month",
    30003: "RTC year (two digits)",
    30004: "Manufacturing day",
    30005: "Manufacturing month",
    30006: "Manufacturing year",
    30007: "Instrument serial number, ASCII character 1",
    30008: "Instrument serial number, ASCII character 2",
    30009: "Instrument serial number, ASCII character 3",
    30010: "Instrument serial number, ASCII character 4",
    30011: "Instrument serial number, ASCII character 5",
    30012: "Instrument serial number, ASCII character 6",
    30013: "Instrument serial number, ASCII character 7",
    30014: "Instrument serial number, ASCII character 8",
    30015: "Instrument serial number, ASCII character 9",
    30016: "Instrument serial number, ASCII character 10",
    30017: "Instrument serial number, ASCII character 11",
    30018: "Instrument serial number, ASCII character 12",
    30019: "Instrument serial number, ASCII character 13",
    30020: "Instrument serial number, ASCII character 14",
    30021: "Instrument serial number, ASCII character 15",
    30022: "Instrument serial number, ASCII character 16",
    30023: "Secondary parameter 1 raw value",
    30024: "Secondary parameter 1 decimal point",
    30025: "Secondary parameter 2 raw value",
    30026: "Secondary parameter 2 decimal point",
    30027: "Secondary parameter 3 raw value",
    30028: "Secondary parameter 3 decimal point",
    30029: "Secondary parameter 4 raw value",
    30030: "Secondary parameter 4 decimal point",
    30031: "Reserved",
    30032: "Operating mode",
    30033: "Diagnostics",
    30034: "Alarms",
    30035: "Calibration status",
    30036: "Gas 1 raw reading",
    30037: "Gas 1 decimal point",
    30038: "Gas 1 mg/L reading",
    30101: "Instrument range low",
    30102: "Instrument range high",
    30103: "Gas name, ASCII character 1",
    30104: "Gas name, ASCII character 2",
    30105: "Gas name, ASCII character 3",
    30106: "Gas name, ASCII character 4",
    30107: "Gas name, ASCII character 5",
    30108: "Gas name, ASCII character 6",
    30109: "Gas name, ASCII character 7",
    30110: "Gas name, ASCII character 8",
    30111: "Gas unit, ASCII character 1",
    30112: "Gas unit, ASCII character 2",
    30113: "Gas unit, ASCII character 3",
    30114: "Gas unit, ASCII character 4",
    30115: "Gas unit, ASCII character 5",
    30116: "Gas unit, ASCII character 6",
    30117: "Gas unit, ASCII character 7",
    30118: "Gas unit, ASCII character 8",
    30119: "Calibration standard used",
    30120: "IR90 zero counts",
    30121: "IR90 span counts",
    30122: "IR90 raw counts",
    30123: "IR90 sensor voltage (mV)",
    30124: "IR180 zero counts",
    30125: "IR180 span counts",
    30126: "IR180 raw counts",
    30127: "IR180 sensor voltage (mV)",
    30128: "Reserved",
    30129: "Reserved",
    30130: "Reserved",
    30131: "Reserved",
    30132: "Last calibration day",
    30133: "Last calibration month",
    30134: "Last calibration year",
    30135: "Zero calibration day",
    30136: "Zero calibration month",
    30137: "Zero calibration year",
    30138: "Zero calibration hour",
    30139: "Zero calibration minute",
    30140: "Zero calibration second",
    30141: "Span calibration day",
    30142: "Span calibration month",
    30143: "Span calibration year",
    30144: "Span calibration hour",
    30145: "Span calibration minute",
    30146: "Span calibration second",
    30147: "Reserved",
    30148: "Reserved",
}

HOLDING_REGISTER_DESCRIPTIONS = {
    40001: "RTC hour",
    40002: "RTC minute",
    40003: "RTC second",
    40004: "RTC day",
    40005: "RTC month",
    40006: "RTC year (two digits)",
    40007: "TLV low alarm",
    40008: "STLV high alarm",
    40009: "Calibration gas value",
    40010: "4 mA loop counts",
    40011: "20 mA loop counts",
    40012: "Remote command",
    40013: "Reset remote calibration",
    40014: "Purge interval",
    40015: "Unit (1=NTU, 2=mg/L)",
    40016: "BOD factor",
    40017: "BOD factor decimal point",
    40018: "NTU-to-mg/L factor",
    40019: "NTU factor decimal point",
    40020: "IR90 digipot",
    40021: "IR180 digipot",
    40022: "Reserved",
    40023: "Reserved",
    40024: "Slave ID",
    40025: "MODBUS version",
}

REMOTE_COMMANDS = {
    "Write Time": 1,
    "Write Date": 2,
    "Write TLV": 3,
    "Write STLV": 4,
    "Set 4 mA Counts": 5,
    "Set 20 mA Counts": 6,
    "Set Slave ID": 10,
    "Gas 1 Zero Calibration": 11,
    "Gas 1 Span Calibration": 12,
    "Gas 1 Zero Check": 13,
    "Gas 1 Span Check": 14,
    "Gas 1 Span2 Calibration": 15,
    "Gas 2 Zero Calibration": 21,
    "Gas 2 Span Calibration": 22,
    "Gas 2 Zero Check": 23,
    "Gas 2 Span Check": 24,
    "Gas 3 Zero Calibration": 31,
    "Gas 3 Span Calibration": 32,
    "Gas 3 Zero Check": 33,
    "Gas 3 Span Check": 34,
    "Gas 4 Zero Calibration": 41,
    "Gas 4 Span Calibration": 42,
    "Gas 4 Zero Check": 43,
    "Gas 4 Span Check": 44,
    "Set Purge Interval": 45,
    "Set Unit": 46,
    "Set NTU-to-mg/L Factor": 47,
    "Set IR90 Digipot": 48,
    "Set IR180 Digipot": 49,
    "Read MODBUS Version": 52,
}

CALIBRATION_STATUS = {
    0: "Calibration inactive",
    1: "Initialization",
    2: "Purging",
    3: "Maintenance / service mode",
    4: "Fault mode",
    10: "Gas 1 zero check active",
    11: "Gas 1 zero calibration active",
    12: "Gas 1 zero calibration complete",
    13: "Gas 1 zero calibration failed: counts below threshold",
    14: "Gas 1 zero calibration failed: counts above threshold",
    15: "Gas 1 span calibration active",
    16: "Gas 1 span calibration complete",
    17: "Gas 1 span calibration failed: counts below threshold",
    18: "Gas 1 span calibration failed: counts above threshold",
    19: "Gas 1 span check active",
    20: "Gas 2 zero check active",
}

MODE_NAMES = {
    1: "Sampling",
    2: "Purging",
    4: "Sleep",
    8: "Idle",
    16: "Zero/span calibration",
}


def input_address(register: int) -> int:
    """Convert a 3x register label to its zero-based Modbus PDU address."""
    if not INPUT_BASE <= register <= 39999:
        raise ValueError(f"{register} is not an input-register label")
    return register - INPUT_BASE


def holding_address(register: int) -> int:
    """Convert a 4x register label to its zero-based Modbus PDU address."""
    if not HOLDING_BASE <= register <= 49999:
        raise ValueError(f"{register} is not a holding-register label")
    return register - HOLDING_BASE


def decode_ascii(registers: Iterable[int]) -> str:
    chars = []
    for value in registers:
        if 0 < value < 128:
            chars.append(chr(value))
        elif value == 0:
            chars.append(" ")
        else:
            chars.append("?")
    return "".join(chars).strip()


def scaled_value(value: int, decimal_point: int) -> float:
    if not 0 <= decimal_point <= 9:
        raise ValueError("Decimal point must be between 0 and 9")
    return value / (10 ** decimal_point)


def expand_year(year: int) -> int:
    """Expand a two-digit Modbus year to its 2000–2099 display value."""
    return year + 2000 if 0 <= year <= 99 else year


def format_calibration_status(value: int) -> str:
    return CALIBRATION_STATUS.get(value, f"Unknown calibration status ({value})")


def format_mode(value: int) -> str:
    return MODE_NAMES.get(value, f"Unknown mode ({value})")


def format_modbus_version(value: int) -> str:
    if value < 0:
        return str(value)
    digits = str(value).zfill(3)
    return ".".join(digits) if len(digits) == 3 else str(value)
