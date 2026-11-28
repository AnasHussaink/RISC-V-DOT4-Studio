`timescale 1ns / 1ps

module tb_dot4_benchmark;
    logic clk = 1'b0;
    logic reset = 1'b1;
    logic [31:0] pc, instruction, alu_result;
    logic program_done, cpu_fault;

    int sw_cycles;
    int dot_cycles;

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

    // Benchmark each method from reset with the same operand setup.
    // Stop PC is the address immediately after the last instruction.
    // We stop on PC rather than program_done because the ROM's existing
    // PROGRAM_WORDS parameter is for the 67-instruction regression program.
    task automatic run_benchmark(
        input string file_name,
        input logic [31:0] stop_pc,
        output int measured_cycles
    );
        @(negedge clk);
        reset = 1'b1;
        #1;

        // Simulation-only: load a benchmark into existing instruction ROM.
        // Previous contents outside the new program are not executed.
        $readmemh(file_name, dut.u_imem.rom);

        repeat (2) @(posedge clk);
        #1;
        reset = 1'b0;
        measured_cycles = 0;

        while (pc !== stop_pc && measured_cycles < 1000) begin
            @(posedge clk);
            #1;
            measured_cycles++;
            if (cpu_fault)
                $fatal(1, "CPU FAULT in %s: PC=%08h INS=%08h",
                       file_name, pc, instruction);
            if (program_done && pc !== stop_pc)
                $fatal(1, "Unexpected program end in %s at PC=%08h",
                       file_name, pc);
        end

        if (pc !== stop_pc)
            $fatal(1, "TIMEOUT in %s: PC=%08h expected=%08h",
                   file_name, pc, stop_pc);

        if (dut.u_datapath.u_regfile.registers[2] !== 32'h04030201 ||
            dut.u_datapath.u_regfile.registers[3] !== 32'h08070605)
            $fatal(1, "Incorrect inputs in %s", file_name);

        if (dut.u_datapath.u_regfile.registers[5] !== 32'd70)
            $fatal(1, "Incorrect result in %s: got %08h, expected 70",
                   file_name, dut.u_datapath.u_regfile.registers[5]);

        $display("PASS: %-20s cycles=%0d result=%0d",
                 file_name, measured_cycles,
                 dut.u_datapath.u_regfile.registers[5]);
    endtask

    initial begin
        // Ensure initial ROM loading in instruction_memory has finished.
        #1;

        run_benchmark("benchmark_sw.mem", 32'h0000006C, sw_cycles);
        run_benchmark("benchmark_dot4.mem", 32'h00000014, dot_cycles);

        if (sw_cycles !== 171 || dot_cycles !== 5)
            $fatal(1, "Unexpected cycles: SW=%0d DOT4=%0d",
                   sw_cycles, dot_cycles);

        $display("============================================");
        $display("SIGNED INT8 DOT PRODUCT BENCHMARK: PASS");
        $display("Software cycles (incl. input setup) = %0d", sw_cycles);
        $display("DOT4 cycles     (incl. input setup) = %0d", dot_cycles);
        $display("Software kernel cycles             = %0d", sw_cycles - 4);
        $display("DOT4 kernel cycles                 = %0d", dot_cycles - 4);
        $display("Whole-program cycle ratio          = %0.2fx",
                 real'(sw_cycles) / real'(dot_cycles));
        $display("Kernel-only cycle ratio            = %0.2fx",
                 real'(sw_cycles - 4) / real'(dot_cycles - 4));
        $display("============================================");
        $finish;
    end

    initial begin
        #20000;
        $fatal(1, "Global benchmark timeout");
    end
endmodule
