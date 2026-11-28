`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/18/2026 05:23:51 PM
// Design Name: 
// Module Name: uart_tx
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


module uart_tx #(
    parameter int CLK_FREQ  = 50_000_000,
    parameter int BAUD_RATE = 115200
)(
    input  logic       clk,
    input  logic       reset,

    input  logic       tx_start,
    input  logic [7:0] tx_data,

    output logic       tx,
    output logic       tx_busy
);

    localparam int CLKS_PER_BIT =
        (CLK_FREQ + BAUD_RATE/2) / BAUD_RATE;

    localparam int COUNTER_WIDTH =
        $clog2(CLKS_PER_BIT + 1);

    typedef enum logic [1:0] {
        IDLE,
        START_BIT,
        DATA_BITS,
        STOP_BIT
    } state_t;

    state_t state;

    logic [COUNTER_WIDTH-1:0] baud_counter;
    logic [2:0] bit_index;
    logic [7:0] data_buffer;

    always_ff @(posedge clk) begin

        if (reset) begin
            state        <= IDLE;
            baud_counter <= '0;
            bit_index    <= 3'd0;
            data_buffer  <= 8'd0;
            tx           <= 1'b1;
            tx_busy      <= 1'b0;
        end

        else begin

            case (state)

                // Wait for transmission request
                IDLE: begin
                    tx      <= 1'b1;
                    tx_busy <= 1'b0;

                    if (tx_start) begin
                        data_buffer  <= tx_data;
                        baud_counter <= '0;
                        bit_index    <= 3'd0;
                        tx_busy      <= 1'b1;
                        tx           <= 1'b0;
                        state        <= START_BIT;
                    end
                end

                // Transmit start bit (0)
                START_BIT: begin
                    if (baud_counter ==
                        CLKS_PER_BIT - 1) begin

                        baud_counter <= '0;
                        tx           <= data_buffer[0];
                        state        <= DATA_BITS;
                    end
                    else begin
                        baud_counter <= baud_counter + 1'b1;
                    end
                end

                // Transmit 8 data bits, LSB first
                DATA_BITS: begin
                    if (baud_counter ==
                        CLKS_PER_BIT - 1) begin

                        baud_counter <= '0;

                        if (bit_index == 3'd7) begin
                            tx    <= 1'b1;
                            state <= STOP_BIT;
                        end
                        else begin
                            bit_index <= bit_index + 1'b1;
                            tx <= data_buffer[bit_index + 1'b1];
                        end
                    end
                    else begin
                        baud_counter <= baud_counter + 1'b1;
                    end
                end

                // Transmit stop bit (1)
                STOP_BIT: begin
                    if (baud_counter ==
                        CLKS_PER_BIT - 1) begin

                        baud_counter <= '0;
                        tx           <= 1'b1;
                        tx_busy      <= 1'b0;
                        state        <= IDLE;
                    end
                    else begin
                        baud_counter <= baud_counter + 1'b1;
                    end
                end

                default: begin
                    state        <= IDLE;
                    tx           <= 1'b1;
                    tx_busy      <= 1'b0;
                    baud_counter <= '0;
                end

            endcase

        end
    end

endmodule
