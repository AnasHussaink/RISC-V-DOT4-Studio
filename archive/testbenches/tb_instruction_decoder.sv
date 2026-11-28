`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 07:35:26 PM
// Design Name: 
// Module Name: tb_instruction_decoder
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


module tb_instruction_decoder;

    logic [31:0] instruction;

    logic [4:0] rs1, rs2, rd;
    logic [3:0] alu_op;
    logic reg_write;
    logic valid_instruction;

    integer pass_count = 0;

    instruction_decoder dut (
        .instruction(instruction),
        .rs1(rs1),
        .rs2(rs2),
        .rd(rd),
        .alu_op(alu_op),
        .reg_write(reg_write),
        .valid_instruction(valid_instruction)
    );

    // Construct a 32-bit R-type instruction
    function automatic logic [31:0] make_rtype(
        input logic [6:0] funct7,
        input logic [4:0] src2,
        input logic [4:0] src1,
        input logic [2:0] funct3,
        input logic [4:0] dest
    );
        return {funct7, src2, src1, funct3,
                dest, 7'b0110011};
    endfunction

    task automatic check_rtype(
        input string name,
        input logic [31:0] encoded,
        input logic [4:0] expected_rs1,
        input logic [4:0] expected_rs2,
        input logic [4:0] expected_rd,
        input logic [3:0] expected_op
    );
        instruction = encoded;
        #1;

        if (rs1 !== expected_rs1 ||
            rs2 !== expected_rs2 ||
            rd !== expected_rd ||
            alu_op !== expected_op ||
            reg_write !== 1'b1 ||
            valid_instruction !== 1'b1)
        begin
            $fatal(1, "FAIL: %s | instruction=%h",
                   name, instruction);
        end

        pass_count++;
        $display("PASS: %s | instruction=%h | alu_op=%0d",
                 name, instruction, alu_op);
    endtask

    initial begin

        // ADD x7, x4, x5
        check_rtype("ADD",
            32'h005203B3, 4, 5, 7, 0);

        // SUB x8, x3, x6
        check_rtype("SUB",
            make_rtype(7'b0100000, 6, 3, 3'b000, 8),
            3, 6, 8, 1);

        // AND x9, x1, x2
        check_rtype("AND",
            make_rtype(7'b0000000, 2, 1, 3'b111, 9),
            1, 2, 9, 2);

        // OR x10, x3, x4
        check_rtype("OR",
            make_rtype(7'b0000000, 4, 3, 3'b110, 10),
            3, 4, 10, 3);

        // XOR x11, x5, x6
        check_rtype("XOR",
            make_rtype(7'b0000000, 6, 5, 3'b100, 11),
            5, 6, 11, 4);

        // SLL x12, x1, x2
        check_rtype("SLL",
            make_rtype(7'b0000000, 2, 1, 3'b001, 12),
            1, 2, 12, 5);

        // SRL x13, x1, x2
        check_rtype("SRL",
            make_rtype(7'b0000000, 2, 1, 3'b101, 13),
            1, 2, 13, 6);

        // SRA x14, x1, x2
        check_rtype("SRA",
            make_rtype(7'b0100000, 2, 1, 3'b101, 14),
            1, 2, 14, 7);

        // SLT x15, x1, x2
        check_rtype("SLT",
            make_rtype(7'b0000000, 2, 1, 3'b010, 15),
            1, 2, 15, 8);

        // SLTU x16, x1, x2
        check_rtype("SLTU",
            make_rtype(7'b0000000, 2, 1, 3'b011, 16),
            1, 2, 16, 9);

        // Unsupported instruction must not enable writes
        instruction = 32'hFFFFFFFF;
        #1;

        if (valid_instruction !== 1'b0 ||
            reg_write !== 1'b0)
            $fatal(1, "FAIL: Invalid instruction accepted");

        pass_count++;
        $display("PASS: Invalid instruction rejected");

        $display("----------------------------");
        $display("ALL DECODER TESTS PASSED: %0d/11",
                 pass_count);

        $finish;
    end

endmodule
