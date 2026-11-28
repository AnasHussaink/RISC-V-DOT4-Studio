`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 06:52:05 PM
// Design Name: 
// Module Name: tb_register_file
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

module tb_register_file;

    logic clk = 0;
    logic reset = 1;

    logic [4:0] rs1, rs2, rd;
    logic [31:0] write_data;
    logic write_enable;

    logic [31:0] read_data1, read_data2;

    always #5 clk = ~clk;

    register_file dut (
        .clk(clk),
        .reset(reset),
        .rs1(rs1),
        .rs2(rs2),
        .rd(rd),
        .write_data(write_data),
        .write_enable(write_enable),
        .read_data1(read_data1),
        .read_data2(read_data2)
    );

    task automatic check_value(
        input logic [31:0] actual,
        input logic [31:0] expected
    );
        if (actual !== expected)
            $fatal(1, "FAIL: Expected %0d, Got %0d",
                   expected, actual);

        $display("PASS: Value = %0d", actual);
    endtask

    initial begin
        rs1 = 0;
        rs2 = 0;
        rd = 0;
        write_data = 0;
        write_enable = 0;

        // Reset all registers
        repeat (2) @(negedge clk);
        reset = 0;

        // Test 1: Write 12 into x4
        rd = 4;
        write_data = 12;
        write_enable = 1;

        @(posedge clk);
        #1;
        rs1 = 4;
        #1;
        check_value(read_data1, 12);

        // Test 2: Write 18 into x5
        @(negedge clk);
        rd = 5;
        write_data = 18;

        @(posedge clk);
        #1;
        rs2 = 5;
        #1;
        check_value(read_data2, 18);

        // Test 3: Read x4 and x5 simultaneously
        rs1 = 4;
        rs2 = 5;
        #1;
        check_value(read_data1, 12);
        check_value(read_data2, 18);

        // Test 4: Attempt writing 100 into x0
        @(negedge clk);
        rd = 0;
        write_data = 100;

        @(posedge clk);
        #1;
        rs1 = 0;
        #1;
        check_value(read_data1, 0);

        // Test 5: Disable writing
        @(negedge clk);
        rd = 4;
        write_data = 99;
        write_enable = 0;

        @(posedge clk);
        #1;
        rs1 = 4;
        #1;
        check_value(read_data1, 12);

        $display("ALL REGISTER FILE TESTS PASSED");
        $finish;
    end

endmodule


