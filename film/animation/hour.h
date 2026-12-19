namespace Platform{
constexpr C carbon=0x141518,card=0xf7eed6,signal=0xf34425,lemon=0xffbd29,marine=0x192e94;
void man(D t){
 // Heel on the lip of the step, body leaning into the wind.
 push();tr(742,427);sc(1.01);
 D wind=sin(4.7*t)+.37*sin(8.6*t);
 D look=E(3.6,5.78,t),arrival=E(1.72,2.38,t);
 poly({{-21,-107},{8,-95},{-11,-5},{-10,0},{-39,0},{-33,-16}},carbon);
 poly({{-10,-7},{2,-2},{2,0},{-31,0}},carbon);
 poly({{-4,-107},{29,-110},{32,-74},{28,-13},{34,-7},{46,-3},{46,0},{6,0},{4,-17}},carbon);
 // shoulder and raised collar
 M(-21,-217);L(26,-236);L(29,-219);L(52,-195);L(45,-133);L(55,-86);L(-80,-75);
 B(-50,-115,-55,-173,-48,-184);L(-23,-203);L(-35,-230);end(carbon);
 M(-43,-184);B(-56,-148,-64,-111,-130,-93+wind*7);
 B(-101,-97+wind*6,-87,-49+wind*4,-47,-62+wind*3);
 L(-11,-86);L(-22,-168);end(carbon);
 M(-122,-92+wind*7);B(-79,-91+4*wind,-90,-52,-46,-64);L(-66,-81);L(-104,-94+wind*6);end(blend(carbon,marine,.64*arrival));
 M(24,-200);L(45,-179);L(41,-153);L(46,-168);L(43,-190);end(blend(carbon,0x2b3991,arrival));
 poly({{40,-156},{6,-114},{11,-108}},blend(carbon,0x283586,arrival));
 poly({{24,-218},{31,-195},{14,-201}},blend(carbon,card,arrival));
 push();tr(1,-220);rot(-.06+.137*look);
 M(-14,12);L(-16,-14);L(-25,-38);L(23,-40);L(24,-31);L(30,-20);L(26,-18);L(22,-7);L(10,-6);L(12,11);end(carbon);
 poly({{14,-31},{24,-31},{19,-24}},blend(carbon,card,arrival));
 push();tr(-2,-36);rot(.071-.185*look);
 M(-51,1);L(-28,-7);L(-21,-35);L(-12,-39);L(19,-38);L(25,-8);L(54,-3);B(51,3,-17,10,-51,1);end(carbon);
 poly({{-25,-12},{23,-13},{26,-8},{-27,-6}},blend(carbon,0x344493,arrival));
 pop();pop();
 // A last thin note of red; a scarf trailing back to the keyboard.
 M(-8,-209);B(-65,-216,-85,-179+11*wind,-146,-201);
 B(-174,-217,-201,-217+13*wind,-229,-204+8*wind);
 B(-184,-207+11*wind,-158,-187,-132,-184);
 B(-83,-177+12*wind,-61,-201,1,-201);end(blend(carbon,signal,arrival));
 pop();
}
void clockface(D t){
 const D r=431;
 circ(0,0,r+42,carbon);ring(0,0,r+39,card,3);
 ring(0,0,r+20,signal,14);ring(0,0,r+7,lemon,4);
 circ(0,0,r,card);
 ring(0,0,354,carbon,2);ring(0,0,349,carbon,1.4);
 for(int i=0;i<60;i++){
  push();rot(tau*i/60.);
  if(i%5==0){box(-13,-417,26,91,carbon);box(-6,-415,12,54,i%15==0?signal:carbon);}
  else box(-3,-416,6,31,carbon);
  pop();
 }
 // Brass rivets, black hands. They draw level at midnight.
 D arrival=E(3.34,6.83,t),sweep=E(.15,6.84,t);
 for(int j=0;j<2;j++){
   D l=j?333:249,w=j?12:20;
   D a=-.118*(1-arrival);
   if(j)a=-.72*(1-sweep);
   push();rot(a);
   poly({{-w,61},{-w,-l+29},{0,-l},{w,-l+29},{w,61}},carbon);
   box(-3,-l+50,6,l-84,j?signal:lemon);pop();
 }
 D k=max(0.,(t-.27)*2.2),tick=floor(k)+E(.68,1,fract(k));
 D sec=.38+tick*pi/23.;
 sec=mix(sec,tau,E(5.67,7.19,t));
 push();rot(sec);
 box(-4,-394,8,522,signal);circ(0,113,22,signal);circ(0,113,11,card);
 poly({{-13,-340},{0,-393},{13,-340}},signal);
 pop();
 circ(0,0,42,carbon);circ(0,0,29,signal);circ(0,0,14,carbon);
}
void draw(D t){
 D unveil=E(.2,2.92,t),sail=E(-.28,5.9,t);
 D wheel=E(4.84,8.38,t);
 D zoom=(1.+.44*sail)*exp(1.06*wheel);
 D x=mix(800,841,sail),y=mix(400,296,sail);
 D centerX=960+22*sail,centerY=1117-895*unveil+37*sail;
 x=mix(x,centerX,E(4.84,7.32,t));y=mix(y,centerY,E(4.84,7.32,t));
 push();tr(800,400);rot(.034*sin(pi*sail)-.21*sin(pi*E(4.84,7.32,t)));sc(zoom);tr(-x,-y);
 bg(carbon);
 D sunrise=E(1.21,3.6,t);
 // Concentric arches of a station and their cast-iron ribs.
 push();
 M(-900,-900);L(3000,-900);
 for(int i=21;i>=-20;i--){
    D u=E(-.07+.045*(i+6),1.21+.045*(i+6),t);
    D y=390-37*i+640*wheel+(i>1?37*(i-1)*u:0);
    L(901+100*i,y+1);L(800+100*i,y+1);
 }
 clip();tr(centerX,centerY);
 if(sunrise>.0001){
  circ(0,0,1060,blend(carbon,0xc72725,sunrise));
  for(int i=-6;i<=6;i++){
    push();rot(pi*i/12.);
    box(-12,-1190,24,1077,carbon);
    box(16,-1190,5,1077,carbon);
    pop();
  }
  for(int j=0;j<3;j++){
    D r=581+172*j;
    ring(0,0,r,carbon,23);ring(0,0,r+22,carbon,4);
    if(!j)for(int i=0;i<48;i++){
     D a=i*tau/48.;
     poly({unit(a)*r,unit(a+.066)*(r-82),unit(a+.131)*r},carbon);
    }
  }
 }
 clockface(t);pop();
 // The last notes lose their accidentals and become real steps.
 D phase=E(.01,1.73,t);
 for(int i=-20;i<=21;i++){
  D x=800+100*i,y=390-37*i+640*wheel;
  D u=E(-.07+.045*(i+6),1.21+.045*(i+6),t);
  D h=553.5+670*u,dx=100.8*(1-u);
  if(i>1)y+=37*(i-1)*u;
  poly({{x,y},{x+94+7*u,y},{x+94+7*u+dx,y+h},{x+dx,y+h}},blend(card,carbon,u));
  box(x,y,101,6,lemon,u*.95);
  if(i<=1)box(x,y,6,37,lemon,u*.94);
  if(u>.003){
   poly({{x+5,y+7},{x+93,y+7},{x+93,y+28},{x+5,y+28}},blend(carbon,marine,.69),u);
   box(x+5,y+14,88,3,carbon,u);
  }
 }
 for(int i=-17;i<=15;i++){
   int n=i+65;if(n%7==0||n%7==3)continue;
   D x=800+100*i-3,y=390-37*i;
   D fade=1-E(0,1.07,t);
   if(fade>0){
    D r=28.6*fade;
    poly({{x-r-6.72,y-36.9},{x+r-6.72,y-36.9},{x+r+59.74,y+332.7},{x-r+59.74,y+332.7}},carbon);
   }
 }
 push();tr(0,640*wheel);
 // the silhouette comes into view when the clock face rises behind it
 if(t>.65){
   push();rect(-450,-650,3120,1078);clip();tr(0,3);man(t);pop();
   // Side light, along the edge of the stone.
   push();for(int j=0;j<9;j++)rect(700-j*100,428+j*37,100,715);clip();
   poly({{716,429},{782,429},{235,733},{4,733}},0x050610,.82*phase);pop();
 }
 pop();pop();
 // A radial wipe follows the second hand into the night.
 D sweep=E(7.24,9.0,t);
 if(sweep>.00001){
   push();tr(800,400);rot(-pi*.5);
   M(0,0);arc(0,0,1030,0,tau*sweep);closepath();clip();rot(pi*.5);tr(-800,-400);
   pivot(800,400,-.027*(9.-t),1.+.047*(9.-t));Travel::draw(0);
   pop();
   push();tr(800,400);rot(tau*sweep);
   D vanish=1-E(8.59,8.99,t);
   box(-13*vanish,-1100,26*vanish,1100,carbon);
   box(-6*vanish,-1100,12*vanish,1100,signal);circ(0,0,42*zoom*vanish,carbon);circ(0,0,29*zoom*vanish,signal);circ(0,0,14*zoom*vanish,carbon);pop();
 }
}
}
