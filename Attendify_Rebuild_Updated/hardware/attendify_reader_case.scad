// Attendify RFID reader: 3D-printable case (base + lid). Units: millimetres.
// Print the base and the lid separately. Preview in OpenSCAD (F5), then export STL (F6).
// MEASURE YOUR OWN BOARDS and edit the numbers in the "Your parts" block before printing.

part = "both";          // "base", "lid" or "both" (both = laid out side by side for printing)

// ---------- Your parts (edit these) ----------
esp_w   = 55;           // ESP32 expansion board width  (x)
esp_l   = 70;           // ESP32 expansion board length (y); USB end faces the back wall
esp_hole_inset = 3.5;   // distance of the board's corner screw holes from its edges (0 = no standoffs)
esp_stack_h = 22;       // height of expansion board + ESP32 + terminal parts above the standoffs
riser   = 4;            // standoff height under the board
usb_w   = 16;           // USB opening width
usb_h   = 14;           // USB opening height
usb_z   = 6;            // USB opening bottom edge above the standoff top
rc_w    = 60.0;         // RC522 module width
rc_d    = 39.0;         // RC522 module depth
rc_total = 12;          // RC522 board + soldered pins + wire clearance below the lid

// ---------- Case ----------
W = 112.0; D = 92.0;        // outside size
wall = 2.4; floor_t = 2.4; lid_t = 3.0;
inner_h = riser + esp_stack_h + rc_total;
base_h  = floor_t + inner_h;
post_in = 6.0;
posts = [[post_in,post_in],[W-post_in,post_in],[post_in,D-post_in],[W-post_in,D-post_in]];

esp_x0 = post_in + 7;                 // board placed left of centre, clear of the screw posts
esp_y0 = D - wall - 1 - esp_l;         // and toward the back wall (USB side)

module standoffs() {
  if (esp_hole_inset > 0)
    for (dx=[esp_hole_inset, esp_w-esp_hole_inset], dy=[esp_hole_inset, esp_l-esp_hole_inset])
      translate([esp_x0+dx, esp_y0+dy, floor_t])
        difference() { cylinder(d=7, h=riser, $fn=32); translate([0,0,-0.1]) cylinder(d=2.4, h=riser+0.2, $fn=24); }
}

module base() {
  difference() {
    union() {
      difference() {
        cube([W, D, base_h]);
        translate([wall, wall, floor_t]) cube([W-2*wall, D-2*wall, base_h]);
      }
      for (p=posts) translate([p[0], p[1], 0]) cylinder(d=7, h=base_h, $fn=32);
    }
    // screw pilot holes in the posts
    for (p=posts) translate([p[0], p[1], base_h-12]) cylinder(d=2.7, h=12.1, $fn=24);
    // USB cable opening in the back wall, aligned with the board
    translate([esp_x0+esp_w/2-usb_w/2, D-wall-0.1, floor_t+riser+usb_z]) cube([usb_w, wall+0.2, usb_h]);
    // ventilation slots in the front wall
    for (i=[0:4]) translate([W/2-25+i*12.5-2, -0.1, floor_t+8]) cube([4, wall+0.2, 14]);
    // two screw holes in the floor for wall mounting
    for (y=[20, D-20]) translate([W-22, y, -0.1]) cylinder(d=4.4, h=floor_t+0.2, $fn=24);
  }
  standoffs();
}

module lid() {
  difference() {
    cube([W, D, lid_t]);
    // screw holes (lid is screwed down onto the posts)
    for (p=posts) translate([p[0], p[1], -0.1]) cylinder(d=3.4, h=lid_t+0.2, $fn=24);
    // RC522 pocket on the underside: leaves 1.8 mm of plastic above the antenna
    translate([40.0-(rc_w+0.6)/2, 46.0-(rc_d+0.6)/2, -0.1]) cube([rc_w+0.6, rc_d+0.6, 1.3]);
    // engraved ring on top marks where to tap the card
    translate([40.0, 46.0, lid_t-0.6]) difference() { cylinder(d=44.0, h=0.7, $fn=72); translate([0,0,-0.1]) cylinder(d=41.6, h=0.9, $fn=72); }
    // status LED holes
    translate([92.0, 64.0, -0.1]) cylinder(d=5.2, h=lid_t+0.2, $fn=32);
    translate([92.0, 50.0, -0.1]) cylinder(d=5.2, h=lid_t+0.2, $fn=32);
    // buzzer sound holes
    for (h=[[0,0],[5,0],[-5,0],[0,5],[0,-5]]) translate([92.0+h[0], 28.0+h[1], -0.1]) cylinder(d=1.8, h=lid_t+0.2, $fn=16);
  }
}

if (part == "base") base();
else if (part == "lid") lid();
else { base(); translate([W+12, 0, 0]) lid(); }
