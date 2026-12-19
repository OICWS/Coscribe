namespace Travel{
constexpr C blue=0x2149be, jet=0x101429, deep=0x101e63, peacock=0x357dcc, warm=0xffc354, red=0xf54123, paper=0xffedc6;
void spire(D x,D top,D width,D height,C shadow,C face,C lamp,int seed,int kind=0){
 push();tr(x,top);D m=width,split=kind==3 ? .384 : .22+.43*R(seed,20);
 if(kind==1||kind==3){
  D h=m*.42;
  rect(.11*m,-h,.78*m,h+1);rect(.24*m,-1.52*h,.5*m,h);rect(.345*m,-1.94*h,.31*m,h);end(shadow);
  rect(.11*m,-h,.15*m,h+1);rect(.24*m,-1.52*h,.099*m,h*.52);rect(.345*m,-1.94*h,.063*m,h*.42);end(face);
  line(m*.5,-2.85*h,m*.5,-1.9*h,shadow,m*.027);
  if(m>=80)box(.479*m,-2.89*h,.042*m,.055*m,red);
  for(int k=0;k<4;k++)rect(.42*m+.052*m*k,-1.73*h,.022*m,h*1.5);end(lamp,.9);
 }
 if(kind==2){
  poly({{0,1},{m*.46,-.36*m},{m*.76,-.30*m},{m,1}},shadow);
  line(.44*m,-.68*m,.44*m,0,shadow,.025*m);
  line(.7*m,-.1*m,.7*m,-.53*m,shadow,.023*m);
 }
 rect(0,0,m,height);end(shadow);
 box(0,0,split*m,height,face);
 if(kind==3){
  for(int i=0;i<3;i++)box((.13+.083*i)*m,12,.042*m,height*.93,shadow);
  for(int i=0;i<4;i++)box((.45+.124*i)*m,24,.026*m,height*.79,lamp);
  pop();return;
 }
 // Keep a constant storey height across the corner, with separate bays on each face.
 int n=2+int(m/29),left=clamp(int(round(split*n)),1,n-1);
 D step=m/(n+.55),py=step*(.7+R(seed,18)*.66),seam=m*split;
 D trim=kind==0&&m>80 ? min(4.,.028*m):0;
 D wall=min(height,545-top);
 if(trim && wall>20)box(seam+trim*.65,10,trim,wall-20,face,.62);
 for(int i=0;i<n;i++){
  bool side=i<left;
  D start=side?0:seam+trim*1.65;
  D pitch=side?seam/left:(m-start)/(n-left);
  D window=min(step*.46,pitch*.48);
  D rx=start+pitch*((side?i:i-left)+.5)-window*.5;
  D high=py*(.2+.15*R(i,seed));
  for(int j=0;(.58+j)*py+high<wall-.23*py;j++){
   if(R(seed+17*j,i+100)>.55+.28*R(seed,47))
    rect(rx,(.58+j)*py,window,high);
  }
 }
 end(lamp);
 pop();
}
D floorY(D x){D t=x/1600.;return 452+76*t+212*t*t;}
D ruler(D x){return .34+.00035*x+.00000035*x*x;}
D X(D u){return (exp(u*.00078)-1)*690;}
V pt(D u,D y){D x=X(u);return{x,floorY(x)+ruler(x)*y};}
void tape(D x,D a,D x2,D b,C col){
 M(pt(x,a));for(int i=1;i<=45;i++)L(pt(mix(x,x2,i/45.),a));
 for(int i=45;i>=0;i--)L(pt(mix(x,x2,i/45.),b));end(col);
}
void train(D d,D time){
 // The path is evenly parameterised in depth. Car lengths diminish toward the left.
 for(int j=0;j<9;j++){
  D a=d-j*390;
  if(a<-330||a>2390)continue;
  D left=a-382;
  D start=j?0:87;
  tape(left,-147,a-start,-17,red);
  if(!j){
    auto p=[&](D x,D y){return pt(a+x,y);};
    auto bez=[&](D x,D y,D u,D v,D w,D q){V A=p(x,y),b=p(u,v),c=p(w,q);B(A.x,A.y,b.x,b.y,c.x,c.y);};
    M(p(-89,-147));bez(-54,-147,-44,-125,-20,-88);bez(4,-54,7,-26,-3,-17);L(p(-91,-17));end(red);
    M(p(-78,-129));L(p(-54,-127));bez(-44,-123,-35,-109,-25,-91);L(p(-64,-91));end(jet);
    M(p(-51,-123));L(p(-42,-116));L(p(-29,-94));L(p(-39,-94));end(paper);
    M(p(-16,-67));L(p(-6,-65));L(p(-1,-49));L(p(-12,-51));end(paper);
    tape(a-100,-84,a-19,-77,paper);
    tape(a-90,-37,a-2,-31,warm);
    tape(a-90,-23,a-2,-8,jet);
   }
  tape(left,-151,a-start,-144,paper);
  tape(left,-129,a-start,-85,jet);
  tape(left,-85,a-start,-77,paper);
  tape(left,-37,a-start,-30,warm);
  tape(left,-23,a-start,-8,jet);
  for(int k=0;k<(j?12:9);k++){
    D z=left+11+30*k;
    C w=R(j*44+k,12)<.2?warm:paper;
    poly({pt(z,-121),pt(z+21,-121),pt(z+21,-96),pt(z,-96)},w);
    if(R(k+17,j+33)>.62){
      V b=pt(z+9,-107);circ(b.x,b.y,ruler(b.x)*4.15,jet);poly({pt(z+4,-96),pt(z+6,-105),pt(z+13,-105),pt(z+15,-96)},jet);
    }
  }
  if(j>0){tape(a+1,-119,a+9,-31,jet);tape(a-30,-68,a-14,-26,jet);}
  tape(left+42,-11,left+100,1,jet);
  tape(left+218,-11,left+265,1,jet);
  if(!j){V head=pt(d-6,-58);D w=ruler(head.x);D dx=725*w+280;
    path({head,{head.x+dx,head.y-126*w},{head.x+dx,head.y+47*w}});P q=grad(head.x,head.y,head.x+dx,head.y);stop(q,0,paper);stop(q,1,paper,.0);paintGrad(q);
    star(head.x,head.y,(13+20*bump((time-2.64)/.17))*w,paper,.86);}
 }
}
void draw(D t){
 bg(deep);
 D arrival=E(-.38,2.33,t),run=E(1.88,4.98,t);
 D moon=E(-.65,2.12,t);
 D glide=52*t+90*run;
 push();pivot(820,435,-.046+.081*arrival-.136*run,1.10-.10*arrival+.27*run);
 // screen printed sky
 rect(-700,-450,3000,1560);P grad1=grad(0,90,0,655);stop(grad1,0,0x112572);stop(grad1,1,0x3167de);paintGrad(grad1);
 D sunX=844-.32*glide, sunY=537-204*moon-16*t;
 D sunR=209+96*moon+18*run;
 D drift=(t-2.58)*73;
 struct Tower{D x,top,width,height;C shadow,face,lamp;int seed,kind;};
 vector<Tower> buildings;
 buildings.reserve(100);
 auto add=[&](D x,D y,D width,D height,C shadow,C face,C lamp,int seed,int kind=0){
  buildings.push_back({x,y,width,height,shadow,face,lamp,seed,kind});
 };
 // Measure tower heights in city coordinates; only the projected x changes during the pan.
 for(int j=0;j<2;j++){
   D z=-440;
   for(int k=0;k<54;k++){
    D wide=27+R(k+24,55*j)*(64+j*32);
    D y=332+76*j+151*R(k+100,56*j)-188*pow(min(1.,abs((z-705)/710)),2)+15*sin(k*3);
    D x=z-glide*(.5+j*.34);
    if(x<1970&&x+wide>-200)add(x,y,wide,905-y,j?0x10266c:0x253797,j?0x3455b8:0x4970c2,j?sky:0x7db8f1,k+j*26,k%7==2?1:0);
    z+=wide*.87;
   }
 }

 add(22-drift,244,196,822,jet,blue,paper,14,0);add(222-drift,209,115,827,jet,blue,paper,18,1);
 add(354-drift,288,119,818,jet,0x2955cf,sky,12,2);
 add(502-drift,425,85,550,jet,blue,paper,22,1);add(772-drift,449,74,620,0x101b4b,blue,paper,43);
 add(931-drift,344,102,709,jet,blue,paper,25,0);
 add(1076-drift,244,162,714,jet,0x3167d6,paper,46,1);
 add(1250-drift,287,117,625,jet,blue,paper,23,2);
 add(1372-drift,107,223,1003,jet,blue,sky,15,3);
 add(1619-drift,255,124,914,jet,blue,warm,157,1);
 add(1780-drift,298,128,905,jet,blue,warm,78,2);

 // Use the same tower positions for sky clearance as for painting. No white pinpoints on roofs.
 auto skylineGap=[&](D x,D y){
  D gap=60;
  for(const auto &b:buildings){
   if(x<b.x-gap||x>b.x+b.width+gap)continue;
   auto roof=[&](D left,D right,D rise){
    D dx=abs(x-b.x-b.width*(left+right)*.5)-b.width*(right-left)*.5;
    gap=min(gap,hypot(max(0.,dx),max(0.,b.top-b.width*rise-y)));
   };
   roof(0,1,0);
   if(b.kind==1||b.kind==3){
    roof(.11,.89,.42);roof(.24,.74,.64);roof(.345,.655,.82);roof(.479,.521,1.215);
   }
   if(b.kind==2){
    roof(0,1,.36);roof(.42,.46,.68);roof(.68,.72,.53);
   }
  }
  return gap;
 };
 static constexpr V stars[]={
  {55,57},{128,138},{198,85},{292,28},{372,95},{468,12},{574,64},{643,173},
  {683,8},{748,113},{795,216},{855,57},{905,156},{976,100},{1029,26},
  {1094,131},{1153,54},{1220,159},{1271,93},{1325,-12},{1385,51},{1450,131},
  {1522,77},{1600,7},{1692,90},{20,171},{495,192},{532,126},{342,186},{259,167}
 };
 V meteors[3];
 for(int j=0;j<3;j++)meteors[j]={-1235+488*t-190*j,-186.+41*j};
 D ca=cos(.265),sa=sin(.265);
 for(int i=0;i<int(size(stars));i++){
  D x=stars[i].x-.14*glide,y=stars[i].y;
  D u=x-sunX,v=y-sunY-45;
  D clear=min(hypot(u,v+45)-sunR,skylineGap(x,y));
  for(auto m:meteors){
   D a=ca*u-sa*v-m.x,b=sa*u+ca*v-m.y;
   D tail=clamp(-a,0.,790.);
   clear=min(clear,hypot(.34*(a+tail),b-30*sq(tail/790.)));
  }
  D r=S(19,39,clear)*(1.55+1.7*R(i,51));
  if(r<.24)continue;
  if(i==2||i==8||i==13||i==20)star(x,y,r*4.1,paper,1.17);
  else circ(x,y,r,i%4?paper:warm);
 }
 circ(sunX-5,sunY+3,sunR,0xeb5271);
 push();arc(sunX,sunY,sunR,0,tau);clip();bg(blend(0xfa551f,0xff5425,moon));
 box(sunX-sunR,sunY-4,sunR*2,sunR+10,red);
 for(int k=0;k<14;k++)box(sunX-sunR,sunY+16*k+6,sunR*2,k*.95,0xdf2338);
 // An eclipse opens up the disc as the chord breaks through.
 D nightfall=E(-.54,2.58,t);
 circ(sunX-71-635*nightfall,sunY-64-222*nightfall,sunR*.916,0x152c86);
 pop();
 for(int j=0;j<3;j++){
    push();tr(sunX,sunY+45);rot(-.265);
    D x=meteors[j].x,y=meteors[j].y;
    M(x-790,y+29);B(x-580,y+11,x-337,y,x,y);L(x-735,y+32);end(j?buff:paper);
    // Let the tips emerge from behind the skyline without resting on an aerial.
    D tipX=sunX+ca*x+sa*y,tipY=sunY+45-sa*x+ca*y;
    D radius=(13.5-2*j)*S(7,35,skylineGap(tipX,tipY));
    if(radius>.35)star(x,y,radius,paper,1.04);
    pop();
 }
 for(const auto &b:buildings)
  spire(b.x,b.top,b.width,b.height,b.shadow,b.face,b.lamp,b.seed,b.kind);
 // At the far end of the viaduct the arches clear the shoreline.
 // Continue its dark back wall below the tracks, so no stray windows flash in the arch crowns.
 M(-600,1105);
 for(D x=-600;x<800;x+=15)L(x,min(545.,floorY(x)+34));
 L(2420,545);L(2420,1105);end(0x152457);
 for(int k=0;k<250;k++){
   D x=R(k,58)*2230-300,y=547+244*R(k);
   box(x,y,10+R(44,k)*80,1+R(k,69)*4,k%7?blue:paper);
 }
 // Repeating arches and thin roadbed
 push();M(-400,1140);
 for(D x=-400;x<2150;x+=12)L(x,floorY(x)-9*ruler(x));
 L(2120,1350);closepath();
 D shift=fmod(t*82,358.);
 for(int k=-1;k<7;k++){
   D x=k*358.-shift,y=floorY(x),farY=floorY(x+285);
   M(x,1300);L(x,y+226);
   B(x,y-13,x+285,farY+1,x+285,farY+226);L(x+285,1300);closepath();
 }
 cairo_set_fill_rule(cr,1);end(jet);pop();
 for(int k=0;k<2;k++){
   M(-415,floorY(-415)+k*15+3);
   for(D x=-415;x<=2050;x+=15)L(x,floorY(x)+k*15+3);
   stroke(k?blue:paper,k?10:5);
 }
 D d=-54+341*t+195*E(1.19,3.24,t);
 train(d,t);
 // Deep graphic foreground wipes accent the train's movement.
 for(int k:{0,1,2}){
  D x=(k==0?402:k==1?2240:4000)-345*t-176*run;
  if(x< -450||x>2130)continue;
  D wide=k==1?82:149;
  if(k==1)x+=95;
  push();tr(x,0);rot(.093);box(-wide/2,-340,wide,1570,jet);
  box(-wide*.50,-280,wide*.11,1421,0x234ad2);box(wide*.24,-230,wide*.03,1451,blue);
  if(k==0)for(int q=0;q<9;q++)box(-wide*.26,65*q,wide*.18,31,warm);
  pop();
 }
 pop();
 // Red livery fills the field and becomes a graphic cut.
 D wipe=E(4.52,5.56,t);
 if(wipe>0){
  push();tr(1690-2250*wipe,0);rot(-.29);
  box(-65,-10,2640,1810,jet);box(-20,-80,2790,1740,paper);box(0,-90,2580,1750,red);
  for(int n=0;n<3;n++)box(68+n*37,0,11,1600,jet);
  pop();
 }
 if(t>5.21)box(0,0,W,H,red,S(5.21,5.49,t));
}
}
