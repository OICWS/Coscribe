// 21 5/6 – 32 3/4. A groove lifted off the record becomes a keyboard.
namespace Vinyl {
constexpr C charcoal=0x141518, red=0xf34425, linen=0xf7eed6, blue=0x243fc8, gold=0xffbf29,
            berry=0xa81f25, midnight=0x152665, shadow=0x0c101f, slate=0x33354b;
constexpr V center={555,403};
constexpr D theta=.668, rad=319;
V needle(){return center+unit(theta)*rad;}
void slice(D r,D R,D a,D b,C c,D opacity=1){
 M(unit(a)*r);L(unit(a)*R);arc(0,0,R,a,b);L(unit(b)*r);arcn(0,0,r,b,a);closepath();end(c,opacity);
}
void groove(D radius,D a,D b,C c,D weight,D opacity=1){
 arc(0,0,radius,a,b);stroke(c,weight,opacity);
}
void platter(D t,D shrink){
 push();tr(center);
 D spin=1.27*t-.22*sin(1.17*t)-2.7;
 // Separation between the metal platter and the record, printed as successive shadows.
 circ(18,19,437,midnight);circ(10,10,436,charcoal);
 circ(5,6,434,linen);circ(2,2,431,blue);
 circ(0,0,429,charcoal);ring(0,0,425,0x33343c,2);
 circ(0,0,411,shadow);
 for(int j=0;j<2;j++){
   D a=-.941+pi*j+.1*sin(spin*.85);
   slice(155,411,a-.28,a+.37,0x242539);
   slice(155,411,a-.16,a+.23,0x333449);
   slice(155,411,a-.013,a+.151,0x4c5266);
   slice(155,411,a+.086,a+.113,0x928e87);
   slice(155,411,a+.312,a+.33,0x5a5a6b);
   slice(155,411,a+1.19,a+1.51,0x182358);
   slice(155,411,a+1.24,a+1.34,0x273b9e);
 }
 for(int n=0;n<52;n++){
   D r=166+n*4.68;
   ring(0,0,r,charcoal,1.43,.92);
   ring(0,0,r+1.26,linen,.83,.20-.09*R(n));
 }
 for(int n=0;n<5;n++){
   D r=188+46*n;
   ring(0,0,r,shadow,n%2?6:3.3);
   ring(0,0,r+2.9,0x435377,1);
 }
 for(int n=0;n<19;n++){
   D r=163+249*R(n,23),a=spin+R(n,77)*tau;
   groove(r,a,a+.16+R(n,9)*.86,n%3?linen:sky,1.02+R(n),.29+.43*R(n,36));
 }
 ring(0,0,413,linen,1.44,.72);ring(0,0,420,blue,1.13,.72);
 groove(420,spin,spin+.85,linen,4.5);groove(418,spin+2.1,spin+2.62,linen,1.72);
 circ(0,0,161,charcoal);ring(0,0,159,0x61667b,1.6);
 // An eclipse, set off-center like a silk-screen record label.
 push();rot(spin);
 circ(0,0,147,red);
 push();arc(0,0,147,0,tau);clip();
 circ(-99,-112,100,berry);circ(-102,-116,100,linen);
 circ(-87,-76,45,blue);circ(-65,-91,35,linen);
 star(-93,-64,20,gold,1.38,.10);
 for(int n=0;n<9;n++){
   D y=58+n*10;
   line(-145,y,145,y,n<2?berry:charcoal,1.67+n*.35);
 }
 circ(89,74,34,gold);
 star(78,-53,13,linen,1.42,.0);
 pop();
 ring(0,0,140,charcoal,1.45,.83);
 pop();
 D a=S(.12,1.48,t);
 ring(0,0,39,berry,1.6,a);ring(0,0,36,linen,.73,a*.63);
 circ(0,0,mix(12.2/shrink,14.,a),charcoal);
 if(a>.001){
   push();sc(a);circ(0,0,8,linen);slice(0,8,-.34,2.57,gold);
   circ(-1.4,-2,2.8,charcoal);pop();
 }
 pop();
}
void arm(D t){
 const V pivot={1424,94};
 const V tip=needle();
 D drop=E(1.72,3.924,t);
 D fall=1-drop;
 D heading=atan2(pivot.y-tip.y,pivot.x-tip.x);
 D length=hypot(pivot.x-tip.x,pivot.y-tip.y);
 D turn=-.915*fall;
 push();tr(pivot);
 circ(26,29,144,midnight);circ(0,0,143,charcoal);circ(0,0,132,linen);
 circ(0,0,124,red);ring(0,0,113,charcoal,2.3);circ(0,0,100,charcoal);
 for(int i=0;i<18;i++){
   D a=1.42+i*.094;
   M(unit(a)*103);L(unit(a)*(i%3==0?119:112));stroke(charcoal,2.2);
 }
 push();rot(heading+turn);tr(-length,0);
 for(int side=0;side<2;side++){
   bool sh=!side;
   push();
   if(sh)tr(-7-fall*13,23+fall*42);
   auto steel=[&](C c){return sh?midnight:c;};
   auto shaft=[&](D y,D thick,C col){
     M(88,51+y);L(287,79+y);B(357,89+y,395,78+y,457,60+y);L(length-127,2+y);L(length+14,y);
     stroke(steel(col),thick);
   };
   shaft(0,43,charcoal);
   if(!sh){shaft(0,32,linen);shaft(7,13,0xd19639);shaft(1,7,gold);shaft(-11,1.75,charcoal);}
   push();tr(0,39);rot(.1396);
   box(112,-23,56,47,steel(charcoal));
   for(int i=0;i<4;i++)box(120+i*11,-19,4,39,steel(linen));
   poly({{-6,-53},{117,-37},{144,-13},{143,34},{19,34},{-13,-4}},steel(charcoal));
   poly({{-1,-45},{113,-30},{124,-14},{118,14},{24,14},{-5,-11}},steel(red));
   poly({{-1,-45},{113,-30},{124,-14},{7,-30}},steel(gold));
   poly({{25,14},{118,14},{129,10},{129,25},{35,25}},steel(berry));
   poly({{3,-44},{-1,-55},{38,-52},{89,-85},{99,-78},{46,-22}},steel(charcoal));
   poly({{8,-48},{38,-47},{91,-81},{92,-76},{44,-30}},steel(linen));
   for(int j=0;j<2;j++){
     circ(61+j*31,-8,10,steel(charcoal));
     circ(61+j*31,-8,6,steel(linen));
     line(58+j*31,-11,64+j*31,-5,steel(charcoal),2.7);
   }
   pop();
   if(!sh){
    M(15,37);L(0,0);L(-6,1);L(5,41);end(linen);
    circ(0,0,5.3,charcoal);circ(-1,-1,2.4,gold);
   }
   pop();
 }
 pop();
 push();rot(heading+turn);
 box(-146,-32,245,64,charcoal);
 box(-126,-24,202,48,gold);
 box(-115,-19,187,14,linen);
 box(48,-40,115,80,charcoal);
 for(int i=0;i<7;i++)box(61+i*14,-31,7,62,linen);
 circ(0,0,70,charcoal);ring(0,0,59,linen,4);
 circ(0,0,47,gold);slice(0,47,.23,pi+.23,0xd77729);
 circ(0,0,28,charcoal);circ(0,0,15,linen);
 line(-11,0,11,0,charcoal,4);
 pop();pop();
}
struct Ribbon {
 D t,scroll,reach,wide,step,inkOut;
 D u(D n){return 17.5*n+.57*n*n;}
 D x(D n){return needle().x+u(n);}
 D y(D n){
   D d=u(n);
   D a=.007*d/(1+d/3600.)-.34*(t-6.7);
   return needle().y-206*S(0,420,d)-1.26*d*exp(-d/197)
      -185*sin(a)*S(0,240,d)+47*sin(a*1.91)*S(0,1300,d);
 }
 D h(D n){return (42+wide*(96+150*S(200,2400,u(n))))*(.06+.94*S(0,124,u(n)));}
 // A score is the first strip of ivory. Its five lines become the edges of a keyboard.
 V P(D n,D v,D stairN){
    D d=u(n);
    D height=h(n);
    D keyx=x(n)+v*height*.21;
    D keyy=y(n)+v*height;
    D newx=scroll+800+100*(n-65-.030)+(v+.38)*112;
    D newy=390-37*(stairN-65)+(v+.38)*615;
    return{mix(keyx,newx,step),mix(keyy,newy,step)};
 }
 V p(D n,D v){return P(n,v,n);}
 void mark(D endN,D v,C c,D weight,D alpha=1){
   if(endN<=0||alpha<.001)return;
   M(p(0,v));
   for(D n=.31;n<endN;n+=.31)L(p(n,v));
   L(p(endN,v));stroke(c,weight,alpha);
 }
 void ribbon(D sn,D en,D a,D b,C c,D alpha=1){
   if(en<=sn||alpha<.001)return;
   M(p(sn,a));
   for(D n=sn+.32;n<en;n+=.32)L(p(n,a));
   L(p(en,a));L(p(en,b));
   for(D n=en-.32;n>sn;n-=.32)L(p(n,b));
   L(p(sn,b));closepath();end(c,alpha);
 }
 void draw(){
   D ful=(sqrt(17.5*17.5+4*.57*max(0.,reach))-17.5)/1.14;
   D on=min(ful,62*E(4.8,7.05,t)+48*E(6.36,8.33,t));
   if(ful<.001)return;
   D sv=-.50;
   for(int i=0;i<5;i++){
     C paint[]={gold,linen,red,charcoal,linen};
     D endN=max(0.,ful-i*.64);
     mark(endN,sv+i*.25,paint[i],i==0?5.8:3.8,1-E(6.42,6.78,t));
   }
   D down=1-inkOut;
   D flare=S(.24,4.10,on);
   D n0=max(0.,on-2.);
   if(on>=.01){
    ribbon(.15,n0,.45,.66,blue,.98*down*flare);
    ribbon(.15,n0,.61,.675,red,down*flare);
    ribbon(.15,n0,.675,.702,gold,down*flare);
    ribbon(.01,n0,-.53,.52,charcoal,flare*(1-step));
    mark(n0,-.55,red,4,flare*down);
    mark(n0,-.62,linen,1.43,flare*down);
    int last=min(109,(int)ceil(on));
    for(int i=0;i<last;i++){
       D f=E(i,i+3.3,on)*flare;
       if(f<.001||x(i)-scroll>2000||x(i+1)-scroll<-430)continue;
       D a= -.48*f+step*.10;
       D b=  .47*f+step*.05;
       D rise=(.052*bump((i-on+4.2)/2.7)+.014*sin(i*.78-t*4.5))*S(0,12,i)*down;
       D lift=rise*bump((t-7.44)/1.61);
       a-=lift;b-=lift;
       D gap=.017+.013*step;
       V A=P(i+gap,a,i),B=P(i+1-gap,a,i),C=P(i+1-gap,b,i),T=P(i+gap,b,i);
       V edge={.6,(7.+17.*wide)*down};
       poly({T,C,C+edge,T+edge},mixColor(i),f);
       poly({A,B,C,T},linen,f);
       if(i%7==3)poly({A,B,ler(B,C,.17),ler(A,T,.17)},0xe3b475,.35*f*down);
    }
    for(int i=1;i<last;i++){
       int m=i%7;
       if(m==0||m==3||x(i)-scroll>2000||x(i)-scroll<-350)continue;
       D f=E(i+.7,i+3.4,on)*flare;
       if(f<.001)continue;
       D a=-.505*f+.065*step;
       D b=.102*f+.046*step;
       D w=.286;
       V A=P(i-w,a,i),B=P(i+w,a,i),C=P(i+w,b,i),T=P(i-w,b,i);
       V cut={2.,8+10*wide};
       poly({A,B,C+cut,T+cut},charcoal,f);
       poly({T,C,C+cut,T+cut},0x323956,f*down);
       M(A);L(T);stroke(blue,1.4,f*down);
    }
   }
   if(on>2&&on<54){V q=p(n0,-.47);star(q.x,q.y,28*S(2,10,on)*S(51,37,on),linen,1.55,.15);}
   if(ful<50)star(p(ful,sv).x,p(ful,sv).y,31*S(0,5,ful)*S(49,44,ful),gold,1.56,.22);
 }
 C mixColor(int i){return blend(i%7==2?gold:red,charcoal,inkOut);}
};
void draw(D t){
 t=clamp(t,0.,10.9167);

 D scroll=3490*E(4.11,10.78,t);
 D length=5860*E(3.80,10.08,t)+488*E(3.85,5.47,t);
 D grow=S(4.57,7.38,t);
 D stair=E(8.4,10.72,t);
 D inkOut=E(8.22,9.84,t);
 D zoom=exp(log(24.)*(1-out(.02,3.11,t)))+.104*S(2.34,4.19,t)-.104*S(4.2,5.73,t);
 V v=needle();
 D focal=E(.29,2.9,t);
 V pos=ler(center,{800,400},focal);
 pos=ler(pos,v,S(2.58,4.1,t)*.12);
 pos=ler(pos,{800,400},S(4.12,5.37,t));
 bg(charcoal);
 push();tr(800,400);sc(zoom);tr(-pos.x,-pos.y);
 // Turntable and its bold diagonal of ultramarine enamel.
 push();tr(-scroll*.76,0);
 poly({{-260,-205},{1280,-205},{590,915},{-260,915}},linen);
 poly({{342,900},{1106,-200},{2350,-200},{1558,940}},blue);
 poly({{394,900},{1158,-200},{1198,-200},{434,900}},midnight);
 poly({{1414,900},{2178,-200},{2350,-200},{1586,900}},red);
 poly({{1512,900},{2276,-200},{2310,-200},{1546,900}},gold);
 if(scroll<2230){
  star(118,105,33,red,1.44,.24);
  star(65,154,8,charcoal,1.68,.24);
  star(88,121,5,blue,1.38,.24);
  for(int i=0;i<11;i++)line(-50,609+i*15,126,797+i*15,charcoal,2);
 }
 pop();
 if(scroll>100){
  push();tr(-scroll*.52,0);
  D sun=E(5.22,6.54,t);
  D ebb=E(7.75,9.76,t);
  D alt=366+827*ebb;
  push();tr(2120,alt);
  circ(0,0,305*sun,red);
  push();arc(0,0,305*sun,0,tau);clip();
  for(int j=0;j<14;j++){
    D d=17+j*20;
    line(-325,d,325,d,j<6?berry:charcoal,1.45+j*.76);
  }
  pop();
  D moon=E(6.83,8.72,t);
  circ(mix(230,-54,moon),-145+102*moon,168*sun,gold);
  circ(mix(320,40,moon),-193+79*moon,156*sun,charcoal);
  star(mix(160,-99,moon),-156+173*moon,19*sun,linen,1.58,.3);
  pop();
  pop();
  push();tr(-scroll*.24,0);
  vector<V> stars;
  for(int i=0;i<40;i++){
   D x=1522+1450*R(i,7),y=55+680*R(i,514);
   D sz=2+sq(R(i,997))*16;
   D dist=hypot(x-scroll*.24-2120+scroll*.52,y-alt);
   bool good=true;for(auto p:stars)if(hypot(p.x-x,p.y-y)<82)good=false;
   if(!good)continue;
   stars.push_back({x,y});
   star(x,y,sz*(1-inkOut)*S(310*sun+20,310*sun+55,dist),i%4==0?gold:linen,1.4,.18);
  }
  pop();
 }
 push();tr(-scroll,0);
 if(scroll<1240)platter(t,zoom);
 if(scroll<1840)arm(t);
 Ribbon score={t,scroll,length,grow,stair,inkOut};
 score.draw();
 D sparkle=41*bump((t-3.94)/.18);
 if(sparkle>.03)star(v.x,v.y,sparkle,linen,1.45,.23);
 pop();pop();
}
}
