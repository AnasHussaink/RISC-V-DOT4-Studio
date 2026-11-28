`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 07:42:33 PM
// Design Name: 
// Module Name: tb_cpu_datapath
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




module tb_cpu_datapath;

    logic clk = 0;
    logic reset = 1;
    logic instruction_valid = 0;
    logic [31:0] instruction = 0;

    logic [31:0] alu_result;
    logic valid_instruction;

    always #5 clk = ~clk;

    cpu_datapath dut (
        .clk(clk),
        .reset(reset),
        .instruction_valid(instruction_valid),
        .instruction(instruction),
        .alu_result(alu_result),
        .valid_instruction(valid_instruction)
    );

    // Build an R-type instruction
    function automatic logic [31:0] make_rtype(
        input logic [6:0] funct7,
        input logic [4:0] rs2,
        input logic [4:0] rs1,
        input logic [2:0] funct3,
        input logic [4:0] rd
    );
        return {funct7, rs2, rs1, funct3,
                rd, 7'b0110011};
    endfunction

    initial begin
        // Apply synchronous reset
        repeat (2) @(negedge clk);
        reset = 0;

        // Testbench-only register initialization
        dut.u_regfile.registers[4] = 12;
        dut.u_regfile.registers[5] = 18;

        // Test 1: ADD x7, x4, x5
        instruction = make_rtype(
            7'b0000000, 5, 4, 3'b000, 7
        );
        instruction_valid = 1;

        #1;

        if (alu_result !== 30 ||
            valid_instruction !== 1)
            $fatal(1, "ADD calculation failed");

        @(posedge clk);
        #1;

        if (dut.u_regfile.registers[7] !== 30)
            $fatal(1, "ADD write-back failed");

        $display("PASS: ADD x7 = 30");

        // Test 2: SUB x8, x7, x4
        @(negedge clk);

        instruction = make_rtype(
            7'b0100000, 4, 7, 3'b000, 8
        );

        #1;

        if (alu_result !== 18)
            $fatal(1, "SUB calculation failed");

        @(posedge clk);
        #1;

        if (dut.u_regfile.registers[8] !== 18)
            $fatal(1, "SUB write-back failed");

        $display("PASS: SUB x8 = 18");

        // Test 3: AND x9, x7, x5
        @(negedge clk);

        instruction = make_rtype(
            7'b0000000, 5, 7, 3'b111, 9
        );

        #1;

        if (alu_result !== 18)
            $fatal(1, "AND calculation failed");

        @(posedge clk);
        #1;

        if (dut.u_regfile.registers[9] !== 18)
            $fatal(1, "AND write-back failed");

        $display("PASS: AND x9 = 18");

        // Stop execution
        @(negedge clk);
        instruction_valid = 0;

        $display("----------------------------");
        $display("ALL CPU DATAPATH TESTS PASSED");
        $finish;
    end

endmodule

