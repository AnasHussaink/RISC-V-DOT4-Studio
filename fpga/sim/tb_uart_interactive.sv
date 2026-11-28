`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 11/18/2026 06:08:02 PM
// Design Name: 
// Module Name: tb_uart_interactive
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

module tb_uart_interactive;

    // FPGA board signals
    logic CLK100MHZ = 1'b0;
    logic btn0 = 1'b1;
    logic uart_rx_pin = 1'b1;

    wire uart_tx_pin;
    wire [3:0] led;

    // 100 MHz input clock
    always #5 CLK100MHZ = ~CLK100MHZ;

    // 115200 baud, approximately 8680 ns/bit
    localparam time BIT_PERIOD = 8680;

    logic [7:0] received [0:5];

    // --------------------------------
    // Device Under Test
    // --------------------------------
    arty_cpu_wrapper dut (
        .CLK100MHZ   (CLK100MHZ),
        .btn0        (btn0),
        .uart_rx_pin (uart_rx_pin),
        .uart_tx_pin (uart_tx_pin),
        .led         (led)
    );

    // --------------------------------
    // Send one UART byte: 8N1
    // --------------------------------
    task automatic uart_send_byte(
        input logic [7:0] data
    );
        integer i;
        begin
            // Start bit
            uart_rx_pin = 1'b0;
            #(BIT_PERIOD);

            // Eight data bits, LSB first
            for (i = 0; i < 8; i = i + 1) begin
                uart_rx_pin = data[i];
                #(BIT_PERIOD);
            end

            // Stop bit
            uart_rx_pin = 1'b1;
            #(BIT_PERIOD);
        end
    endtask

    // --------------------------------
    // Receive one UART byte: 8N1
    // --------------------------------
    task automatic uart_read_byte(
        output logic [7:0] data
    );
        integer i;
        begin
            data = 8'd0;

            // Detect TX start bit
            @(negedge uart_tx_pin);

            // Move to center of first data bit
            #(BIT_PERIOD + BIT_PERIOD/2);

            for (i = 0; i < 8; i = i + 1) begin
                data[i] = uart_tx_pin;
                #(BIT_PERIOD);
            end

            // Check stop bit
            if (uart_tx_pin !== 1'b1)
                $fatal(1, "UART stop bit error");
        end
    endtask

    // --------------------------------
    // Send one DOT4 command
    // Header + 8 signed INT8 bytes
    // --------------------------------
    task automatic send_command(
        input logic [31:0] a,
        input logic [31:0] b
    );
        integer i;
        begin
            uart_send_byte(8'hA5);

            for (i = 0; i < 4; i = i + 1)
                uart_send_byte(a[i*8 +: 8]);

            for (i = 0; i < 4; i = i + 1)
                uart_send_byte(b[i*8 +: 8]);
        end
    endtask

    // --------------------------------
    // Read six response bytes
    // --------------------------------
    task automatic read_response;
        integer i;
        logic [7:0] byte_value;
        begin
            for (i = 0; i < 6; i = i + 1) begin
                uart_read_byte(byte_value);
                received[i] = byte_value;
            end
        end
    endtask

    // --------------------------------
    // Run and verify one calculation
    // --------------------------------
    task automatic run_test(
        input integer test_number,
        input logic [31:0] a,
        input logic [31:0] b,
        input logic [31:0] expected
    );
        logic [31:0] actual;
        begin
            $display(
                "Starting DOT4 test %0d",
                test_number
            );

            // Send and receive concurrently.
            // FPGA may start replying before
            // the final input stop bit ends.
            fork
                begin
                    send_command(a, b);
                end

                begin
                    read_response();
                end
            join

            actual = {
                received[5],
                received[4],
                received[3],
                received[2]
            };

            // Verify response header
            if (received[0] !== 8'h5A)
                $fatal(
                    1,
                    "Test %0d: Bad response header",
                    test_number
                );

            // Verify CPU status
            if (received[1] !== 8'h00)
                $fatal(
                    1,
                    "Test %0d: CPU reported error",
                    test_number
                );

            // Independently check result
            if (actual !== expected)
                $fatal(
                    1,
                    "Test %0d FAIL: expected=%0d actual=%0d",
                    test_number,
                    $signed(expected),
                    $signed(actual)
                );

            // LD4 = complete, LD5 = fault,
            // LD6 = successful execution
            if (led[0] !== 1'b1 ||
                led[1] !== 1'b0 ||
                led[2] !== 1'b1)
                $fatal(
                    1,
                    "Test %0d: LED status incorrect",
                    test_number
                );

            $display(
                "PASS Test %0d: DOT4 result = %0d",
                test_number,
                $signed(actual)
            );

            // Allow controller to return to IDLE
            repeat (100) @(posedge CLK100MHZ);
        end
    endtask

    // --------------------------------
    // Main verification sequence
    // --------------------------------
    initial begin

        $display(
            "=== INTERACTIVE RISC-V DOT4 UART TEST ==="
        );

        // Release reset
        #200;
        btn0 = 1'b0;

        // Wait for Clocking Wizard to lock
        wait (dut.locked === 1'b1);

        repeat (20) @(posedge dut.clk50);

        // Test 1: result = 70
        run_test(
            1,
            32'h04030201,
            32'h08070605,
            32'd70
        );

        // Test 2: result = -70
        run_test(
            2,
            32'h04FD02FF,
            32'hF807FA05,
            -32'sd70
        );

        // Test 3: result = 387
        run_test(
            3,
            32'h807F01FF,
            32'hFF0203FE,
            32'd387
        );

        $display(
            "ALL INTERACTIVE UART DOT4 TESTS PASSED"
        );

        $finish;
    end

    // Global timeout prevents endless simulation
    initial begin
        #20_000_000;
        $fatal(1, "Simulation timeout");
    end

endmodule
