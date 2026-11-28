`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 07:49:40 PM
// Design Name: 
// Module Name: tb_cpu_addi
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


module tb_cpu_addi;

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

    // Create an I-type ADDI instruction
    function automatic logic [31:0] make_addi(
        input logic [11:0] imm,
        input logic [4:0] rs1,
        input logic [4:0] rd
    );
        return {imm, rs1, 3'b000, rd, 7'b0010011};
    endfunction

    // Create an R-type ADD instruction
    function automatic logic [31:0] make_add(
        input logic [4:0] rs2,
        input logic [4:0] rs1,
        input logic [4:0] rd
    );
        return {
            7'b0000000, rs2, rs1,
            3'b000, rd, 7'b0110011
        };
    endfunction

    // Apply one instruction for one clock edge
    task automatic execute_instruction(
        input logic [31:0] instr,
        input logic [4:0]  destination,
        input logic [31:0] expected
    );
        @(negedge clk);

        instruction = instr;
        instruction_valid = 1;

        #1;

        if (valid_instruction !== 1'b1)
            $fatal(1, "Instruction rejected: %h", instr);

        @(posedge clk);
        #1;

        if (dut.u_regfile.registers[destination] !== expected)
            $fatal(1,
                "FAIL x%0d: expected %0d, got %0d",
                destination,
                expected,
                dut.u_regfile.registers[destination]
            );

        $display("PASS: x%0d = %0d",
                 destination, expected);
    endtask

    initial begin
        // Apply reset
        repeat (2) @(negedge clk);
        reset = 0;

        // ADDI x4, x0, 12
        execute_instruction(
            make_addi(12, 0, 4),
            4, 12
        );

        // ADDI x5, x0, 18
        execute_instruction(
            make_addi(18, 0, 5),
            5, 18
        );

        // ADD x7, x4, x5
        execute_instruction(
            make_add(5, 4, 7),
            7, 30
        );

        // ADDI x8, x7, -5
        execute_instruction(
            make_addi(12'hFFB, 7, 8),
            8, 25
        );

        @(negedge clk);
        instruction_valid = 0;

        $display("----------------------------");
        $display("ALL ADDI DATAPATH TESTS PASSED");
        $finish;
    end

endmodule
