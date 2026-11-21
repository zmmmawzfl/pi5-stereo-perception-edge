// Raspberry Pi 5 盒子（132 x 70 x 47），配 camera_mount.scad 的 lid=1 顶盖（2026-11-22）。
// 装上顶盖 = 一台完整的双目相机；拧掉 4 颗 M3x55 把顶盖拿走，顶盖自带 1/4-20 三脚架孔，能单独当相机用。
// 坐标系与 camera_mount.scad 完全一致：x 以两镜头基线中心为 0，y 以相机底板中心 -11 为 0。
// 四壁对称开窗：Pi 掉头 180 度（pi_flip=1）装也照样能出线、能进风。
// 打印：底板贴床、四壁朝上；所有螺母槽都开在底面，腔里不需要支撑。
// 单位 mm。

/* [Baseline：必须与 camera_mount.scad 一致] */
baseline = 80;          // 镜头中心距
plate_w = 34;           // camera_mount 的立板宽
base_margin = 8;        // camera_mount 的底板端部余量

/* [Box] */
box_pad = 1;            // 比相机底板每端多 1mm → 132
box_dep = 70;           // 深（= 顶盖深）
box_h = 47;             // 底面到墙顶；顶盖 8mm 坐上去 = 55，再加立板 36 = 总高 91
floor_t = 7;            // 底板厚：M3 / M2.5 的螺母槽全在底面，顶面留 3mm 承力
wall_t = 3;             // 壁厚
box_r = 8;              // 外角圆角（与顶盖同半径）
wall_r = 5;             // 内角圆角
box_cy = -11;           // 盒子中心 Y = 相机底板中心 Y

/* [Ports] */
ports = 1;              // 1 = 四面开窗（默认）；0 = 封闭，只留 Pi 的孔
win_s_w = 52;           // 短边窗宽（沿 Y）：Pi 短边 56，两侧各让 2
win_s_z0 = 7;           // 短边窗下沿到地面：microSD 卡要能抽出来
win_s_z1 = 27;          // 上沿：USB/网口本体顶面约 26
win_l_w = 70;           // 长边窗宽（沿 X）：USB-C + 2 个 microHDMI 都在这条边
win_l_z0 = 12;
win_l_z1 = 21;
win_r = 6;              // 窗角圆角
win_into = 8;           // 切成器往墙里多伸多少（只影响布尔，不影响成品）

/* [Lid screws：必须与 camera_mount.scad 的孔位一致] */
m3_clear = 3.4;         // M3 过孔
m3_nut_af = 5.7;        // M3 六角螺母对边间隙（5.5 + 0.2）
m3_pocket_h = 2.5;      // 螺母槽深（螺母 2.4 + 0.1）
m3_pocket_z0 = 1.5;     // 槽下沿：下面留 1.5 的入口通道，螺母从底面顶进来
m3_bore = 7.2;          // 入口通道直径（> 螺母对角 6.35）

/* [Pi 5] */
pi_w = 85;              // 长边 X
pi_d = 56;              // 短边 Y
pi_hole_dx = 58;        // 孔距 X
pi_hole_dy = 49;        // 孔距 Y
pi_edge = 3.5;          // 孔心离板边
pi_flip = 0;            // 0 = 默认；1 = 整块 Pi 掉头 180 度（孔位 X 向不对称）
stand_d = 7;            // Pi 支柱外径
stand_h = 4;            // Pi 支柱高（板面离底板 4mm）
m25_clear = 2.9;        // M2.5 过孔
m25_nut_af = 5.2;       // M2.5 六角螺母对边间隙（5.0 + 0.2）
m25_pocket_h = 2.5;
m25_pocket_z0 = 1.4;
m25_bore = 6.4;

$fn = 32;

base_len = baseline + plate_w + 2 * base_margin;   // 130
box_len = base_len + 2 * box_pad;                  // 132
post_x = base_len / 2 - 6;                         // ±59，与 camera_mount 同一公式
post_y1 = 4;            // = camera_mount 原来的扎带孔 Y
post_y2 = -25;          // = camera_mount 的 stack_y2

px0 = -pi_w / 2 + pi_edge;      // -39
px1 = px0 + pi_hole_dx;         //  19
py0 = box_cy - pi_hole_dy / 2;  // -35.5
py1 = box_cy + pi_hole_dy / 2;  //  13.5

module rounded_plate(l, d, t, r, cy) {
    hull()
        for (sx = [-1, 1], sy = [-1, 1])
            translate([sx * (l / 2 - r), cy + sy * (d / 2 - r), 0])
                cylinder(h = t, d = 2 * r);
}

// 开在 x = ±box_len/2 的短边上的圆角窗（孔轴沿 X）
// rr 要夹住：h/2 - r 变负时 hull 会把窗撑高（9 高的窗会变成 15）
module win_yz(cy, cz, w, h, r, x0) {
    rr = min(r, min(w, h) / 2 - 0.01);
    hull()
        for (sy = [-1, 1], sz = [-1, 1])
            translate([x0, cy + sy * (w / 2 - rr), cz + sz * (h / 2 - rr)])
                rotate([0, 90, 0])
                    cylinder(h = win_into * 2, r = rr);
}

// 开在 y = box_cy ± box_dep/2 的长边上的圆角窗（孔轴沿 Y）
module win_xz(cx, cz, w, h, r, y0) {
    rr = min(r, min(w, h) / 2 - 0.01);
    hull()
        for (sx = [-1, 1], sz = [-1, 1])
            translate([cx + sx * (w / 2 - rr), y0, cz + sz * (h / 2 - rr)])
                rotate([-90, 0, 0])
                    cylinder(h = win_into * 2, r = rr);
}

// 壳体：外廓挖掉内腔（挖内腔必须在加支柱之前，否则支柱会被内腔一起切掉）
module shell() {
    difference() {
        rounded_plate(box_len, box_dep, box_h, box_r, box_cy);
        translate([0, 0, floor_t])
            rounded_plate(box_len - 2 * wall_t, box_dep - 2 * wall_t, box_h - floor_t + 0.2, wall_r, box_cy);
    }
}

difference() {
    union() {
        shell();

        // Pi 的 4 个支柱（站在底板顶面上）
        for (x = [px0, px1], y = [py0, py1])
            translate([x * (pi_flip == 1 ? -1 : 1), y, floor_t - 0.05])
                cylinder(h = stand_h + 0.05, d = stand_d);
    }

    // 短边窗：一面对 USB/网口，一面对 microSD，两面做成一样 → 掉头装也能用
    if (ports == 1)
        for (sx = [-1, 1])
            win_yz(box_cy, (win_s_z0 + win_s_z1) / 2, win_s_w, win_s_z1 - win_s_z0, win_r,
                   sx * box_len / 2 - win_into);

    // 长边窗：USB-C / 两个 microHDMI / 电源键那条边，两面一样
    if (ports == 1)
        for (sy = [-1, 1])
            win_xz(0, (win_l_z0 + win_l_z1) / 2, win_l_w, win_l_z1 - win_l_z0, win_r,
                   box_cy + sy * box_dep / 2 - win_into);

    // 顶盖的 4 颗 M3：螺钉从顶盖上方穿过整个盒子，拧进底面的 M3 螺母
    for (x = [-post_x, post_x], y = [post_y1, post_y2]) {
        translate([x, y, -0.1])
            cylinder(h = m3_pocket_z0 + 0.1, d = m3_bore);
        translate([x, y, m3_pocket_z0])
            cylinder(h = m3_pocket_h, d = m3_nut_af / cos(30), $fn = 6);
        translate([x, y, m3_pocket_z0 + m3_pocket_h])
            cylinder(h = floor_t - m3_pocket_z0 - m3_pocket_h + 0.1, d = m3_clear);
    }

    // Pi 的 4 颗 M2.5：从板面往下穿地板，拧进底面的 M2.5 螺母
    for (x = [px0, px1], y = [py0, py1]) {
        cx = x * (pi_flip == 1 ? -1 : 1);
        translate([cx, y, -0.1])
            cylinder(h = m25_pocket_z0 + 0.1, d = m25_bore);
        translate([cx, y, m25_pocket_z0])
            cylinder(h = m25_pocket_h, d = m25_nut_af / cos(30), $fn = 6);
        translate([cx, y, m25_pocket_z0 + m25_pocket_h])
            cylinder(h = floor_t + stand_h - m25_pocket_z0 - m25_pocket_h + 0.2, d = m25_clear);
    }
}

echo(str("盒子 ", box_len, " x ", box_dep, " x ", box_h, " mm，壁 ", wall_t, "，内腔 ",
         box_len - 2 * wall_t, " x ", box_dep - 2 * wall_t, " x ", box_h - floor_t));
echo(str("顶盖 8 坐上去 = ", box_h + 8, "，加立板 36 = 总高 ", box_h + 8 + 36, " mm；顶盖 M3x55 x4"));
echo(str("Pi ", pi_w, " x ", pi_d, " 在盒内以 y=", box_cy, " 居中，支柱 ", stand_h, " mm，板面 z=", floor_t + stand_h,
         "；M2.5x12 + M2.5 螺母 x4"));
echo(str("窗（ports=", ports, "）：短边 ", win_s_w, " x ", win_s_z1 - win_s_z0, "（z ", win_s_z0, "..", win_s_z1,
         "），长边 ", win_l_w, " x ", win_l_z1 - win_l_z0, "（z ", win_l_z0, "..", win_l_z1, "）"));
// 拆装：拧掉顶盖 4 颗 M3x55 → 相机（含风扇）整体拿走，盒子 + Pi 留在桌上。
// 注意：Pi 的 microSD 在板背面、贴地，从短边窗下沿伸手能抽；换卡时不用拆 Pi。
// 注意：顶盖的三脚架孔在装到盒子上时被风扇挡住，只在单独当相机时用。