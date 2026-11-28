`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/18/2026 05:35:01 PM
// Design Name: 
// Module Name: uart_command_controller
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


module uart_command_controller (
    input  logic        clk,
    input  logic        reset,

    // From UART receiver
    input  logic [7:0]  rx_data,
    input  logic        rx_valid,

    // High when execution controller
    // can accept another calculation
    input  logic        ready,

    // Packed operands for the CPU
    output logic [31:0] operand_a,
    output logic [31:0] operand_b,

    // One clock pulse when data is ready
    output logic        command_valid
);

    typedef enum logic [1:0] {
        WAIT_HEADER,
        RECEIVE_DATA,
        WAIT_READY
    } state_t;

    state_t state;

    logic [2:0] byte_index;

    always_ff @(posedge clk) begin

        if (reset) begin
            state         <= WAIT_HEADER;
            byte_index    <= 3'd0;
            operand_a     <= 32'd0;
            operand_b     <= 32'd0;
            command_valid <= 1'b0;
        end

        else begin

            // Pulse only for one clock cycle
            command_valid <= 1'b0;

            case (state)

                // Wait for command marker
                WAIT_HEADER: begin
                    byte_index <= 3'd0;

                    if (ready && rx_valid &&
                        rx_data == 8'hA5) begin

                        state <= RECEIVE_DATA;
                    end
                end

                // Receive eight payload bytes
                RECEIVE_DATA: begin
                    if (rx_valid) begin

                        case (byte_index)

                            3'd0:
                                operand_a[7:0]
                                    <= rx_data;

                            3'd1:
                                operand_a[15:8]
                                    <= rx_data;

                            3'd2:
                                operand_a[23:16]
                                    <= rx_data;

                            3'd3:
                                operand_a[31:24]
                                    <= rx_data;

                            3'd4:
                                operand_b[7:0]
                                    <= rx_data;

                            3'd5:
                                operand_b[15:8]
                                    <= rx_data;

                            3'd6:
                                operand_b[23:16]
                                    <= rx_data;

                            3'd7: begin
                                operand_b[31:24]
                                    <= rx_data;

                                command_valid <= 1'b1;
                                state <= WAIT_READY;
                            end

                        endcase

                        if (byte_index != 3'd7)
                            byte_index <= byte_index + 1'b1;
                    end
                end

                // Wait for processing to finish
                WAIT_READY: begin
                    if (!ready)
                        state <= WAIT_HEADER;
                end

                default: begin
                    state <= WAIT_HEADER;
                end

            endcase
        end
    end

endmodule

