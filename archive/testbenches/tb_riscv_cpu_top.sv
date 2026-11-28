`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 05:51:00 PM
// Design Name: 
// Module Name: tb_riscv_cpu_top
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

`timescale 1ns / 1ps

module tb_riscv_cpu_top;

    logic clk = 1'b0;
    logic reset = 1'b1;
    logic [31:0] pc;
    logic [31:0] instruction;
    logic [31:0] alu_result;
    logic program_done;
    logic cpu_fault;

    int cycles;

    always #5 clk = ~clk;

    riscv_cpu_top dut (
        .clk(clk),
        .reset(reset),
        .pc(pc),
        .instruction(instruction),
        .alu_result(alu_result),
        .program_done(program_done),
        .cpu_fault(cpu_fault)
    );

    task automatic check_reg(
        input int index,
        input logic [31:0] expected
    );
        if (dut.u_datapath.u_regfile.registers[index] !== expected) begin
            $fatal(1, "FAIL x%0d: expected=%08h actual=%08h",
                index, expected,
                dut.u_datapath.u_regfile.registers[index]);
        end
        $display("PASS x%0d = %08h", index, expected);
    endtask

    initial begin
        repeat (2) @(negedge clk);
        #1 reset = 1'b0;

        // Stop if program does not finish. Do not count reset cycles.
        cycles = 0;
        while (!program_done && cycles < 100) begin
            @(posedge clk);
            #1;
            cycles++;
            if (cpu_fault)
                $fatal(1, "Unexpected CPU fault at PC=%08h instr=%08h",
                    pc, instruction);
        end

        if (!program_done)
            $fatal(1, "TIMEOUT at PC=%08h", pc);

        if (cpu_fault)
            $fatal(1, "CPU fault at PC=%08h", pc);

        if (pc !== 32'h0000010C)
            $fatal(1, "Wrong final PC: %08h", pc);

        $display("Program finished in %0d executed clock cycles", cycles);

        // Packed data and custom 4x INT8 dot product
        check_reg(2,  32'h04030201);
        check_reg(3,  32'h08070605);
        check_reg(5,  32'd70);

        // Immediate, R-type, signed/unsigned arithmetic
        check_reg(4,  32'hFFFFFFFF);
        check_reg(6,  32'h12345000);
        check_reg(7,  32'h00001024);
        check_reg(8,  32'd12);
        check_reg(9,  32'd5);
        check_reg(10, 32'd8);
        check_reg(11, 32'd13);
        check_reg(12, 32'd2);
        check_reg(13, 32'd1);
        check_reg(14, 32'd0);
        check_reg(15, 32'd20);
        check_reg(16, 32'd10);
        check_reg(17, 32'hFFFFFFFF);
        check_reg(18, 32'd1);
        check_reg(19, 32'd0);
        check_reg(25, 32'd5);
        check_reg(29, 32'hFFFFFFFF);

        // Byte, halfword, and word loads/stores
        check_reg(20, 32'hFFFFFFFF);
        check_reg(21, 32'h000000FF);
        check_reg(22, 32'hFFFFFFFF);
        check_reg(23, 32'h0000FFFF);
        check_reg(24, 32'h04030201);

        // Branch taken/not taken, jump and return
        check_reg(1,  32'h000000F4);
        check_reg(26, 32'd77);
        check_reg(27, 32'd7);
        check_reg(28, 32'd1);
        check_reg(30, 32'd0);  // No forbidden branch paths
        check_reg(31, 32'd6);  // Six untaken branches

        // Verify actual stored bytes in new byte-bank memory
        if (dut.u_datapath.u_dmem.bank0[0] !== 8'hFF ||
            dut.u_datapath.u_dmem.bank2[0] !== 8'hFF ||
            dut.u_datapath.u_dmem.bank3[0] !== 8'hFF ||
            dut.u_datapath.u_dmem.bank0[1] !== 8'h01 ||
            dut.u_datapath.u_dmem.bank1[1] !== 8'h02 ||
            dut.u_datapath.u_dmem.bank2[1] !== 8'h03 ||
            dut.u_datapath.u_dmem.bank3[1] !== 8'h04)
            $fatal(1, "FAIL: memory byte banks");

        $display("PASS: memory byte banks");
        $display("====================================");
        $display("ALL COMPREHENSIVE CPU TESTS PASSED");
        $display("DOT4 RESULT = 70");
        $display("====================================");
        $finish;
    end

    initial begin
        #2000;
        $fatal(1, "Global timeout");
    end

endmodule
