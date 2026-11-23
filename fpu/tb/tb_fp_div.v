`timescale 1ns / 1ps
// Self-checking testbench for fp_div. Vector line: a b expected flags(invalid,overflow,underflow,inexact)
module tb_fp_div;
    parameter VEC = "div_vectors.txt";

    reg  [31:0] a, b;
    wire [31:0] result;
    wire        invalid, overflow, underflow, inexact, stub_active;

    fp_div dut (.a(a), .b(b), .result(result), .invalid(invalid),
                .overflow(overflow), .underflow(underflow),
                .inexact(inexact), .stub_active(stub_active));

    reg [31:0] mem [0:65535];       // 4 words per vector
    integer i, errors, count;
    reg [31:0] exp_y;
    reg [3:0]  exp_f, got_f;

    initial begin
        $readmemh(VEC, mem);
        errors = 0; count = 0; i = 0;
        while (mem[4*i] !== 32'bx) begin
            a = mem[4*i]; b = mem[4*i+1]; exp_y = mem[4*i+2]; exp_f = mem[4*i+3][3:0];
            #1;
            got_f = {invalid, overflow, underflow, inexact};
            if (result !== exp_y || got_f !== exp_f || stub_active !== 1'b0) begin
                errors = errors + 1;
                if (errors <= 10)
                    $display("FAIL a=%h b=%h got=%h/%h exp=%h/%h", a, b, result, got_f, exp_y, exp_f);
            end
            count = count + 1;
            i = i + 1;
        end
        if (errors == 0) $display("RESULT: PASS (%0d vectors)", count);
        else             $display("RESULT: FAIL (%0d of %0d vectors)", errors, count);
        $finish;
    end
endmodule
