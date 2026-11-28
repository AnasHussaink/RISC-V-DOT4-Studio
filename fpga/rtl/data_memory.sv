`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 06:37:08 PM
// Design Name: 
// Module Name: data_memory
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


module data_memory (
    input  logic        clk,
    input  logic        reset,

    input  logic        mem_read,
    input  logic        mem_write,

    input  logic [31:0] address,
    input  logic [31:0] write_data,
    input  logic [2:0]  mem_funct3,

    output logic [31:0] read_data
);

    // Four byte-wide memory banks.
    // Total size: 4 x 256 x 8 = 8192 bits.

    (* ram_style = "distributed" *)
    logic [7:0] bank0 [0:255];

    (* ram_style = "distributed" *)
    logic [7:0] bank1 [0:255];

    (* ram_style = "distributed" *)
    logic [7:0] bank2 [0:255];

    (* ram_style = "distributed" *)
    logic [7:0] bank3 [0:255];

    logic [7:0]  word_index;
    logic [1:0]  byte_offset;

    logic [31:0] selected_word;
    logic [31:0] shifted_word;

    logic address_valid;
    logic alignment_valid;
    logic access_valid;

    integer i;

    assign word_index  = address[9:2];
    assign byte_offset = address[1:0];

    // Initialize memory at configuration/startup.
    // No full-memory synchronous reset.
    initial begin
        for (i = 0; i < 256; i = i + 1) begin
            bank0[i] = 8'd0;
            bank1[i] = 8'd0;
            bank2[i] = 8'd0;
            bank3[i] = 8'd0;
        end
    end

    // Memory address must be within 1 KiB.
    assign address_valid =
        (address[31:10] == 22'd0);

    // Natural alignment requirements.
    always_comb begin
        alignment_valid = 1'b0;

        case (mem_funct3)

            // Byte access
            3'b000, 3'b100:
                alignment_valid = 1'b1;

            // Halfword access
            3'b001, 3'b101:
                alignment_valid = !address[0];

            // Word access
            3'b010:
                alignment_valid =
                    (address[1:0] == 2'b00);

            default:
                alignment_valid = 1'b0;

        endcase
    end

    assign access_valid =
        address_valid && alignment_valid;

    // Asynchronous word read.
    // Four byte banks form one 32-bit word.
    always_comb begin
        selected_word = 32'd0;

        if (access_valid) begin
            selected_word = {
                bank3[word_index],
                bank2[word_index],
                bank1[word_index],
                bank0[word_index]
            };
        end
    end

    // Move selected byte or halfword
    // to the least significant position.
    assign shifted_word =
        selected_word >> (byte_offset * 8);

    // Load operations
    always_comb begin
        read_data = 32'd0;

        if (mem_read && access_valid) begin
            case (mem_funct3)

                // Signed byte
                3'b000:
                    read_data = {
                        {24{shifted_word[7]}},
                        shifted_word[7:0]
                    };

                // Signed halfword
                3'b001:
                    read_data = {
                        {16{shifted_word[15]}},
                        shifted_word[15:0]
                    };

                // Full word
                3'b010:
                    read_data = selected_word;

                // Unsigned byte
                3'b100:
                    read_data = {
                        24'd0,
                        shifted_word[7:0]
                    };

                // Unsigned halfword
                3'b101:
                    read_data = {
                        16'd0,
                        shifted_word[15:0]
                    };

                default:
                    read_data = 32'd0;

            endcase
        end
    end

    // Synchronous byte-lane writes.
    // Runtime reset prevents writes but
    // does not clear existing memory.
    always_ff @(posedge clk) begin

        if (!reset && mem_write && access_valid) begin

            case (mem_funct3)

                // Store Byte
                3'b000: begin
                    case (byte_offset)
                        2'd0:
                            bank0[word_index] <=
                                write_data[7:0];

                        2'd1:
                            bank1[word_index] <=
                                write_data[7:0];

                        2'd2:
                            bank2[word_index] <=
                                write_data[7:0];

                        2'd3:
                            bank3[word_index] <=
                                write_data[7:0];
                    endcase
                end

                // Store Halfword
                3'b001: begin
                    if (byte_offset[1] == 1'b0) begin
                        bank0[word_index] <=
                            write_data[7:0];

                        bank1[word_index] <=
                            write_data[15:8];
                    end
                    else begin
                        bank2[word_index] <=
                            write_data[7:0];

                        bank3[word_index] <=
                            write_data[15:8];
                    end
                end

                // Store Word
                3'b010: begin
                    bank0[word_index] <=
                        write_data[7:0];

                    bank1[word_index] <=
                        write_data[15:8];

                    bank2[word_index] <=
                        write_data[23:16];

                    bank3[word_index] <=
                        write_data[31:24];
                end

                default: begin
                    // Unsupported store: no write
                end

            endcase
        end
    end

endmodule
