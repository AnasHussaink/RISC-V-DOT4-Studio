`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 07:41:10 PM
// Design Name: 
// Module Name: cpu_datapath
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


module cpu_datapath (
    input  logic        clk,
    input  logic        reset,
    input  logic        instruction_valid,
    input  logic [31:0] instruction,
    input  logic [31:0] pc,

    // External UART operand loading
    input  logic        ext_load,
    input  logic [31:0] ext_operand_a,
    input  logic [31:0] ext_operand_b,

    output logic [31:0] alu_result,
    output logic        valid_instruction,
    output logic        branch_taken,
    output logic [31:0] branch_target,

    // Actual register x5 value
    output logic [31:0] debug_x5
);

    logic [4:0] rs1, rs2, rd;
    logic [3:0] alu_op;

    logic alu_src_imm;
    logic reg_write;
    logic mem_read;
    logic mem_write;
    logic mem_to_reg;
    logic branch_enable;

    logic jump_jal;
    logic jump_jalr;
    logic upper_lui;
    logic upper_auipc;

    logic dot4_enable;
    logic [31:0] dot4_result;

    logic [31:0] immediate;
    logic [31:0] read_data1;
    logic [31:0] read_data2;
    logic [31:0] alu_operand_b;
    logic [31:0] memory_read_data;
    logic [31:0] write_back_data;

    logic execute_valid;
    logic raw_branch_taken;
    logic [31:0] raw_branch_target;

    logic [31:0] jal_offset;
    logic [31:0] pc_plus_4;

    // Block normal instruction execution
    // during external operand loading.
    assign execute_valid =
        instruction_valid &&
        valid_instruction &&
        !reset &&
        !ext_load;

    assign pc_plus_4 = pc + 32'd4;

    // 1. Instruction Decoder
    instruction_decoder u_decoder (
        .instruction(instruction),
        .rs1(rs1),
        .rs2(rs2),
        .rd(rd),
        .alu_op(alu_op),
        .alu_src_imm(alu_src_imm),
        .immediate(immediate),
        .reg_write(reg_write),
        .mem_read(mem_read),
        .mem_write(mem_write),
        .mem_to_reg(mem_to_reg),
        .branch_enable(branch_enable),
        .jump_jal(jump_jal),
        .jump_jalr(jump_jalr),
        .upper_lui(upper_lui),
        .upper_auipc(upper_auipc),
        .dot4_enable(dot4_enable),
        .valid_instruction(valid_instruction)
    );

    // 2. Register File
    register_file u_regfile (
        .clk(clk),
        .reset(reset),
        .rs1(rs1),
        .rs2(rs2),
        .rd(rd),
        .write_data(write_back_data),
        .write_enable(execute_valid && reg_write),
        .read_data1(read_data1),
        .read_data2(read_data2),

        // New UART operand connections
        .ext_load(ext_load),
        .ext_operand_a(ext_operand_a),
        .ext_operand_b(ext_operand_b),

        .debug_x5(debug_x5)
    );

    // 3. ALU input selection
    assign alu_operand_b =
        alu_src_imm ? immediate : read_data2;

    // 4. Standard ALU
    alu u_alu (
        .operand_a(read_data1),
        .operand_b(alu_operand_b),
        .alu_op(alu_op),
        .result(alu_result)
    );

    // 5. Custom INT8 DOT4 accelerator
    int8_dot4 u_dot4 (
        .operand_a(read_data1),
        .operand_b(read_data2),
        .result(dot4_result)
    );

    // 6. Data Memory
    data_memory u_dmem (
        .clk(clk),
        .reset(reset),
        .mem_read(execute_valid && mem_read),
        .mem_write(execute_valid && mem_write),
        .address(alu_result),
        .write_data(read_data2),
        .mem_funct3(instruction[14:12]),
        .read_data(memory_read_data)
    );

    // 7. Write-back selection
    always_comb begin
        if (dot4_enable)
            write_back_data = dot4_result;

        else if (upper_lui)
            write_back_data = immediate;

        else if (upper_auipc)
            write_back_data = pc + immediate;

        else if (jump_jal || jump_jalr)
            write_back_data = pc_plus_4;

        else if (mem_to_reg)
            write_back_data = memory_read_data;

        else
            write_back_data = alu_result;
    end

    // 8. Conditional Branch Unit
    branch_unit u_branch (
        .pc(pc),
        .instruction(instruction),
        .rs1_data(read_data1),
        .rs2_data(read_data2),
        .branch_enable(branch_enable),
        .branch_taken(raw_branch_taken),
        .branch_target(raw_branch_target)
    );

    // 9. JAL offset
    assign jal_offset = {
        {11{instruction[31]}},
        instruction[31],
        instruction[19:12],
        instruction[20],
        instruction[30:21],
        1'b0
    };

    // 10. Branch and jump selection
    always_comb begin
        branch_taken  = 1'b0;
        branch_target = pc_plus_4;

        if (execute_valid) begin

            if (jump_jal) begin
                branch_taken  = 1'b1;
                branch_target = pc + jal_offset;
            end

            else if (jump_jalr) begin
                branch_taken  = 1'b1;
                branch_target =
                    (read_data1 + immediate) &
                    32'hFFFFFFFE;
            end

            else if (raw_branch_taken) begin
                branch_taken  = 1'b1;
                branch_target = raw_branch_target;
            end
        end
    end

endmodule
