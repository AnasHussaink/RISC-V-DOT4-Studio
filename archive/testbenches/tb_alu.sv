`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 07:27:54 PM
// Design Name: 
// Module Name: tb_alu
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

module tb_alu;

    logic [31:0] operand_a;
    logic [31:0] operand_b;
    logic [3:0]  alu_op;
    logic [31:0] result;

    integer pass_count = 0;

    alu dut (
        .operand_a(operand_a),
        .operand_b(operand_b),
        .alu_op(alu_op),
        .result(result)
    );

    task automatic check_alu(
        input logic [31:0] a,
        input logic [31:0] b,
        input logic [3:0]  op,
        input logic [31:0] expected,
        input string       test_name
    );
        operand_a = a;
        operand_b = b;
        alu_op = op;

        #1; // Allow combinational logic to settle

        if (result !== expected) begin
            $fatal(1,
                "FAIL %s: Expected %h, Got %h",
                test_name, expected, result
            );
        end

        pass_count++;
        $display("PASS: %s | Result = %h",
                 test_name, result);
    endtask

    initial begin

        // Arithmetic
        check_alu(12, 10, 0, 22, "ADD");
        check_alu(12, 10, 1,  2, "SUB");

        // Bitwise logic
        check_alu(12, 10, 2,  8, "AND");
        check_alu(12, 10, 3, 14, "OR");
        check_alu(12, 10, 4,  6, "XOR");

        // Shifts
        check_alu(3, 2, 5, 12, "SLL");
        check_alu(16, 2, 6, 4, "SRL");

        check_alu(32'hFFFFFFF0, 2, 7,
                  32'hFFFFFFFC, "SRA");

        // Signed and unsigned comparisons
        check_alu(32'hFFFFFFFF, 1, 8, 1, "SLT");
        check_alu(32'hFFFFFFFF, 1, 9, 0, "SLTU");

        // Zero and edge cases
        check_alu(0, 0, 0, 0, "ADD ZERO");

        check_alu(32'hFFFFFFFF, 1, 0,
                  0, "ADD WRAPAROUND");

        check_alu(32'h80000000, 1, 7,
                  32'hC0000000, "SRA NEGATIVE");

        // Invalid operation defaults to zero
        check_alu(12, 10, 15, 0, "DEFAULT");

        $display("----------------------------");
        $display("ALL ALU TESTS PASSED: %0d/14",
                 pass_count);
        $finish;
    end

endmodule
