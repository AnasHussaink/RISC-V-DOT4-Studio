`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/16/2026 02:04:24 PM
// Design Name: 
// Module Name: arty_cpu_wrapper
// Project Name: 
// Target Devices: 
// Tool Versions: 
// Description: 
// 
// Dependencies: 
// 
// Revision:
// Revision 0.01 - File Created
// Additional Comments:
// 
//////////////////////////////////////////////////////////////////////////////////


module arty_cpu_wrapper (
    input  logic       CLK100MHZ,
    input  logic       btn0,

    // UART connection to PC
    input  logic       uart_rx_pin,
    output logic       uart_tx_pin,

    // Arty green LEDs
    output logic [3:0] led
);

    // ---------------------------------
    // 1. Clocking Wizard: 100 -> 50 MHz
    // ---------------------------------
    logic clk50;
    logic locked;

    clk_wiz_1 u_clk_wiz (
        .clk_in1 (CLK100MHZ),
        .reset   (btn0),
        .clk_out1(clk50),
        .locked  (locked)
    );

    // ---------------------------------
    // 2. Synchronized system reset
    // ---------------------------------
    logic [1:0] reset_sync;
    logic system_reset;
    logic cpu_reset;

    always_ff @(posedge clk50 or negedge locked) begin
        if (!locked)
            reset_sync <= 2'b11;
        else
            reset_sync <= {reset_sync[0], btn0};
    end

    assign system_reset = reset_sync[1];

    // ---------------------------------
    // 3. UART Receiver
    // ---------------------------------
    logic [7:0] rx_data;
    logic       rx_valid;

    uart_rx #(
        .CLK_FREQ (50_000_000),
        .BAUD_RATE(115200)
    ) u_uart_rx (
        .clk     (clk50),
        .reset   (system_reset),
        .rx      (uart_rx_pin),
        .rx_data (rx_data),
        .rx_valid(rx_valid)
    );

    // ---------------------------------
    // 4. UART Command Parser
    // ---------------------------------
    logic [31:0] operand_a;
    logic [31:0] operand_b;
    logic        command_valid;
    logic        controller_ready;

    uart_command_controller u_command (
        .clk          (clk50),
        .reset        (system_reset),
        .rx_data      (rx_data),
        .rx_valid     (rx_valid),
        .ready        (controller_ready),
        .operand_a    (operand_a),
        .operand_b    (operand_b),
        .command_valid(command_valid)
    );

    // ---------------------------------
    // 5. CPU signals
    // ---------------------------------
    logic        cpu_reset_req;
    logic        ext_load;
    logic        run_enable;

    logic [31:0] cpu_operand_a;
    logic [31:0] cpu_operand_b;

    logic [31:0] pc;
    logic [31:0] instruction;
    logic [31:0] alu_result;
    logic [31:0] dot4_debug_result;

    logic program_done;
    logic cpu_fault;

    assign cpu_reset =
        system_reset || cpu_reset_req;

    riscv_cpu_top u_cpu (
        .clk              (clk50),
        .reset            (cpu_reset),

        .run_enable       (run_enable),
        .ext_load         (ext_load),
        .ext_operand_a    (cpu_operand_a),
        .ext_operand_b    (cpu_operand_b),

        .pc               (pc),
        .instruction      (instruction),
        .alu_result       (alu_result),
        .program_done     (program_done),
        .cpu_fault        (cpu_fault),
        .dot4_debug_result(dot4_debug_result)
    );

    // ---------------------------------
    // 6. UART Transmitter
    // ---------------------------------
    logic       tx_start;
    logic [7:0] tx_data;
    logic       tx_busy;

    uart_tx #(
        .CLK_FREQ (50_000_000),
        .BAUD_RATE(115200)
    ) u_uart_tx (
        .clk     (clk50),
        .reset   (system_reset),
        .tx_start(tx_start),
        .tx_data (tx_data),
        .tx      (uart_tx_pin),
        .tx_busy (tx_busy)
    );

    // ---------------------------------
    // 7. Execution and response FSM
    // ---------------------------------
    uart_execution_controller u_execution (
        .clk          (clk50),
        .reset        (system_reset),

        .command_valid(command_valid),
        .operand_a    (operand_a),
        .operand_b    (operand_b),
        .ready        (controller_ready),

        .cpu_reset_req(cpu_reset_req),
        .ext_load     (ext_load),
        .run_enable   (run_enable),
        .cpu_operand_a(cpu_operand_a),
        .cpu_operand_b(cpu_operand_b),

        .program_done (program_done),
        .cpu_fault    (cpu_fault),
        .dot4_result  (dot4_debug_result),

        .tx_busy      (tx_busy),
        .tx_start     (tx_start),
        .tx_data      (tx_data)
    );

    // ---------------------------------
    // 8. LED status and heartbeat
    // ---------------------------------
    logic [25:0] heartbeat_counter;
    logic        result_available;

    always_ff @(posedge clk50) begin
        if (system_reset) begin
            heartbeat_counter <= 26'd0;
            result_available  <= 1'b0;
        end
        else begin
            heartbeat_counter <=
                heartbeat_counter + 1'b1;

            // Clear when starting new calculation
            if (cpu_reset_req)
                result_available <= 1'b0;

            // Mark result ready after CPU finishes
            else if (run_enable &&
                     program_done &&
                     !cpu_fault)
                result_available <= 1'b1;
        end
    end

    // LED0: Calculation complete
    assign led[0] = result_available;

    // LED1: CPU fault
    assign led[1] = cpu_fault;

    // LED2 (LD6): DOT4 execution completed successfully
    assign led[2] =
        result_available &&
        !cpu_fault;
    
    // LED3: Running heartbeat
    assign led[3] = heartbeat_counter[25];

endmodule


