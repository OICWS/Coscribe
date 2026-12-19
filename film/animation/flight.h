namespace Wing{
constexpr C verm=0xf64424,nightBlue=0x112471,inkBlue=0x11142d,azure=0x254bca,paper=0xffefcc,blonde=0xffbf28,guava=0xdf2638;
void stratus(D x,D y,D w,C c,bool stripe){
 push();tr(x,y);sc(w/500.);
 // Long tapering cloud. A flat bottom cut out with a single knife.
 M(-268,0);B(-142,-3,-147,-39,-59,-35);B(18,-117,102,-29,110,-28);
 B(126,-30,139,-30,156,-21);L(298,0);end(c);
 if(stripe)poly({{-111,11},{312,10},{69,19}},c);
 pop();
}
void firmament(D t){
 D morning=E(3.73,6.03,t), flight=E(.04,5.94,t);
 D tilt=E(2.61,5.32,t);
 D sweep=E(6.37,10.8,t);
 bg(nightBlue);
 push();pivot(800,400,-.203+.44*E(.23,3.39,t)-.439*tilt+.13*sweep,1.);
 rect(-1600,-1320,4840,3850);P sky=grad(0,-65,0,990);stop(sky,0,0x102060);stop(sky,.63,0x224ece);stop(sky,1,0x5397e4);paintGrad(sky);
 V stars[]={{-85,184},{86,99},{236,198},{303,373},{362,47},{526,149},{648,312},{756,52},{892,221},{968,98},{1121,185},{1217,22},{1347,313},{1492,157},{1705,290},{1612,43},{1798,115},{2003,48},{1992,250},{2199,210},{2354,2},{1893,398},{527,-120},{1189,-186},{1333,-40},{1667,-184},{2346,328}};
 for(int i=0;i<int(size(stars));i++){
    auto p=stars[i]+V{-53*t,120*sin(.65*t)};
    D r=2.89+.71*cos(t*3.+i);
    if(i%5==2)star(p.x,p.y,r*4.8,paper,1.25);else circ(p.x,p.y,r,paper);
 }
 D exit=E(9.21,11.03,t);
 D sunX=1860-520*flight-510*morning-271*sweep,sunY=393-81*flight+50*morning, r=182+193*flight+48*sweep;
 sunX=mix(sunX,800,exit); sunY=mix(sunY,400,exit); r+=724*exit;
 circ(sunX,sunY,r+4,guava);
 push();arc(sunX,sunY,r,0,tau);clip();
 rect(sunX-r-4,sunY-r-4,2*r+8,2*r+8);P light=grad(0,sunY-r,0,sunY+r);stop(light,0,blend(blonde,verm,exit));stop(light,.42,verm);stop(light,1,blend(guava,verm,exit));paintGrad(light);
 for(int k=0;k<19;k++)box(sunX-r-3,sunY+21*k,2*r+6,1.4+.69*k,0xd12335,1-exit);
 pop();
 for(int i=0;i<13;i++){
   D x=-60+612*i+159*sin(24.67*i)-510*t;
   D y=1111*exit+(i%2?438:711)+96*cos(4*i)+143*sin(.885*t);
   if(x>-600 && x<2300)stratus(x,y,540+i%4*119,i%3==0?0x609edd:0x88c5e8,true);
 }
 for(int j=0;j<3;j++){
  C col=j==0?0xf7eece:j==1?nightBlue:inkBlue;
  for(int i=0;i<15;i++){
   D x=-445+i*758- (592+132*j)*t-291*flight;
   if(x>2480||x<-900)continue;
   D y=920*exit+755+118*j+85*sin(i*2.86+j)-231*sin(.78*t-.13*j)+56*flight;
   stratus(x,y,1435+141*sin(i*2.77),col,false);
   box(x-568,y-2,1238,592,col);
  }
 }
 pop();
}
// The plane draws four printing inks across the sky. The arc sampled
// behind it is continuous in camera space, so the trails don't detach.
V lead(D t){
 D intro=E(-.29,2.76,t),rise=E(2.72,5.39,t);
 D swell=E(5.71,7.33,t),bank=E(7.14,9.19,t);
 D x=1206-585*intro+316*rise-137*swell+135*bank+1070*E(9.62,11.66,t);
 D y=202+282*intro-179*rise+127*swell-96*bank+46*sin(2.08*t)*S(0,1.2,t)-718*E(9.53,11.31,t);
 return{x,y};
}
V pos(D t,D delay){
 V h=lead(t-delay);
 D q=S(.07,2.77,t);
 return h+V{-(850+673*q)*delay, delay*(369-456*q+404*E(2.64,4.76,t))+145*delay*sin(5.42*(t-delay)*.48)};
}
D heading(D t){V a=pos(t,0)-pos(t,.001);return atan2(a.y,a.x);}
void plume(D t,D size){
 D out=E(5.17,6.69,t);
 if(out>.999)return;
 auto lane=[&](D v,D spread){
  D q=v*1.49;
  V a=pos(t,q);V b=pos(t,q+.001);
  D h=pow(S(0,.73,q),.56);
  D wide=(.043*size+226*h)*(.85+.15*sin(2.35*t-3*q));
  wide*=S(out-.13,out+.19,v);
  return a+unit(atan2(a.y-b.y,a.x-b.x)+pi/2)*(spread*wide);};
 D bands[]={-1.,-.79,-.69,-.17,.65,.74,.91,1.};
 C inks[]={paper,nightBlue,blonde,verm,inkBlue,paper,inkBlue};
 for(int j=0;j<7;j++){
  M(lane(out,bands[j]));for(int i=1;i<=88;i++)L(lane(out+(1-out)*i/88,bands[j]));for(int i=88;i>=0;i--)L(lane(out+(1-out)*i/88,bands[j+1]));end(inks[j]);
 }
}
void bird(D x,D y,D width,D a,D phase,D spread,C coat,C shade,bool focus){
 push();tr(x,y);rot(a);sc(width/400.);
 D up=.72+.28*cos(phase);
 D flap=.52+.48*cos(phase-.47);
 D k=spread;
 // Two blades of tail, black below the fold.
 const V fan={-90,-6};
 V low=ler({-119,59},{-313,89+26*up},k);
 V high=ler({-117,-36},{-262,-47-33*flap},k);
 V seam=ler({-29,36},{-157,2},k);
 poly({{-12,10},low,seam,high,{-8,-7}},coat);
 poly({low,seam,{17,2}},shade);
 // Folded far wing, tilting forward from the shoulders.
 V tip=ler({-137,-142},{-123+55*up,-331*up},k);
 V elbow=ler({-74,-94},{44+36*up,-166*flap-64},k);
 poly({fan,tip,elbow,{85,-3}},shade);
 poly({tip,elbow,{19,-73*k}},coat);
 poly({tip,{-2,-74*k},fan},focus?blonde:shade);
 // Rounded breast, split into two long facets.
 M(-141,-12);L(57,-37);B(76,-39,93,-50,123,-39);L(156,-23);
 L(121,-7);B(52,26,8,48,-69,13);L(-150,31);end(coat);
 poly({{151,-24},{115,2},{-143,31},{1,5}},shade);
 poly({{145,-28},{193,-20},{132,-12}},focus?inkBlue:shade);
 if(width>149){
   circ(118,-28,5.3,focus?inkBlue:shade);
   circ(119.3,-29.3,1.35,paper);
 }
 // Wing folds towards the viewer and back, with one clean diagonal
 // visible in projection on the downbeat.
 V joint={34-63*flap,48+93*flap};
 V vane={-167-47*flap,118+204*flap};
 if(k<1){joint=ler({-29,23},joint,k);vane=ler({-148,84},vane,k);}
 poly({{-112,2},vane,joint,{66,-4}},coat);
 poly({{-112,2},vane,{-24,59*k}},shade);
 poly({vane,{-21,59*k},joint},focus?0xffc030:coat);
 if(focus){
   poly({vane,{7,61*k},joint},verm);
   poly({{66,-4},joint,{-40,5}},paper);
   poly({{-37,-8},{-86,4},{16,5}},0xedac34);
 }
 pop();
}
void group(D t){
 D open=E(4.57,6.19,t);
 if(open<.0001)return;
 V p=lead(t);
 // Nested V, alternately seen against the sun and the night.
 V rel[]={{-310,-216},{-489,-109},{-562,-271},{-691,-192},{-811,-344},{-383,209},{-584,191},{-531,318},{-786,341},{-706,240}};
 for(int j=0;j<10;j++){
   D u=E(4.69+.13*j,6.83+.12*j,t);
   D disperse=E(7.98+j*.063,10.43+.08*j,t);
   V q=rel[j];
   D x=p.x+q.x-1330*(1-u)+98*disperse+20*sin(2*t+j);
   D y=p.y+q.y*(.93+1.91*disperse)+1120*E(9.18,10.91,t)*(j>=5 ? 1:-1)+24*cos(2.94*t+j*1.91);
   D w=100-4.3*(j%5);
   bird(x,y,w,-.15+.26*sin(t*1.6+.35*j)-.81*disperse*(j<5?1:-1),4.52*t+.71*j,1,paper,0x7fb4ea,false);
 }
}
void draw(D t){
 if(t<1.6)Riviera::draw(262./24);
 push();
 if(t<1.6){
   V p=lead(.0);
   D r=23+4780*E(-.08,1.8,t);
   push();tr(p);rot(.10+.37*E(.0,1.58,t));
   M(-r,0);B(-r*.17,-r*.09,-r*.11,-r*.16,0,-r);B(r*.1,-r*.16,r*.16,-r*.079,r,0);B(r*.16,r*.08,r*.13,r*.17,0,r);B(-r*.1,r*.16,-r*.15,r*.082,-r,0);
   ink(paper);cairo_fill_preserve(cr);clip();
   pop();
   // A second, inset star cuts through the ivory star, revealing sky.
   tr(p);D a=.10+.37*E(.0,1.58,t);rot(a);r=max(.01,r*.84-24);
   M(-r,0);B(-r*.17,-r*.09,-r*.11,-r*.16,0,-r);B(r*.1,-r*.16,r*.16,-r*.079,r,0);B(r*.16,r*.08,r*.13,r*.17,0,r);B(-r*.1,r*.16,-r*.15,r*.082,-r,0);clip();rot(-a);tr(-p.x,-p.y);
 }
 firmament(t);
 V p=lead(t);
 D z=87+231*E(.31,2.81,t)+163*E(2.72,4.16,t)-201*E(4.13,5.56,t);
 D a=heading(t);
 D fold=E(4.78,5.87,t);
 D soar=E(7.06,8.89,t);
 plume(t,z);group(t);
 if(fold<1){
   push();tr(p);rot(a);sc(1,max(.002,(1-fold)*(.82+.18*cos(t*2.94))));
   dart(-9,13,z+5,.78,inkBlue,inkBlue,inkBlue);
   dart(0,0,z,.78,blonde,verm,inkBlue);
   // pale rim catches the rising sun
   M(-.319*z,-.388*z);L(.692*z,-.002*z);L(-.288*z,-.344*z);end(paper);
   pop();
 }
 if(fold>.00001){
   D phase=(t-5.98)*3.44;
   push();tr(p);rot(-.217+.26*sin(2.04*t)-.68*E(9.37,10.87,t));
   sc(1.,max(.0001,fold));
   bird(0,0,278+94*E(5.3,6.7,t)+82*soar,0,phase,fold,paper,0x78abe2,true);
   pop();
 }
 D shine=E(4.81,5.4,t)*(1.-E(5.4,6.17,t));
 if(shine>.001)star(p.x,p.y,253*shine,paper,.57+.76*shine,.16);
 pop();
}
}
