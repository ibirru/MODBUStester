"""Single-thread-owned Modbus RTU client and polling worker."""

from __future__ import annotations

import inspect
import logging
import queue
import threading
import time
from typing import Callable, Iterable, Optional, Tuple

from pymodbus.client import ModbusSerialClient
from pymodbus.exceptions import ModbusException

from modbus_map import (
    HOLDING_BASE,
    HOLDING_BLOCKS,
    INPUT_BLOCKS,
    REMOTE_COMMAND,
    holding_address,
    input_address,
)


EventCallback = Callable[[dict], None]


class _PacketLogHandler(logging.Handler):
    def __init__(self, callback: Callable[[str], None]):
        super().__init__(level=logging.DEBUG)
        self._callback = callback

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith(("SEND:", "RECV:", "send:", "recv:")):
            self._callback(f"RTU FRAME {message}")


class ModbusWorker:
    """Owns the serial client on one worker thread; all GUI communication is queued."""

    def __init__(self, callback: EventCallback):
        self._callback = callback
        self._requests = queue.Queue()
        self._thread = None
        self._stop_requested = False
        self._client = None
        self._slave_id = 1
        self._input_values = {}
        self._holding_values = {}

    def start(self, port: str, slave_id: int, poll_interval: float) -> None:
        if self._thread and self._thread.is_alive():
            raise RuntimeError("The Modbus worker is already running")
        self._stop_requested = False
        self._slave_id = slave_id
        self._thread = threading.Thread(
            target=self._run,
            args=(port, poll_interval),
            name="TSS-Modbus-RTU",
            daemon=True,
        )
        self._thread.start()

    def write_sequence(
        self,
        start_register: int,
        values: Iterable[int],
        command: Optional[int] = None,
    ) -> None:
        values = tuple(values)
        if not values:
            raise ValueError("At least one register value is required")
        self._requests.put(("write", start_register, values, command))

    def read_all(self) -> None:
        self._requests.put(("read",))

    def stop(self) -> None:
        self._stop_requested = True
        self._requests.put(("stop",))

    @staticmethod
    def _device_keyword(method: Callable, slave_id: int) -> dict:
        parameters = inspect.signature(method).parameters
        for keyword in ("device_id", "slave", "unit"):
            if keyword in parameters:
                return {keyword: slave_id}
        return {"device_id": slave_id}

    def _emit(self, event_type: str, **payload) -> None:
        self._callback({"type": event_type, **payload})

    def _log(self, message: str, level: str = "info") -> None:
        self._emit("log", level=level, message=message)

    def _run(self, port: str, poll_interval: float) -> None:
        trace_logger = logging.getLogger("pymodbus.logging")
        previous_log_level = trace_logger.level
        trace_handler = _PacketLogHandler(self._log)
        trace_logger.addHandler(trace_handler)
        trace_logger.setLevel(logging.DEBUG)
        try:
            self._client = ModbusSerialClient(
                port=port,
                baudrate=9600,
                bytesize=8,
                parity="N",
                stopbits=1,
                timeout=1,
            )
            if not self._client.connect():
                self._emit("connection", connected=False, message=f"Could not open {port}")
                self._log(f"Connection failed: could not open serial port {port}", "error")
                return
            self._emit("connection", connected=True, message=f"Connected to {port}")
            self._log(
                f"Connected: port={port}, baud=9600, 8-N-1, slave={self._slave_id}"
            )
            next_poll = 0.0
            while not self._stop_requested:
                timeout = max(0.0, min(0.2, next_poll - time.monotonic()))
                try:
                    request = self._requests.get(timeout=timeout)
                except queue.Empty:
                    request = None

                if request:
                    if request[0] == "stop":
                        break
                    if request[0] == "write":
                        self._handle_write(request[1], request[2], request[3])
                    if request[0] == "read":
                        self._poll()
                        next_poll = time.monotonic() + poll_interval

                now = time.monotonic()
                if now >= next_poll and not self._stop_requested:
                    self._poll()
                    next_poll = time.monotonic() + poll_interval
        except (OSError, ModbusException) as exc:
            self._log(f"Connection error: {exc}", "error")
            self._emit("connection", connected=False, message=f"Connection error: {exc}")
        finally:
            trace_logger.removeHandler(trace_handler)
            trace_logger.setLevel(previous_log_level)
            if self._client:
                self._client.close()
            self._client = None
            self._emit("connection", connected=False, message="Disconnected")
            self._log("Disconnected")

    def _poll(self) -> None:
        updated = False
        status_read = False
        for block in INPUT_BLOCKS:
            pdu_address = input_address(block.start)
            self._log(
                f"TX FC04 read input {block.start}-{block.start + block.count - 1} "
                f"(PDU={pdu_address}, count={block.count}, slave={self._slave_id})"
            )
            try:
                response = self._client.read_input_registers(
                    address=pdu_address,
                    count=block.count,
                    **self._device_keyword(
                        self._client.read_input_registers, self._slave_id
                    ),
                )
            except (OSError, ModbusException) as exc:
                self._log(f"FC04 error at {block.start}: {exc}", "error")
                continue
            if response is None:
                self._log(f"FC04 timeout at {block.start}: no response", "error")
                continue
            if response.isError():
                self._log(f"FC04 exception response at {block.start}: {response}", "error")
                continue
            registers = response.registers
            self._input_values.update(
                {block.start + index: value for index, value in enumerate(registers)}
            )
            updated = True
            status_read = status_read or block.start <= 30035 < block.start + len(registers)
            self._log(
                f"RX FC04 {block.start}-{block.start + len(registers) - 1}: "
                f"{registers}"
            )

        for block in HOLDING_BLOCKS:
            pdu_address = block.start - HOLDING_BASE
            self._log(
                f"TX FC03 read holding {block.start}-{block.start + block.count - 1} "
                f"(PDU={pdu_address}, count={block.count}, slave={self._slave_id})"
            )
            try:
                response = self._client.read_holding_registers(
                    address=pdu_address,
                    count=block.count,
                    **self._device_keyword(
                        self._client.read_holding_registers, self._slave_id
                    ),
                )
            except (OSError, ModbusException) as exc:
                self._log(f"FC03 error at {block.start}: {exc}", "error")
                continue
            if response is None:
                self._log(f"FC03 timeout at {block.start}: no response", "error")
                continue
            if response.isError():
                self._log(f"FC03 exception response at {block.start}: {response}", "error")
                continue
            registers = response.registers
            self._holding_values.update(
                {block.start + index: value for index, value in enumerate(registers)}
            )
            updated = True
            self._log(
                f"RX FC03 {block.start}-{block.start + len(registers) - 1}: "
                f"{registers}"
            )

        if updated:
            self._emit(
                "snapshot",
                input_values=dict(self._input_values),
                holding_values=dict(self._holding_values),
                status_read=status_read,
            )

    def _handle_write(
        self, start_register: int, values: Tuple[int, ...], command: Optional[int]
    ) -> None:
        count = len(values)
        function_code = 6 if count == 1 else 16
        try:
            address = holding_address(start_register)
            self._log(
                f"TX FC{function_code:02d} write holding {start_register}"
                f"{'-' + str(start_register + count - 1) if count > 1 else ''} "
                f"(PDU={address}, values={list(values)}, slave={self._slave_id})"
            )
            if count == 1:
                response = self._client.write_register(
                    address=address,
                    value=values[0],
                    **self._device_keyword(self._client.write_register, self._slave_id),
                )
            else:
                response = self._client.write_registers(
                    address=address,
                    values=list(values),
                    **self._device_keyword(self._client.write_registers, self._slave_id),
                )
            if response is None:
                message = f"FC{function_code:02d} timeout: no response"
                self._log(message, "error")
                self._emit("write_result", success=False, message=message)
                return
            if response.isError():
                message = f"FC{function_code:02d} exception response: {response}"
                self._log(message, "error")
                self._emit("write_result", success=False, message=message)
                return
            self._log(f"RX FC{function_code:02d} write acknowledged: {response}")
        except (OSError, ModbusException, ValueError) as exc:
            message = f"Parameter write failed: {exc}"
            self._log(message, "error")
            self._emit("write_result", success=False, message=message)
            return

        if command is not None:
            try:
                command_address = holding_address(REMOTE_COMMAND)
                self._log(
                    f"TX FC06 write Remote Command 40012 (PDU={command_address}, "
                    f"value={command}, slave={self._slave_id})"
                )
                response = self._client.write_register(
                    address=command_address,
                    value=command,
                    **self._device_keyword(self._client.write_register, self._slave_id),
                )
                if response is None:
                    message = f"Remote Command {command} timed out: no response"
                    self._log(message, "error")
                    self._emit("write_result", success=False, message=message)
                    return
                if response.isError():
                    message = f"Remote Command {command} rejected: {response}"
                    self._log(message, "error")
                    self._emit("write_result", success=False, message=message)
                    return
                self._log(f"RX FC06 Remote Command acknowledged: {response}")
            except (OSError, ModbusException, ValueError) as exc:
                message = f"Remote Command {command} failed: {exc}"
                self._log(message, "error")
                self._emit("write_result", success=False, message=message)
                return

        changed_slave = None
        if start_register == 40024 and values and command == 10:
            changed_slave = values[0]
            self._slave_id = changed_slave
            self._log(f"Using new slave ID {changed_slave} for subsequent transactions")
        result_message = "Write completed"
        if command is not None:
            result_message += f" (Remote Command {command} sent separately)"
        self._emit(
            "write_result",
            success=True,
            message=result_message,
            slave_id=changed_slave,
        )
