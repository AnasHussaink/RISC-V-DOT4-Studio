`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/18/2026 05:55:08 PM
// Design Name: 
// Module Name: uart_execution_controller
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


module uart_execution_controller (
    input  logic        clk,
    input  logic        reset,

    // Command parser interface
    input  logic        command_valid,
    input  logic [31:0] operand_a,
    input  logic [31:0] operand_b,
    output logic        ready,

    // CPU control interface
    output logic        cpu_reset_req,
    output logic        ext_load,
    output logic        run_enable,
    output logic [31:0] cpu_operand_a,
    output logic [31:0] cpu_operand_b,

    // CPU status and actual result
    input  logic        program_done,
    input  logic        cpu_fault,
    input  logic [31:0] dot4_result,

    // UART transmitter interface
    input  logic        tx_busy,
    output logic        tx_start,
    output logic [7:0]  tx_data
);

    typedef enum logic [3:0] {
        IDLE,
        CPU_RESET,
        LOAD_INPUTS,
        RUN_CPU,
        CAPTURE_RESULT,
        SEND_BYTE,
        WAIT_TX_BUSY,
        WAIT_TX_DONE
    } state_t;

    state_t state;

    logic [31:0] saved_operand_a;
    logic [31:0] saved_operand_b;

    logic [31:0] saved_result;
    logic [7:0]  saved_status;

    logic [2:0] byte_index;

    // -----------------------------------
    // Combinational control outputs
    // -----------------------------------
    always_comb begin

        ready         = 1'b0;
        cpu_reset_req = 1'b0;
        ext_load      = 1'b0;
        run_enable    = 1'b0;
        tx_start      = 1'b0;
        tx_data       = 8'h00;

        cpu_operand_a = saved_operand_a;
        cpu_operand_b = saved_operand_b;

        case (state)

            IDLE: begin
                ready = 1'b1;
            end

            CPU_RESET: begin
                cpu_reset_req = 1'b1;
            end

            LOAD_INPUTS: begin
                ext_load = 1'b1;
            end

            RUN_CPU: begin
                run_enable = 1'b1;
            end

            SEND_BYTE: begin
                tx_start = 1'b1;

                case (byte_index)
                    // Response header
                    3'd0: tx_data = 8'h5A;

                    // Status:
                    // 00 = success
                    // 01 = CPU fault
                    3'd1: tx_data = saved_status;

                    // Signed result, little endian
                    3'd2: tx_data = saved_result[7:0];
                    3'd3: tx_data = saved_result[15:8];
                    3'd4: tx_data = saved_result[23:16];
                    3'd5: tx_data = saved_result[31:24];

                    default: tx_data = 8'h00;
                endcase
            end

            default: begin
            end

        endcase
    end

    // -----------------------------------
    // Sequential state machine
    // -----------------------------------
    always_ff @(posedge clk) begin

        if (reset) begin

            state           <= IDLE;
            saved_operand_a <= 32'd0;
            saved_operand_b <= 32'd0;
            saved_result    <= 32'd0;
            saved_status    <= 8'd0;
            byte_index      <= 3'd0;

        end

        else begin

            case (state)

                // Wait for a complete command
                IDLE: begin
                    if (command_valid) begin
                        saved_operand_a <= operand_a;
                        saved_operand_b <= operand_b;
                        state <= CPU_RESET;
                    end
                end

                // Reset PC and CPU registers
                CPU_RESET: begin
                    state <= LOAD_INPUTS;
                end

                // Load x2 and x3
                LOAD_INPUTS: begin
                    state <= RUN_CPU;
                end

                // Run the real DOT4 instruction
                RUN_CPU: begin
                    if (program_done || cpu_fault)
                        state <= CAPTURE_RESULT;
                end

                // Capture the actual register x5
                CAPTURE_RESULT: begin

                    saved_result <= dot4_result;

                    if (cpu_fault)
                        saved_status <= 8'h01;
                    else
                        saved_status <= 8'h00;

                    byte_index <= 3'd0;
                    state <= SEND_BYTE;
                end

                // Request transmission of one byte
                SEND_BYTE: begin
                    state <= WAIT_TX_BUSY;
                end

                // Wait until UART accepts the byte
                WAIT_TX_BUSY: begin
                    if (tx_busy)
                        state <= WAIT_TX_DONE;
                end

                // Wait for transmission completion
                WAIT_TX_DONE: begin
                    if (!tx_busy) begin

                        if (byte_index == 3'd5) begin
                            state <= IDLE;
                        end
                        else begin
                            byte_index <= byte_index + 1'b1;
                            state <= SEND_BYTE;
                        end

                    end
                end

                default: begin
                    state <= IDLE;
                end

            endcase
        end
    end

endmodule

