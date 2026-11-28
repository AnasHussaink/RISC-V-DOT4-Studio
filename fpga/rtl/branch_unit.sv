`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/14/2026 07:44:38 PM
// Design Name: 
// Module Name: branch_unit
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


module branch_unit (
    input  logic [31:0] pc,
    input  logic [31:0] instruction,

    input  logic [31:0] rs1_data,
    input  logic [31:0] rs2_data,

    input  logic        branch_enable,

    output logic        branch_taken,
    output logic [31:0] branch_target
);

    logic [31:0] branch_offset;
    logic [2:0]  funct3;

    assign funct3 = instruction[14:12];

    // Reconstruct and sign-extend B-type offset
    assign branch_offset = {
        {19{instruction[31]}},
        instruction[31],
        instruction[7],
        instruction[30:25],
        instruction[11:8],
        1'b0
    };

    // Branch target is PC-relative
    assign branch_target = pc + branch_offset;

    // Choose the correct comparison
    always_comb begin
        branch_taken = 1'b0;

        if (branch_enable) begin
            case (funct3)

                3'b000: // BEQ
                    branch_taken =
                        (rs1_data == rs2_data);

                3'b001: // BNE
                    branch_taken =
                        (rs1_data != rs2_data);

                3'b100: // BLT (signed)
                    branch_taken =
                        ($signed(rs1_data) <
                         $signed(rs2_data));

                3'b101: // BGE (signed)
                    branch_taken =
                        ($signed(rs1_data) >=
                         $signed(rs2_data));

                3'b110: // BLTU (unsigned)
                    branch_taken =
                        (rs1_data < rs2_data);

                3'b111: // BGEU (unsigned)
                    branch_taken =
                        (rs1_data >= rs2_data);

                default:
                    branch_taken = 1'b0;

            endcase
        end
    end

endmodule
