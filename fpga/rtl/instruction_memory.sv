`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 05:43:31 PM
// Design Name: 
// Module Name: instruction_memory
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


module instruction_memory #(
    parameter int PROGRAM_WORDS = 1
)(
    input  logic [31:0] address,

    output logic [31:0] instruction,
    output logic        instruction_valid
);

    // 256 instructions x 32 bits
    // Total capacity = 1024 bytes

    (* rom_style = "distributed" *)
    logic [31:0] rom [0:255];

    integer i;

    // Load program when simulation starts
    // or FPGA is configured
    initial begin

        // Default unused memory to NOP
        for (i = 0; i < 256; i = i + 1)
            rom[i] = 32'h00000013;

        // Load our program
        $readmemh("program.mem", rom);

    end

    // Combinational instruction fetch
    always_comb begin

        instruction       = 32'h00000013;
        instruction_valid = 1'b0;

        // Address must be aligned, within ROM,
        // and within the loaded program length
        if ((address[31:10] == 22'd0) &&
            (address[1:0] == 2'b00) &&
            (address[9:2] < PROGRAM_WORDS)) begin

            instruction = rom[address[9:2]];
            instruction_valid = 1'b1;

        end

    end

endmodule
