import unittest
import logging

from modbus_client import ModbusWorker, _PacketLogHandler


class Response:
    def __init__(self, error=False):
        self.error = error

    def isError(self):
        return self.error


class FakeClient:
    def __init__(self, fail_first=False):
        self.calls = []
        self.fail_first = fail_first

    def write_register(self, address, value, slave=0):
        self.calls.append(("fc06", address, value, slave))
        return Response()

    def write_registers(self, address, values, slave=0):
        self.calls.append(("fc10", address, values, slave))
        return Response(error=self.fail_first)


class WriteSequenceTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.worker = ModbusWorker(self.events.append)
        self.client = FakeClient()
        self.worker._client = self.client
        self.worker._slave_id = 7

    def test_parameter_write_and_remote_command_are_separate_transactions(self):
        self.worker._handle_write(40001, (12, 34, 56), 1)

        self.assertEqual(
            self.client.calls,
            [
                ("fc10", 0, [12, 34, 56], 7),
                ("fc06", 11, 1, 7),
            ],
        )
        result = [event for event in self.events if event["type"] == "write_result"][-1]
        self.assertTrue(result["success"])

    def test_remote_command_is_not_sent_when_parameter_write_fails(self):
        self.client.fail_first = True

        self.worker._handle_write(40001, (12, 34, 56), 1)

        self.assertEqual(len(self.client.calls), 1)
        result = [event for event in self.events if event["type"] == "write_result"][-1]
        self.assertFalse(result["success"])

    def test_reset_value_does_not_trigger_remote_command_register(self):
        self.worker._handle_write(40013, (4,), None)

        self.assertEqual(self.client.calls, [("fc06", 12, 4, 7)])

    def test_read_all_queues_an_immediate_poll_request(self):
        self.worker.read_all()

        self.assertEqual(self.worker._requests.get_nowait(), ("read",))


class PacketLogTests(unittest.TestCase):
    def test_handler_forwards_raw_send_and_receive_frames(self):
        messages = []
        handler = _PacketLogHandler(messages.append)
        for message in ("SEND: 07 06 00 0B 00 01", "RECV: 07 06 00 0B 00 01", "noise"):
            record = logging.LogRecord(
                "pymodbus.logging",
                logging.DEBUG,
                __file__,
                1,
                message,
                (),
                None,
            )
            handler.emit(record)

        self.assertEqual(
            messages,
            [
                "RTU FRAME SEND: 07 06 00 0B 00 01",
                "RTU FRAME RECV: 07 06 00 0B 00 01",
            ],
        )


if __name__ == "__main__":
    unittest.main()
