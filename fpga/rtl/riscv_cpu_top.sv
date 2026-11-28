`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 05:49:49 PM
// Design Name: 
// Module Name: riscv_cpu_top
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


module riscv_cpu_top (
    input  logic        clk,
    input  logic        reset,

    // Interactive execution control
    input  logic        run_enable,
    input  logic        ext_load,
    input  logic [31:0] ext_operand_a,
    input  logic [31:0] ext_operand_b,

    // CPU monitoring outputs
    output logic [31:0] pc,
    output logic [31:0] instruction,
    output logic [31:0] alu_result,
    output logic        program_done,
    output logic        cpu_fault,

    // Actual register x5 value
    output logic [31:0] dot4_debug_result
);

    logic memory_valid;
    logic decoded_valid;

    logic branch_taken;
    logic [31:0] branch_target;

    logic pc_enable;
    logic illegal_instruction;

    logic cpu_execute_enable;

    // CPU executes only after receiving
    // a RUN request from the controller.
    assign cpu_execute_enable =
        run_enable &&
        !ext_load &&
        !reset &&
        !cpu_fault;

    // Detect illegal instructions only
    // while the CPU is executing.
    assign illegal_instruction =
        cpu_execute_enable &&
        memory_valid &&
        !decoded_valid;

    // PC must remain stationary when
    // waiting or loading external data.
    assign pc_enable =
        cpu_execute_enable &&
        memory_valid &&
        decoded_valid;

    // Program finishes at the end of ROM
    // or when an illegal instruction occurs.
    assign program_done =
        !memory_valid ||
        cpu_fault ||
        illegal_instruction;

    // Remember CPU faults until reset.
    always_ff @(posedge clk) begin
        if (reset)
            cpu_fault <= 1'b0;

        else if (illegal_instruction)
            cpu_fault <= 1'b1;
    end

    // --------------------------------
    // Program Counter
    // --------------------------------
    program_counter u_pc (
        .clk(clk),
        .reset(reset),
        .pc_enable(pc_enable),
        .branch_taken(branch_taken),
        .branch_target(branch_target),
        .pc(pc)
    );

    // --------------------------------
    // Instruction Memory
    // --------------------------------
    instruction_memory u_imem (
        .address(pc),
        .instruction(instruction),
        .instruction_valid(memory_valid)
    );

    // --------------------------------
    // CPU Datapath
    // --------------------------------
    cpu_datapath u_datapath (
        .clk(clk),
        .reset(reset),

        .instruction_valid(
            memory_valid &&
            cpu_execute_enable
        ),

        .instruction(instruction),
        .pc(pc),

        // UART operand loading
        .ext_load(ext_load),
        .ext_operand_a(ext_operand_a),
        .ext_operand_b(ext_operand_b),

        .alu_result(alu_result),
        .valid_instruction(decoded_valid),
        .branch_taken(branch_taken),
        .branch_target(branch_target),

        // Actual result from register x5
        .debug_x5(dot4_debug_result)
    );

endmodule
