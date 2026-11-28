# Build, program and run

## Prerequisites

- Digilent Arty A7-35T (`xc7a35ticsg324-1L`), USB data cable, board/JTAG drivers.
- AMD Vivado with Artix-7 support. The supplied project metadata says 2026.1; the Clock Wizard XCI may require an IP upgrade in another release.
- Python 3.12 is the documented GUI interpreter; install `software/requirements.txt` in a virtual environment.
- An optional webcam for the live camera panel.

## Source build

1. Run `vivado -mode batch -source fpga/scripts/create_project.tcl` from the repository root. The script uses paths relative to itself and creates `build/vivado/`.
2. Open the generated `dot4_studio.xpr`. If the output project already exists, reuse it or move that generated directory aside before recreating it; the script does not overwrite it with `-force`.
3. Confirm design top `arty_cpu_wrapper`, part `xc7a35ticsg324-1L`, and Clock Wizard instance `clk_wiz_1`.
4. Verify `program.mem` contains `0031028B` and `instruction_memory.sv` has `PROGRAM_WORDS=1`. Only the active program is added by the creation script. Benchmark ROMs are historical examples.
5. Generate IP output products if prompted. Confirm 100 MHz input and 50 MHz output.
6. Run behavioral simulation with top `tb_uart_interactive`, for 5 ms or until `$finish`. The saved original run shows three PASS results (70, −70, 387).
7. Run synthesis and implementation. Inspect design-rule checks, timing and utilization; then generate the bitstream.
8. Open Hardware Manager, connect the matching board, open target and program the newly built bitstream.
9. Run the GUI as described in the main README, connect the serial port and check the known result 70.

The original XPR/cache/generated-output tree is intentionally replaced by a clean source layout and creation script. The original XCI, RTL, constraints and saved bitstream are included. The script was prepared from those inputs but has not been validated by a new Vivado run in this packaging session.

## Actual pin constraints

| Signal | Pin |
|---|---|
| CLK100MHZ | E3 |
| BTN0 | D9 |
| led[0], led[1], led[2], led[3] | H5, J5, T9, T10 |
| uart_rx_pin | A9 |
| uart_tx_pin | D10 |

All listed I/O use LVCMOS33. The supplied XDC constrains the input clock to 10 ns.

## Troubleshooting

- **COM port busy:** close serial terminals or other GUI instances, then reconnect.
- **No response:** verify the correct port, 115200 8N1, matching bitstream, USB data cable, reset and heartbeat.
- **Incorrect result:** check signed INT8 range, lane byte order and response framing. Use the known 70 example before random tests.
- **Missing program data:** confirm the `.mem` file is in the source fileset and available to simulation/synthesis.
- **IP locked:** inspect Vivado's IP status, regenerate output products and review any upgrade rather than silently changing clock settings.
- **Camera unavailable:** choose another camera or close software holding it. Camera operation is independent of arithmetic execution.
- **Slow transaction:** GUI round-trip latency includes USB, driver, UART and host scheduling; it does not measure a single CPU cycle.

Historical testbenches in `archive/` may use earlier module ports or ROM lengths. They are excluded from the default simulation fileset deliberately.
