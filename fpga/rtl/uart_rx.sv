`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/18/2026 05:32:16 PM
// Design Name: 
// Module Name: uart_rx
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


module uart_rx #(
    parameter int CLK_FREQ  = 50_000_000,
    parameter int BAUD_RATE = 115200
)(
    input  logic       clk,
    input  logic       reset,
    input  logic       rx,

    output logic [7:0] rx_data,
    output logic       rx_valid
);

    localparam int CLKS_PER_BIT =
        (CLK_FREQ + BAUD_RATE/2) / BAUD_RATE;

    localparam int HALF_BIT = CLKS_PER_BIT / 2;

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

    // Synchronize asynchronous UART RX input
    (* ASYNC_REG = "TRUE" *)
    logic rx_meta;

    (* ASYNC_REG = "TRUE" *)
    logic rx_sync;

    always_ff @(posedge clk) begin
        if (reset) begin
            rx_meta <= 1'b1;
            rx_sync <= 1'b1;
        end
        else begin
            rx_meta <= rx;
            rx_sync <= rx_meta;
        end
    end

    always_ff @(posedge clk) begin

        if (reset) begin
            state        <= IDLE;
            baud_counter <= '0;
            bit_index    <= 3'd0;
            data_buffer  <= 8'd0;
            rx_data      <= 8'd0;
            rx_valid     <= 1'b0;
        end

        else begin

            // Normally low; becomes high for one
            // clock cycle after a complete byte
            rx_valid <= 1'b0;

            case (state)

                IDLE: begin
                    baud_counter <= '0;

                    if (!rx_sync)
                        state <= START_BIT;
                end

                START_BIT: begin
                    if (baud_counter == HALF_BIT-1) begin
                        baud_counter <= '0;

                        // Confirm start bit is still low
                        if (!rx_sync) begin
                            bit_index <= 3'd0;
                            state <= DATA_BITS;
                        end
                        else
                            state <= IDLE;
                    end
                    else
                        baud_counter <= baud_counter + 1'b1;
                end

                DATA_BITS: begin
                    if (baud_counter == CLKS_PER_BIT-1) begin
                        baud_counter <= '0;

                        data_buffer[bit_index] <= rx_sync;

                        if (bit_index == 3'd7)
                            state <= STOP_BIT;
                        else
                            bit_index <= bit_index + 1'b1;
                    end
                    else
                        baud_counter <= baud_counter + 1'b1;
                end

                STOP_BIT: begin
                    if (baud_counter == CLKS_PER_BIT-1) begin
                        baud_counter <= '0;

                        if (rx_sync) begin
                            rx_data  <= data_buffer;
                            rx_valid <= 1'b1;
                        end

                        state <= IDLE;
                    end
                    else
                        baud_counter <= baud_counter + 1'b1;
                end

                default: state <= IDLE;

            endcase
        end
    end

endmodule
