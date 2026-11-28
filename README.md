# RISC-V DOT4 — Single-Cycle CPU & Custom INT8 Accelerator

[![Watch the RISC-V DOT4 project video](docs/images/demo-preview.gif)](media/risc-v-dot4-showcase.mp4)

*Animated preview — click to open the full video.*

**▶ [Watch the complete project demonstration — 2:33, 1080p](media/risc-v-dot4-showcase.mp4)**

**A processor I built, an instruction I added, and a result verified on a real FPGA.**

RISC-V DOT4 is a personal hardware–software project by **Anas Hussain**: a **single-cycle RV32I-subset processor** written in **SystemVerilog**, extended with a **custom four-lane signed INT8 dot-product instruction**, implemented on a **Digilent Arty A7-35T / Artix-7 FPGA**. A Python desktop application sends operands over USB-UART, compares the returned result against a software reference, and makes the transaction visible through plots, register views, packet logs and a live hardware camera.

**SystemVerilog · RISC-V · Custom ISA · FPGA · Computer Architecture · INT8 Arithmetic · Vivado · Python · PySide6 · UART · Hardware Verification**

[Architecture](#architecture) · [Instruction support](#more-than-a-dot-product-unit) · [Results](#results-and-evidence) · [Build and run](#build-and-run) · [Documentation](#documentation)

## The problem

A dot product multiplies matching pairs of numbers and adds the products. It appears in digital signal processing and machine-learning arithmetic. On a simple processor without a multiply instruction, a software implementation can require repeated additions, counters and branches.

This project explores a concrete solution: **add a dedicated arithmetic path and a custom instruction to a processor**, then verify the entire route from a desktop request to an FPGA result. It is an arithmetic accelerator demonstration; it does not run an AI model.

```text
A = [1, 2, 3, 4]     B = [5, 6, 7, 8]
DOT4 = 1×5 + 2×6 + 3×7 + 4×8 = 70
```

## More than a dot-product unit

The CPU RTL contains standard arithmetic, logic, memory and control-flow support. **DOT4 is the custom extension, not the entire processor.**

| Category | Instructions implemented in RTL |
|---|---|
| Arithmetic | ADD, SUB, ADDI |
| Bitwise logic | AND, OR, XOR, ANDI, ORI, XORI |
| Shifts | SLL, SRL, SRA, SLLI, SRLI, SRAI |
| Comparisons | SLT, SLTU, SLTI, SLTIU |
| Loads / stores | LB, LH, LW, LBU, LHU / SB, SH, SW |
| Conditional branches | BEQ, BNE, BLT, BGE, BLTU, BGEU |
| Jumps | JAL, JALR |
| Upper immediates | LUI, AUIPC |
| Custom arithmetic | DOT4: four signed INT8 products and their sum |

This is an **RV32I subset**, not a claim of complete ISA compliance or exhaustive verification of every instruction. The current interactive FPGA build uses a **one-word DOT4 ROM**; the GUI loads operands into `x2` and `x3`, executes `DOT4 x5, x2, x3`, and reads the result in `x5`.

![Instruction overview](docs/images/instruction-overview.png)

## Architecture

```mermaid
flowchart LR
    GUI[Python / PySide6 desktop GUI] -->|9-byte request| UART[USB-UART / 115200 baud]
    UART --> CTRL[UART execution controller]
    CTRL -->|Load x2 and x3; run CPU| REG[Register file]
    ROM[Instruction ROM] --> DEC[Instruction decoder]
    DEC --> ALU[Standard ALU]
    DEC --> DOT[Custom DOT4 unit]
    REG --> ALU
    REG --> DOT
    ALU --> MEM[Data memory / branch path]
    DOT --> WB[Write-back selection]
    MEM --> WB
    WB -->|x5 result| CTRL
    CTRL -->|6-byte response| UART
    UART --> GUI
    GUI --> CHECK[Independent Python reference check]
```

The single-cycle datapath includes a program counter, instruction decoder, register file, ALU, data memory, branch/jump logic and write-back selection. The four DOT4 multiplications operate in parallel, their products are added, and the signed result is written back as 32 bits.

![Software loop versus custom arithmetic hardware](docs/images/custom-dot4.png)

**Instruction encoding:** custom-0 opcode `0001011`, `funct3=000`, `funct7=0000000`. The demo instruction is `0x0031028B` (`DOT4 x5, x2, x3`). Each operand packs four signed 8-bit lanes, least-significant byte first. The full result range is **−65,024 to +65,536**.

## Hardware and software

| Layer | Implementation |
|---|---|
| FPGA board | Digilent Arty A7-35T, device `xc7a35ticsg324-1L` |
| Clock | 100 MHz board input; Clock Wizard/MMCM supplies 50 MHz |
| RTL and implementation | SystemVerilog, AMD Vivado; original project identifies Vivado 2026.1 |
| Communication | USB-UART, 115200 baud, 8 data bits, no parity, 1 stop bit |
| Desktop software | Python, PySide6, PySerial; optional webcam via Qt Multimedia |
| Verification | RTL testbenches, UART simulation, Python reference and GUI regression vectors |

![Actual FPGA hardware](docs/images/hardware.jpg)

## Development workflow

1. **Build the CPU:** program counter, register file, ALU, decoder, memory and control flow.
2. **Extend the instruction set:** implement the signed INT8 DOT4 unit and connect decode/write-back control.
3. **Compare programs in simulation:** run repeated-addition software and the custom-instruction program on the same example.
4. **Integrate UART:** accept operands, execute the fixed ROM program, and return status plus `x5`.
5. **Implement on FPGA:** synthesize, place, route, inspect timing/utilization, and generate the bitstream.
6. **Build DOT4 Studio:** create the desktop interface, reference calculation, transaction views and camera panel.
7. **Demonstrate and check:** compare actual FPGA responses against Python, including signed boundary cases.

## Results and evidence

### Simulation and benchmark

![UART simulation and PASS results](docs/images/uart-simulation.png)

The saved integrated UART simulation reports **PASS for 70, −70 and 387**. Its log is included in [evidence/reports](evidence/reports).

| Historical simulation benchmark | Cycles |
|---|---:|
| Repeated-addition software program | 171 |
| Custom DOT4 program | 5 |
| Whole-program cycle-count ratio | 34.2× |

Both programs produce 70. The counts include program setup. **The DOT4 instruction itself is single-cycle; the benchmark program takes five cycles.** The baseline uses repeated addition, not an optimized hardware MUL implementation. This is a simulated cycle-count comparison, not a measured 34.2× end-to-end hardware speedup. The benchmark predates the final UART interface; its historical testbench needs adaptation before rerunning with the final CPU ports.

![Original benchmark waveform and console](docs/images/benchmark.png)

### FPGA implementation

| Saved final interactive build | Result |
|---|---:|
| LUTs | 493 |
| Registers | 358 |
| Processor clock | 50 MHz |
| Setup worst negative slack (WNS) | +4.811 ns |
| Hold worst slack (WHS) | +0.048 ns |
| Failing setup / hold endpoints | 0 / 0 |

These are saved implementation-report results for the **fixed-ROM interactive design**. Synthesis can remove unused CPU logic, so this utilization is not a general-purpose CPU configuration measurement. Positive slack is timing margin, not execution latency.

![Vivado implementation and timing](docs/images/implementation.png)

### DOT4 Studio: the hardware becomes visible

![DOT4 Studio GUI and live board camera](docs/images/gui-demo.jpg)

- Enter signed vectors, use known examples, randomize values, or run regression vectors.
- Execute on the FPGA and compare its returned result with Python.
- Inspect lane products, packed operands, instruction fields and UART frames.
- View transaction history, host round-trip timing and CSV export.
- Show the physical board through an optional live camera.

| Display element | Source |
|---|---|
| Status and result in `x5` | Actual FPGA UART response |
| Expected result, lane products, packed `x2`/`x3` | Host calculation/model |
| Instruction decoding | Known static ROM instruction |
| Animated board path / LED indicators | Host visualization / inferred state |
| Live camera | Physical camera feed |
| Round-trip time | Host timing including USB, serial and software overhead |

## Build and run

### 1. Launch the GUI

From the repository root on Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r software/requirements.txt
.\.venv\Scripts\python.exe software/main.py
```

The GUI can be opened without the FPGA; hardware execution requires the connected, programmed board. Select the correct serial port, connect, enter `[1,2,3,4]` and `[5,6,7,8]`, then select **Execute on FPGA**. Expect **70** and a matching Python result.

### 2. Program the supplied hardware build

For the matching Arty A7-35T board, open Vivado Hardware Manager, connect the board using a data-capable USB cable, open the target and program [arty_cpu_wrapper.bit](fpga/prebuilt/arty_cpu_wrapper.bit). This is the original archived bitstream; it was not rebuilt during repository packaging.

### 3. Recreate the Vivado project from source

With Vivado available in your terminal:

```powershell
vivado -mode batch -source fpga/scripts/create_project.tcl
```

Open `build/vivado/dot4_studio.xpr`. The script selects `arty_cpu_wrapper`, imports the supplied Clock Wizard XCI and constraints, and selects `tb_uart_interactive` for simulation. Run behavioral simulation, then synthesis, implementation and bitstream generation. See [BUILD.md](docs/BUILD.md) for the complete sequence and compatibility notes. The new project-creation script has not been executed in Vivado during packaging.

## UART protocol

| Direction | Frame |
|---|---|
| PC → FPGA | `A5 A0 A1 A2 A3 B0 B1 B2 B3` |
| FPGA → PC | `5A STATUS R0 R1 R2 R3` |

Operands are signed INT8 bytes; the response is a signed little-endian INT32. Status `00` means success and `01` indicates a CPU fault.

```text
Request:  A5 01 02 03 04 05 06 07 08
Response: 5A 00 46 00 00 00             # 70
```

## Repository layout

```text
fpga/       RTL, programs, constraints, IP, current simulation, build script, bitstream
software/   Final modular DOT4 Studio GUI and dependencies
docs/       Build guide, architecture, verification, publishing guide, original PDF
evidence/   Original screenshots, hardware photographs and saved implementation reports
media/      Final edited showcase and compressed original GUI recording
archive/    Earlier GUI versions and historical testbenches
tests/      Host-side reference/packing checks
```

## Documentation

- [Architecture and instruction details](docs/ARCHITECTURE.md)
- [Build, program and troubleshoot](docs/BUILD.md)
- [Verification, evidence and limitations](docs/VERIFICATION.md)
- [Original project revision PDF](docs/reference/original-project-revision.pdf) — historical revision notes; this README takes precedence for current file availability.
- [Publishing instructions and GitHub topics](docs/GITHUB_SETUP.md)
- [Source provenance and file hashes](docs/PROVENANCE.md)

## Engineering concepts demonstrated

CPU datapath and control design; RISC-V instruction decoding; custom ISA extensions; signed and packed arithmetic; FPGA synthesis and timing analysis; UART protocol design; hardware–software integration; reference-based verification; desktop GUI development; technical visualization and documentation.

**Scope:** the supplied evidence demonstrates DOT4 on hardware and broader CPU instruction support in RTL. Complete ISA compliance, broad instruction regression coverage and general application execution are not claimed.

## Authorship and reuse

Personal project by **Anas Hussain**. Original source and evidence are preserved with a provenance manifest. The promotional thumbnail is AI-generated; hardware photographs, GUI recordings and Vivado screenshots are original project evidence. Architecture diagrams and video animations are explanatory illustrations.

No open-source license has been selected for this package. Public availability alone does not grant a reuse license; see [NOTICE.md](NOTICE.md).
