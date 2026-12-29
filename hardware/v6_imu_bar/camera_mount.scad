// 双目 IMX219 基线支架（参数化）；车架打印件当前版本 v6.3.3（2026-12-29，底面全平）
// 单位：mm。默认按 24x25mm IMX219( DC-IMX219-V1 )板、13x21mm 孔距、1.5mm 板厚设计。
// 摄像头由 4 个 Ø6.5 立柱架空 standoff_h；M2 螺丝从正面穿过 PCB 与立柱，
// 拧进立板背面的六角螺母（screw_mode=1，默认），螺母槽开在立板后面、PCB 装好后从背面塞入。
// 这块板所有元件（含 FPC 座）都在正面、背面是空板：排线座落在 25mm 竖边上，不穿板、不压线。
// 孔位是 13.25x21 的对称矩形，模组只有 0/180 两种装法：两只必须把排线座朝**同一侧**（一内一外），
// 镜像装（都朝外 / 都朝内）会让两个传感器差 180°，详见 hardware/README.md §4 与 docs/rig_check.md。
// fpc_down=1 变体：板转 90°，排线座朝底板，排线从立板下方一条 16x3.5 的斜槽穿到背面（Pi 放背面用）。
// 架空只留 1.0mm：把板抬过立板里的 Ø2.4 长圆孔，让立柱顶面那圈 Ø6.5 环整圈压住板（不会陷进槽里、不会翘）。
// 通孔是 Ø2.4 水平孔，顶部做了 45° 泪滴，避免 FDM 把孔顶拉塌成椭圆。
// 打印前务必用卡尺量你手头的板：孔距、孔径、板厚、排线座高度、镜头中心偏移。
// 基线 = 两个镜头中心距离，不是两块 PCB 边缘距离。
// 四种形态同一个文件：默认 128x38 车架版（chassis_mount=1，适配 128x195 小车底板的 24x30 孔组，8 个 M3 顶面垫片沉头孔（底面全平））；
// chassis_mount=0 退回旧 130x38 独立版本；stack=1 与 Pi 托盘叠装；lid=1 当 Pi 5 盒子顶盖（底板放大到 132x70 + 两条排线槽）；
// fpc_down=1 排线朝下 + 立板过线槽（Pi 放在支架后面）。stack/lid/fpc_down 互斥/可叠加，默认关掉；chassis_mount 默认开。

/* [Baseline] */
baseline = 80;          // 镜头中心距；推荐 80（近距操作/室内）

/* [Camera board] */
board_w = 24;           // 板宽 X
board_h = 25;           // 板高 Z（含 FPC 边）
board_t = 1.5;          // PCB 板厚（2026-11-21 实测 1.5；只影响螺钉长度，不影响导出几何）
hole_dx = 13.25;        // 左右安装孔距（X）；实测 13.0 / 图纸 13.5，底孔做长圆孔兼容两者
hole_dy = 21;           // 上下安装孔距（Z）
standoff_h = 1.0;       // PCB 背面与立板的架空高度：把板抬过长圆孔、让立柱顶面那圈环整圈压住板（不是给 FPC 座让位——座在正面）
boss_d = 6.5;           // 立柱外径（M2 盘头约 3.8，留支撑面）
pilot_d = 1.9;          // M2 自攻底孔（仅 screw_mode=0；拧塑料 1.8–1.9）
pilot_into = 4.0;       // 自攻底孔深度（仅 screw_mode=0；立板 6，背面留 2.0）
pilot_slot = 1.2;       // 立板内长圆孔沿 X 的行程（±0.6），13.0–13.6 孔距都能装
screw_mode = 1;         // 1 = M2 机牙 + 背面六角螺母（默认）；0 = M2 自攻拧塑料
nut_af = 4.3;           // 六角螺母**对边**间隙：ISO 4032 M2 对边 4.0 + 0.3（不要填对角 4.6！）
nut_h = 1.9;            // 螺母槽深 = 螺母厚 1.6 + 0.3
nut_bridge = 1;         // 1 = 通孔顶部加 45° 泪滴，防止水平孔顶塌陷；0 = 纯圆孔（可钻）
lens_dx = 0;            // 镜头中心相对板中心的 X 偏移
lens_dz = 0;            // 镜头中心相对板中心的 Z 偏移

/* [IMU：ICM-45686 模块（15.14 x 15.34 mm，空面朝上/元件朝下，排针朝上）] */
imu_mount = 0;          // 1 = v6：平放 IMU 托盘 + 两排针间小压板（底部 M2 螺钉）
imu_raise_z = 4;        // 镜头/立板/排线槽整体上移量；v6.2 设为 4：整组上移（镜头 z30、立板顶48、槽前14.5–18/后12–15.5），槽截面 16×3.5、相对镜头中心距离同旧版；IMU 托盘/压板不随之上移
imu_part = 0;           // 0=支架主体（含托盘/前后螺孔凸台）, 1=中央小压板（单独打印）, 2=主体+压板并排预览
imu_w = 15.14;          // 模块 PCB 短边（旋转后沿托盘 Y）
imu_h = 15.34;          // 模块 PCB 长边（旋转后沿托盘 X）
imu_t = 1.2;            // 模块 PCB 厚 Z（用户实测 1.2；含元件模块总厚 ≤2.0）
imu_side_clear = 0.40;  // 托盘侧壁与板边单边间隙（总0.8mm余量，防FDM收缩/板边公差塞不进；别小于0.3）
imu_wall_t = 1.2;       // 托盘立壁厚
imu_lip = 1.2;          // 底部支撑条托住板边的宽度（板可平移±0.4后仍至少托0.8）
imu_flat_rail_h = 3.0;  // 支撑条高出底板顶面高度（元件朝下时给板下元件/焊点留空）
imu_flat_cy = -17.9;    // 平放托盘中心 Y（底板后缘 -30 与前侧留量之间居中，给前后沉孔留边；底部不再开三脚架槽）
imu_pin_row_x = 5.0;    // 排针两排中心距 10 mm → 旋转后位于 y=imu_flat_cy±5
imu_pin_long_len = 6.0; // 排针长端（朝上；用户实测 6 mm）
imu_pin_tail_len = 3.2; // 排针短端（从塑胶底到针尖；用户实测约 3.2 mm）
imu_pin_block_clear = 1.1; // 板底到定位台顶面的距离（给焊点/板下元件留余量）
imu_pin_hole_d = 2.0;   // 短针定位盲孔直径（0.64 方针；径向余量约0.68，相邻孔间壁0.54，容忍焊针偏斜/板位偏移）
imu_pin_hole_depth = 4.0; // 定位盲孔深度（从台顶往下；孔底 z=5.9 在底板内；3.2→4.0 加长余量）
// 单独打印的小压板：放在两排排针之间，只压板中央；两端带 M2 六角螺母槽
imu_bar_w = 6.0;        // 小压板宽（旋转后沿 Y；排针塑胶内缘 y≈±3.73，左右留 0.73；螺母槽侧壁0.515）
imu_bar_len = 26.5;     // 小压板长（旋转后沿 X，覆盖板并把两端螺钉放到板外；两端螺母槽壁约1.02）
imu_bar_t = 3.0;        // 小压板厚 Z
imu_bar_screw_y = 9.75; // 螺钉中心距托盘中心（旋转后 x=±9.75，两螺钉连线沿 X 与相机基线平行；外移后凸台/过孔壁厚≥0.5）
imu_nut_af = 4.3;       // M2 六角螺母槽对边（用户实测对边≈4.0；留 0.3 间隙，适配标准 M2 螺母）
imu_nut_depth = 2.0;    // 螺母槽深（从压板顶面往下；用户实测螺母厚 1.5~1.75，留余量）
imu_screw_d = 2.2;      // M2 螺杆过孔（压板/底板/凸台）
imu_head_d = 4.0;       // 底板底部螺钉头沉孔直径（M2 盘头 Ø≈3.8）
imu_head_cb = 5.0;      // 底部沉孔深度（z=0..5.0；M2x10 螺杆从 z=5.0 穿到 z=15.0，满牙咬合 1.5~1.75 螺母；底板剩 3.0mm）
imu_lug_w = 5.0;        // 底板左右螺钉凸台宽 Y
imu_lug_x_out = 11.35;  // 左右凸台外缘距托盘中心 X（内缘在 x=imu_flat_x_in=8.07，避让板边；螺钉x=9.75，过孔Ø2.2两侧壁0.58/0.50）
raise_z = (imu_mount == 1) ? imu_raise_z : 0;

/* [Mount] */
plate_w = 34;           // 立板宽
plate_h = 38 + raise_z; // 立板高（imu_mount=1 时随镜头上移加高）
plate_t = 6;            // 立板厚：M2x8 刚好穿完 PCB+立柱+螺母、尖端不出背面；螺母槽后墙 4.05
base_t = 8;             // 底板厚（v6 起底部实心，无三脚架槽）
base_depth = 38;        // 底板深
base_margin = 8;        // 底板两端余量
lens_z = 26 + raise_z;  // 镜头中心离底面高度（imu_mount=1 时上移）
tripod_d = 6.4;         // 1/4-20 螺钉过孔
tripod_trap_d = 13;     // 1/4-20 六角螺母对角间隙（按你的螺母实测）
tripod_trap_h = 5.6;    // 螺母槽深；底板 8mm，留 2.4mm 顶

/* [Chassis mount：128×195 小车底板（24×30 孔组，M3）] */
chassis_mount = 1;       // 1 = 车架版（默认）：底板宽 128（与车底板齐平）+ 8 个 M3 顶面垫片沉头孔 + 底面全平（前排或后排 24×30 孔组通用）；0 = 旧 130×38 独立版
chassis_mount_len = 128; // 小车底板宽 128；原独立版底板 130 宽，车架版收窄到 128
chassis_hole_d = 3.6;    // M3 通孔（Ø3.0 螺杆 + 0.6 间隙；垫片内径约 4.0 仍能压住孔口）
chassis_washer_od = 7.0; // 2026-12-29 用户实测 M3 垫片外径约 7.0 mm（手工测量）
chassis_washer_clear = 0.4; // 沉台直径余量：7.0 + 0.4 = 7.4
chassis_washer_d = chassis_washer_od + chassis_washer_clear; // 沉台直径 7.4
chassis_washer_depth = 1.6; // 顶面垫片沉台深度（从底板顶面向下；放螺丝头垫片，也给 M3×14 留长度）
chassis_washer_depth_bottom = 0.0; // v6.3.3：底面全平（0 = 不开底槽）；0.4 为已取消的 v6.3.2 浅底槽（无支撑悬空打印，已废弃）。中间余板厚 = 8 - 1.6 - 0 = 6.4
chassis_pad_d = 11.2;    // 孔周加强耳直径：孔心距前/后缘仅 4.0，加耳后沉台外壁 (11.2-7.4)/2 = 1.9 mm
chassis_hole_x_out = 52; // 外侧孔 X（底板中心为 0；对应车底板 x=12/116，即 ±52）
chassis_hole_x_in = 28;  // 内侧孔 X（对应车底板 x=36/92，即 ±28）；内外间距 24
chassis_hole_y_front = 4; // 前排孔 Y（底板本地；前缘 Y=+8，孔心距前缘 4.0）
chassis_hole_row_dy = 30; // 前后排孔距 30（后排 Y=4-30=-26；距后缘 4.0）
chassis_edge_chamfer = 3; // 车架版底板前角 3×3 倒角，避开车底板前角约 3mm 斜切（不悬出）

/* [Stack：与 Pi 5 托盘叠装（2026-11-21 追加）] */
stack = 0;              // 1 = 叠装版：后侧加 2 个 M3 立柱孔 + 底面加 4 个风扇螺母槽与 6mm 风扇立柱
stack_y2 = -25;         // 后侧 M3 立柱孔的 Y（前侧沿用原来的 Y=+4 扎带孔，正好对齐）
m3_nut_af = 5.7;        // M3 六角螺母对边间隙：ISO 4032 M3 对边 5.5 + 0.2
m3_nut_h = 3.2;         // M3 螺母槽深 = 螺母厚 2.4 + 0.8
m3_clear_d = 3.4;       // M3 过孔
fan_size = 40;          // 风扇边长（40x40x20 独立风扇）
fan_hole = 32;          // 风扇安装孔距（40mm 风扇标准 32，不是 40）
fan_cx = -10;           // 风扇中心 X：Pi 的 USB/以太网座占 x 16.5–32.5（掉头装时 -52.5..-36.5），
                         // 风扇 40 宽不能越界 → 中心只能落在 (-16.5,-3.5)，取 -10 正好居中、两种朝向都躲开
fan_cy = -11;           // 风扇中心 Y（-11 = 相机条 Y 向正中）
fan_boss_d = 8;         // 风扇立柱外径
fan_boss_h = 6;         // 风扇立柱高度 = 风扇顶面与相机条底面之间的进风缝

/* [Lid：当 Pi 5 盒子的顶盖（2026-11-22 追加）] */
lid = 0;                // 1 = 顶盖版：底板放大到 132x70（盖住盒子）、开两条排线槽；风扇/4 个 M3 孔与 stack 版相同
lid_len = 132;          // 顶盖长（= 盒子外廓）
lid_depth = 70;         // 顶盖深（= 盒子外廓）
lid_r = 8;              // 顶盖四角圆角（与盒子同半径）
rib_x0 = 50;            // 排线槽：|x| 从 50 到 62，必须留在盒子内腔里（|x|<63，盒壁占 63..66）
rib_x1 = 62;
rib_y0 = 8;             // 排线槽 y 8..18：**不能压到前侧 M3 螺钉头**（头 Ø5.5 在 y 1.25..6.75），
rib_d = 10;             // 留 1.25 间隙，螺钉头才有完整的承力环；y 上沿 18 距盒壁内面 21 还有 3

/* [FPC：排线朝下，穿立板到背面（2026-11-26 追加）] */
fpc_down = 0;           // 1 = 板转 90°：21 孔距横放、排线座朝底板；立板下方开斜槽把排线引到背面
rib_w = 16;             // 过线槽宽：实测排线 13 宽，16 两边各留 1.5。再宽会顶到两侧加强筋（筋内面 cx±9.5，上限约 19）；别低于 15
rib_h = 3.5;            // 过线槽高（排线 0.3 厚，留足余量好穿）
rib_zf = 10.5 + raise_z; // 前口下沿：随镜头/PCB 上移；上沿仍对齐板下沿
rib_zb = 8.0 + raise_z;  // 后口下沿：随镜头上移（整体抬高，不再贴着底板顶面）
rib_y = 0.25;           // 槽口在前后端面外各多切 0.25，保证切穿（不留薄膜）
lip_r = 1.4;            // 前口上下沿、后口上沿各倒 R1.4 圆角（防刮排线）

$fn = 32;

// lid 与 stack 都要风扇立柱和 4 个 M3 孔，统一用这个开关
stack_eff = (stack == 1 || lid == 1) ? 1 : 0;
lid_cy = -11;           // 顶盖中心 Y：相机底板本来就在 y -30..8，中心就在 -11，放大时不挪动相机

// 排线朝下时板转 90°：21 那组孔距横放、13.25 那组竖放（孔位跟着板走，立柱/螺母槽一起转）
hd_x = (fpc_down == 1) ? hole_dy : hole_dx;
hd_z = (fpc_down == 1) ? hole_dx : hole_dy;
slot_ax = (fpc_down == 1) ? 0 : 1;   // 长圆孔的方向：默认沿 X，转板后沿 Z（13.0–13.6 的公差跟着走）
slot_az = 1 - slot_ax;
// 转板后孔位横移到 cx±10.5，螺母槽（半径 2.485）会伸到 cx±13，正好顶到侧筋；
// 所以把 fpc_down 的加强筋压低到 z<=15，让开两个螺母槽（最低的槽下沿在 16.89）也避开过线槽。
gusset_top = (fpc_down == 1) ? 15 + raise_z : lens_z;

// 立板中心 = PCB 中心；镜头中心相对 PCB 中心偏移 lens_dx/lens_dz。
plate_spacing = baseline - 2 * lens_dx;
base_len = plate_spacing + plate_w + 2 * base_margin;
base_len_eff = (chassis_mount == 1) ? chassis_mount_len : base_len;
base_y0 = -base_depth + 8;   // 底板后缘 Y=-30（前缘 Y=+8，深 38 不变）
plate_z0 = base_t - 2;  // 与底板重叠 2mm，保证 union 后不脱开
plate_z1 = plate_z0 + plate_h;
board_cz = lens_z - lens_dz;
hole_y = standoff_h;    // 通孔起点：立柱顶面 == PCB 背面
nut_d = nut_af / cos(30);  // OpenSCAD 的 $fn=6 圆柱直径是**对角**，所以由对边换算
screw_clear_d = 2.4;    // M2 过孔（ISO 273 中等间隙），开在立板里
boss_bore_d = 2.8;      // 立柱内的圆孔：比过孔大 0.4，让螺钉歪一点也穿得过；PCB 面仍是完整支撑环
tee_apex = sqrt(2) * screw_clear_d / 2;  // 泪滴顶点离孔心高度：切线正好 45°

// IMU 平放托盘几何（仅 imu_mount=1 时使用）
imu_flat_z0 = base_t + imu_flat_rail_h;       // 板底面 z
imu_flat_z1 = imu_flat_z0 + imu_t;            // 板上表面 z（小压板坐落面）
imu_flat_bx = imu_h / 2;                      // 板 X 半长（旋转后长边 15.34 沿 X）
imu_flat_by = imu_w / 2;                      // 板 Y 半宽（旋转后短边 15.14 沿 Y）
imu_flat_x_in = imu_flat_bx + imu_side_clear;
imu_flat_y_in = imu_flat_by + imu_side_clear;
imu_flat_x_out = imu_flat_x_in + imu_wall_t;
imu_flat_y_out = imu_flat_y_in + imu_wall_t;
imu_support_y0 = imu_flat_by - imu_lip;       // 支撑条内侧边（沿 Y 托板边；旋转后板边在 y=±7.57）
imu_support_y1 = imu_flat_y_out;
imu_pin_tail_protrude = imu_pin_tail_len - imu_t; // 短针穿板后伸出板底（≈2.0）
imu_pin_block_top_z = imu_flat_z0 - imu_pin_block_clear; // 定位台顶 z（≈9.9）
imu_pin_block_y_in = imu_pin_row_x - 1.7;     // 定位台内侧边 y=±3.3（孔壁约0.8）
imu_pin_block_y_out = imu_support_y0 + 0.2;   // 定位台外侧边 y=±6.77（与支撑条搭接）
imu_pin_block_x_half = imu_flat_x_in + 0.1;   // 定位台 X 半长（与左右立壁搭接）

// 一颗螺丝的孔：默认机牙通孔 + 背面六角螺母槽（沿 X 做成 1.6mm 长圆孔，容忍 13.0–13.6 孔距）
module screw_hole(x, z) {
    if (screw_mode == 0) {
        hull() {
            for (o = [-pilot_slot / 2, pilot_slot / 2])
                translate([x + o * slot_ax, hole_y, z + o * slot_az])
                    rotate([90, 0, 0])
                        cylinder(h = standoff_h + pilot_into, d = pilot_d);
        }
    } else {
        // 立柱内：Ø2.8 圆孔——PCB 面留完整的 Ø6.5 支撑环，螺钉头压板时板不会陷进长圆孔里
        translate([x, 0, z])
            rotate([-90, 0, 0])
                cylinder(h = standoff_h + 0.05, d = boss_bore_d);
        // 立板内：Ø2.4 长圆孔（只在立板里开，吃 13.0–13.6 孔距公差），顶部 45° 泪滴
        hull() {
            for (o = [-pilot_slot / 2, pilot_slot / 2])
                translate([x + o * slot_ax, -plate_t - 1, z + o * slot_az])
                    rotate([-90, 0, 0])
                        cylinder(h = plate_t + 1.05, d = screw_clear_d);
            if (nut_bridge == 1)
                translate([x, -plate_t - 1, z + tee_apex - 0.005])
                    cube([0.01, plate_t + 1.05, 0.01]);
        }
        // 六角螺母槽：从立板背面挖，深 nut_h（$fn=6 → 平顶朝上，正好贴床方向）
        translate([x, -plate_t, z])
            rotate([-90, 0, 0])
                cylinder(h = nut_h + 0.05, d = nut_d, $fn = 6);
    }
}

module plate(cx) {
    difference() {
        union() {
            // 立板
            translate([cx - plate_w / 2, -plate_t, plate_z0])
                cube([plate_w, plate_t, plate_h]);

            // 四个镜头立柱：把 PCB 抬过立板里的长圆孔，顶面那圈环整圈压住板
            for (sx = [-1, 1], sz = [-1, 1])
                translate([cx + sx * hd_x / 2, 0, board_cz + sz * hd_z / 2])
                    rotate([-90, 0, 0])
                        cylinder(h = standoff_h, d = boss_d);
        }

        // 四颗 M2 螺丝孔：孔位就在立柱中心
        for (sx = [-1, 1], sz = [-1, 1])
            screw_hole(cx + sx * hd_x / 2, board_cz + sz * hd_z / 2);

    }
}

module gusset(cx, side) {
    // 三角筋：底板 -> 立板背面。放在两侧，给中间让路。
    gx = cx + side * (plate_w / 2 - 5);
    hull() {
        translate([gx - 2.5, -plate_t, plate_z0]) cube([5, plate_t, 1]);
        translate([gx - 2.5, -plate_t - 14, plate_z0]) cube([5, 1, 1]);
        translate([gx - 2.5, -plate_t, gusset_top]) cube([5, 1, 1]);
    }
}

// 平放 IMU 托盘：固定传感器部分整体旋转 90°（模块长边沿 X，两螺钉在
// x=±9.75, y=imu_flat_cy，连线沿 X 与两相机连线平行）；四周围壁定位 +
// 前后两条支撑条托住板边（y=±6.57..8.87）；元件面朝下（板下净空 3.0），
// 空面朝上，排针两排位于 y=imu_flat_cy±5、针朝上；左右各一个凸台，给底部 M2 螺钉让孔。
module imu_flat_tray() {
    // 四周立壁，与底板重叠 0.2mm 保证布尔实体
    for (sx = [-1, 1])
        translate([sx == 1 ? imu_flat_x_in : -imu_flat_x_out,
                   imu_flat_cy - imu_flat_y_out, base_t - 0.2])
            cube([imu_wall_t, 2 * imu_flat_y_out, imu_flat_z1 - (base_t - 0.2)]);
    for (sy = [-1, 1])
        translate([-imu_flat_x_out,
                   sy == 1 ? imu_flat_cy + imu_flat_y_in : imu_flat_cy - imu_flat_y_out,
                   base_t - 0.2])
            cube([2 * imu_flat_x_out, imu_wall_t, imu_flat_z1 - (base_t - 0.2)]);

    // 前后支撑条：只托板边（y = ±(6.37..7.57)，托边1.2），中间空出让元件/焊点朝下
    for (sy = [-1, 1]) {
        y0 = sy == 1 ? imu_flat_cy + imu_support_y0 : imu_flat_cy - imu_support_y1;
        y1 = sy == 1 ? imu_flat_cy + imu_support_y1 : imu_flat_cy - imu_support_y0;
        translate([-imu_flat_bx, y0, base_t - 0.2])
            cube([2 * imu_flat_bx, y1 - y0, imu_flat_rail_h + 0.2]);
    }

    // 排针短针定位/让位台：贴住左右立壁与前后支撑条，顶面 z=9.9（板底下方 1.1）；
    // 12 个 Ø2.0 盲孔深 4.0（z=5.9..9.9）接收伸出板底约 2.0mm 的短针，兼作 PCB 定位/防转。
    // 排针长端 6mm + 塑胶朝上，托盘上方开放、无遮挡。
    for (sy = [-1, 1]) {
        y0 = sy == 1 ? imu_flat_cy + imu_pin_block_y_in : imu_flat_cy - imu_pin_block_y_out;
        y1 = sy == 1 ? imu_flat_cy + imu_pin_block_y_out : imu_flat_cy - imu_pin_block_y_in;
        translate([-imu_pin_block_x_half, y0, base_t - 0.2])
            cube([2 * imu_pin_block_x_half, y1 - y0, imu_pin_block_top_z - (base_t - 0.2)]);
    }

    // 左右螺钉凸台：内缘从立壁内面 8.07 才开始，不侵入板边/元件区域；
    // 外缘到 ±11.35，凸台顶 z=12.2，承托小压板两端并容纳底部螺钉过孔。
    for (sx = [-1, 1])
        translate([sx == 1 ? imu_flat_x_in : -imu_lug_x_out,
                   imu_flat_cy - imu_lug_w / 2,
                   base_t - 0.2])
            cube([imu_lug_x_out - imu_flat_x_in, imu_lug_w,
                  imu_flat_z1 - (base_t - 0.2)]);
}

// 单独打印的小压板（平放打印）：6.4 x 24.6 x 3.0 mm，放在两排排针之间，
// 压住板中央空面；两端各有一个贯通螺钉孔 + 从顶面进入的 M2 六角螺母槽。
module imu_bar_plate() {
    difference() {
        translate([-imu_bar_w / 2, -imu_bar_len / 2, 0])
            cube([imu_bar_w, imu_bar_len, imu_bar_t]);
        for (sy = [-1, 1])
            translate([0, sy * imu_bar_screw_y, -0.1])
                cylinder(h = imu_bar_t + 0.2, d = imu_screw_d, $fn = 24);
        for (sy = [-1, 1])
            translate([0, sy * imu_bar_screw_y, imu_bar_t - imu_nut_depth])
                cylinder(h = imu_nut_depth + 0.1, d = imu_nut_af / cos(30), $fn = 6);
    }
}

// 孔周加强耳：8 个 M3 垫片沉头孔（沉台 Ø7.4）在孔心距前/后缘仅 4.0 mm 的底板上，
// 原地开沉台会把边切穿、只剩 0.3 mm 薄壁；故每个孔周围加 Ø11.2 圆耳（与底板同厚，
// 前/后各凸出 1.6 mm，最大外形 128×41.2），沉台外壁 1.9 mm；圆耳落在车底板轮廓内。
module chassis_mount_pads() {
    if (chassis_mount == 1)
        for (sx = [-1, 1], hx = [chassis_hole_x_out, chassis_hole_x_in])
            for (hy = [chassis_hole_y_front, chassis_hole_y_front - chassis_hole_row_dy])
                translate([sx * hx, hy, 0])
                    cylinder(h = base_t, d = chassis_pad_d, $fn = 48);
}

// 底板：普通版 130×38；车架版收窄到 128 并在前角做 3×3 倒角；顶盖版另算
module chassis_base() {
    difference() {
        union() {
            translate([-base_len_eff / 2, base_y0, 0])
                cube([base_len_eff, base_depth, base_t]);
            chassis_mount_pads();
        }
        if (chassis_mount == 1)
            for (sx = [-1, 1])
                translate([0, 0, -0.1])
                    linear_extrude(height = base_t + 0.2)
                        polygon(points = [
                            [sx * (base_len_eff / 2 - chassis_edge_chamfer), base_y0 + base_depth],
                            [sx * base_len_eff / 2, base_y0 + base_depth],
                            [sx * base_len_eff / 2, base_y0 + base_depth - chassis_edge_chamfer]
                        ]);
    }
}

module body() {
    union() {
        // 底板：普通版 130x38；顶盖版放大到 132x70 圆角板，四角与盒子同半径
        if (lid == 1)
            hull()
                for (sx = [-1, 1], sy = [-1, 1])
                    translate([sx * (lid_len / 2 - lid_r), lid_cy + sy * (lid_depth / 2 - lid_r), 0])
                        cylinder(h = base_t, r = lid_r);
        else
            chassis_base();

        // 两片立板
        plate(-plate_spacing / 2);
        plate( plate_spacing / 2);

        // 加强筋
        for (sx = [-1, 1]) {
            gusset(-plate_spacing / 2, sx);
            gusset( plate_spacing / 2, sx);
        }

        // 平放 IMU 托盘（imu_mount=1）
        if (imu_mount == 1) imu_flat_tray();

        // 叠装/顶盖版：底面往下伸 4 根风扇立柱，给 40x40x20 风扇留进风缝
        if (stack_eff == 1)
            for (fx = [-1, 1], fy = [-1, 1])
                translate([fan_cx + fx * fan_hole / 2, fan_cy + fy * fan_hole / 2, -fan_boss_h])
                    cylinder(h = fan_boss_h + 0.05, d = fan_boss_d);
    }
}

module mount_all() {
difference() {
    body();

    // 车架版（chassis_mount=1）：8 个 M3 垫片沉头孔，对准 128×195 小车底板的 24×30 孔组
    // （前组 y=20.4/50.4 或后组 y=142.3/172.3；x=12/36/92/116；见 README 与车架安装图）。
    // 通孔 Ø3.6 过 M3 螺杆；顶面垫片沉台 Ø7.4×1.6（螺丝头侧），底面全平（v6.3.3 取消底槽，避免无支撑悬空）；
    // 中间余板厚 6.4；沉台坐在加强耳 Ø11.2 内，外壁 1.9 mm。
    // 适配 M3 六角母-母 22 mm 螺柱：上 M3×14（入柱约 6.7–7.1；内螺纹浅改 M3×12 约 4.7–5.1）、下 M3×8（M3×5 仅车底板≤2 mm）；也可直接穿车底板 + 螺母（M3×14，车底板厚≤3 mm 且螺母下不加垫片）。
    // 其余旧三脚架槽/六角槽/前侧孔保持删除。
    if (chassis_mount == 1)
        for (sx = [-1, 1], hx = [chassis_hole_x_out, chassis_hole_x_in])
            for (hy = [chassis_hole_y_front, chassis_hole_y_front - chassis_hole_row_dy]) {
                translate([sx * hx, hy, -0.1])
                    cylinder(h = base_t + 0.2, d = chassis_hole_d, $fn = 32);
                translate([sx * hx, hy, base_t - chassis_washer_depth])
                    cylinder(h = chassis_washer_depth + 0.1, d = chassis_washer_d, $fn = 48);
                if (chassis_washer_depth_bottom > 0)
                    translate([sx * hx, hy, -0.1])
                        cylinder(h = chassis_washer_depth_bottom + 0.1, d = chassis_washer_d, $fn = 48);
            }

    if (stack_eff == 1) {
        // 后侧两个 M3 立柱孔（叠装时 M3x55 从这里穿下去，进托盘的螺母）
        for (sx = [-1, 1])
                translate([sx * (base_len_eff / 2 - 6), stack_y2, -fan_boss_h - 0.1])
                cylinder(h = base_t + fan_boss_h + 0.2, d = m3_clear_d, center = false);

        for (fx = [-1, 1], fy = [-1, 1]) {
            x = fan_cx + fx * fan_hole / 2;
            y = fan_cy + fy * fan_hole / 2;
            // 风扇立柱内的过孔
            translate([x, y, -fan_boss_h - 0.1])
                cylinder(h = fan_boss_h + 0.2, d = m3_clear_d, center = false);
            // 风扇螺母槽：开在底板底面，螺母从下面推上去，靠槽顶受力（M3 螺母厚 2.4）
            translate([x, y, -0.1])
                cylinder(h = m3_nut_h + 0.1, d = m3_nut_af / cos(30), center = false, $fn = 6);
            // 槽顶以上的过孔（螺钉尖端藏在这里，不到顶面）
            translate([x, y, m3_nut_h])
                cylinder(h = base_t - m3_nut_h + 0.1, d = m3_clear_d, center = false);
        }
    }

    // 顶盖版：两条排线槽。相机模组的 FPC 座在板的外侧竖边、排线朝外走，
    // 从 PCB 下沿垂到顶盖上表面、直接落进这两条槽进盒子，绕开立柱与加强筋。
    if (lid == 1)
        for (sx = [-1, 1])
            translate([sx == 1 ? rib_x0 : -rib_x1, rib_y0, -0.1])
                cube([rib_x1 - rib_x0, rib_d, base_t + 0.2]);

    // 排线朝下版：每块立板下方一条前高后低的斜槽，
    // 排线从板上排线座朝下走 -> 折进前口(14.5..18，旧版10.5..14整体+4) -> 从背面 12..15.5 出来往后走。
    // 斜槽顶面是 23° 左右的斜坡，FDM 不用支撑；下沿与底板顶面平齐，不割底板。
    if (fpc_down == 1)
        for (cx = [-plate_spacing / 2, plate_spacing / 2])
            hull() {
                translate([cx - rib_w / 2, rib_y, rib_zf])
                    cube([rib_w, 0.02, rib_h]);
                translate([cx - rib_w / 2, -plate_t - rib_y, rib_zb])
                    cube([rib_w, 0.02, rib_h]);
            }

    // IMU 平放托盘：左右凸台的 M2 通孔 + 底板底部沉头孔（螺钉由底部装入，x=±9.75）
    if (imu_mount == 1) {
        for (sx = [-1, 1]) {
            translate([sx * imu_bar_screw_y, imu_flat_cy, -0.1])
                cylinder(h = imu_flat_z1 + 0.2, d = imu_screw_d, $fn = 24);
            translate([sx * imu_bar_screw_y, imu_flat_cy, -0.1])
                cylinder(h = imu_head_cb + 0.1, d = imu_head_d, $fn = 24);
        }
        // 排针短针定位盲孔：y=cy±5 两排，每排 6 个（x=±1.27/±3.81/±6.35），Ø2.0 深 4.0；孔底 z=5.9 仍在底板内
        for (sy = [-1, 1])
            for (j = [-2.5, -1.5, -0.5, 0.5, 1.5, 2.5])
                translate([j * 2.54,
                           imu_flat_cy + sy * imu_pin_row_x,
                           imu_pin_block_top_z - imu_pin_hole_depth])
                    cylinder(h = imu_pin_hole_depth + 0.2, d = imu_pin_hole_d, $fn = 24);
    }

    // 口沿倒圆：前后口的锐边各倒 R1.4，排线抽插时不会被刃口刮出白痕。
    // 只切"边"，切不到加强筋（筋内面 cx±9.5，这里只到 cx±9.1）也切不到底板（最低 9.1 > 8）。
    if (fpc_down == 1)
        for (cx = [-plate_spacing / 2, plate_spacing / 2])
            for (e = [[rib_y, rib_zf],
                      [rib_y, rib_zf + rib_h],
                      [-plate_t - rib_y, rib_zb + rib_h]])
                hull() {
                    translate([cx - rib_w / 2 - 0.1, e[0], e[1]])
                        rotate([0, 90, 0]) cylinder(h = 0.02, r = lip_r, $fn = 24);
                    translate([cx + rib_w / 2 + 0.1, e[0], e[1]])
                        rotate([0, 90, 0]) cylinder(h = 0.02, r = lip_r, $fn = 24);
                }
}
}

// 叠装版的零件要底面朝下打印：立柱在 -fan_boss_h..0，整体抬到 0 以上再导出
if (imu_mount == 1 && imu_part == 1) {
    imu_bar_plate();
} else if (imu_mount == 1 && imu_part == 2) {
    translate([0, 0, stack_eff == 1 ? fan_boss_h : 0]) mount_all();
    translate([0, imu_flat_cy, imu_flat_z1]) rotate([0, 0, 90]) imu_bar_plate();
} else {
    translate([0, 0, stack_eff == 1 ? fan_boss_h : 0]) mount_all();
}

echo(str("baseline = ", baseline, " mm, plate spacing = ", plate_spacing, " mm"));
if (lid == 1)
    echo(str("顶盖版：底板 ", lid_len, " x ", lid_depth, " mm（与盒子外廓一致），排线槽 2 条 ", rib_x1 - rib_x0, " x ", rib_d, "，风扇中心 x=", fan_cx));
if (fpc_down == 1 && lid == 1)
    echo("警告：fpc_down 与 lid 不要同时开——顶盖版的两条排线槽是按「排线朝左右两侧」挖的");
if (fpc_down == 1)
    echo(str("排线朝下版：板转 90°，孔距 ", hd_x, " x ", hd_z, "（横 x 竖），过线斜槽 ",
             rib_w, " x ", rib_h, "，前口 ", rib_zf, "..", rib_zf + rib_h, "，后口 ", rib_zb, "..", rib_zb + rib_h,
             "，口沿 R", lip_r));
if (imu_mount == 1)
    echo(str("IMU 平放托盘版（元件朝下/排针朝上，固定部分旋转90°）：板 X=", imu_h, " Y=", imu_w, " Z=", imu_t,
             "，中心 y=", imu_flat_cy, "，板底 z=", imu_flat_z0, "，板顶 z=", imu_flat_z1,
             "，小压板 ", imu_bar_w, "x", imu_bar_len, "x", imu_bar_t,
             "，2×M2x10 底部装入+顶部螺母槽，螺钉 x=±", imu_bar_screw_y, " y=", imu_flat_cy,
             "（两螺钉连线沿X，与相机基线平行），排针两排 y=cy±", imu_pin_row_x,
             "，镜头中心 z=", lens_z, "（上移 ", raise_z, "）"));
if (imu_mount == 1)
    echo(str("IMU 排针：长端 ", imu_pin_long_len, "mm 朝上；短端 ", imu_pin_tail_len,
             "mm，穿板后伸出板底 ", imu_pin_tail_protrude, "mm；定位台顶 z=", imu_pin_block_top_z,
             "（板底下方 ", imu_pin_block_clear, "），盲孔 Ø", imu_pin_hole_d,
             " 深 ", imu_pin_hole_depth, "，孔底 z=", imu_pin_block_top_z - imu_pin_hole_depth,
             "；短针伸入约 ", imu_pin_tail_protrude - imu_pin_block_clear, "mm，孔底到短针尖余量 ", (imu_flat_z0 - imu_pin_tail_protrude) - (imu_pin_block_top_z - imu_pin_hole_depth), "mm；12 孔兼作 PCB 定位"));
if (imu_mount == 1 && fpc_down == 0)
    echo("提示：imu_mount=1 配合 fpc_down=1 才是完整新版本（抬高镜头+排线槽+IMU 卡夹）");
if (chassis_mount == 1)
    echo(str("车架版：底板 ", base_len_eff, " × ", base_depth, " × ", base_t,
             "（+8×Ø", chassis_pad_d, " 加强耳，最大外形 ", base_len_eff, "×", base_depth + chassis_pad_d - 8, "）；",
             "8×M3 通孔 Ø", chassis_hole_d, " + 顶面垫片沉台 Ø", chassis_washer_d, "×深", chassis_washer_depth,
             "（底面全平；底槽深 ", chassis_washer_depth_bottom, "；中间余板厚 ", base_t - chassis_washer_depth - chassis_washer_depth_bottom,
             "；沉台外壁 ", (chassis_pad_d - chassis_washer_d) / 2, "）；X=±", chassis_hole_x_out, "/±", chassis_hole_x_in,
             "，Y=+", chassis_hole_y_front, "/", chassis_hole_y_front - chassis_hole_row_dy,
             "（底板本地；前排距前缘 ", 8 - chassis_hole_y_front, "，后排距后缘 ",
             (chassis_hole_y_front - chassis_hole_row_dy) - base_y0,
             "）；对准 128×195 车底板 24×30 孔组：前组 y=20.4/50.4 或后组 y=142.3/172.3，x=12/36/92/116；",
             "适配 M3 六角母-母 22mm 螺柱（上 M3×14+垫片；下 M3×5 需车底板≤2mm，否则 M3×8）或直接穿车底板+螺母；垫片实测 OD≈7.0/ID≈4.0/厚<1mm"));
if (chassis_mount == 1 && lid == 1)
    echo("警告：chassis_mount 与 lid 同时开会把 8 个 M3 孔也开到顶盖上，一般不要同时用");
echo(str("PCB 架空 ", standoff_h, " mm，M2 ", screw_mode == 0 ? "自攻×8" : str("机牙×8 + 六角螺母×8（对边 ", nut_af, "，深 ", nut_h, "）"), "，孔距 ", hole_dx, "x", hole_dy));
// 打印方向：底板贴床，立板朝上；螺母槽开口朝后（-Y），默认配置无需支撑。
// v6.3.3 底面全平（取消 v6.3.2 的 0.4mm 底槽/短桥，首层整面贴床）；顶面 Ø7.4×1.6 沉台开口朝上自支撑；
// 其余深孔/槽（FPC 斜槽、IMU 盲孔等）均为自支撑或小跨距；切片器若提示悬垂，仅局部加支撑，不要全支撑。
// 材料：PETG 优于 PLA（抗蠕变、刚性更好）；不要用柔性材料。
