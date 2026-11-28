# Architecture and data flow

The PC sends two vectors of four signed INT8 values. The UART controller loads packed operands into registers x2 and x3, resets/starts execution, waits for completion or a fault, and returns x5.

The CPU comprises `program_counter`, `instruction_memory`, `instruction_decoder`, `register_file`, `alu`, `data_memory`, `branch_unit`, `cpu_datapath` and `riscv_cpu_top`. `arty_cpu_wrapper` supplies the clock/reset and UART integration. `uart_execution_controller` is the final execution controller; the older `uart_command_controller` source is retained for history.

## DOT4 datapath

Each 32-bit source register is unpacked into four signed bytes. Four signed 8×8 multiplications produce 16-bit products. The 18-bit signed sum is sign-extended to 32 bits. The decoder selects this result for register write-back.

```text
rs1[7:0]   × rs2[7:0]   ─┐
rs1[15:8]  × rs2[15:8]  ─┤
rs1[23:16] × rs2[23:16] ─┼─ sum → sign extend → rd
rs1[31:24] × rs2[31:24] ─┘
```

The encoding is custom-0 (`0x0B`), funct3=0, funct7=0. The fixed demo instruction is `DOT4 x5,x2,x3`, encoded as `0031028B`.

The custom instruction is combinational arithmetic within the single-cycle CPU datapath. Fetch/decode/execute/write-back are explanatory functional steps, not a four-stage pipeline.

## GUI modules

| Module | Responsibility |
|---|---|
| protocol.py | Frame constants, reference dot product, packing, directed vectors |
| serial_link.py | Serial communication worker |
| main_window.py | Controls, execution, comparison, history and export |
| instruments.py | Lane chart, registers, decoding and transaction views |
| board.py | Explanatory board/datapath animation |
| camera.py | Physical camera view and overlays |
| theme.py / widgets.py | Styling and reusable UI elements |

The GUI reports the actual FPGA status/result, but models intermediate datapath views on the host. It is not an internal FPGA logic analyzer. The current ROM contains only DOT4, even though more standard instructions exist in the source CPU.
