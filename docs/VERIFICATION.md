# Verification and evidence

## Evidence supplied with the project

- Original integrated UART simulation log: `evidence/reports/uart-simulation.log`; PASS outputs 70, −70, 387.
- Original Vivado screenshots: `evidence/screenshots/`; the README selects relevant simulation, benchmark and implementation images.
- Original implementation reports: `evidence/reports/`; 493 LUTs, 358 registers, setup WNS +4.811 ns, hold slack +0.048 ns at the configured 50 MHz CPU clock.
- Physical board photos: `evidence/hardware-photos/`.
- GUI recording: `media/original-gui-demo.mp4` (compressed from the original, same sequence).
- Final narrated-by-captions showcase: `media/risc-v-dot4-showcase.mp4`.

## Benchmark interpretation

171 software-program cycles versus 5 custom-program cycles gives 34.2× for the archived repeated-addition example. This includes setup instructions; it is distinct from the one-cycle DOT4 operation. It is neither an optimized MUL comparison nor an end-to-end USB performance measurement. Historical benchmark testbenches may require interface adaptation for the final CPU.

## What is and is not checked here

The repository packaging checks parse Python sources, verify host-reference boundary values and lane packing, validate local documentation links, compare copied source hashes, and check media limits. These do not replace RTL simulation, FPGA implementation, ISA compliance testing or a new hardware test.

Run the included host checks from the repository root:

```powershell
py -m unittest discover -s tests -v
```

The supplied current `tb_uart_interactive.sv` tests the final board-level UART path. Older unit and CPU testbenches remain under `archive/testbenches/`; they are historical evidence, not a guaranteed drop-in regression suite for the latest interfaces. Saved reports describe the original run, not a newly executed build.

## Current boundaries

- Selected RV32I instructions are implemented; full ISA compliance is not established.
- Interactive FPGA execution uses a fixed one-word DOT4 ROM and externally loaded operands.
- Synthesis can optimize away logic unused by this ROM; utilization must be interpreted accordingly.
- GUI lane products/register views are host models; only UART status and x5 are read back.
- Hardware round-trip latency includes serial/USB/host overhead.
