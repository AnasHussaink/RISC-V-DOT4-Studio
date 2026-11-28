`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/12/2026 07:32:59 PM
// Design Name: 
// Module Name: instruction_decoder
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


module instruction_decoder (
    input  logic [31:0] instruction,

    output logic [4:0]  rs1,
    output logic [4:0]  rs2,
    output logic [4:0]  rd,

    output logic [3:0]  alu_op,
    output logic        alu_src_imm,
    output logic [31:0] immediate,

    output logic        reg_write,
    output logic        mem_read,
    output logic        mem_write,
    output logic        mem_to_reg,

    output logic        branch_enable,
    output logic        jump_jal,
    output logic        jump_jalr,
    output logic        upper_lui,
    output logic        upper_auipc,

    // Custom AI instruction
    output logic        dot4_enable,

    output logic        valid_instruction
);

    logic [6:0] opcode;
    logic [2:0] funct3;
    logic [6:0] funct7;

    assign opcode = instruction[6:0];
    assign funct3 = instruction[14:12];
    assign funct7 = instruction[31:25];

    assign rs1 = instruction[19:15];
    assign rs2 = instruction[24:20];
    assign rd  = instruction[11:7];

    always_comb begin

        // Default control signals
        alu_op            = 4'd0;
        alu_src_imm       = 1'b0;
        immediate         = 32'd0;

        reg_write         = 1'b0;
        mem_read          = 1'b0;
        mem_write         = 1'b0;
        mem_to_reg        = 1'b0;

        branch_enable     = 1'b0;
        jump_jal          = 1'b0;
        jump_jalr         = 1'b0;
        upper_lui         = 1'b0;
        upper_auipc       = 1'b0;
        dot4_enable       = 1'b0;

        valid_instruction = 1'b0;

        case (opcode)

            // R-type arithmetic and logic
            7'b0110011: begin
                case (funct3)
                    3'b000: begin
                        if (funct7 == 7'b0000000) begin
                            alu_op = 4'd0; // ADD
                            valid_instruction = 1'b1;
                        end
                        else if (funct7 == 7'b0100000) begin
                            alu_op = 4'd1; // SUB
                            valid_instruction = 1'b1;
                        end
                    end

                    3'b111: begin // AND
                        alu_op = 4'd2;
                        valid_instruction =
                            (funct7 == 7'b0000000);
                    end

                    3'b110: begin // OR
                        alu_op = 4'd3;
                        valid_instruction =
                            (funct7 == 7'b0000000);
                    end

                    3'b100: begin // XOR
                        alu_op = 4'd4;
                        valid_instruction =
                            (funct7 == 7'b0000000);
                    end

                    3'b001: begin // SLL
                        alu_op = 4'd5;
                        valid_instruction =
                            (funct7 == 7'b0000000);
                    end

                    3'b101: begin
                        if (funct7 == 7'b0000000) begin
                            alu_op = 4'd6; // SRL
                            valid_instruction = 1'b1;
                        end
                        else if (funct7 == 7'b0100000) begin
                            alu_op = 4'd7; // SRA
                            valid_instruction = 1'b1;
                        end
                    end

                    3'b010: begin // SLT
                        alu_op = 4'd8;
                        valid_instruction =
                            (funct7 == 7'b0000000);
                    end

                    3'b011: begin // SLTU
                        alu_op = 4'd9;
                        valid_instruction =
                            (funct7 == 7'b0000000);
                    end

                    default: valid_instruction = 1'b0;
                endcase

                reg_write = valid_instruction;
            end

            // I-type arithmetic and logic
            7'b0010011: begin
                immediate = {
                    {20{instruction[31]}},
                    instruction[31:20]
                };

                alu_src_imm = 1'b1;

                case (funct3)
                    3'b000: begin // ADDI
                        alu_op = 4'd0;
                        valid_instruction = 1'b1;
                    end

                    3'b010: begin // SLTI
                        alu_op = 4'd8;
                        valid_instruction = 1'b1;
                    end

                    3'b011: begin // SLTIU
                        alu_op = 4'd9;
                        valid_instruction = 1'b1;
                    end

                    3'b100: begin // XORI
                        alu_op = 4'd4;
                        valid_instruction = 1'b1;
                    end

                    3'b110: begin // ORI
                        alu_op = 4'd3;
                        valid_instruction = 1'b1;
                    end

                    3'b111: begin // ANDI
                        alu_op = 4'd2;
                        valid_instruction = 1'b1;
                    end

                    3'b001: begin // SLLI
                        if (funct7 == 7'b0000000) begin
                            alu_op = 4'd5;
                            valid_instruction = 1'b1;
                        end
                    end

                    3'b101: begin
                        if (funct7 == 7'b0000000) begin
                            alu_op = 4'd6; // SRLI
                            valid_instruction = 1'b1;
                        end
                        else if (funct7 == 7'b0100000) begin
                            alu_op = 4'd7; // SRAI
                            valid_instruction = 1'b1;
                        end
                    end

                    default: valid_instruction = 1'b0;
                endcase

                reg_write = valid_instruction;
            end

            // Loads: LB, LH, LW, LBU, LHU
            7'b0000011: begin
                immediate = {
                    {20{instruction[31]}},
                    instruction[31:20]
                };

                case (funct3)
                    3'b000, 3'b001, 3'b010,
                    3'b100, 3'b101: begin
                        alu_op            = 4'd0;
                        alu_src_imm       = 1'b1;
                        mem_read          = 1'b1;
                        mem_to_reg        = 1'b1;
                        reg_write         = 1'b1;
                        valid_instruction = 1'b1;
                    end

                    default: valid_instruction = 1'b0;
                endcase
            end

            // Stores: SB, SH, SW
            7'b0100011: begin
                immediate = {
                    {20{instruction[31]}},
                    instruction[31:25],
                    instruction[11:7]
                };

                case (funct3)
                    3'b000, 3'b001, 3'b010: begin
                        alu_op            = 4'd0;
                        alu_src_imm       = 1'b1;
                        mem_write         = 1'b1;
                        valid_instruction = 1'b1;
                    end

                    default: valid_instruction = 1'b0;
                endcase
            end

            // Six conditional branches
            7'b1100011: begin
                case (funct3)
                    3'b000, 3'b001,
                    3'b100, 3'b101,
                    3'b110, 3'b111: begin
                        branch_enable     = 1'b1;
                        valid_instruction = 1'b1;
                    end

                    default: valid_instruction = 1'b0;
                endcase
            end

            // JAL
            7'b1101111: begin
                jump_jal          = 1'b1;
                reg_write         = 1'b1;
                valid_instruction = 1'b1;
            end

            // JALR
            7'b1100111: begin
                if (funct3 == 3'b000) begin
                    immediate = {
                        {20{instruction[31]}},
                        instruction[31:20]
                    };

                    jump_jalr         = 1'b1;
                    reg_write         = 1'b1;
                    valid_instruction = 1'b1;
                end
            end

            // LUI
            7'b0110111: begin
                immediate = {
                    instruction[31:12],
                    12'b0
                };

                upper_lui         = 1'b1;
                reg_write         = 1'b1;
                valid_instruction = 1'b1;
            end

            // AUIPC
            7'b0010111: begin
                immediate = {
                    instruction[31:12],
                    12'b0
                };

                upper_auipc       = 1'b1;
                reg_write         = 1'b1;
                valid_instruction = 1'b1;
            end

            // CUSTOM AI: DOT4
            // opcode = custom-0 (0001011)
            // funct3 = 000, funct7 = 0000000
            7'b0001011: begin
                if (funct3 == 3'b000 &&
                    funct7 == 7'b0000000) begin

                    dot4_enable       = 1'b1;
                    reg_write         = 1'b1;
                    valid_instruction = 1'b1;
                end
            end

            default: valid_instruction = 1'b0;

        endcase
    end

endmodule

