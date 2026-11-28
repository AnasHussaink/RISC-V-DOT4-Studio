`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 06:49:56 PM
// Design Name: 
// Module Name: register_file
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

module register_file (
    input  logic        clk,
    input  logic        reset,

    // Normal CPU register interface
    input  logic [4:0]  rs1,
    input  logic [4:0]  rs2,
    input  logic [4:0]  rd,

    input  logic [31:0] write_data,
    input  logic        write_enable,

    output logic [31:0] read_data1,
    output logic [31:0] read_data2,

    // External loading from UART controller
    input  logic        ext_load,
    input  logic [31:0] ext_operand_a,
    input  logic [31:0] ext_operand_b,

    // Debug output for FPGA/GUI
    output logic [31:0] debug_x5
);

    logic [31:0] registers [0:31];

    integer i;

    // Asynchronous register reads
    assign read_data1 =
        (rs1 == 5'd0) ? 32'd0 : registers[rs1];

    assign read_data2 =
        (rs2 == 5'd0) ? 32'd0 : registers[rs2];

    // Expose actual DOT4 result register
    assign debug_x5 = registers[5];

    // Synchronous register writes
    always_ff @(posedge clk) begin

        if (reset) begin

            for (i = 0; i < 32; i = i + 1)
                registers[i] <= 32'd0;

        end

        // External loading gets priority
        else if (ext_load) begin

            registers[2] <= ext_operand_a;
            registers[3] <= ext_operand_b;

        end

        // Normal CPU instruction write
        else if (write_enable && rd != 5'd0) begin

            registers[rd] <= write_data;

        end

    end

endmodule
