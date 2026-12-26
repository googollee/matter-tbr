// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Googol Lee
//
// 外壳：前壳、后壳、按钮小柱。用 OpenSCAD 生成：
//   openscad -D 'part="front"' -o front.stl -o front.3mf enclosure.scad
// part 取 "front"、"back"、"button"（打印方向），或 "assembly"（装配位置）、"exploded"（爆炸图）、"groove"（板角的角托）用于预览。
//
// 坐标系：开发板 ESP Thread BR 的 STEP 坐标，单位 mm。原点在板子左下角，x 向右（USB 在右），
// y 向上（H2 在上，S3 在下），z 向上，z=0 是 STEP 里元件的基准面，PCB 顶面在 z=0.3。
// 前后壳、小柱先按这个坐标建，打印方向的模块再翻转。

part = "assembly";

$fn = 64;

// ---------------------------------------------------------------- 开发板（来自 STEP 模型）
PCB_TOP = 0.3;                      // PCB 顶面
PCB_T = 1.6;                        // 板厚（实测约 1.6）
PCB_BOT = PCB_TOP - PCB_T;          // -1.3
PIN_TAIL = -2.47;                   // J4 排针背面针尾
ANT_Y = [-6.28, 56.36];             // 两个模组的板载天线伸出的 y 范围（S3 在下，H2 在上）
USB_X_MAX = 51.41;                  // USB 口超出 PCB 的右端
USB2_Y = 14.0;                      // USB2（S3 口）开口的中心
USB_Z = 1.5;                        // USB 口中心高度，也是分型面
BOOT_XY = [38.0, 3.0];              // S3 的 BOOT 键
RST_XY = [47.0, 3.0];               // S3 的 RESET 键
SW_TOP = 3.12;                      // 轻触开关顶面

// ---------------------------------------------------------------- 插板和屏幕
PLUG_BOT = 11.1;                    // 插板 PCB 底面：J4 排针座顶面 2.61 + J1 排母 8.5
PLUG_T = 1.6;
PLUG_TOP = PLUG_BOT + PLUG_T;       // 12.7
PLUG_X = [0.0, 48.5];               // 插板在开发板坐标里的范围（由 board/gen_board.py 换算）
PLUG_Y = [7.0, 47.0];
SCREEN_T = 0.8;                     // 屏幕总厚度（含胶），实测
SCREEN_TOP = PLUG_TOP + SCREEN_T;   // 13.5
SCREEN_FPC_X = 46.0;                // 屏幕外形的 FPC 一侧
SCREEN_W = 37.32;
SCREEN_Y = [11.1, 42.9];            // 屏幕外形的 y 范围
AA_CENTER = [24.58, 27.0];          // 屏幕显示区中心（27×27）

// ---------------------------------------------------------------- 外壳参数
WALL = 1.6;
CLR = 7.0;                          // 左侧装配间隙：插板先靠左放进来，再向右平移让开角托，要比角托直角边多 1 mm
SEAM = USB_Z;                       // 分型面
FLOOR_T = 1.6;
FLOOR_TOP = PIN_TAIL - 0.5;         // 内腔底面：留出针尾间隙
FLOOR_BOT = FLOOR_TOP - FLOOR_T;
PLATE_T = 1.6;
SCREEN_GAP = 0.3;                   // 屏幕顶面到面板内侧的间隙
PLATE_U = SCREEN_TOP + SCREEN_GAP;  // 前壳面板内侧
TOP = PLATE_U + PLATE_T;            // 前壳面板外侧

XI = [-CLR, USB_X_MAX + 0.5];       // 内腔 x、y 范围
YI = [ANT_Y[0] - 0.7, ANT_Y[1] + 0.7];
XO = [XI[0] - WALL, XI[1] + WALL];
YO = [YI[0] - WALL, YI[1] + WALL];

LAP_T = 0.7;                        // 前后壳的搭接舌：厚、高、间隙
LAP_H = 2.0;
LAP_CLR = 0.2;

WIN = 28.4;                         // 屏幕窗口
USB_OPEN_W = 13.0;                  // USB 口开口：y 向宽
USB_OPEN_Z = [-2.0, 5.0];           // USB 口开口：z 范围
BTN_HOLE_D = 5.4;                   // 面板孔
BTN_CAP_D = 5.0;
BTN_FLANGE_D = 7.0;
BTN_STEM_D = 3.0;
BTN_FLANGE_T = 1.0;
BTN_SLEEVE_L = 8.0;                 // 面板内侧的导向套管长度，帽穿过面板和套管，被导向的长度是面板厚加套管长
BTN_SLEEVE_D = 7.4;                 // 套管外径，壁厚 1.0
BTN_PROUD = 1.0;                    // 帽顶凸出面板外表面的高度
BTN_SEAT_H = 0.4;                   // 套管下端的 45° 锥形座的深度，法兰的锥面坐在里面
BTN_ZF = PLATE_U - BTN_SLEEVE_L;    // 套管下端面，法兰的锥面卡在这里
BTN_TIP_GAP = 0.3;
TEXT_SIZE = 2.4;                    // 字高
TEXT_DEPTH = 0.4;                   // 阴刻深度
TEXT_FONT = "Liberation Sans:style=Bold";

PAD_FRONT_GAP = 0.3;                // 凸台底面高出插板顶面的间隙，和屏幕顶面到面板的间隙一致
PADS_FRONT = [[0.6, 2.3, 7.2, 11.2], [0.6, 2.3, 42.8, 46.8]];   // J1 侧压在插板上方的小凸台 [x0,x1,y0,y1]
// J2 侧压在插板上方的小凸台：从角托的墙向板内伸出，压在屏幕外面的两个板角（屏幕 y 范围是 11.1～42.9）的裸板上方
PADS_FRONT_J2 = [[44.0, 48.8, 6.7, 10.6], [44.0, 48.8, 43.4, 47.3]];

// 前后壳的 M2 自攻螺丝柱：位于 PCB 范围外、天线净空外的空地
SCREW_POS = [[2.6, -4.2], [49.3, -4.2], [49.3, 54.5], [22.0, 54.5]];
POST_D = 5.0;
PILOT_D = 1.7;
THRU_D = 2.4;
PILOT_DEPTH = 8.0;                  // 螺丝为 M2×12：穿过后壳约 6.1 mm，旋入前壳立柱约 6 mm
CSK_D = 4.0;                        // 沉头：M2 沉头螺丝头径 3.8
CSK_H = 0.9;

// 后壳托住开发板：底面小凸台和横向限位块 [x0,x1,y0,y1]
PADS_BACK = [[0.3, 2.1, 0.5, 6.0], [0.3, 2.1, 44.0, 50.0], [49.0, 50.8, 0.5, 6.0],
             [28.0, 32.0, 0.5, 6.0], [30.0, 34.0, 44.0, 50.0]];
PAD_GAP = 0.2;                      // 凸台顶面低于 PCB 底面
// 压柱正下方的凸台：顶面贴着 PCB 底面，和压柱把板边夹住。位置见 HOLD_*
CLAMP_PADS = [[6.95, 8.05, 0.8, 6.0], [49.4, 50.8, 21.0, 26.0], [49.4, 50.8, 43.0, 50.0]];

// 前壳压住开发板的三根压柱，柱端落在 PCB 顶面的裸板上，位置按 STEP 核对过：
//   J：J4 排针座（到 x=6.56）和 S3 模组（本体从 x=8.7）之间的窄缝；柱端以上 4.2 mm 起向 +x 加宽，越过 S3 屏蔽罩（顶面 z=3.43）
//   F：两个 USB 口之间的右缘裸板
//   H：右上角的右缘裸板，上端并入高位角托的墙
// 压柱都在插板范围之外，离插板至少 0.85 mm。
HOLD_TIP = PCB_TOP;                 // 柱端高度；试装后按实物调，压不紧就把它调低
HOLD_J = [6.95, 8.05, 0.8, 6.0];    // [x0,x1,y0,y1]
HOLD_J_WIDE_X1 = 12.0;              // 加宽处的右端
HOLD_J_FLARE_Z = 4.2;               // 加宽开始的高度：屏蔽罩顶面上方留 0.77 mm
HOLD_F = [49.4, 51.9, 21.0, 26.0];  // x1 取到前壳内壁，和侧壁连成一体
HOLD_H = [49.4, 51.9, 43.0, 50.0];
STOPS = [[31, 35, -2.3, -0.3], [38, 42, -2.3, -0.3], [31, 35, 51.3, 53.3], [38, 42, 51.3, 53.3],
         [-1.3, -0.3, 20.0, 26.0], [-1.3, -0.3, 36.0, 40.0],                   // 左侧
         [51.3, XI[1] + 0.1, 20.0, 26.0], [51.3, XI[1] + 0.1, 40.0, 48.0]];    // 右侧，贴内壁，避开 USB 口

// ---------------------------------------------------------------- 基本形状
module box(x0, x1, y0, y1, z0, z1) {
    translate([x0, y0, z0]) cube([x1 - x0, y1 - y0, z1 - z0]);
}

module cyl(cx, cy, z0, z1, d) {
    translate([cx, cy, z0]) cylinder(h = z1 - z0, d = d);
}

// xz 平面上的多边形，沿 y 拉伸成 [y0, y1]
module wedge_y(pts, y0, y1) {
    translate([0, y1, 0]) rotate([90, 0, 0]) linear_extrude(y1 - y0) polygon(pts);
}

module usb_opening() {
    box(XI[1] - 0.2, XO[1] + 0.2, USB2_Y - USB_OPEN_W / 2, USB2_Y + USB_OPEN_W / 2, USB_OPEN_Z[0], USB_OPEN_Z[1]);
}

// ---------------------------------------------------------------- 压柱（前壳的一部分，单独成模块供核对用）
module hold_post_box(r) { box(r[0], r[1], r[2], r[3], HOLD_TIP, PLATE_U + 0.1); }

// J 柱：窄柱从柱端到 HOLD_J_FLARE_Z；之上按 45° 向 +x 加宽到 HOLD_J_WIDE_X1，再直上到面板。
// 面板朝下打印时越往下越窄，不悬空。
module hold_post_j() {
    r = HOLD_J;
    zw = HOLD_J_FLARE_Z + (HOLD_J_WIDE_X1 - r[1]);
    box(r[0], r[1], r[2], r[3], HOLD_TIP, HOLD_J_FLARE_Z + 0.01);
    hull() {
        box(r[0], r[1], r[2], r[3], HOLD_J_FLARE_Z, HOLD_J_FLARE_Z + 0.01);
        box(r[0], HOLD_J_WIDE_X1, r[2], r[3], zw - 0.01, zw);
    }
    box(r[0], HOLD_J_WIDE_X1, r[2], r[3], zw - 0.01, PLATE_U + 0.1);
}
module hold_post_f() { hold_post_box(HOLD_F); }
module hold_post_h() { hold_post_box(HOLD_H); }

// ---------------------------------------------------------------- 前壳
module front_shell() {
    difference() {
        union() {
            // 壳体，搭接缺口在壁的内侧一半
            difference() {
                difference() {
                    box(XO[0], XO[1], YO[0], YO[1], SEAM, TOP);
                    box(XI[0], XI[1], YI[0], YI[1], SEAM - 1, PLATE_U);
                }
                box(XI[0] - LAP_T - LAP_CLR, XI[1] + LAP_T + LAP_CLR,
                    YI[0] - LAP_T - LAP_CLR, YI[1] + LAP_T + LAP_CLR, SEAM - 1, SEAM + LAP_H + LAP_CLR);
            }
            // 螺丝立柱
            for (p = SCREW_POS) cyl(p[0], p[1], SEAM, PLATE_U + 0.1, POST_D);
            // 插板的角托，从面板垂下
            corner_support_low();
            corner_support_high();
            // 按钮的导向套管，从面板内侧垂下
            for (b = [BOOT_XY, RST_XY]) cyl(b[0], b[1], BTN_ZF, PLATE_U + 0.1, BTN_SLEEVE_D);
            // J1 侧压住插板的小凸台
            for (p = PADS_FRONT) box(p[0], p[1], p[2], p[3], PLUG_TOP + PAD_FRONT_GAP, PLATE_U + 0.1);
            // J2 侧压住插板的小凸台
            for (p = PADS_FRONT_J2) box(p[0], p[1], p[2], p[3], PLUG_TOP + PAD_FRONT_GAP, PLATE_U + 0.1);
            // 压住开发板的压柱
            hold_post_j();
            hold_post_f();
            hold_post_h();
        }
        // 按钮法兰让位：角托的墙会碰到 RST 的法兰
        for (b = [BOOT_XY, RST_XY]) cyl(b[0], b[1], BTN_ZF - BTN_FLANGE_T - 0.2, BTN_ZF, BTN_FLANGE_D + 0.4);
        // 螺丝孔
        for (p = SCREW_POS) cyl(p[0], p[1], SEAM - 0.1, SEAM + PILOT_DEPTH, PILOT_D);
        // 屏幕窗口、按钮孔
        box(AA_CENTER[0] - WIN / 2, AA_CENTER[0] + WIN / 2, AA_CENTER[1] - WIN / 2, AA_CENTER[1] + WIN / 2,
            PLATE_U - 0.1, TOP + 0.1);
        for (b = [BOOT_XY, RST_XY]) {
            cyl(b[0], b[1], BTN_ZF - 0.1, TOP + 0.1, BTN_HOLE_D);
            // 套管下端的锥形座，45°，孔径在座的上端等于面板孔
            translate([b[0], b[1], BTN_ZF - 0.1]) cylinder(h = BTN_SEAT_H + 0.1, d1 = BTN_HOLE_D + 2 * (BTN_SEAT_H + 0.1), d2 = BTN_HOLE_D);
        }
        // 文字阴刻，字朝向与开发板丝印一致（从正面看，x 向右、y 向上），放在按钮外侧
        for (t = [[BOOT_XY, "BOOT"], [RST_XY, "RST"]])
            translate([t[0][0], t[0][1] - 5.5, TOP - TEXT_DEPTH])
                linear_extrude(TEXT_DEPTH + 0.5)
                    text(t[1], size = TEXT_SIZE, font = TEXT_FONT, halign = "center", valign = "center");
        usb_opening();
    }
}

// ---------------------------------------------------------------- 后壳
// 压柱正下方的凸台，顶面贴着 PCB 底面
module clamp_pads() {
    for (p = CLAMP_PADS) box(p[0], p[1], p[2], p[3], FLOOR_TOP - 0.1, PCB_BOT);
}

module back_shell() {
    difference() {
        union() {
            difference() {
                box(XO[0], XO[1], YO[0], YO[1], FLOOR_BOT, SEAM);
                box(XI[0], XI[1], YI[0], YI[1], FLOOR_TOP, SEAM + 1);
            }
            // 搭接舌
            difference() {
                box(XI[0] - LAP_T, XI[1] + LAP_T, YI[0] - LAP_T, YI[1] + LAP_T, SEAM - 0.1, SEAM + LAP_H);
                box(XI[0], XI[1], YI[0], YI[1], SEAM - 1, SEAM + LAP_H + 1);
            }
            // 托住开发板的小凸台和横向限位块
            for (p = PADS_BACK) box(p[0], p[1], p[2], p[3], FLOOR_TOP - 0.1, PCB_BOT - PAD_GAP);
            for (p = STOPS) box(p[0], p[1], p[2], p[3], FLOOR_TOP - 0.1, PCB_BOT + 1.0);
            clamp_pads();
            // 螺丝柱
            for (p = SCREW_POS) cyl(p[0], p[1], FLOOR_TOP - 0.1, SEAM, POST_D);
        }
        // 螺丝通孔和沉头
        for (p = SCREW_POS) {
            cyl(p[0], p[1], FLOOR_BOT - 0.1, SEAM + LAP_H + 0.1, THRU_D);
            translate([p[0], p[1], FLOOR_BOT - 0.001]) cylinder(h = CSK_H, d1 = CSK_D, d2 = THRU_D);
        }
        usb_opening();
    }
}

// ---------------------------------------------------------------- 按钮小柱（以按钮中心为原点，装配高度）
// 帽穿过面板孔和面板内侧的导向套管，法兰在套管下端挡住，柱杆顶到轻触开关
// 法兰朝套管的一面是 45° 锥面：帽朝下打印时，法兰比帽宽出的部分不悬空，不需要支撑。
// 套管下端有同样 45° 的锥形座，法兰的锥面坐在座里，面接触；锥面从帽的直径开始，向上伸进孔里一小段。
module button() {
    tip = SW_TOP + BTN_TIP_GAP;
    zhigh = BTN_ZF + BTN_SEAT_H + (BTN_HOLE_D - BTN_CAP_D) / 2;   // 锥面上端，直径等于帽
    zlow = zhigh - (BTN_FLANGE_D - BTN_CAP_D) / 2;                // 锥面下端，直径等于法兰
    cyl(0, 0, BTN_ZF, TOP + BTN_PROUD, BTN_CAP_D);
    translate([0, 0, zlow]) cylinder(h = zhigh - zlow, d1 = BTN_FLANGE_D, d2 = BTN_CAP_D);
    cyl(0, 0, BTN_ZF - BTN_FLANGE_T, zlow + 0.01, BTN_FLANGE_D);
    cyl(0, 0, tip, BTN_ZF - BTN_FLANGE_T + 0.1, BTN_STEM_D);
}

// 装配位置的两根小柱
module button_boot() { translate([BOOT_XY[0], BOOT_XY[1], 0]) button(); }
module button_rst() { translate([RST_XY[0], RST_XY[1], 0]) button(); }

// ---------------------------------------------------------------- 插板和屏幕（供预览和 check_fit.py 用）
// m：每边外扩的量，模拟打印和粘贴的误差
module plugin_pcb(m = 0) {
    box(PLUG_X[0] - m, PLUG_X[1] + m, PLUG_Y[0] - m, PLUG_Y[1] + m, PLUG_BOT - m, PLUG_TOP + m);
}

module plugin_screen(m = 0) {
    box(SCREEN_FPC_X - SCREEN_W - m, SCREEN_FPC_X + m, SCREEN_Y[0] - m, SCREEN_Y[1] + m,
        PLUG_TOP - 0.01, PLUG_TOP + SCREEN_T + m);     // 顶面就是 SCREEN_TOP
}

module plugin_board(m = 0) {
    plugin_pcb(m);
    plugin_screen(m);
}

module j1_socket() {
    box(1.7, 6.4, 19.0, 34.0, 2.61, PLUG_BOT);       // 排母的粗略外形
}

// 插板装入前壳时的姿态：绕右缘中面向开口一侧翘起 phi 度（左端朝下），再平移 tx、dz
module plugin_pose(phi, tx, dz, m = 0) {
    pz = (PLUG_BOT + PLUG_TOP) / 2;
    translate([tx, 0, dz]) translate([PLUG_X[1], 0, pz]) rotate([0, -phi, 0])
        translate([-PLUG_X[1], 0, -pz]) plugin_board(m);
}

// ---------------------------------------------------------------- 开发板包络（供预览和 check_fit.py 用）
// 由开发板 STEP 模型量得：PCB，体积不小于 2.5 mm3 的 21 个元件的包围盒，J4 的排针场。
// 其余约 950 个小元件最高只到 z=1.72，不低于 z=-0.5，外壳碰不到，不收录。
// [x0, x1, y0, y1, z0, z1]，顺序按元件体积从大到小
DEV_PCB = [0.0, 51.0, 0.0, 51.0, PCB_BOT, PCB_TOP];
DEV_BOXES = [
    [1.52, 6.56, 1.38, 34.28, 0.07, 2.62],       // J4 排针座
    [8.70, 26.71, -6.28, 19.23, 0.35, 1.09],     // S3 模组（含板载天线）
    [2.93, 16.14, 39.75, 56.36, 0.35, 1.19],     // H2 模组（含板载天线）
    [43.53, 51.42, 9.52, 18.48, -0.48, 3.49],    // USB2（S3 口）
    [43.53, 51.42, 27.52, 36.48, -0.48, 3.49],   // USB1（H2 口）
    [17.96, 28.13, 39.66, 44.75, 0.30, 2.85],    // J5 排针座
    [9.80, 25.61, 0.57, 18.18, 1.12, 3.43],      // S3 屏蔽罩
    [15.54, 22.59, 3.80, 10.85, 1.12, 1.98],
    [18.78, 27.30, 40.48, 43.92, -2.24, 8.69],   // J5 排针
    [35.90, 40.10, 1.39, 4.61, 0.42, 3.13],      // S3 的 BOOT 键（SW4）
    [44.90, 49.10, 1.39, 4.61, 0.42, 3.13],      // S3 的 RESET 键（SW3）
    [26.90, 31.10, 46.90, 50.10, 0.42, 3.13],    // H2 一侧的两个按键
    [17.89, 22.10, 46.90, 50.10, 0.42, 3.13],
    [25.60, 29.11, 30.45, 36.96, 0.32, 1.93],
    [13.09, 19.30, 12.47, 17.48, 1.12, 2.74],
    [3.56, 15.52, 40.37, 50.33, 1.18, 2.79],     // H2 屏蔽罩
    [5.34, 11.01, 42.05, 47.72, 1.22, 2.08],
    [41.22, 42.78, 18.14, 21.86, 0.32, 1.59],
    [41.22, 42.78, 24.14, 27.86, 0.32, 1.59],
    [10.71, 13.22, 4.85, 8.06, 1.13, 1.84],
    [10.90, 14.77, 45.75, 49.62, 1.23, 1.94]
];
DEV_J4_PINS = [2.45, 5.64, 2.27, 33.40, -2.47, 8.66];

module dev_pcb() {
    box(DEV_PCB[0], DEV_PCB[1], DEV_PCB[2], DEV_PCB[3], DEV_PCB[4], DEV_PCB[5]);
}

module dev_parts() {
    for (b = DEV_BOXES) box(b[0], b[1], b[2], b[3], b[4], b[5]);
    box(DEV_J4_PINS[0], DEV_J4_PINS[1], DEV_J4_PINS[2], DEV_J4_PINS[3], DEV_J4_PINS[4], DEV_J4_PINS[5]);
}

module dev_board() {
    dev_pcb();
    dev_parts();
}

// 爆炸图：各组零件沿 z 轴拉开，从下到上依次是后壳、开发板、插板和屏幕、按钮小柱、前壳
EXPLODE_DZ = [-34, -12, 14, 30, 50];
module exploded() {
    color([0.58, 0.65, 0.75]) translate([0, 0, EXPLODE_DZ[0]]) back_shell();
    translate([0, 0, EXPLODE_DZ[1]]) {
        color([0.12, 0.41, 0.27]) dev_pcb();
        color([0.45, 0.46, 0.50]) dev_parts();
    }
    translate([0, 0, EXPLODE_DZ[2]]) {
        color([0.10, 0.24, 0.51]) plugin_pcb();
        color([0.92, 0.92, 0.90]) plugin_screen();
        color([0.16, 0.16, 0.18]) j1_socket();
    }
    translate([0, 0, EXPLODE_DZ[3]]) color([0.92, 0.51, 0.16]) { button_boot(); button_rst(); }
    color([0.80, 0.82, 0.84]) translate([0, 0, EXPLODE_DZ[4]]) front_shell();
}

// ---------------------------------------------------------------- 插板角托：俯视为等腰直角三角形
// 靠 USB 的两个板角各一个，只托板子，不碰屏幕。直角顶点在板角外侧，两条直角边沿着板子的两条边，是包住板边的两堵墙（竖直，不悬空）；
// 托住板底的是一块等腰直角三角形的托板，斜边在板子里面，只靠两堵墙支撑，倒置打印时是两边搭桥。
CS_LEG = 6.0;                       // 直角边长（墙长，也是托板的直角边长）
CS_GAP = 0.3;                       // 墙内侧到板边的间隙
CS_WALL = 1.2;                      // 墙厚
CS_LEDGE_T = 1.0;                   // 托板厚
CS_LEDGE_TOP = PLUG_BOT;            // 托板上表面：直接托住板底，不留间隙，板装好后不晃

// 靠 y 小的那个板角（板角在 (PLUG_X[1], PLUG_Y[0])，板在它的 -x、+y 一侧）
module corner_support_low() {
    xc = PLUG_X[1] + CS_GAP;            // 直角顶点（墙内侧）的 x
    yc = PLUG_Y[0] - CS_GAP;            // 直角顶点（墙内侧）的 y
    zb = CS_LEDGE_TOP - CS_LEDGE_T;
    zt = PLATE_U + 0.1;                 // 墙一直接到面板
    box(xc, xc + CS_WALL, yc - CS_WALL, yc + CS_LEG, zb, zt);            // 沿板右缘的墙
    box(xc - CS_LEG, xc + CS_WALL, yc - CS_WALL, yc, zb, zt);            // 沿板下缘的墙
    translate([0, 0, zb]) linear_extrude(CS_LEDGE_T)                      // 托板
        polygon([[xc + 0.01, yc - 0.01], [xc - CS_LEG, yc - 0.01], [xc + 0.01, yc + CS_LEG]]);
}

// 另一个板角：关于板的 y 向中线镜像
module corner_support_high() {
    yz = (PLUG_Y[0] + PLUG_Y[1]) / 2;
    translate([0, yz, 0]) mirror([0, 1, 0]) translate([0, -yz, 0]) corner_support_low();
}

// 预览：一个板角的角托，加上旁边的面板和插板的角
module groove_preview() {
    color([0.55, 0.60, 0.68]) corner_support_low();
    color([0.80, 0.82, 0.84]) box(PLUG_X[1] - 12, PLUG_X[1] + 4, PLUG_Y[0] - 4, PLUG_Y[0] + 12, PLATE_U, TOP);
    color([0.10, 0.24, 0.51]) box(PLUG_X[1] - 12, PLUG_X[1], PLUG_Y[0], PLUG_Y[0] + 12, PLUG_BOT, PLUG_TOP);
}

// ---------------------------------------------------------------- 打印方向（开口朝上、最低面在 z=0）
module print_front() { translate([0, 0, TOP]) rotate([180, 0, 0]) front_shell(); }
module print_back() { translate([0, 0, -FLOOR_BOT]) back_shell(); }
module print_button() { translate([0, 0, TOP + BTN_PROUD]) rotate([180, 0, 0]) button(); }

// ---------------------------------------------------------------- 入口
if (part == "front") print_front();
else if (part == "back") print_back();
else if (part == "button") print_button();
else if (part == "exploded") exploded();
else if (part == "groove") groove_preview();
else if (part == "assembly") {
    // 装配位置的预览：按钮在 BOOT、RST 键上方
    front_shell();
    back_shell();
    button_boot();
    button_rst();
    %dev_board();
    %plugin_board();
}
