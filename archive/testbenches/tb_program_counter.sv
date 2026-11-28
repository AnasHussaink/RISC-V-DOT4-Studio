`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/01/2026 05:02:37 PM
// Design Name: 
// Module Name: tb_program_counter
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


module tb_program_counter;

    logic clk = 0;
    logic reset = 1;
    logic [31:0] pc;

    // Clock period = 10 ns
    always #5 clk = ~clk;

    // Connect our Program Counter
    program_counter dut (
        .clk(clk),
        .reset(reset),
        .pc(pc)
    );

    initial begin
        // Hold reset through two rising edges
        repeat (2) @(negedge clk);

        // PC should be zero
        if (pc !== 32'd0)
            $fatal(1, "RESET FAILED");

        reset = 0;

        // Check four consecutive updates
        for (int i = 1; i <= 4; i++) begin
            @(posedge clk);
            #1;

            if (pc !== i * 4)
                $fatal(1, "PC FAILED at step %0d", i);

            $display("PASS: PC = %h", pc);
        end

        $display("ALL PC TESTS PASSED");
        $finish;
    end

endmodule