// The only view is from behind. The curve of the brim, silk, the coast and
// the hanging disc share the same changing angle of the wind.
namespace Rouge{
constexpr C red=0xf34425, verm=0xc11d2b, gold=0xffbe29, butter=0xffedc6,black=0x11141d,
            deep=0x132573,nightSea=0x142a89, blue=0x244bc0;
void scarf(D t){
 auto point=[&](D u,int j,D side){
  D wave=sin(7.4*u-2.25*t+j*1.74)+.22*sin(12.2*u-2.9*t);
  D w=mix(20.,41+66*u+15*sin(7*u-3.22*t+2*j),S(0,.164,u));
  D drift=169+146*sin(t*.86+.7)+133*E(3.45,6.04,t);
  return V{-140-u*1630,211+11*j+67*j*S(0,.129,u)+u*(j?164:-drift)+u*166*wave+side*w};
 };
 for(int j=1;j>=0;j--){
  auto band=[&](D a,D b,C c){
   M(point(0,j,a));for(int i=1;i<=136;i++)L(point(i/136.,j,a));
   for(int i=136;i>=0;i--)L(point(i/136.,j,b));end(c);
  };
  band(-1,1,j?0x9f182b:red);band(.36,.418,j?red:butter);band(.61,.76,j?black:verm);
 }
}
void coast(D t){
 D s=E(-.58,6.4,t);
 bg(gold);
 push();tr(53-158*s,8+28*s);
 rect(-2000,-1200,4000,2400);
 P sky=grad(0,-388,0,202);stop(sky,0,0xf8782c);stop(sky,1,0xffcc41);paintGrad(sky);
 circ(363,-116+50*s,333,butter);
 // A stepped harbour recedes to the right of the figure.
 M(-1750,-36);L(-938,-86);L(-773,-73);L(-681,-43);L(-633,-44);
 L(-524,-4);L(-454,2);L(-314,65);L(-250,98);L(-1765,133);end(0xf46730);
 M(475,101);L(643,46);L(692,46);L(751,17);L(866,9);L(899,-9);L(1093,-26);L(1260,-117);L(1683,170);end(0xf67930);
 M(-1570,94);L(1706,94);L(1706,1270);L(-1570,1270);end(blue);
 for(int i=0;i<20;i++){
   D y=95+i*13,x=390+13*cos(i*13.7+t*2.14),w=198-i*7.8+19*sin(1.3*t+i);
   box(x-w,y,w*2,8.-i*.29,gold);
   box(x-w*.63+28*sin(i*2.68+t),y,1.31*w,8-i*.29,butter);
 }
 for(int i=0;i<30;i++){
  D x=-872+i*75+12*sin(t*2.88+i), y=107+fmod(i*47.,128.);
  if(x>110&&x<614)continue;
  poly({{x,y},{x+78,y},{x+9,y+4.}},i%4?0x789fe4:butter);
 }
 M(-1721,-42);L(-810,63);L(-744,92);L(-651,75);L(-632,97);L(-525,108);L(-346,157);L(-1211,490);end(deep);
 // Negative space between a trio of sails.
 for(int i=0;i<3;i++){
  D u=.37+i*.18;push();tr(495+i*99-8.8*t,127+9*i+3.1*sin(t*1.54+i));sc(u);rot(.04*sin(t*2+i));
  poly({{-73,0},{66,0},{44,14},{-43,14}},black);
  poly({{-48,-6},{9,-156},{9,-6}},i==1?verm:butter);poly({{18,-9},{18,-110},{56,-9}},black);pop();
 }
 pop();
}
void hat(D t,D angle){
 push();tr(-15,-41);rot(angle);
 // Ribbon and crown. The outside ellipse and the inside of the brim have
 // different curvatures, so a tilt reveals an ultramarine underlay.
 M(-338,-53);B(-276,-303,-295,-333,-208,-352);
 B(-41,-392,218,-367,244,-307);L(322,-61);end(black);
 M(55,-364);B(214,-358,230,-333,244,-307);L(292,-157);L(265,-159);
 B(230,-327,199,-342,55,-364);end(deep);
 M(-325,-133);B(-121,-181,147,-183,300,-149);L(314,-79);L(-342,-59);end(verm);
 M(-326,-148);B(-116,-196,127,-192,294,-162);L(308,-107);
 B(145,-134,-169,-124,-337,-78);end(red);
 M(-321,-144);B(-107,-190,159,-193,293,-159);stroke(gold,3.9);
 // Tucked grosgrain bow.
 M(-222,-139);L(-327,-184);L(-322,-106);L(-216,-124);L(-159,-179);L(-201,-179);end(verm);
 poly({{-317,-108},{-319,-162},{-231,-129}},red);
 poly({{-236,-153},{-216,-153},{-214,-107},{-243,-107}},0xff8e33);
 D flutter=18*sin(1.77*t);
 M(-814,77+flutter);B(-620,-162,434,-217,764,-37-flutter*.61);
 B(813,23-flutter*.61,366,105,-115,119);B(-615,132,-842,89+flutter,-814,77+flutter);end(black);
 M(-813,77+flutter);B(-439,-69,492,-115,764,-37-flutter*.61);
 B(778,-5,488,65,204,85);L(-184,129);
 B(-488,131,-769,112+flutter,-813,77+flutter);end(deep);
 M(-813,77+flutter);B(-394,-64,447,-115,764,-37-flutter*.61);
 B(664,-61,423,-38,160,22);B(-250,117,-745,112+flutter,-813,77+flutter);end(black);
 M(-801,74+flutter);B(-491,-94,477,-160,753,-39-flutter*.61);
 B(543,-162,-490,-113,-801,74+flutter);end(butter);
 M(-815,76+flutter);B(-634,129+flutter,467,107,760,-34-flutter*.61);stroke(blue,8);
 // Small glimmer carried by the ribbon.
 D f=E(1.54,5.97,t);D x=-254+493*f;D y=-179+.000388*sq(x-28);
 D glint=sin(pi*f);
 if(glint>0)star(x,y,15*glint,butter,1.38,.02);
 pop();
}
void draw(D t){
 D turn=E(.08,4.43,t),lift=E(3.68,7.42,t),pull=E(6.89,9.24,t);
 D zoom=1.63-.77*turn+.086*lift+.42*pull;
 D spin=.094-.113*lift-.045*turn;
 D sway=.11*sin(2.44*t+.42)+.079*cos(1.22*t);
 V stud={147,66},jewel=stud+unit(pi*.5+sway)*119;
 D ringUp=E(7.61,10.99,t), aim=E(7.24,9.63,t);
 D cx=582+99*turn+23*lift, cy=424-119*(1-turn)-17*lift;
 D z=zoom*exp(2.972*ringUp);
 V jc=V{cx,cy}+unit(spin+atan2(jewel.y,jewel.x))*(zoom*hypot(jewel.x,jewel.y));
 push();tr(ler(jc,{800,400},aim));sc(z);rot(spin);tr(-jewel.x,-jewel.y);
 coast(t);
 // Backswept cut, the nape and the dip of the dress.
 M(-107,151);L(102,127);B(75,313,383,260,517,482);L(857,985);
 L(-968,922);L(-552,439);B(-441,278,-135,334,-107,151);end(black);
 M(-107,151);L(93,117);B(76,203,147,263,237,290);
 L(77,512);L(-264,294);B(-186,284,-112,248,-107,151);end(0xf59453);
 M(-67,174);L(77,136);B(96,272,168,244,235,291);
 L(75,500);L(72,335);end(butter);
 M(-147,263);L(116,248);L(44,376);end(0xc04629);
 M(68,500);L(239,287);L(276,306);L(248,313);end(blue);
 M(82,514);L(-292,300);L(-359,301);L(-229,342);end(deep);
 // Bob haircut viewed from the sea wall. No facial planes.
 M(-161,-164);L(152,-168);B(217,-63,177,72,134,116);
 B(36,199,-55,182,-202,150);L(-330,171);
 B(-281,157,-255,102,-249,16);end(black);
 M(-232,-25);B(-223,76,-273,169,-411,159);
 B(-307,192,-233,174,-159,159);L(-103,1);end(black);
 for(int i=0;i<7;i++){
    M(-167+17*i,-34);B(-201+i*21,165,-271+i*33,166,-321+i*36,150);
    stroke(i==4?0x5787d7:deep,3.4+.51*i);
 }
 // Reflected rim of the water on the bob.
 M(154,-23);B(139,120,52,146,-102,151);B(32,189,189,110,173,-34);end(0x1b3182);
 hat(t,-.036-.173*turn-.073*lift+.03*sin(1.7*t));
 scarf(t);
 // Silk tied around the collar, matching the shape of the long tails.
 M(-104,180);B(-31,211,48,209,110,173);L(128,231);
 B(25,263,-46,279,-147,252);L(-154,201);end(verm);
 M(-118,168);B(-62,204,83,185,116,170);L(109,213);
 B(59,236,-39,250,-146,207);end(red);
 M(-93,214);B(-47,229,54,222,109,201);stroke(butter,3.2);
 poly({{-163,163},{-92,188},{-112,250},{-178,252},{-191,203}},red);
 poly({{-182,202},{-131,217},{-111,250},{-173,253}},verm);
 // A tiny gold hinge on the dark silhouette.
 circ(stud.x,stud.y,15,black);circ(stud.x,stud.y,10,gold);
 line(stud.x,stud.y,jewel.x,jewel.y,black,9);line(stud.x,stud.y,jewel.x,jewel.y,gold,5);
 push();tr(jewel);rot(sway);
 D radius=49+19*E(7.13,10.36,t);
 circ(0,0,radius+11,black);circ(0,0,radius+6,gold);circ(0,0,radius,red);
 line(0,-radius-14,0,-radius-4,gold,5);
 ring(0,0,radius*.75,verm,2.4,1-E(8.2,9.5,t));
 circ(0,0,9.7-9.34*ringUp,black);
 star(29,-41,(12+39*bump((t-6.88)/.23)+26*bump((t-7.67)/.16))*(1-S(8.24,9.27,t)),butter,1.39,.12);
 pop();pop();
 D curtain=E(-.03,1.59,t);
 if(curtain<1){
  push();tr(800,400);rot(-.141);
  for(int j=-6;j<=6;j++)box(-1280,j*119-61,2560,122*(1-curtain),butter);
  pop();
 }
}
}
