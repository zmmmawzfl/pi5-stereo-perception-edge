// Raspberry Pi 5 托盘（与 camera_mount.scad 的 stack=1 版本叠装）
// 用途：Pi 5 在下面、相机条在上面，4 根 Ø10 立柱把两层撑开；上下两层用 4 颗 M3x55 长螺钉 + 托盘底部的 M3 螺母连接，
// 拧 4 颗螺钉就能把整台相机拆下来，不是永久一体。
// 这块托盘只做 Pi 5 的固定与配重，不参与相机光学：相机基线仍由 camera_mount.scad 决定。
// 单位 mm。板子按官方 85x56、孔距 58x49、孔位距板边 3.5 设计（Pi 4/5 通用）。

/* [Baseline：必须与 camera_mount.scad 的 baseline 一致] */
baseline = 80;          // 镜头中心距；托盘长度跟着它变
plate_w = 34;           // camera_mount 的立板宽（用来算底板长度，别改）
base_margin = 8;        // camera_mount 的底板端部余量（别改）

/* [Tray] */
tray_t = 7;             // 托盘厚：要能吃下 M3/M2.5 螺母槽 + 3mm 顶
tray_pad = 1;           // 托盘比相机底板每端多出的长度
tray_dep = 70;          // 托盘深度（Pi 板 56 + 前后各 7）
tray_r = 8;             // 四角圆角

/* [Posts：与相机条的孔位严格对齐] */
// post_x 在下面 base_len 之后算，保证与 camera_mount 的 base_len/2-6 一致
post_y1 = 4;            // 前侧立柱 Y = camera_mount 原来的扎带孔 Y
post_y2 = -25;          // 后侧立柱 Y = camera_mount 的 stack_y2
post_d = 10;            // 立柱外径
post_h = 40;            // 立柱高：托盘顶面到相机条底面

/* [Screws] */
m3_clear = 3.4;         // M3 过孔
m3_nut_af = 5.7;        // M3 六角螺母对边间隙（5.5 + 0.2）
m3_pocket_h = 2.5;      // M3 螺母槽深（螺母 2.4 + 0.1）
m3_pocket_z0 = 1.5;     // 螺母槽下沿高度（下面留 1.5 的入口通道，螺母从底面顶进来）
m3_bore = 7.2;          // 入口通道直径（> 螺母对角 6.35）
m25_clear = 2.9;        // M2.5 过孔
m25_nut_af = 5.2;       // M2.5 六角螺母对边间隙（5.0 + 0.2）
m25_pocket_h = 2.5;     // M2.5 螺母槽深（螺母 2.4 + 0.1）
m25_pocket_z0 = 1.4;
m25_bore = 6.4;

/* [Pi 5] */
pi_w = 85;              // 长边 X
pi_d = 56;              // 短边 Y
pi_hole_dx = 58;        // 孔距 X
pi_hole_dy = 49;        // 孔距 Y
pi_edge = 3.5;          // 孔心离板边
pi_flip = 0;            // 0 = 默认；1 = 整块 Pi 掉头 180° 装（孔位不对称，想要另一种走线方向时用）
stand_d = 7;            // Pi 支柱外径
stand_h = 4;            // Pi 支柱高（板子离托盘 4mm，走底部焊点/散热）

$fn = 32;

base_len = baseline + plate_w + 2 * base_margin;   // 130
tray_len = base_len + 2 * tray_pad;                // 132
post_x = base_len / 2 - 6;                         // ±59，与 camera_mount 的孔位同一公式

px0 = -pi_w / 2 + pi_edge;          // -39
px1 = px0 + pi_hole_dx;             //  19

module rounded_plate(l, d, t, r) {
    hull() {
        for (sx = [-1, 1], sy = [-1, 1])
            translate([sx * (l / 2 - r), sy * (d / 2 - r), 0])
                cylinder(h = t, d = 2 * r);
    }
}

// 托盘底面朝下打印：所有螺母槽都开在底面，向内向上，不需要支撑
difference() {
    union() {
        rounded_plate(tray_len, tray_dep, tray_t, tray_r);

        // 4 根立柱
        for (x = [-post_x, post_x], y = [post_y1, post_y2])
            translate([x, y, tray_t - 0.05])
                cylinder(h = post_h + 0.05, d = post_d);

        // Pi 的 4 个支柱
        for (x = [px0, px1], y = [-pi_hole_dy / 2, pi_hole_dy / 2])
            translate([x * (pi_flip == 1 ? -1 : 1), y, tray_t - 0.05])
                cylinder(h = stand_h + 0.05, d = stand_d);
    }

    // 叠装用的 M3：入口通道（底面）→ 六角螺母槽 → 过孔
    for (x = [-post_x, post_x], y = [post_y1, post_y2]) {
        translate([x, y, -0.1])
            cylinder(h = m3_pocket_z0 + 0.1, d = m3_bore);
        translate([x, y, m3_pocket_z0])
            cylinder(h = m3_pocket_h, d = m3_nut_af / cos(30), $fn = 6);
        translate([x, y, m3_pocket_z0 + m3_pocket_h])
            cylinder(h = tray_t + post_h + 0.2, d = m3_clear);
    }

    // Pi 的 M2.5
    for (x = [px0, px1], y = [-pi_hole_dy / 2, pi_hole_dy / 2]) {
        cx = x * (pi_flip == 1 ? -1 : 1);
        translate([cx, y, -0.1])
            cylinder(h = m25_pocket_z0 + 0.1, d = m25_bore);
        translate([cx, y, m25_pocket_z0])
            cylinder(h = m25_pocket_h, d = m25_nut_af / cos(30), $fn = 6);
        translate([cx, y, m25_pocket_z0 + m25_pocket_h])
            cylinder(h = tray_t + stand_h + 0.2, d = m25_clear);
    }
}

echo(str("tray ", tray_len, " x ", tray_dep, " x ", tray_t, " mm，立柱 ", post_h, " mm，总高 ", tray_t + post_h + 8 + 36, " mm"));
echo(str("叠装 M3x", tray_t + post_h + 8, "（=托盘 ", tray_t, " + 立柱 ", post_h, " + 相机条 8；螺母槽上沿 1.5，M3x55 正好齐平）"));
echo(str("Pi 固定 M2.5x12 + M2.5 螺母 x4；风扇 M3x35 + M3 螺母 x4（螺母槽在相机条底面，M3x30 差 0.8 mm 咬不到）"));