"""Tkinter desktop GUI for the TSS Probe Version 1.2 Modbus map."""

from __future__ import annotations

import csv
import queue
import tkinter as tk
from pathlib import Path
from collections import deque
from datetime import date, datetime
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Dict, Optional, Tuple

from modbus_client import ModbusWorker
from modbus_map import (
    CALIBRATION_GAS_VALUE,
    DEFAULT_SLAVE_ID,
    HOLDING_REGISTER_DESCRIPTIONS,
    INPUT_REGISTER_DESCRIPTIONS,
    REMOTE_COMMAND,
    RESET_REMOTE_CALIBRATION,
    decode_ascii,
    expand_year,
    format_calibration_status,
    format_mode,
    format_modbus_version,
    scaled_value,
)

ACTIVATION_CODE = "2002"
EXPIRATION_DATE = date(2027, 10, 2)


def activation_status(code: Optional[str], today: date) -> Optional[str]:
    if today > EXPIRATION_DATE:
        return "This software expired on 2 October 2027."
    if code != ACTIVATION_CODE:
        return "Invalid activation code."
    return None


class TSSProbeApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("TSS Probe - Modbus RTU")
        self.root.geometry("1120x820")
        self.root.minsize(900, 650)

        self.events = queue.Queue()
        self.worker: Optional[ModbusWorker] = None
        self.connected = False
        self.status_was_read = False
        self.input_values: Dict[int, int] = {}
        self.holding_values: Dict[int, int] = {}
        self.entry_by_register = {}
        self.entry_dirty = set()
        self.initialized_registers = set()
        self.trend_values = deque(maxlen=120)
        self.csv_file = None
        self.csv_writer = None
        self.csv_path = None
        self.details_window = None
        self.details_trees = {}
        self.pending_year_readback = None

        self.port_var = tk.StringVar()
        self.slave_var = tk.StringVar(value=str(DEFAULT_SLAVE_ID))
        self.interval_var = tk.StringVar(value="1.0")
        self.connection_text = tk.StringVar(value="Disconnected")
        self.connection_color = "#9c2b2b"
        self.cal_status_var = tk.StringVar(value="Waiting for status read")
        self.write_feedback_var = tk.StringVar(value="Ready")
        self.log_visible = True
        self.live_vars = {}

        self._build_ui()
        self.refresh_ports()
        self.root.after(100, self._process_events)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        self._configure_style()
        connection = ttk.LabelFrame(self.root, text="Serial / MODBUS RTU")
        connection.pack(fill="x", padx=10, pady=(10, 5))

        ttk.Label(connection, text="COM port").grid(row=0, column=0, padx=(8, 4), pady=8)
        self.port_combo = ttk.Combobox(
            connection, textvariable=self.port_var, state="readonly", width=16
        )
        self.port_combo.grid(row=0, column=1, padx=4, pady=8)
        ttk.Button(connection, text="Refresh Ports", command=self.refresh_ports).grid(
            row=0, column=2, padx=4, pady=8
        )
        ttk.Label(connection, text="Slave ID").grid(row=0, column=3, padx=(12, 4))
        self.slave_entry = ttk.Entry(connection, textvariable=self.slave_var, width=7)
        self.slave_entry.grid(row=0, column=4, padx=4)
        ttk.Label(connection, text="Poll (s)").grid(row=0, column=5, padx=(12, 4))
        self.interval_entry = ttk.Entry(
            connection, textvariable=self.interval_var, width=7
        )
        self.interval_entry.grid(row=0, column=6, padx=4)
        self.connect_button = ttk.Button(
            connection, text="Connect", command=self.connect
        )
        self.connect_button.grid(row=0, column=7, padx=(12, 4))
        self.disconnect_button = ttk.Button(
            connection, text="Disconnect", command=self.disconnect, state="disabled"
        )
        self.disconnect_button.grid(row=0, column=8, padx=4)
        self.read_all_button = ttk.Button(
            connection,
            text="Read All Parameters",
            command=self.read_all_parameters,
            state="disabled",
        )
        self.read_all_button.grid(row=0, column=9, padx=(12, 4))
        self.details_button = ttk.Button(
            connection,
            text="Details",
            command=self.open_details,
            state="disabled",
        )
        self.details_button.grid(row=0, column=10, padx=(4, 12))
        self.connection_indicator = tk.Label(
            connection,
            textvariable=self.connection_text,
            fg=self.connection_color,
            font=("Segoe UI", 10, "bold"),
        )
        self.connection_indicator.grid(row=0, column=11, padx=12)
        ttk.Label(connection, text="9600-8-N-1").grid(row=0, column=12, padx=8)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=5)
        self.live_tab = ttk.Frame(self.notebook)
        self.calibration_tab = ttk.Frame(self.notebook)
        self.settings_tab = ttk.Frame(self.notebook)
        self.probe_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.live_tab, text="Live Readings")
        self.notebook.add(self.calibration_tab, text="Calibration")
        self.notebook.add(self.settings_tab, text="Date, Time & Settings")
        self.notebook.add(self.probe_tab, text="Probe & Optical")
        self._build_live_tab()
        self._build_calibration_tab()
        self._build_settings_tab()
        self._build_probe_tab()

        feedback = ttk.Label(
            self.root, textvariable=self.write_feedback_var, anchor="w"
        )
        feedback.pack(fill="x", padx=12, pady=(0, 3))

        self.log_frame = ttk.LabelFrame(self.root, text="MODBUS Transactions / Errors")
        self.log_toggle = ttk.Button(
            self.root, text="Hide Transaction Log", command=self.toggle_log
        )
        self.log_toggle.pack(anchor="e", padx=10)
        self.log_frame.pack(fill="x", padx=10, pady=(0, 8))
        self.log_frame.rowconfigure(0, weight=1)
        self.log_frame.columnconfigure(0, weight=1)
        self.log_text = tk.Text(self.log_frame, height=8, wrap="none", state="disabled")
        self.log_scroll_y = ttk.Scrollbar(
            self.log_frame, orient="vertical", command=self.log_text.yview
        )
        self.log_scroll_x = ttk.Scrollbar(
            self.log_frame, orient="horizontal", command=self.log_text.xview
        )
        self.log_text.configure(
            yscrollcommand=self.log_scroll_y.set, xscrollcommand=self.log_scroll_x.set
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")
        self.log_scroll_y.grid(row=0, column=1, sticky="ns")
        self.log_scroll_x.grid(row=1, column=0, sticky="ew")
        self.log_text.tag_configure("error", foreground="#b00020")

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        style.configure("Title.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("Value.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Detector.TLabelframe.Label", font=("Segoe UI", 11, "bold"))

    def _build_live_tab(self) -> None:
        container = ttk.Frame(self.live_tab, padding=8)
        container.pack(fill="both", expand=True)
        for column in range(3):
            container.columnconfigure(column, weight=1)

        process = ttk.LabelFrame(container, text="Process Values", padding=8)
        process.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        self._add_live_metric(process, 0, "Gas / Sensor 1", "gas1")
        self._add_live_metric(process, 1, "mg/L Reading", "mg_l")
        self._add_live_metric(process, 2, "Gas Name", "gas_name")
        self._add_live_metric(process, 3, "Gas Unit", "gas_unit")
        self._add_live_metric(process, 4, "Instrument Range", "range")
        self._add_live_metric(process, 5, "Mode", "mode")
        self._add_live_metric(process, 6, "Calibration Status", "status")
        self._add_live_metric(process, 7, "Alarms (30034)", "alarms")
        self._add_live_metric(process, 8, "Diagnostics (30033)", "diagnostics")
        for index in range(1, 5):
            self._add_live_metric(
                process, 8 + index, f"Secondary Parameter {index}", f"secondary{index}"
            )

        self._build_detector(
            container,
            1,
            0,
            "Detector 1 (IR90)",
            (30120, 30121, 30122, 30123),
        )
        self._build_detector(
            container,
            1,
            1,
            "Detector 2 (IR180)",
            (30124, 30125, 30126, 30127),
        )

        info = ttk.LabelFrame(container, text="Instrument / Time Information", padding=8)
        info.grid(row=2, column=0, columnspan=3, sticky="nsew", padx=4, pady=4)
        for index, (label, key) in enumerate(
            (
                ("RTC Date / Time", "rtc"),
                ("Manufacturing Date", "manufacture"),
                ("Instrument Serial Number", "serial"),
                ("Last Calibration Date", "calibration"),
                ("Zero Calibration", "zero_time"),
                ("Span Calibration", "span_time"),
            )
        ):
            self._add_live_metric(info, index // 3, label, key, column=(index % 3) * 2)

        trend_panel = ttk.LabelFrame(container, text="Gas 1 Trend (last 120 polls)", padding=6)
        trend_panel.grid(row=3, column=0, columnspan=3, sticky="nsew", padx=4, pady=4)
        controls = ttk.Frame(trend_panel)
        controls.pack(fill="x")
        self.csv_button = ttk.Button(
            controls, text="Start CSV Logging", command=self.toggle_csv_logging
        )
        self.csv_button.pack(side="left")
        self.csv_path_var = tk.StringVar(value="CSV logging is off")
        ttk.Label(controls, textvariable=self.csv_path_var).pack(
            side="left", padx=10
        )
        self.trend_canvas = tk.Canvas(
            trend_panel, height=145, background="white", highlightthickness=1
        )
        self.trend_canvas.pack(fill="x", expand=True, pady=(5, 0))
        self.trend_canvas.bind("<Configure>", lambda _event: self._draw_trend())

    def _add_live_metric(
        self, parent, row: int, title: str, key: str, column: int = 0
    ) -> None:
        ttk.Label(parent, text=title).grid(
            row=row, column=column, sticky="w", padx=(3, 8), pady=2
        )
        value = tk.StringVar(value="—")
        ttk.Label(parent, textvariable=value, style="Value.TLabel").grid(
            row=row, column=column + 1, sticky="w", padx=3, pady=2
        )
        self.live_vars[key] = value

    def _build_detector(
        self, parent, row, column, title, registers, key_prefix: str = ""
    ) -> None:
        box = ttk.LabelFrame(
            parent,
            text=title,
            padding=10,
            style="Detector.TLabelframe",
        )
        box.grid(row=row, column=column, sticky="nsew", padx=4, pady=4)
        for index, (label, register) in enumerate(
            zip(("Zero Counts", "Span Counts", "Raw Counts", "Sensor mV"), registers)
        ):
            self._add_live_metric(box, index, label, f"{key_prefix}reg{register}")

    def _build_calibration_tab(self) -> None:
        tab = self.calibration_tab
        setup = ttk.LabelFrame(tab, text="Calibration Setup / Status", padding=10)
        setup.pack(fill="x", padx=10, pady=10)
        ttk.Label(setup, text="Calibration Gas Value (40009)").grid(
            row=0, column=0, sticky="w", padx=5, pady=5
        )
        self.cal_gas_entry = ttk.Entry(setup, width=12)
        self.cal_gas_entry.grid(row=0, column=1, padx=5)
        self._register_entry(CALIBRATION_GAS_VALUE, self.cal_gas_entry, 0, 9999)
        ttk.Button(
            setup,
            text="Write Gas Value",
            command=lambda: self._save_single(CALIBRATION_GAS_VALUE),
        ).grid(row=0, column=2, padx=5)
        ttk.Label(
            setup,
            text="Readback: 30119 Standard Used",
        ).grid(row=0, column=3, sticky="w", padx=12)
        self.cal_gas_readback_var = tk.StringVar(value="—")
        ttk.Label(setup, textvariable=self.cal_gas_readback_var, style="Value.TLabel").grid(
            row=0, column=4, sticky="w", padx=4
        )
        ttk.Label(setup, text="Calibration Status (30035)").grid(
            row=1, column=0, sticky="w", padx=5, pady=5
        )
        ttk.Label(
            setup, textvariable=self.cal_status_var, style="Value.TLabel"
        ).grid(row=1, column=1, columnspan=2, sticky="w", padx=5)
        self.reset_cal_button = ttk.Button(
            setup,
            text="Reset Remote Cal (40013 = 4)",
            command=self.reset_remote_calibration,
            state="disabled",
        )
        self.reset_cal_button.grid(row=1, column=3, padx=8, pady=5)

        commands = ttk.LabelFrame(tab, text="Remote Calibration Commands", padding=10)
        commands.pack(fill="x", padx=10, pady=5)
        ttk.Label(
            commands,
            text="A command is written to 40012 as its own transaction. Span2 is mapped only for Gas 1.",
            wraplength=950,
        ).grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        actions = (
            ("Zero Calibration", "Zero Calibration"),
            ("Span Calibration", "Span Calibration"),
            ("Zero Check", "Zero Check"),
            ("Span Check", "Span Check"),
        )
        for gas in range(1, 5):
            ttk.Label(commands, text=f"Gas {gas}", style="Title.TLabel").grid(
                row=gas, column=0, sticky="w", padx=4, pady=4
            )
            for index, (caption, suffix) in enumerate(actions, start=1):
                command = {
                    "Zero Calibration": gas * 10 + 1,
                    "Span Calibration": gas * 10 + 2,
                    "Zero Check": gas * 10 + 3,
                    "Span Check": gas * 10 + 4,
                }[suffix]
                ttk.Button(
                    commands,
                    text=caption,
                    command=lambda code=command: self._send_command(code),
                ).grid(row=gas, column=index, padx=4, pady=3, sticky="ew")
        ttk.Button(
            commands,
            text="Gas 1 Span2 Calibration",
            command=lambda: self._send_command(15),
        ).grid(row=5, column=1, columnspan=2, padx=4, pady=6, sticky="ew")

        detectors = ttk.Frame(tab)
        detectors.pack(fill="x", padx=10, pady=5)
        self._build_detector(
            detectors, 0, 0, "Detector 1 (IR90)", (30120, 30121, 30122, 30123), "cal_"
        )
        self._build_detector(
            detectors, 0, 1, "Detector 2 (IR180)", (30124, 30125, 30126, 30127), "cal_"
        )
        stamps = ttk.LabelFrame(tab, text="Calibration Date / Time Readbacks", padding=10)
        stamps.pack(fill="x", padx=10, pady=6)
        self._add_live_metric(stamps, 0, "Last Calibration Date", "cal_calibration")
        self._add_live_metric(stamps, 1, "Zero Calibration", "cal_zero_time")
        self._add_live_metric(stamps, 2, "Span Calibration", "cal_span_time")

    def _build_settings_tab(self) -> None:
        tab = self.settings_tab
        container = ttk.Frame(tab, padding=10)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)

        rtc = ttk.LabelFrame(container, text="RTC Date & Time", padding=8)
        rtc.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self._settings_field(rtc, 0, "Hour (40001)", 40001, 0, 23)
        self._settings_field(rtc, 1, "Minute (40002)", 40002, 0, 59)
        self._settings_field(rtc, 2, "Second (40003)", 40003, 0, 59)
        ttk.Button(rtc, text="Write Time", command=self._write_time).grid(
            row=3, column=1, sticky="w", padx=4, pady=3
        )
        self._settings_field(rtc, 4, "Day (40004)", 40004, 1, 31)
        self._settings_field(rtc, 5, "Month (40005)", 40005, 1, 12)
        self._settings_field(rtc, 6, "Year (40006, YY)", 40006, 0, 99)
        ttk.Button(rtc, text="Write Date", command=self._write_date).grid(
            row=7, column=1, sticky="w", padx=4, pady=3
        )
        ttk.Button(
            rtc, text="Sync from PC Clock", command=self._sync_from_pc
        ).grid(row=8, column=1, sticky="w", padx=4, pady=3)

        alarms = ttk.LabelFrame(container, text="Alarm Thresholds & 4–20 mA Loop", padding=8)
        alarms.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
        self._settings_field(alarms, 0, "TLV Low Alarm (40007)", 40007, 0, 65535, 3)
        self._settings_field(alarms, 1, "STLV High Alarm (40008)", 40008, 0, 65535, 4)
        self._ma_loop_field(
            alarms,
            2,
            "4 mA Low Counts (40010)",
            40010,
            5,
        )
        self._ma_loop_field(
            alarms,
            3,
            "20 mA High Counts (40011)",
            40011,
            6,
        )

        comms = ttk.LabelFrame(container, text="Communication & Device Info", padding=8)
        comms.grid(row=1, column=1, sticky="nsew", padx=5, pady=5)
        self._settings_field(comms, 0, "New Slave ID (40024)", 40024, 1, 248, 10)
        ttk.Label(comms, text="MODBUS Version (40025)").grid(
            row=1, column=0, sticky="w", padx=4, pady=3
        )
        self.modbus_version_var = tk.StringVar(value="—")
        ttk.Label(comms, textvariable=self.modbus_version_var, style="Value.TLabel").grid(
            row=1, column=1, sticky="w", padx=4, pady=3
        )
        ttk.Label(comms, text="Instrument Serial Number").grid(
            row=2, column=0, sticky="w", padx=4, pady=3
        )
        self.device_serial_var = tk.StringVar(value="—")
        ttk.Label(comms, textvariable=self.device_serial_var).grid(
            row=2, column=1, sticky="w", padx=4, pady=3
        )
        ttk.Label(comms, text="Manufacturing Date").grid(
            row=3, column=0, sticky="w", padx=4, pady=3
        )
        self.device_mfg_var = tk.StringVar(value="—")
        ttk.Label(comms, textvariable=self.device_mfg_var).grid(
            row=3, column=1, sticky="w", padx=4, pady=3
        )

    def _build_probe_tab(self) -> None:
        container = ttk.Frame(self.probe_tab, padding=10)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)

        probe = ttk.LabelFrame(container, text="Probe & Optical Parameters", padding=12)
        probe.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=5, pady=5)
        probe.columnconfigure(0, weight=1)
        probe.columnconfigure(3, weight=1)

        self._settings_field(
            probe, 0, "Purge Interval (40014)", 40014, 0, 600, 45
        )
        self._settings_field(
            probe, 1, "Unit: 1=NTU, 2=mg/L (40015)", 40015, 1, 2, 46
        )
        self._settings_field(probe, 2, "BOD Factor (40016)", 40016, 0, 65535)
        self._settings_field(probe, 3, "BOD Factor DP (40017)", 40017, 0, 9)
        ttk.Button(
            probe,
            text="Write BOD Factor / DP",
            command=lambda: self._write_group(40016, (40016, 40017)),
        ).grid(row=4, column=1, sticky="w", padx=4, pady=3)

        self._settings_field(
            probe,
            0,
            "NTU-to-mg/L Factor (40018)",
            40018,
            0,
            65535,
            column_offset=3,
        )
        self._settings_field(
            probe,
            1,
            "NTU Factor DP (40019)",
            40019,
            0,
            9,
            column_offset=3,
        )
        ttk.Button(
            probe,
            text="Write NTU Factor / DP",
            command=lambda: self._write_group(40018, (40018, 40019), 47),
        ).grid(row=2, column=4, sticky="w", padx=4, pady=3)
        self._settings_field(
            probe,
            3,
            "Digipot IR90 (40020)",
            40020,
            0,
            65535,
            48,
            column_offset=3,
        )
        self._settings_field(
            probe,
            4,
            "Digipot IR180 (40021)",
            40021,
            0,
            65535,
            49,
            column_offset=3,
        )
        ttk.Label(
            probe,
            text="BOD fields have no remote command listed in Version 1.2.",
            wraplength=700,
        ).grid(row=5, column=0, columnspan=6, sticky="w", padx=4, pady=8)

    def _register_entry(self, register: int, entry, low: int, high: int) -> None:
        self.entry_by_register[register] = (entry, low, high)
        entry.bind("<Key>", lambda _event, reg=register: self.entry_dirty.add(reg))

    def _settings_field(
        self,
        parent,
        row: int,
        label: str,
        register: int,
        low: int,
        high: int,
        command: Optional[int] = None,
        column_offset: int = 0,
    ) -> None:
        ttk.Label(parent, text=label).grid(
            row=row, column=column_offset, sticky="w", padx=4, pady=3
        )
        entry = ttk.Entry(parent, width=13)
        entry.grid(
            row=row,
            column=column_offset + 1,
            sticky="w",
            padx=4,
            pady=3,
        )
        self._register_entry(register, entry, low, high)
        ttk.Button(
            parent,
            text="Write",
            command=lambda reg=register, cmd=command: self._save_single(reg, cmd),
        ).grid(
            row=row,
            column=column_offset + 2,
            sticky="w",
            padx=4,
            pady=3,
        )

    def _ma_loop_field(
        self,
        parent,
        row: int,
        label: str,
        register: int,
        command: int,
    ) -> None:
        ttk.Label(parent, text=label).grid(
            row=row, column=0, sticky="w", padx=4, pady=3
        )
        entry = ttk.Entry(parent, width=13)
        entry.grid(row=row, column=1, sticky="w", padx=4, pady=3)
        self._register_entry(register, entry, 0, 65535)
        ttk.Label(parent, text="mAx1000").grid(
            row=row, column=2, sticky="w", padx=4, pady=3
        )
        ttk.Button(
            parent,
            text=f"Send Command {command}",
            command=lambda cmd=command: self._queue_write(REMOTE_COMMAND, (cmd,)),
        ).grid(row=row, column=3, sticky="w", padx=4, pady=3)
        ttk.Button(
            parent,
            text="Write Counts",
            command=lambda reg=register: self._save_single(reg),
        ).grid(row=row, column=4, sticky="w", padx=4, pady=3)

    def refresh_ports(self) -> None:
        try:
            from serial.tools import list_ports
        except ImportError:
            self._set_feedback("Install dependencies from requirements.txt to list COM ports.")
            return
        ports = sorted(port.device for port in list_ports.comports())
        self.port_combo["values"] = ports
        if self.port_var.get() not in ports:
            self.port_var.set(ports[0] if ports else "")
        if not ports:
            self._set_feedback("No serial ports detected. Connect the adapter and refresh.")

    def connect(self) -> None:
        if self.connected or (self.worker and self.worker._thread and self.worker._thread.is_alive()):
            return
        port = self.port_var.get().strip()
        if not port:
            messagebox.showerror("Missing COM port", "Select a serial port first.")
            return
        try:
            slave_id = int(self.slave_var.get())
            if not 1 <= slave_id <= 248:
                raise ValueError
            poll_interval = float(self.interval_var.get())
            if not 0.2 <= poll_interval <= 60:
                raise ValueError
        except ValueError:
            messagebox.showerror(
                "Invalid connection settings",
                "Slave ID must be 1–248 and poll interval must be 0.2–60 seconds.",
            )
            return
        self.status_was_read = False
        self.input_values.clear()
        self.holding_values.clear()
        self.initialized_registers.clear()
        for value in self.live_vars.values():
            value.set("--")
        self.cal_status_var.set("Waiting for status read")
        self.reset_cal_button.configure(state="disabled")
        self.connection_text.set("Connecting…")
        self.connection_indicator.configure(fg="#9a6500")
        self.write_feedback_var.set("Opening serial connection…")
        self.worker = ModbusWorker(self.events.put)
        try:
            self.worker.start(port, slave_id, poll_interval)
        except RuntimeError as exc:
            messagebox.showerror("Connection error", str(exc))
            return

    def disconnect(self) -> None:
        if self.worker:
            self.worker.stop()
        self._set_connection(False, "Disconnecting…")
        self.write_feedback_var.set("Disconnect requested")

    def toggle_log(self) -> None:
        if self.log_visible:
            self.log_frame.pack_forget()
            self.log_toggle.configure(text="Show Transaction Log")
        else:
            self.log_frame.pack(fill="x", padx=10, pady=(0, 8), before=self.notebook)
            self.log_toggle.configure(text="Hide Transaction Log")
        self.log_visible = not self.log_visible

    def _set_connection(self, connected: bool, message: str) -> None:
        self.connected = connected
        self.connection_text.set(message)
        self.connection_indicator.configure(
            fg="#247a36" if connected else "#9c2b2b"
        )
        self.connect_button.configure(state="disabled" if connected else "normal")
        self.disconnect_button.configure(state="normal" if connected else "disabled")
        self.read_all_button.configure(state="normal" if connected else "disabled")
        self.details_button.configure(state="normal" if connected else "disabled")
        self.port_combo.configure(state="disabled" if connected else "readonly")
        self.slave_entry.configure(state="disabled" if connected else "normal")

    def _process_events(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            event_type = event["type"]
            if event_type == "connection":
                self._set_connection(event["connected"], event["message"])
                if event["connected"]:
                    self.write_feedback_var.set(event["message"])
            elif event_type == "log":
                self._append_log(event["message"], event.get("level", "info"))
            elif event_type == "snapshot":
                self._handle_snapshot(event)
            elif event_type == "write_result":
                self.write_feedback_var.set(event["message"])
                if event.get("success") and event.get("slave_id"):
                    self.slave_var.set(str(event["slave_id"]))
                if self.pending_year_readback is not None:
                    if event.get("success"):
                        self.worker.read_all()
                    else:
                        self.pending_year_readback = None
        self.root.after(100, self._process_events)

    def _append_log(self, message: str, level: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{datetime.now():%H:%M:%S} {message}\n", level)
        line_count = int(self.log_text.index("end-1c").split(".")[0])
        if line_count > 4000:
            self.log_text.delete("1.0", "1000.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _handle_snapshot(self, event: dict) -> None:
        self.input_values = event["input_values"]
        self.holding_values = event["holding_values"]
        self._check_pending_year_readback()
        if event.get("status_read"):
            self.status_was_read = True
            self.reset_cal_button.configure(state="normal")
        self._populate_holding_entries()
        self._update_live_values()
        self.cal_gas_readback_var.set(
            str(self._value(30119)) if self._value(30119) is not None else "—"
        )
        value = self._gas1_value()
        if value is not None:
            self.trend_values.append(value)
            self._draw_trend()
        self._write_csv_row()
        self._refresh_details()

    def _populate_holding_entries(self) -> None:
        for register, (entry, _low, _high) in self.entry_by_register.items():
            if register in self.entry_dirty or register in self.initialized_registers:
                continue
            if register in self.holding_values:
                entry.delete(0, "end")
                entry.insert(0, str(self.holding_values[register]))
                self.initialized_registers.add(register)

    def _value(self, register: int, default=None):
        return self.input_values.get(register, default)

    def _set_live(self, key: str, value) -> None:
        self.live_vars[key].set("—" if value is None else str(value))

    def _gas1_value(self) -> Optional[float]:
        raw = self._value(30036)
        dp = self._value(30037)
        if raw is None or dp is None or not 0 <= dp <= 9:
            return None
        return scaled_value(raw, dp)

    def _update_live_values(self) -> None:
        gas = self._gas1_value()
        self._set_live("gas1", f"{gas:g}" if gas is not None else "—")
        self._set_live("mg_l", self._value(30038))
        self._set_live("gas_name", decode_ascii(self._range_values(30103, 8)))
        self._set_live("gas_unit", decode_ascii(self._range_values(30111, 8)))
        low_range, high_range = self._value(30101), self._value(30102)
        self._set_live(
            "range",
            f"{low_range} – {high_range}" if low_range is not None and high_range is not None else None,
        )
        self._set_live("mode", self._decoded(30032, format_mode))
        self._set_live("status", self._decoded(30035, format_calibration_status))
        self._set_live("alarms", self._hex_value(30034))
        self._set_live("diagnostics", self._hex_value(30033))
        status = self._value(30035)
        self.cal_status_var.set(
            format_calibration_status(status) if status is not None else "Waiting for status read"
        )
        for index, register in enumerate((30120, 30121, 30122, 30123, 30124, 30125, 30126, 30127)):
            self._set_live(f"reg{register}", self._value(register))
            self._set_live(f"cal_reg{register}", self._value(register))
        for index, register in enumerate((30023, 30025, 30027, 30029), start=1):
            raw, dp = self._value(register), self._value(register + 1)
            if raw is None:
                value = None
            elif dp is not None and 0 <= dp <= 9:
                value = f"{scaled_value(raw, dp):g}"
            else:
                value = raw
            self._set_live(f"secondary{index}", value)

        day, month, year = self._value(30001), self._value(30002), self._value(30003)
        hour = self.holding_values.get(40001)
        minute = self.holding_values.get(40002)
        second = self.holding_values.get(40003)
        if None not in (day, month, year):
            date_time = f"{expand_year(year):04d}-{month:02d}-{day:02d}"
            if None not in (hour, minute, second):
                date_time += f" {hour:02d}:{minute:02d}:{second:02d}"
        else:
            date_time = None
        self._set_live("rtc", date_time)

        mfg = self._date_text(30004, 30005, 30006, four_digit_year=True)
        self._set_live("manufacture", mfg)
        serial = decode_ascii(self._range_values(30007, 16))
        self._set_live("serial", serial)
        self._set_live(
            "calibration",
            self._date_text(30132, 30133, 30134, four_digit_year=True),
        )
        self._set_live("zero_time", self._calibration_timestamp(30135))
        self._set_live("span_time", self._calibration_timestamp(30141))
        self._set_live(
            "cal_calibration",
            self._date_text(30132, 30133, 30134, four_digit_year=True),
        )
        self._set_live("cal_zero_time", self._calibration_timestamp(30135))
        self._set_live("cal_span_time", self._calibration_timestamp(30141))
        self.device_serial_var.set(serial or "—")
        self.device_mfg_var.set(mfg or "—")
        version = self.holding_values.get(40025)
        self.modbus_version_var.set(format_modbus_version(version) if version is not None else "—")

    def _range_values(self, start: int, count: int):
        return [self.input_values.get(start + offset, 0) for offset in range(count)]

    def _decoded(self, register: int, decoder):
        value = self._value(register)
        return decoder(value) if value is not None else None

    def _hex_value(self, register: int):
        value = self._value(register)
        return f"{value} (0x{value:04X})" if value is not None else None

    def _date_text(self, day_reg, month_reg, year_reg, four_digit_year=False):
        day, month, year = (
            self._value(day_reg),
            self._value(month_reg),
            self._value(year_reg),
        )
        if None in (day, month, year):
            return None
        if not four_digit_year and 0 <= year <= 99:
            year += 2000
        return f"{year:04d}-{month:02d}-{day:02d}"

    def _calibration_timestamp(self, start: int):
        day = self._value(start)
        month = self._value(start + 1)
        year = self._value(start + 2)
        hour = self._value(start + 3)
        minute = self._value(start + 4)
        second = self._value(start + 5)
        if None in (day, month, year, hour, minute, second):
            return None
        year = year + 2000 if year <= 99 else year
        return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d}"

    def _draw_trend(self) -> None:
        if not hasattr(self, "trend_canvas"):
            return
        canvas = self.trend_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 200)
        height = max(canvas.winfo_height(), 100)
        margin = 30
        left, right, top, bottom = margin, width - 10, 10, height - 22
        canvas.create_line(left, top, left, bottom, fill="#666")
        canvas.create_line(left, bottom, right, bottom, fill="#666")
        if len(self.trend_values) < 2:
            canvas.create_text(
                width // 2, height // 2, text="Waiting for Gas 1 readings", fill="#777"
            )
            return
        values = list(self.trend_values)
        low, high = min(values), max(values)
        spread = high - low or 1.0
        points = []
        for index, value in enumerate(values):
            x = left + index * (right - left) / (len(values) - 1)
            y = bottom - (value - low) * (bottom - top) / spread
            points.extend((x, y))
        canvas.create_line(*points, fill="#1769aa", width=2)
        canvas.create_text(left, top, anchor="nw", text=f"{high:g}")
        canvas.create_text(left, bottom, anchor="sw", text=f"{low:g}")

    def toggle_csv_logging(self) -> None:
        if self.csv_file:
            self.csv_file.close()
            self.csv_file = None
            self.csv_writer = None
            self.csv_button.configure(text="Start CSV Logging")
            self.csv_path_var.set("CSV logging is off")
            self._set_feedback("CSV logging stopped")
            return
        path = filedialog.asksaveasfilename(
            title="Save TSS Probe readings",
            defaultextension=".csv",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            self.csv_file = open(path, "w", newline="", encoding="utf-8")
            self.csv_writer = csv.writer(self.csv_file)
            self.csv_writer.writerow(
                (
                    "timestamp",
                    "gas1_scaled",
                    "mg_l",
                    "calibration_status",
                    "ir90_zero",
                    "ir90_span",
                    "ir90_raw",
                    "ir90_mv",
                    "ir180_zero",
                    "ir180_span",
                    "ir180_raw",
                    "ir180_mv",
                )
            )
            self.csv_file.flush()
        except OSError as exc:
            self.csv_file = None
            self.csv_writer = None
            messagebox.showerror("CSV logging error", str(exc))
            return
        self.csv_path = path
        self.csv_button.configure(text="Stop CSV Logging")
        self.csv_path_var.set(path)
        self._set_feedback(f"Logging readings to {path}")

    def _write_csv_row(self) -> None:
        if not self.csv_writer:
            return
        gas = self._gas1_value()
        status = self._value(30035)
        registers = (30120, 30121, 30122, 30123, 30124, 30125, 30126, 30127)
        try:
            self.csv_writer.writerow(
                (
                    datetime.now().isoformat(timespec="seconds"),
                    gas,
                    self._value(30038),
                    status,
                    *(self._value(register) for register in registers),
                )
            )
            self.csv_file.flush()
        except OSError as exc:
            self._append_log(f"CSV write failed: {exc}", "error")
            self.toggle_csv_logging()

    def _parse_register(self, register: int) -> Optional[int]:
        entry, low, high = self.entry_by_register[register]
        text = entry.get().strip()
        try:
            value = int(text)
        except ValueError:
            messagebox.showerror("Invalid value", f"Register {register} requires an integer.")
            return None
        if not low <= value <= high:
            messagebox.showerror(
                "Value out of range",
                f"Register {register} must be between {low} and {high}.",
            )
            return None
        return value

    def _save_single(self, register: int, command: Optional[int] = None) -> None:
        value = self._parse_register(register)
        if value is not None:
            self._queue_write(register, (value,), command)

    def _write_group(
        self, start_register: int, registers: Tuple[int, ...], command: Optional[int] = None
    ) -> None:
        values = []
        for register in registers:
            value = self._parse_register(register)
            if value is None:
                return
            values.append(value)
        self._queue_write(start_register, tuple(values), command)

    def _write_time(self) -> None:
        self._write_group(40001, (40001, 40002, 40003), 1)

    def _write_date(self) -> None:
        values = []
        for register in (40004, 40005, 40006):
            value = self._parse_register(register)
            if value is None:
                return
            values.append(value)
        self.pending_year_readback = values[-1]
        self._queue_write(40004, tuple(values), 2)

    def _sync_from_pc(self) -> None:
        now = datetime.now()
        values = {
            40001: now.hour,
            40002: now.minute,
            40003: now.second,
            40004: now.day,
            40005: now.month,
            40006: now.year % 100,
        }
        for register, value in values.items():
            entry = self.entry_by_register[register][0]
            entry.delete(0, "end")
            entry.insert(0, str(value))
            self.entry_dirty.add(register)
        self._set_feedback("PC clock values populated; use Write Time and Write Date to apply.")

    def read_all_parameters(self) -> None:
        if not self.connected or not self.worker:
            messagebox.showwarning("Not connected", "Connect to the probe before reading.")
            return
        self.entry_dirty.clear()
        self.initialized_registers.clear()
        self.worker.read_all()
        self._set_feedback("Reading all parameters...")

    def _check_pending_year_readback(self) -> None:
        if self.pending_year_readback is None:
            return
        readback = self.holding_values.get(40006)
        if readback is None:
            return
        expected = self.pending_year_readback
        self.pending_year_readback = None
        if readback != expected:
            message = (
                f"Year write readback mismatch: wrote {expected:02d}, "
                f"device returned {readback}."
            )
            self._set_feedback(message)
            self._append_log(message, "error")
            messagebox.showerror("Date write verification failed", message)

    def open_details(self) -> None:
        if not self.connected or not self.worker:
            messagebox.showwarning("Not connected", "Connect to the probe before reading.")
            return
        if self.details_window and self.details_window.winfo_exists():
            self.details_window.lift()
            return

        window = tk.Toplevel(self.root)
        window.title("TSS Probe Register Details")
        window.geometry("860x620")
        window.minsize(700, 500)
        window.protocol("WM_DELETE_WINDOW", self._close_details)
        self.details_window = window

        buttons = ttk.Frame(window, padding=8)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Read Registers", command=self.read_all_parameters).pack(
            side="left"
        )
        ttk.Button(buttons, text="Export CSV", command=self._export_details_csv).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Export PDF", command=self._export_details_pdf).pack(
            side="left"
        )

        notebook = ttk.Notebook(window)
        notebook.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.details_trees = {
            "holding": self._build_details_table(notebook, "Holding Registers"),
            "input": self._build_details_table(notebook, "Input Registers"),
        }
        self._refresh_details()
        self.read_all_parameters()

    def _build_details_table(self, notebook, title: str):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text=title)
        tree = ttk.Treeview(
            frame,
            columns=("register", "description", "value"),
            show="headings",
        )
        tree.heading("register", text="Register")
        tree.heading("description", text="Description")
        tree.heading("value", text="Value")
        tree.column("register", width=90, anchor="center")
        tree.column("description", width=450)
        tree.column("value", width=140, anchor="e")
        scroll_y = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        scroll_x = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return tree

    def _refresh_details(self) -> None:
        if not self.details_window or not self.details_window.winfo_exists():
            return
        for table_name, descriptions, values in (
            ("holding", HOLDING_REGISTER_DESCRIPTIONS, self.holding_values),
            ("input", INPUT_REGISTER_DESCRIPTIONS, self.input_values),
        ):
            tree = self.details_trees[table_name]
            tree.delete(*tree.get_children())
            for register, description in descriptions.items():
                value = values.get(register)
                tree.insert(
                    "",
                    "end",
                    values=(register, description, "—" if value is None else value),
                )

    def _details_rows(self):
        rows = []
        for table_name, descriptions, values in (
            ("Holding", HOLDING_REGISTER_DESCRIPTIONS, self.holding_values),
            ("Input", INPUT_REGISTER_DESCRIPTIONS, self.input_values),
        ):
            for register, description in descriptions.items():
                value = values.get(register)
                rows.append((table_name, register, description, "" if value is None else value))
        return rows

    def _export_details_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export register details",
            defaultextension=".csv",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(("Register type", "Register", "Description", "Value"))
                writer.writerows(self._details_rows())
        except OSError as exc:
            messagebox.showerror("CSV export error", str(exc))
            return
        self._set_feedback(f"Register details exported to {Path(path).name}")

    def _export_details_pdf(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export register details",
            defaultextension=".pdf",
            filetypes=(("PDF files", "*.pdf"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            self._write_details_pdf(path)
        except OSError as exc:
            messagebox.showerror("PDF export error", str(exc))
            return
        self._set_feedback(f"Register details exported to {Path(path).name}")

    @staticmethod
    def _pdf_text(value) -> bytes:
        text = str(value).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        return text.encode("latin-1", errors="replace")

    def _write_details_pdf(self, path: str) -> None:
        rows = self._details_rows()
        page_width, page_height = 595, 842
        margin = 36
        line_height = 15
        pages = []
        page_rows = []
        available_lines = int((page_height - 2 * margin - 30) / line_height)
        for index, row in enumerate(rows):
            page_rows.append(row)
            if len(page_rows) == available_lines or index == len(rows) - 1:
                pages.append(page_rows)
                page_rows = []

        objects = []
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        page_ids = list(range(4, 4 + len(pages) * 2, 2))
        kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
        objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())

        for index, page in enumerate(pages):
            page_id = page_ids[index]
            content_id = page_id + 1
            commands = [
                b"BT /F1 10 Tf 36 805 Td (TSS Probe Register Details) Tj ET",
                b"BT /F1 8 Tf 36 784 Td (Type     Register     Description                                      Value) Tj ET",
            ]
            y = 765
            for table_name, register, description, value in page:
                line = (
                    f"{table_name[:4]:<8} {register:<11} "
                    f"{description[:43]:<43} {value}"
                )
                commands.append(
                    b"BT /F1 8 Tf 36 "
                    + str(y).encode()
                    + b" Td ("
                    + self._pdf_text(line)
                    + b") Tj ET"
                )
                y -= line_height
            stream = b"\n".join(commands)
            objects.append(
                f"<< /Type /Page /Parent 3 0 R /MediaBox [0 0 {page_width} {page_height}] "
                "/Resources << /Font << /F1 1 0 R >> >> /Contents "
                f"{content_id} 0 R >>".encode()
            )
            objects.append(
                f"<< /Length {len(stream)} >>\nstream\n".encode()
                + stream
                + b"\nendstream"
            )

        objects.insert(0, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        pdf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for object_number, obj in enumerate(objects, start=1):
            offsets.append(len(pdf))
            pdf.extend(f"{object_number} 0 obj\n".encode())
            pdf.extend(obj)
            pdf.extend(b"\nendobj\n")
        xref = len(pdf)
        pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode())
        pdf.extend(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            pdf.extend(f"{offset:010d} 00000 n \n".encode())
        pdf.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n".encode()
        )
        with open(path, "wb") as pdf_file:
            pdf_file.write(pdf)

    def _close_details(self) -> None:
        if self.details_window:
            self.details_window.destroy()
        self.details_window = None
        self.details_trees.clear()

    def _send_command(self, command: int) -> None:
        self._queue_write(REMOTE_COMMAND, (command,))

    def reset_remote_calibration(self) -> None:
        if not self.status_was_read:
            self._set_feedback("Read calibration status 30035 before requesting reset.")
            return
        self._queue_write(RESET_REMOTE_CALIBRATION, (4,))

    def _queue_write(
        self, start_register: int, values: Tuple[int, ...], command: Optional[int] = None
    ) -> None:
        if not self.connected or not self.worker:
            messagebox.showwarning("Not connected", "Connect to the probe before writing.")
            return
        self.write_feedback_var.set("Write queued…")
        self.worker.write_sequence(start_register, values, command)

    def _set_feedback(self, message: str) -> None:
        self.write_feedback_var.set(message)

    def _close(self) -> None:
        if self.worker:
            self.worker.stop()
        if self.csv_file:
            self.csv_file.close()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    root.withdraw()
    code = simpledialog.askstring(
        "Software Activation",
        "Enter activation code:",
        parent=root,
        show="*",
    )
    error = activation_status(code, date.today())
    if error:
        messagebox.showerror("Software Unavailable", error, parent=root)
        root.destroy()
        return

    root.deiconify()
    TSSProbeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
