# RISC-V DOT4 Studio

Desktop test bench for **RISC-V DOT4: a single-cycle RISC-V core with a 4-lane INT8 accelerator on FPGA**
(Digilent Arty A7-35T, Artix-7 XC7A35T, 50 MHz).

The app sends signed INT8 vectors to the FPGA over USB-UART, reads back the DOT4 result from `x5`,
and checks it against an independent Python reference.

## Run

```powershell
py -m pip install -r requirements.txt
py main.py
```

In VS Code: open this folder, pick the Python 3.12 interpreter, then press **F5** (configuration "DOT4 Studio").

## UART protocol (115200 8N1)

| Direction | Bytes | Meaning |
|---|---|---|
| PC → FPGA | `A5 A0 A1 A2 A3 B0 B1 B2 B3` | start byte + 4 × INT8 A + 4 × INT8 B |
| FPGA → PC | `5A ST R0 R1 R2 R3` | start byte + status + signed int32 result (little-endian) |

Example: `A5 01 02 03 04 05 06 07 08` → `5A 00 46 00 00 00` (= 70).

## What is real and what is modelled

| Source | Shown as | Content |
|---|---|---|
| FPGA readback | `FPGA READBACK` | status byte and `x5` result |
| Host model | `HOST MODEL` | lane products, packed x2/x3, expected result |
| Static ROM | `STATIC ROM` | decode of `0x0031028B` (`DOT4 x5, x2, x3`) |
| Host timing | `HOST TIMING` | serial round trip incl. USB/driver latency (not CPU time) |
| Inferred | `LEDS INFERRED` | board LEDs and heartbeat derived from the reply, not read back |

The board animation starts on the real serial write and returns only on the real reply,
slowed down so it can be followed. The live camera shows the physical board.

## Project layout

```
main.py                 entry point
requirements.txt
dot4studio/
  protocol.py           UART constants + reference math + regression vectors
  serial_link.py        serial worker (own QThread)
  theme.py              colours, fonts, stylesheet
  widgets.py            layout helpers
  instruments.py        lane chart, registers, instruction decode, frames, latency plot
  board.py              stylised Arty A7 view, packet animation, inferred LEDs
  camera.py             live webcam panel with result overlay
  main_window.py        application window
legacy/                 earlier single-file versions (v4, v5)
```

## Shortcuts

`Ctrl+Enter` execute · `Ctrl+R` random operands · `Ctrl+Shift+R` regression · `Ctrl+K` connect ·
`F5` rescan ports · `Ctrl+Shift+C` camera · `Ctrl+T` theme · `Ctrl+E` export CSV · `F1` all shortcuts

If the port cannot be opened ("Access is denied"), close any other program using COM5
(serial terminal, Vivado, an older copy of this app).
