`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/16/2026 12:36:15 PM
// Design Name: 
// Module Name: int8_dot4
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


module int8_dot4 (
    input  logic [31:0] operand_a,
    input  logic [31:0] operand_b,
    output logic [31:0] result
);

    // Extract four signed 8-bit values
    // from each 32-bit operand

    logic signed [7:0] a0, a1, a2, a3;
    logic signed [7:0] b0, b1, b2, b3;

    // Each signed 8x8 multiplication
    // produces a signed 16-bit result

    logic signed [15:0] p0, p1, p2, p3;

    // Packed operand A
    assign a0 = $signed(operand_a[7:0]);
    assign a1 = $signed(operand_a[15:8]);
    assign a2 = $signed(operand_a[23:16]);
    assign a3 = $signed(operand_a[31:24]);

    // Packed operand B
    assign b0 = $signed(operand_b[7:0]);
    assign b1 = $signed(operand_b[15:8]);
    assign b2 = $signed(operand_b[23:16]);
    assign b3 = $signed(operand_b[31:24]);

    // Four parallel signed multipliers
    assign p0 = a0 * b0;
    assign p1 = a1 * b1;
    assign p2 = a2 * b2;
    assign p3 = a3 * b3;

    // Sum all products and sign-extend
    // the final result to 32 bits

    logic signed [17:0] sum;

    assign sum =
        $signed(p0) +
        $signed(p1) +
        $signed(p2) +
        $signed(p3);

    assign result = {{14{sum[17]}}, sum};

endmodule

