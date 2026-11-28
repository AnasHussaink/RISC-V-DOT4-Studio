`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 05:46:03 PM
// Design Name: 
// Module Name: tb_instruction_memory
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




module tb_instruction_memory;

    logic [31:0] address;
    logic [31:0] instruction;
    logic instruction_valid;

    integer pass_count = 0;

    instruction_memory dut (
        .address(address),
        .instruction(instruction),
        .instruction_valid(instruction_valid)
    );

    task automatic check_instruction(
        input logic [31:0] test_address,
        input logic [31:0] expected_instruction,
        input logic expected_valid
    );

        address = test_address;
        #1;

        if (instruction !== expected_instruction ||
            instruction_valid !== expected_valid)
        begin
            $fatal(1,
                "FAIL address=%h expected=%h got=%h",
                address, expected_instruction, instruction
            );
        end

        pass_count++;

        $display(
            "PASS: Address=%h Instruction=%h Valid=%b",
            address, instruction, instruction_valid
        );

    endtask

    initial begin

        check_instruction(
            32'h00000000, 32'h00C00213, 1'b1
        );

        check_instruction(
            32'h00000004, 32'h01200293, 1'b1
        );

        check_instruction(
            32'h00000008, 32'h005203B3, 1'b1
        );

        check_instruction(
            32'h0000000C, 32'hFFB38413, 1'b1
        );

        // Address outside our program
        check_instruction(
            32'h00000010, 32'h00000013, 1'b0
        );

        $display("----------------------------");
        $display(
            "ALL INSTRUCTION MEMORY TESTS PASSED: %0d/5",
            pass_count
        );

        $finish;
    end

endmodule

