# TSS Probe Modbus GUI

A Python/Tkinter desktop client for the TSS Probe Version 1.2 register map. It
uses Modbus RTU over a serial port (9600-8-N-1, default slave ID 1).

## Run

1. Install Python 3.9 or newer.
2. From this folder, install dependencies:

   ```powershell
   py -m pip install -r requirements.txt
   ```

3. Start the application:

   ```powershell
   py gui_app.py
   ```

Select the serial port, verify the device ID and poll interval, then connect.
The map uses human-readable 3x/4x register labels; the application translates
them to zero-based Modbus PDU addresses. Writes to a parameter and its remote
command are sent as separate transactions, in that order. Calibration gas
value (40009) and BOD settings are written without a remote command because
the Version 1.2 map does not define one for those fields.

For the 4-20 mA loop, send command 5 or 6 to 40012 first, then use the
corresponding `Write Counts` button for 40010 or 40011. Count values are
entered in `mAx1000` units.

The year in holding register 40006 is entered as two digits (`00`–`99`) and is
displayed as a year in the 2000–2099 range. Use **Read All Parameters** to
immediately refresh the date/time, settings, probe, and optical values.
The **Details** window lists every holding and input register with descriptions
and current values. It can export the same register data to CSV or PDF.

Probe and optical parameters are on the dedicated **Probe & Optical** tab.

The trend chart is drawn with Tkinter. CSV logging writes one row per poll to
a file selected by the operator. The transaction log shows function codes,
register labels, PDU addresses, values, responses, errors, and raw RTU TX/RX
frame bytes when emitted by pymodbus.

Run the unit tests with:

```powershell
py -m unittest discover -v
```

The spreadsheet map was supplied with the request. The referenced two-page
PDF was not available in the provided attachments, so the UI follows the
register map and explicit requirements in the request.
