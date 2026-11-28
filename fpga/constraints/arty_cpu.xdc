
## Arty A7-35 FPGA Pin Constraints
## Top module: arty_cpu_wrapper

## 100 MHz input clock
set_property PACKAGE_PIN E3 [get_ports CLK100MHZ]
set_property IOSTANDARD LVCMOS33 [get_ports CLK100MHZ]

create_clock -name sys_clk_pin \
    -period 10.000 \
    -waveform {0 5} \
    [get_ports CLK100MHZ]

## Reset pushbutton BTN0
set_property PACKAGE_PIN D9 [get_ports btn0]
set_property IOSTANDARD LVCMOS33 [get_ports btn0]

## LED 0: Program completed
set_property PACKAGE_PIN H5 [get_ports {led[0]}]
set_property IOSTANDARD LVCMOS33 [get_ports {led[0]}]

## LED 1: CPU fault
set_property PACKAGE_PIN J5 [get_ports {led[1]}]
set_property IOSTANDARD LVCMOS33 [get_ports {led[1]}]

## LED 2: DOT4 instruction detected
set_property PACKAGE_PIN T9 [get_ports {led[2]}]
set_property IOSTANDARD LVCMOS33 [get_ports {led[2]}]

## LED 3: Heartbeat
set_property PACKAGE_PIN T10 [get_ports {led[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {led[3]}]


# UART: PC to FPGA
set_property PACKAGE_PIN A9 [get_ports uart_rx_pin]
set_property IOSTANDARD LVCMOS33 [get_ports uart_rx_pin]

# UART: FPGA to PC
set_property PACKAGE_PIN D10 [get_ports uart_tx_pin]
set_property IOSTANDARD LVCMOS33 [get_ports uart_tx_pin]

