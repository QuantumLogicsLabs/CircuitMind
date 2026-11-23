`timescale 1ns / 1ps
//=============================================================================
// fp_div - IEEE-754 binary32 divider (round-to-nearest-even)
//
// Drop-in replacement for stubs/fp_div_stub.v (same port list).
// Combinational, single cycle, like the rest of the FPU.
//
//   sign     = sa ^ sb
//   exponent = ea - eb + bias            (done on unbiased, signed integers)
//   mantissa = (ma << 27) / mb  (+ sticky from the remainder)
//   then: normalize (1 bit), round to nearest even, handle subnormal /
//         overflow, pack.
// x/0 returns +/-inf (no divide-by-zero flag exists on the integrated FPU yet).
//=============================================================================
module fp_div (
    input  wire [31:0] a,
    input  wire [31:0] b,
    output reg  [31:0] result,
    output reg         invalid,
    output reg         overflow,
    output reg         underflow,
    output reg         inexact,
    output wire        stub_active
);

    assign stub_active = 1'b0;

    localparam [31:0] QNAN = 32'h7FC00000;

    function [4:0] lzc24;
        input [23:0] v;
        integer i;
        reg seen;
        begin
            lzc24 = 5'd0;
            seen  = 1'b0;
            for (i = 23; i >= 0; i = i - 1) begin
                if (!seen && !v[i])
                    lzc24 = lzc24 + 5'd1;
                else
                    seen = 1'b1;
            end
        end
    endfunction

    reg         sa, sb, sign;
    reg  [7:0]  ea, eb;
    reg  [22:0] fa, fb;
    reg         a_nan, b_nan, a_inf, b_inf, a_zero, b_zero, a_snan, b_snan;
    reg  [23:0] ma, mb;
    integer     la, lb, ea_n, eb_n, e_unb, biased, k;
    reg  [50:0] num, q, rem;
    reg  [27:0] qn;
    reg  [47:0] pn;
    reg  [63:0] p64, kept, mask;
    reg         guard, sticky, rup, sub_path;
    reg  [24:0] rounded;
    reg  [7:0]  efield;

    always @(*) begin
        sa = a[31]; ea = a[30:23]; fa = a[22:0];
        sb = b[31]; eb = b[30:23]; fb = b[22:0];
        sign = sa ^ sb;

        a_nan  = (ea == 8'hFF) && (fa != 23'd0);
        b_nan  = (eb == 8'hFF) && (fb != 23'd0);
        a_inf  = (ea == 8'hFF) && (fa == 23'd0);
        b_inf  = (eb == 8'hFF) && (fb == 23'd0);
        a_zero = (ea == 8'd0)  && (fa == 23'd0);
        b_zero = (eb == 8'd0)  && (fb == 23'd0);
        a_snan = a_nan && !fa[22];
        b_snan = b_nan && !fb[22];

        // defaults
        result = 32'd0; invalid = 1'b0; overflow = 1'b0;
        underflow = 1'b0; inexact = 1'b0;
        ma = 24'd0; mb = 24'd0; la = 0; lb = 0; ea_n = 0; eb_n = 0;
        e_unb = 0; biased = 0; k = 24;
        num = 51'd0; q = 51'd0; rem = 51'd0; qn = 28'd0; pn = 48'd0;
        p64 = 64'd0; kept = 64'd0; mask = 64'd0;
        guard = 1'b0; sticky = 1'b0; rup = 1'b0; sub_path = 1'b0;
        rounded = 25'd0; efield = 8'd0;

        if (a_nan || b_nan) begin
            result  = QNAN;
            invalid = a_snan | b_snan;
        end else if ((a_inf && b_inf) || (a_zero && b_zero)) begin
            result  = QNAN;                         // inf/inf, 0/0
            invalid = 1'b1;
        end else if (a_inf) begin
            result = {sign, 8'hFF, 23'd0};
        end else if (b_inf) begin
            result = {sign, 31'd0};
        end else if (b_zero) begin
            result = {sign, 8'hFF, 23'd0};          // x/0
        end else if (a_zero) begin
            result = {sign, 31'd0};
        end else begin
            // ---- unpack, normalize subnormal operands ----
            ma   = {(ea != 8'd0), fa};
            mb   = {(eb != 8'd0), fb};
            ea_n = (ea == 8'd0) ? 1 : ea;
            eb_n = (eb == 8'd0) ? 1 : eb;
            la   = lzc24(ma);
            lb   = lzc24(mb);
            ma   = ma << la;
            mb   = mb << lb;
            ea_n = ea_n - la;
            eb_n = eb_n - lb;

            // ---- mantissa divide: ma/mb in (0.5, 2) -> q in [2^26, 2^28) ----
            num = {ma, 27'd0};
            q   = num / {27'd0, mb};
            rem = num % {27'd0, mb};

            // ---- exponent subtract + normalize (leading one at bit 27) ----
            e_unb = ea_n - eb_n;
            if (q[27]) begin
                qn = q[27:0];
            end else begin
                qn = q[27:0] << 1;
                e_unb = e_unb - 1;
            end
            pn = {qn, 20'd0};
            pn[0] = (rem != 51'd0);                 // sticky from the remainder
            biased = e_unb + 127;

            // ---- round to nearest even (normal or subnormal) ----
            sub_path = (biased < 1);
            k = sub_path ? (24 + (1 - biased)) : 24;
            if (k > 62) k = 62;
            p64    = {16'd0, pn};
            kept   = p64 >> k;
            guard  = p64[k-1];
            mask   = (64'd1 << (k-1)) - 64'd1;
            sticky = |(p64 & mask);
            rup    = guard & (sticky | kept[0]);
            rounded = kept[24:0] + {24'd0, rup};
            inexact = guard | sticky;

            if (!sub_path) begin
                if (rounded[24]) begin
                    rounded = rounded >> 1;
                    biased  = biased + 1;
                end
                if (biased >= 255) begin
                    result   = {sign, 8'hFF, 23'd0};
                    overflow = 1'b1;
                    inexact  = 1'b1;
                end else begin
                    efield = biased;
                    result = {sign, efield, rounded[22:0]};
                end
            end else begin
                result    = {sign, 7'd0, rounded[23:0]};
                underflow = inexact & ~rounded[23];
            end
        end
    end

endmodule
