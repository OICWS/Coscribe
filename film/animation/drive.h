// Riviera · a cut-paper nocturne in three shots. Local time in seconds.
namespace Riviera {
constexpr C soot=0x141518, tar=0x10132c, navy=0x101e61, sea=0x1e42b2, azur=0x3d7bd9,
    mist=0x86cfef, paper=0xffefca, signal=0xff4525, rosewood=0xc41328,
    gold=0xffbd32, sunset=0xff6739, shade=0x690f23;
constexpr D beat=15./22.; // 88 bpm

// Silk in the slipstream. The waves travel away from the knot, with
// amplitude rising toward the free end.
V fold(D u,D t,D side,int strand){
 D a=8.8*u-8.45*t+strand*.82,b=15.2*u-11.4*t+.74;
 D y=-17.*u+(21+8*strand)*sin(a)*u+10*u*sin(b)-13.*strand*u;
 D w=(7+7*u+2*sin(a-.8))*(strand?.74:1.);
 return {-u*(strand?286.:354.)+2*side*u,y+side*w};
}
void silk(D t,int strand){
 M(fold(0,t,-1,strand));
 for(int i=1;i<=101;i++)L(fold(i/101.,t,-1,strand));
 L(fold(.935,t,0,strand));
 for(int i=101;i>=0;i--)L(fold(i/101.,t,1,strand));
 end(strand?0xf68624:gold);
 M(fold(.07,t,-.65,strand));
 for(int i=9;i<=101;i++)L(fold(i/101.,t,-.65,strand));
 stroke(strand?rosewood:paper,1.45);
}
void driver(D t){
 push();tr(-127,-202);rot(.009*sin(3*t)+.007*sin(6.9*t));
 // Streaming hair, collar, and two lengths of silk.
 D f=sin(t*8.6),g=sin(t*6.4-.34);
 M(-15,-26);B(-68,-22,-62,25,-141,7+8*f);B(-111,27+8*g,-71,26,-45,13);
 B(-65,31,-113,45,-177,25+16*g);B(-147,55+16*f,-63,57,-33,42);L(-8,9);end(soot);
 M(-48,-8);B(-88,36,-174,-13+9*g,-199,14+11*f);B(-154,-5+9*g,-83,41,-43,1);end(soot);
 push();tr(-13,46);silk(t,1);silk(t,0);pop();
 M(-15,34);L(15,29);L(19,76);L(8,89);L(-26,65);end(soot);
 // A single featureless silhouette, with one glint of cool glass.
 M(-23,46);B(-44,35,-58,14,-46,-12);
 B(-34,-41,14,-48,31,-22);B(40,-9,36,20,19,35);
 L(16,49);end(soot);
 M(-72,16);B(-39,1,-39,-54,24,-31);B(-41,-48,-24,10,-72,16);end(navy);
 M(-10,-33);B(12,-38,25,-29,30,-23);B(18,-32,12,-32,-10,-33);end(azur);
 M(1,-6);B(16,-11,31,-10,42,-8);L(36,4);B(24,6,15,7,11,-2);end(soot);
 M(6,-5);L(37,-7);L(33,-2);L(20,0);end(mist);
 poly({{28,-6.5},{33,-7},{28,-1.4},{24,-1}},paper);
 // The shoulders and arm share the same flat ink as the hair.
 M(-43,120);B(-48,86,-35,46,-17,46);L(11,46);B(29,50,44,78,55,88);L(124,128);L(-36,140);end(soot);
 M(5,70);B(17,53,29,56,42,67);L(95,85);L(166,62);L(171,73);L(102,109);L(16,90);end(soot);
 M(158,65);L(166,56);L(179,52);L(186,56);L(187,66);L(181,70);L(178,66);L(169,74);end(soot);
 M(11,58);B(25,52,29,58,42,66);L(95,84);L(157,64);L(95,88);L(39,70);end(mist);

 M(-27,40);L(16,45);L(22,55);L(-25,53);end(gold);
 M(-24,42);L(12,46);L(-22,45);end(paper);
 pop();
}
void wheel(D x,D t,D mag){
 push();tr(x,0);
 circ(0,0,93,soot);
 ring(0,0,83,0x292836,2.8);
 arc(0,0,87,3.67,5.44);stroke(0x59555c,1.7);
 circ(0,0,68,paper);
 circ(0,0,60.5,soot);
 circ(0,0,52.5,0x272737);
 // Seven curved steel spokes, each with a recessed facet.
 // Ease out of slow motion as the hub recedes. The seven spokes
 // stay below the 24 fps temporal sampling limit in the tracking shot.
 D slow=ramp(.55,1.81,t);
 D turn=1.2*t+8.1*(1.26*slow*slow*slow*(1.-.5*slow)+max(0.,t-1.81));
 push();rot(turn);
 for(int i=0;i<7;i++){
   M(-7,-10);B(-7,-31,-12,-43,-23,-53);L(-8,-58);
   B(3,-49,5,-30,8,-16);end(paper);
   M(-3,-18);L(-9,-43);L(-4,-39);L(4,-18);end(0x8face2);
   rot(tau/7);
 }
 pop();
 ring(0,0,55,0x87aadb,2.5);
 circ(0,0,24,paper);circ(0,0,21,soot);
 if(mag<36){
  D wink=bump((t-.68)/.12)+bump((t-2.7-.0005*x)/.12);
  star(41,-50,4+13*wink,paper,1.17,.02);
 }
 pop();
}
void roadster(D t,D mag,bool far=false){
 // Ground reflection, wheel wells and windshield.
 M(-592,96);B(-501,82,2,79,342,79);B(689,78,479,105,39,107);L(-384,106);end(tar);
 M(-532,-40);L(-415,-115);L(438,-100);L(490,5);L(426,18);L(-448,18);end(soot);
 if(mag<14){
    M(-385,-109);L(-282,-132);L(-173,-119);L(126,-111);L(209,-67);L(-304,-47);end(shade);
    M(-206,-72);B(-231,-175,-205,-182,-179,-164);L(-148,-104);end(soot);
    driver(t);
    line(40,-81,92,-126,soot,9);
    M(43,-154);L(98,-93);stroke(soot,6);
    M(54,-227);B(91,-207,132,-164,157,-117);L(71,-112);end(mist,.64);
    poly({{68,-214},{119,-164},{101,-123},{84,-124}},paper,.56);
    M(48,-231);B(89,-208,134,-161,160,-114);stroke(paper,5);
    line(54,-227,95,-113,soot,8);
    line(50,-229,90,-114,paper,3.5);
 }
 // Signature silhouette. Long deck, waist and raised headlamp fairing.
 M(-544,-119);L(-477,-133);
 B(-380,-161,-311,-151,-215,-126);B(-60,-100,76,-116,163,-122);
 B(228,-125,300,-161,392,-143);B(462,-131,493,-107,523,-84);
 B(538,-74,544,-46,538,-34);L(524,5);L(485,22);L(441,28);
 B(441,-130,236,-128,232,26);L(-238,29);
 B(-237,-123,-443,-131,-448,21);L(-506,3);L(-530,-25);end(signal);
 // Sculpted shadow and yellow sill.
 M(-237,3);L(231,-6);L(230,25);L(-237,30);end(rosewood);
 M(-239,2);B(-138,1,-50,-3,62,-21);L(203,-45);L(228,-43);L(231,3);end(0xde2023);
 poly({{-235,17},{231,11},{230,18},{-237,24}},paper);
 M(-539,-86);L(-402,-86);L(-448,21);L(-507,4);L(-532,-27);end(rosewood);
 M(421,-53);L(539,-45);L(527,5);L(480,22);L(440,28);end(rosewood);
 M(-517,-113);B(-410,-151,-341,-149,-219,-123);
 B(-307,-137,-387,-120,-473,-106);end(0xff9963);
 M(-511,-109);B(-418,-132,-363,-143,-265,-126);B(-360,-140,-445,-126,-511,-109);end(paper);
 M(-477,-90);B(-247,-96,-89,-56,208,-104);B(98,-74,-193,-67,-477,-90);end(paper);
 M(-193,-121);B(-71,-102,85,-118,167,-121);stroke(paper,5.5);
 M(136,-113);B(235,-116,300,-162,408,-133);B(323,-145,290,-121,182,-112);end(0xffb07a);
 M(229,-123);B(303,-145,362,-151,440,-120);B(351,-149,306,-136,229,-123);end(paper);
 // Door seams, chrome handle and side mirror.
 M(-186,-115);B(-148,-79,-181,-29,-139,1);L(108,-4);B(137,-19,122,-61,126,-116);stroke(rosewood,2.5);
 line(-159,-93,-118,-93,shade,7);line(-158,-95,-119,-95,paper,4.2);
 // The silver foot, ruby bullet casing, and inset reflective glass
 // are visible here before the move to the exterior insert.
 M(72,-114);L(80,-121);L(78,-132);L(84,-137);L(91,-121);L(104,-115);end(soot);
 M(76,-114);L(82,-121);L(80,-131);L(84,-125);L(93,-116);end(paper);
 M(65,-134);B(52,-157,87,-164,103,-142);B(106,-134,87,-125,65,-134);end(soot);
 M(69,-153);B(90,-158,98,-147,101,-140);L(84,-131);end(signal);
 M(73,-153);B(84,-156,95,-147,96,-145);end(paper);
 push();tr(72,-143);sc(.87,1);
 circ(0,0,14,soot);circ(0,0,12,paper);circ(0,0,9,navy);
 poly({{-8,3},{7,-4},{1,7}},mist);
 star(8,-8,1.9+5.4*bump((t-4.34)/.077),paper,1.29,-.19);pop();
 // Three cut-out vents and polished wheel lips.
 M(151,-72);L(241,-77);L(216,-50);L(151,-52);end(shade);
 for(int i=0;i<3;i++)line(152,-73+9*i,237-10*i,-76+9*i,paper,2.6);
 for(D x:{-343.,336.}){
   arc(x,0,103,pi-.12,tau+.1);stroke(soot,9);
   arc(x,0,107,pi+.18,tau-.44);stroke(paper,3.2);
 }
 // Chromed over-riders, rear lamp, intake and faired-in headlamp.
 M(-551,-51);L(-463,-46);L(-467,-26);L(-546,-36);end(paper);
 poly({{-541,-100},{-482,-94},{-518,-63},{-536,-68}},shade);
 poly({{-539,-97},{-508,-93},{-533,-80}},gold);
 M(469,-54);L(541,-52);L(534,-20);L(487,-26);end(soot);
 for(int i=0;i<3;i++)line(494,-46+7*i,533,-44+7*i,0x465894,2);
 M(458,-31);L(548,-28);L(542,-14);L(461,-16);end(paper);
 M(437,-118);B(460,-120,500,-109,527,-83);L(526,-69);L(486,-73);end(shade);
 M(451,-115);B(483,-112,510,-99,527,-82);L(525,-73);L(492,-77);end(gold);
 M(458,-114);B(485,-108,505,-101,525,-85);L(522,-78);L(494,-81);end(paper);
 // A triangular pencil of light rises on the second beat.
 D fire=S(1.01,1.35,t);
 if(fire>0&&!far){
   M(517,-80);L(2180,-279);L(2180,73);end(paper,fire*.53);
   M(520,-83);L(2091,-129);L(1811,-78);end(paper,fire*.79);
   D ray=17*fire+68*bump((t-1.355)/.109)+28*bump((t-3.389)/.114);
   star(515,-85,ray*1.23,gold,1.33,.04);star(515,-85,ray,paper,1.43,.04);
 }
 wheel(-343,t,mag);wheel(336,t,mag);
}
void heavens(D x,D y,D r,D t,bool warm=false){
 rect(-1600,-1600,4800,3400);
 P g=grad(0,-93,0,416);stop(g,0,warm?0x121535:0x14267e);stop(g,1,warm?0xee482d:0x325ad8);paintGrad(g);
 const V stars[]={{30,81},{190,208},{325,57},{473,183},{593,113},{641,-32},{701,184},{778,84},{900,145},{1038,35},{1135,239},{1249,102},{1393,134},{1512,35},{1648,94},{1587,227},{1305,-62},{469,-33},{89,-58},{247,113},{94,136},{269,45},{1034,195},{950,66}};
 int k=0;
 for(V p:stars){
   D a=p.x+61-11*t;
   D clear=S(r+6,r+35,hypot(a-x,p.y-y));
   if(k%5==2)star(a,p.y,clear*(8.5+2.6*sin(t*4+k)),paper,1.41,.07);
   else circ(a,p.y,clear*(1.7+(k%3)*.6),k%4?paper:mist);
   ++k;
 }
 circ(x,y,r,warm?0xff9144:paper);
 push();arc(x,y,r,0,tau);clip();
 for(int i=0;i<11;i++)box(x-r-1,y+r*(.34+.066*i),2*r+2,1+i*.89,warm?0xf65624:0xffc949);
 pop();
}
void cliff(D x,D y,D w,D h,C col,C light){
 push();tr(x,y);sc(w,h);
 M(-.45,0);L(-.17,-.32);L(-.08,-.42);L(.09,-.99);L(.243,-.93);L(.27,-.88);L(.36,-.52);L(.45,-.47);
 L(.51,-.39);L(.66,-.42);L(.76,-.16);L(1,0);end(col);
 poly({{.25,-.884},{.27,-.88},{.36,-.52},{.66,-.42},{.76,-.16},{.61,-.34},{.328,-.48}},light);
 poly({{.36,-.49},{.47,-.43},{.44,-.14}},light);
 poly({{.167,-.63},{.25,-.36},{.255,-.2}},light);
 pop();
}
void coast(D d,D t){
 box(-1600,325,4900,1480,sea);
 line(-800,325,2400,325,mist,3);
 for(int i=0;i<13;i++){
   D y=331+i*11.7;
   D shift=fmod(d*1.67,530.);
   for(int j=-1;j<6;j++){
      D x=j*530+((i*154)%477)-shift;
      M(x,y);L(x+26+((i*21)%110),y-2.3);L(x+19,y+2);end(i%3?azur:mist,.8);
   }
 }
 cliff(604-d,332,612,108,0x1e3499,azur);
 cliff(2070-d,363,-623,126,navy,sea);
 cliff(260-d,349,-834,159,navy,sea);
}
void cypress(D x,D y,D h,C face=tar){
 push();tr(x,y);sc(h/280);
 M(-8,4);L(-6,-80);B(-21,-122,-15,-209,4,-291);B(16,-206,22,-98,3,-75);L(6,4);end(face);pop();
}
void lateral(D t){
 // Logarithmic dolly from the black hub to a whole-car tracking shot.
 D pull=E(-.355,2.455,t),go=E(2.45,3.96,t),send=E(3.93,4.98,t);
 D z=exp(3.36*pow(1-pull,1.12)+.59*exp(-4.3*t))*(1.12-.125*go+.226*send);
 D angle=-.085-.097*E(.34,1.85,t)+.126*go-.054*send;
 D vx=800+341*E(.77,2.17,t)-138*go+487*send;
 D vy=400+89*E(.47,1.83,t)+29*go-35*send;
 D d=194*t+44*t*t;
 if(z>4)bg(navy);
 else {
  push();pivot(800,400,angle*.53,1+.045*(z-1));
  D mx=1377-55*t;
  heavens(mx,207,141,t);
  coast(d*.21,t);
  for(int i=0;i<11;i++){
   D y=332+11*i,x=mx-64+43*sin(i*2.58+t*1.52);
   poly({{x,y},{x+95.+27*sin(i*2.4),y},{x+15,y+2+i*.36}},i%2?paper:gold);
  }
  push();tr(412-92*t,358);sc(.73); // running before the wind
  M(-60,-6);L(54,-6);L(34,2);L(-36,2);end(tar);
  M(-46,-12);B(-12,-48,-12,-80,7,-112);L(7,-12);end(paper);
  poly({{11,-92},{11,-12},{49,-12}},signal);pop();
  pop();
 }
 push();tr(vx,vy);rot(angle);sc(z);tr(-336,0);
 // Coast road. The railing and the center stripe travel at different speeds.
 box(-2100,10,4200,1200,navy);box(-2100,9,4200,11,mist);
 box(-2100,25,4200,13,sea);
 for(int i=-4;i<5;i++){
   D x=i*578-fmod((t*764+t*t*106.95),578.);
   poly({{x,144},{x+331,144},{x+304,160},{x-49,160}},paper);
 }
 line(-2100,209,2100,209,sea,8);
 if(z<3.5){
   D k=d*1.53;
   cliff(210-k,7,-1360,370,tar,navy);
   cliff(2318-k,7,1910,146,tar,sea);
   cypress(25-k,8,559);cypress(91-k,8,416);
   cypress(1949-k,8,311);cypress(1992-k,8,211);cypress(2418-k,8,316);
   for(int i=-7;i<8;i++){
     D x=i*274-fmod(d*1.98,274.);
     box(x,-63,15,77,tar);box(x,-56,14,10,gold);
   }
   line(-2100,-56,2100,-56,tar,7); line(-2100,-61,2100,-61,mist,2.7);
   line(-2100,-28,2100,-28,tar,5);
 }
 roadster(t,z);
 pop();
 // A cypress and the edge of a tunnel make vertical wipes at speed.
 if(t>1.99){
    D x=955-4880*(t-2.55);
    push();tr(x,0);rot(-.19);cypress(0,1420,2104,soot);pop();
 }
}
// The lighthouse, the foreground and the stars all have separate camera
// velocities. Windows are constructed inside the painted faces.
void cape(D t){
 M(-420,467);L(-410,311);L(47,278);L(175,257);L(260,253);
 L(303,242);L(404,251);L(413,278);L(461,291);L(480,333);L(562,346);
 L(606,381);L(657,397);L(666,418);L(729,444);L(827,470);end(navy);
 M(-355,310);L(272,250);L(362,251);L(387,271);L(366,354);L(447,387);
 L(529,401);L(497,419);L(651,435);L(744,470);L(-255,466);end(tar);
 poly({{387,271},{402,262},{418,331},{398,312},{388,337}},sea);
 poly({{468,312},{487,330},{554,343},{567,370},{479,349}},sea);
 poly({{396,362},{428,387},{552,388},{618,410},{528,404}},azur);
 poly({{138,294},{264,270},{243,296},{168,305},{149,369}},sea);
 // White hillside cottages, dark shutters.
 for(int i=0;i<6;i++){
   D x=-93+62*i,y=288-5*i;
   D w=i%2?57:46,h=(i%3)*9+33;
   box(x,y-h,w,h,navy);box(x+w*.61,y-h,w*.39,h,paper);
   poly({{x-2,y-h},{x+10,y-h-11},{x+w-7,y-h-13},{x+w+3,y-h}},rosewood);
   for(int j=0;j<2;j++)box(x+6+j*12,y-h+7,6,12,j?mist:gold);
   box(x+w*.72,y-h+8,6,12,navy);
 }
 cypress(291,258,99);cypress(309,257,63);cypress(86,290,112);
 // Lantern on the headland.
 push();tr(363,247);
 poly({{-27,8},{-16,-104},{15,-104},{25,8}},paper);
 poly({{-27,8},{-16,-104},{-4,-104},{-7,8}},tar);
 poly({{-21,-61},{19,-61},{22,-30},{-23,-30}},signal);
 poly({{-21,-61},{-5,-61},{-6,-30},{-23,-30}},rosewood);
 box(0,-89,6,15,tar);box(0,-22,9,27,tar);
 box(-26,-108,52,11,tar);
 box(-17,-136,34,30,tar);box(-12,-133,23,21,gold);
 poly({{-24,-136},{-1,-158},{24,-136}},tar);
 line(0,-155,0,-167,tar,3.2);
 D q=sin(1.22*(t-6.24));
 if(q>0){
   M(1,-122);L(905*q,-163-35*q);L(905*q,-100);
   P a=grad(1,-122,905*q,-122);stop(a,0,gold,.86);stop(a,.45,paper,.42);stop(a,1,paper,.0);paintGrad(a);
 }
 star(0,-122,7+6*bump((t-7.50)/.26),paper,1.2);
 pop();
}
// Project the strip of road and the chrome edging down its own curve.
// The local derivative also controls the pitch of the little speedster.
D grade(D x){D u=(x-1420.)*.00165;return 546.-104.*tanh(u)+29*sin((x-625)*.0038);}
D incline(D x){return (grade(x+1)-grade(x-1))*.5;}
D lane(D x){return mix(1.28,.37,S(-460,2080,x));}
V pos(D x,D depth){return {x,grade(x)+depth*lane(x)};}
void strip(D x0,D x1,D a,D b,C c){
 int n=int((x1-x0)/14)+2;
 M(pos(x0,a));
 for(int i=1;i<=n;i++)L(pos(mix(x0,x1,D(i)/n),a));
 for(int i=n;i>=0;i--)L(pos(mix(x0,x1,D(i)/n),b));
 end(c);
}
V sweep(V a,V b,V c,V d,D u){
 return ler(ler(ler(a,b,u),ler(b,c,u),u),ler(ler(b,c,u),ler(c,d,u),u),u);
}
void trail(V source,D t,D tilt){
 // First real headlight reflection, then the curved streak that can
 // become a paper plane in the next shot.
 D leave=E(9.48,10.88,t);
 V ray=unit(tilt-.023);
 V tip=source+ray*920;
 D shadow=S(6.30,6.72,t)*(1-S(9.68,10.69,t));
 M(source);L(tip.x,tip.y-81);L(tip.x,tip.y+37);
 P g=grad(source.x,source.y,tip.x,tip.y);
 stop(g,0,paper,.77*shadow);stop(g,.73,paper,.08*shadow);stop(g,1,paper,0);paintGrad(g);
 M(source);L(tip.x,tip.y-15);L(tip.x,tip.y-1);P q=grad(source.x,source.y,tip.x,tip.y);
 stop(q,0,paper,shadow);stop(q,.85,paper,0);paintGrad(q);
 if(leave<=0)return;
 V p1=source+ray*174,p2=V{1034.,326.};
 V to=V{1200.,205.};
 for(int k=0;k<2;k++){
   D f=pow(leave,k?1.35:1.);
   auto p=[&](D u,D sign){
      D w=(1-u)*3.1+1.1;
      return sweep(source,p1,p2,to,u)+V{0.,-k*14*sin(pi*u)+sign*(k?w*.72:w)};
   };
   M(source);
   for(int j=0;j<=42;j++)L(p(j*f/42.,1));
   for(int j=42;j>=0;j--)L(p(j*f/42.,-1));
   end(k?gold:paper);
 }
 V flare=sweep(source,p1,p2,to,leave);
 star(flare.x,flare.y,leave*23+12*bump((t-10.77)/.061),paper,1.29,.09);
}
void panorama(D t){
 D u=ramp(6.34,10.9167,t),d=E(6.28,10.1,t),a=E(8.83,10.9167,t);
 D pan=684*u+221*d;
 D carX=pan+244+536*u+57*a-750*(1-E(6.31,7.34,t));
 D roll=-.067*(1-d)-.042*sin(pi*u);
 D cameraZ=1.077-.077*d;
 push();pivot(800,400,roll,cameraZ);
 D mx=653-239*u;
 heavens(mx,237,213,t);
 // Moonlit water and the windward side of two islands.
 box(-1600,413,4800,1010,sea);
 line(-1100,414,2100,414,mist,4);
 for(int i=0;i<36;i++){
   D y=424+i*14;
   for(int j=0;j<5;j++){
     D x=-300+j*456+((i*127+154*j)%294)-pan*.17;
     if(x>=-70&&x<1740){
       M(x,y);L(x+83+37*sin(2.7*i+j),y-3);L(x+24,y+3);end((i+j)%5?azur:mist);
     }
   }
 }
 for(int i=0;i<22;i++){
   D y=422.+i*11,x=mx-35+62*cos(i*2.2+t*.93);
   M(x,y);L(x+113+24*sin(i*7.5+t),y+3);L(x+16,y+5);end(i%4?gold:paper);
 }
 cliff(1820-121*u,443,-507,182,navy,sea);
 cliff(148-195*u,416,913,122,0x2437a0,azur);
 push();tr(242-297*u,4);cape(t);pop();
 push();tr(-pan,0);
 // Cantilevered curve above dark rocks.
 // Slender concrete supports face the light from the left.
 push();M(-860,1510);for(int x=-860;x<3450;x+=10)L(pos(x,96));L(3440,1510);clip();
 for(int i=0;i<6;i++){
   D x=-30+i*482,y=grade(x)+49*lane(x),h=147*lane(x);
   M(x-221,y);B(x-136,y+97,x-45,y+h*.67,x-51,y+h+61);
   L(x-57,1250);L(x+47,1250);L(x+39,y+h+53);
   B(x+42,y+h*.69,x+136,y+h*.38,x+241,y-51);
   L(x+235,y-95);L(x-238,y-43);end(tar);
   M(x-182,y+8);B(x-97,y+62,x-31,y+h*.69,x-33,y+h+51);
   L(x-41,1100);L(x-57,1100);L(x-51,y+h+61);
   B(x-45,y+h*.67,x-136,y+97,x-221,y);end(navy);
 }
 pop();
 strip(-860,3460,-14,158,tar);
 strip(-860,3460,-47,-37,paper);
 strip(-860,3460,-38,107,navy);
 strip(-860,3460,103,121,sea);
 strip(-860,3460,124,129,paper);
 for(int k=-680;k<3010;k+=169){
    D x=k;
    strip(x,x+105,59,69,paper);
    V pt=pos(x,-40);
    D h=lane(x);
    box(pt.x-5*h,pt.y-38*h,13*h,42*h,tar);
    box(pt.x-3*h,pt.y-36*h,8*h,10*h,gold);
 }
 strip(-860,3460,-68,-62,tar);
 // This end of the curve is still vacant in the mirror.
 if(t<6.3){pop();pop();return;}
 // Cobalt and vermilion exhaust strokes chase the turn.
 D z=.294*lane(carX)+.065;
 D rotCar=atan(incline(carX));
 V base=pos(carX,3.);
 D endX=carX-441*z;
 for(int k=0;k<3;k++){
    D y=-41+k*15;
    M(pos(endX,y-9));for(int j=1;j<86;j++){D r=j/85.;L(pos(endX-r*(632-49*k),y-9*(1.-r)));}
    for(int j=85;j>=0;j--){D r=j/85.;L(pos(endX-r*(632-49*k),y+5*(1.-r)));}
    end(k==1?gold:k==2?signal:rosewood);
 }
 V source=base+unit(rotCar)* (518*z)+unit(rotCar+pi/2)*(-85*z);
 push();tr(base);rot(rotCar);sc(z);roadster(t,z,true);pop();
 pop();
 pop();
 V v=(source-V{pan,0}-V{800,400})*cameraZ;
 V head=V{800,400}+unit(roll)*v.x+unit(roll+pi/2)*v.y;
 trail(head,t,rotCar+roll);
 star(head.x,head.y,8+12*bump((t-8.20)/.08),paper,1.46);
}
// Exterior insert. The chrome case travels past the door; a reflection
// inside it becomes the next shot as the camera crosses the glass.
void mirror(D t){
 D arrive=E(4.68,5.52,t),through=E(5.89,6.97,t),roll=E(4.90,6.45,t);
 D x=1560-678*arrive-82*roll, y=262+57*arrive+81*through;
 D z=.77+.21*roll+2.78*through*through;
 D angle=-.14+.072*roll+.068*through;
 D streak=E(4.88,5.88,t);
 push();tr(x,y);rot(angle);sc(z);
 // Air flowing over the sill and a slanting chrome windshield pillar.
 bg(navy);
 M(-3850,-130);L(2810,-392);L(2810,800);L(-3850,800);
 P g=grad(0,-170,0,400);stop(g,0,sea);stop(g,.83,azur);paintGrad(g);
 for(int k=0;k<3;k++){
   D offset=2500-1960*(t-4.55)-137*k;
   D py=22+k*43;
   M(offset-2460,py);L(offset,py+16);L(offset-1842,py+22);end(k==1?mist:sea);
 }
 D post=363+230*(1-arrive)+108*roll;
 poly({{post-861,-1060},{post+1223,-1060},{post+1910,620},{post+223,620}},tar);
 poly({{post-837,-1060},{post-780,-1060},{post+318,620},{post+257,620}},paper);
 poly({{post-753,-1060},{post-728,-1060},{post+376,620},{post+351,620}},mist);
 poly({{post-695,-1060},{post-399,-1060},{post+695,620},{post+423,620}},navy);
 // Red enamel door, reflected light and polished beltline.
 M(-3570,293);B(-821,336,289,469,1780,262);L(2740,1500);L(-3570,1500);end(soot);
 M(-3550,302);B(-821,351,289,480,1780,271);L(2740,1500);L(-3570,1500);end(paper);
 M(-3530,350);B(-1004,350,348,535,1820,278);L(2740,1500);L(-3530,1500);end(signal);
 M(-3020,369);B(-555,398,335,542,1544,350);B(712,541,-349,461,-3020,369);end(0xff9657);
 M(-2860,540);B(-521,422,864,635,1880,374);L(2410,1510);L(-3020,1510);end(rosewood);
 M(-2700,462);L(1170,601);L(1210,694);end(shade);
 M(-1026,680);L(1190,451);L(1260,461);end(paper);
 // Chrome foot and swept pedestal.
 M(-381,489);B(-370,440,-232,407,-166,438);L(26,473);B(47,504,-39,509,-381,489);end(shade);
 M(-385,478);B(-353,447,-298,431,-258,430);L(-205,418);
 B(-148,398,-139,302,-169,230);L(-81,203);
 B(-61,345,-58,400,-15,436);L(22,474);B(41,503,-319,484,-385,478);end(soot);
 M(-350,468);B(-244,444,-159,450,-146,318);L(-127,226);L(-84,248);
 B(-99,314,-114,419,-62,452);L(-20,477);end(paper);
 M(-135,393);L(-122,296);L(-110,409);L(-73,451);L(-222,448);end(azur);
 M(-307,467);L(-95,466);L(-65,475);end(0xb4a794);
 // Bullet casing, with a hot rim turned away from the viewer.
 M(-274,-188);B(-91,-413,371,-308,462,-60);
 B(548,145,241,339,-14,333);B(-218,327,-323,189,-333,-34);end(soot);
 M(-62,-278);B(161,-347,454,-185,462,4);
 B(464,132,281,261,154,279);B(331,128,315,-210,-62,-278);end(signal);
 M(153,-255);B(333,-203,429,-118,461,-10);B(382,-123,323,-176,153,-255);end(paper);
 M(235,233);B(366,185,451,89,462,12);B(453,146,334,216,188,262);end(rosewood);
 // Burnished ring, seven contiguous geometric patches of reflected color.
 push();sc(1.143,1);
 circ(0,0,327,soot);
 circ(0,0,317,paper);
 arc(0,0,305,-.50,1.24);stroke(azur,25);
 arc(0,0,305,1.24,2.62);stroke(0xa6bcca,25);
 arc(0,0,305,2.62,3.21);stroke(navy,25);
 arc(0,0,314,1.17,2.46);stroke(paper,8);
 arc(0,0,308,-2.60,-1.64);stroke(mist,12);
 circ(0,0,292,soot);
 ring(0,0,278,0x56505b,5);
 push();arc(0,0,270,0,tau);clip();
 // Recompose the reflected world independently of the outside of the
 // car. By the time the bezel leaves frame this matrix is the identity.
 sc(1./1.143,1);sc(1./z);rot(-angle);
 D follow=E(5.80,6.82,t);
 D reflectedZoom=.495+.505*follow;
 sc(reflectedZoom);
 tr(-mix(681.,800.,follow),-mix(317.,400.,follow));
 panorama(t);
 pop();
 // Light slips across the actual surface of the glass.
 push();arc(0,0,269,0,tau);clip();
 rot(.43);tr(-527+1153*streak,0);
 box(-64,-500,71,1000,paper,.48);box(42,-500,18,1000,paper,.67);
 pop();
 D bright=bump((t-5.45)/.128);
 star(220,-217,13+62*bright,paper,1.43,.09);
 star(-259,164,6+31*bump((t-5.95)/.108),paper,1.28,.09);
 pop();pop();
}
void draw(D t){
 if(t<4.77)lateral(t);
 else if(t<6.93)mirror(t);
 else panorama(t);
 if(t>4.46&&t<5.08){
   D x=1930-4760*ramp(4.46,5.08,t);
   push();tr(x,0);rot(-.25);
   box(-65,-480,2350,2300,navy);box(-18,-440,2200,2200,soot);
   box(2093,-102,29,1840,sea);box(2159,-107,13,1841,paper);
   pop();
 }
}
}
