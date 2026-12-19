namespace Beacon {
constexpr C ink0=0x0b1021,sea=0x152374,lit=0xffedc6,fire=0xf94724,azure=0x2858d5,glow=0xffc033;
void rays(D t,D x,D y,D radians,D spread,D reach,C c,D opacity){
 push();tr(x,y);rot(radians);
 M(0,0);L(reach,-spread);L(reach,spread);
 P light=grad(0,0,reach,0);stop(light,0,c,opacity);stop(light,.62,c,.72*opacity);stop(light,1,c,.22*opacity);paintGrad(light);
 poly({{0,0},{reach,-spread},{reach,-spread+9}},lit,.85*opacity);pop();
}
void tower(D x,D y,D z,D power,D hand){
 push();tr(x,y);sc(z);
 // curved outline and a shaded, tapering face
 poly({{-63,357},{-30,42},{30,42},{60,357}},ink0);
 push();path({{-29,47},{30,42},{61,359},{-17,359}});clip();
 bg(lit);
 for(int i=0;i<3;i++){
  D h=61+i*97;
  poly({{-45,h+43},{61,h-29},{65,h+27},{-45,h+96}},fire);
 }
 poly({{-46,36},{-16,36},{-6,356},{-45,356}},ink0,.26);
 pop();
 for(int i=0;i<3;i++){D h=113+i*96;D a=5+2*i;box(a,h,11,20,ink0);box(a+2,h+6,7,10,glow);}
 box(-53,32,106,13,ink0);
 box(-52,31,103,4,fire);
 for(int i=-3;i<=3;i++)box(i*17-1,11,2.7,22,ink0);
 line(-53,11,53,11,ink0,3.2);
 poly({{-50,43},{49,43},{33,56},{-31,56}},ink0);
 line(-37,58,37,58,fire,4);
 box(-34,-30,68,43,ink0);box(-28,-25,56,37,glow);box(-14,-25,38,37,lit);
 for(int i=0;i<3;i++)box(i*20-21,-25,3.3,38,ink0);
 box(-34,13,68,9,ink0);
 box(-39,-32,78,7,ink0);
 poly({{-40,-32},{0,-58},{40,-32}},ink0);poly({{0,-58},{40,-32},{8,-32}},fire);
 line(0,-56,0,-89,ink0,3.5);
 circ(0,-69,5,ink0);
 // weather pennant
 M(2,-87);B(19,-85,16,-95+hand,48,-84+hand);B(29,-85+hand,26,-69,2,-72);end(fire);
 star(4,-6,15+39*power,lit,1.14,.11*hand);
 pop();
}
void rock(){
 M(-870,344);L(-284,354);L(-181,411);L(-48,411);L(53,416);L(253,425);L(341,430);
 L(456,450);L(490,484);L(558,494);L(597,555);L(613,569);L(723,580);L(895,680);L(-860,990);end(ink0);
 poly({{404,462},{472,484},{495,515},{506,576},{452,525}},0x1e3297);
 poly({{518,520},{565,551},{587,595},{673,601},{713,631},{527,596}},0x2347b5);
 poly({{455,496},{479,513},{494,554},{487,546}},fire);
 poly({{288,525},{342,486},{426,475},{368,494}},0x244eae);
 // keeper's cottage
 box(207,382,137,72,ink0);
 box(267,390,68,47,lit);
 poly({{197,383},{237,346},{332,346},{364,385}},ink0);
 poly({{239,346},{330,346},{356,373},{263,373}},fire);
 box(228,336,13,42,ink0);
 box(264,382,74,10,ink0);
 box(274,404,17,34,ink0);box(309,401,14,16,ink0);
 box(223,397,20,17,glow);box(232,397,3,17,ink0);
 for(int i=0;i<7;i++){
   D x=37+i*26;D h=48+69*R(i,9);
   M(x-11,440);B(x-14,415,x-5,428-h,x,428-h);B(x+5,430-h,x+20,427,x+11,436);end(ink0);
 }
}
void swell(D t,D y,D h,D period,D vel,C c,D shine){
 for(int i=0;i<2;i++){
  D k=vel*t;
  auto point=[&](D x){return V{x,y+h*(sin((x+k)/period)+.19*sin(x/(period*.52)+k/period+.2))};};
  M(-800,1220);
  for(int x=-800;x<=2450;x+=11)L(point(x));
  if(i){
   for(int x=2445;x>=-800;x-=11)L(point(x)+V{0,shine*(.5+.5*sin((x+k)/period-1.7))});
   end(blend(c,lit,.53));
  }else{L(2450,1220);end(c);}
 }
}
void gull(D x,D y,D w,D phase,D rotation,C c){
 push();tr(x,y);rot(rotation);sc(w);
 D k=sin(phase)*.205;
 M(-1,-.18-k);B(-.76,-.39-k*.58,-.2,-.31-k*.25,0,-.06);
 B(.19,-.35-k*.4,.64,-.46-k*.88,1,-.27-k);B(.5,-.38-k,.22,-.18,0,.114);B(-.27,-.143,-.58,-.29-k,-1,-.18-k);end(c);pop();
}
void draw(D t){
 D start=E(-.9,5.65,t),rise=E(.2,6.3,t),reveal=E(4.38,10.9,t);
 D flash=bump((t-4.14)/.59)+bump((t-8.45)/.49);
 D zoom=1.435-.29*start-.16*reveal;
 push();tr(602-221*start-47*reveal,329-97*start-17*reveal);rot(-.044+.044*start);sc(zoom);tr(-403,-165);
 bg(ink0);
 rect(-1000,-900,4200,1640);P frame=grad(0,-50,0,580);stop(frame,0,0x0e143b);stop(frame,.78,blend(0x193490,azure,rise));stop(frame,1,0x779ae6);paintGrad(frame);
 D mx=1089+24*rise,my=551-242*rise-17*reveal,mr=231+21*rise;
 // Carefully spaced navigation lights. No procedural doublets.
 V lights[]={{28,74},{152,175},{302,88},{193,291},{535,397},{498,66},{596,293},{667,112},{737,218},{852,153},{920,51},{1220,116},{1374,68},{1458,225},{1521,93},{1618,196},{70,220},{1344,329},{1276,245},{821,353},{1043,202},{1108,43}};
 for(int i=0;i<22;i++){
  V p=lights[i];p.x+=14*(1-start);
  D d=hypot(p.x-mx,p.y-my)-mr;
  D factor=S(9,35,d);
  D a=.73+.18*sin(2.1*t+i*4.1);
  if(factor>.005){
    if(i==6||i==9||i==13||i==21)star(p.x,p.y,11*a*factor,lit,1.3);
    else circ(p.x,p.y,(2.1+i%4*.53)*a*factor,i%4?lit:glow);
  }
 }
 circ(mx+3,my,mr,0xcd2341);circ(mx,my,mr,fire);
 push();arc(mx,my,mr,0,tau);clip();
 rect(mx-mr,my-mr,mr*2,mr*2);P d=grad(0,my-mr,0,my+mr);stop(d,0,0xffb32e);stop(d,.62,fire);stop(d,1,0xe92828);paintGrad(d);
 for(int k=0;k<16;k++)box(mx-mr,my-5+17*k,2*mr,1+.62*k,0xce242b);
 pop();
 // Long low islands in the haze.
 push();tr(154-11*t,0);
 M(-620,567);L(222,337);L(513,475);L(591,476);L(644,497);L(682,497);L(843,548);L(927,566);end(0x233392);
 M(1111,543);L(1205,513);L(1294,513);L(1422,464);L(1491,461);L(1722,399);L(2096,399);L(2152,581);L(1073,559);end(0x1a2c83);
 M(1262,550);L(1396,520);L(1452,520);L(1651,464);L(2276,442);L(2189,578);L(1262,578);end(ink0);pop();
 box(-810,539,3550,710,0x162980);
 line(-710,540,2330,540,lit,3);
 for(int i=0;i<22;i++){
  D h=542+6*i;
  D a=188-i*6+sin(i*5+t*2)*14;
  D x=mx+25*sin(i*9+t*1.7);
  box(x-a,h,a*2,4.65-i*.118,i%3?fire:glow);
  box(x-.46*a+23*cos(t+i),h,a*.86,4.68-i*.118,lit);
 }
 for(int i=0;i<61;i++){
  D x=R(i,73)*2120-251+13*sin(t+i*.83);
  if(abs(x-mx)>238)box(x,546+80*R(i,72),17+70*R(i,55),1.8,i%4?azure:lit,.72);
 }
 // The beam crosses the rising disc, then passes close to the viewer.
 D sweep=-.85+1.2*E(-1.2,4.89,t)-.56*E(4.7,8.5,t)+.32*E(8.55,10.9,t);
 D strength=.45+.5*S(.1,1.8,t);
 rays(t,408,159,sweep,117+84*flash,2130,lit,strength);
 rays(t,400,159,sweep+pi,143,1230,sky,.18);
 rock();tower(403,165,1,.29+.71*flash,4*sin(3*t));
 swell(t,650,21,130,63,0x203fab,4.4);
 swell(t,685,37,192,97,0x111e63,8);
 swell(t,744,39,134,119,azure,5);
 swell(t,775,54,171,144,ink0,3);
 swell(t,832,32,115,184,0x152374,4);
 for(int i=0;i<3;i++){
  D f=(t-3.94)-i*.58;
  D x=1954-181*f;
  D y=247+42*i+31*sin(.83*f+i*.42)-87*S(3.8,6.16,f);
  gull(x,y,23+(2-i)*6+6*f,.63*i+3.73*t,-.09+.14*sin(1.53*t+i),ink0);
 }
 // Sweep into the window in the following shot
 D into=E(9.27,11.61,t);
 if(into>.000001){
  push();tr(407-1340*into,159+120*into);rot(sweep*(1-into));
  poly({{0,0},{2990,-223-2720*into},{2990,223+2720*into}},lit,S(9.27,10.31,t));pop();
 }
 pop();
}
}
