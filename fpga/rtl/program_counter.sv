`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/01/2026 05:00:52 PM
// Design Name: 
// Module Name: program_counter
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

module program_counter (
    input  logic        clk,
    input  logic        reset,
    input  logic        pc_enable,
    input  logic        branch_taken,
    input  logic [31:0] branch_target,

    output logic [31:0] pc
);

    always_ff @(posedge clk) begin
        if (reset)
            pc <= 32'h00000000;

        else if (pc_enable) begin
            if (branch_taken)
                pc <= branch_target;
            else
                pc <= pc + 32'd4;
        end
    end

endmodule
