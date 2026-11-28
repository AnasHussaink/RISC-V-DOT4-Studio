`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 06:43:06 PM
// Design Name: 
// Module Name: tb_data_memory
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


module tb_data_memory;

    logic clk = 0;
    logic reset = 1;

    logic mem_read = 0;
    logic mem_write = 0;

    logic [31:0] address = 0;
    logic [31:0] write_data = 0;
    logic [31:0] read_data;

    integer pass_count = 0;

    // Connect Data Memory
    data_memory dut (
        .clk(clk),
        .reset(reset),
        .mem_read(mem_read),
        .mem_write(mem_write),
        .address(address),
        .write_data(write_data),
        .read_data(read_data)
    );

    // 100 MHz simulation clock
    always #5 clk = ~clk;

    // Reusable checking task
    task automatic check_value(
        input logic [31:0] expected,
        input string test_name
    );
        #1;
        if (read_data !== expected)
            $fatal(1,
                "FAIL: %s | Expected=%0d Got=%0d",
                test_name, expected, read_data
            );

        pass_count++;
        $display("PASS: %s | Value=%0d",
                 test_name, read_data);
    endtask

    initial begin

        // RESET
        repeat (2) @(negedge clk);
        reset = 0;

        // TEST 1: Store 50 at address 108
        address = 108;
        write_data = 50;
        mem_write = 1;

        @(posedge clk);
        #1;
        mem_write = 0;
        mem_read = 1;

        check_value(50, "STORE AND LOAD");

        // TEST 2: Store 75 at address 200
        @(negedge clk);
        address = 200;
        write_data = 75;
        mem_read = 0;
        mem_write = 1;

        @(posedge clk);
        #1;
        mem_write = 0;
        mem_read = 1;

        check_value(75, "SECOND ADDRESS");

        // TEST 3: Recheck address 108
        address = 108;
        check_value(50, "DATA RETENTION");

        // TEST 4: Disable reading
        mem_read = 0;
        check_value(0, "READ DISABLED");

        // TEST 5: Verify reset clears memory
        @(negedge clk);
        reset = 1;

        @(posedge clk);
        #1;
        reset = 0;
        mem_read = 1;
        address = 108;

        check_value(0, "RESET CLEARS MEMORY");

        $display("-----------------------------");
        $display(
            "ALL DATA MEMORY TESTS PASSED: %0d/5",
            pass_count
        );

        $finish;
    end

endmodule
