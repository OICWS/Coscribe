namespace Edition {
constexpr C stock=0xf5ecda,icon=0x11120f,candy=0xf681a1,verm=0xf84a25,leaf=0x009268,cad=0xffc42d,corn=0x284acb,aqua=0x83d4f1;
void sector(D lo,D hi,D a,D b,C c,D alpha=1){
 M(unit(a)*lo);L(unit(a)*hi);arc(0,0,hi,a,b);L(unit(b)*lo);arcn(0,0,lo,b,a);end(c,alpha);
}
void thickC(D angle,D size,D bite,C col,D inset=.562){
 push();rot(angle);sc(size);
 sector(inset,1,bite,tau-bite,col);pop();
}
void pinwheel(D t,D id,D curve){
 constexpr C inks[]={icon,leaf,0x0e6249,0x2fb381,aqua,0x4377e4,corn,0x112476,icon,candy,0xf7616f,0xe93620,verm,0xff8a26,cad,icon};
 D q=id/15.;
 D f=E(.14+.038*id,1.35+.045*id,t);
 if(f<.00001)return;
 D end=E(2.14+.019*id,2.68+.016*id,t);
 if(end>.99996)return;
 D angle=mix(-1.4,.44+(1-q)*4.99,f)+.30*curve-.32;
 D radius=(349+38*sin(q*tau+.2)+37*sin(q*3*pi+.6))*(1.-.036*end)*f;
 D ang=.33-.022*sin(q*31);
 D start=radius*(.235+.071*cos(q*tau));
 push();rot(angle-1.77*end);
 D k=sin(pi*f);
 tr(18*k-71*end,-33*end);
 sc(max(.0002,1.-end));
 V p={start,-start*.19},p2={start+6,start*.18},p3={radius+29*q,radius*.14},p4={radius-13*q,-radius*.313};
 V tip=ler(p4,p3,.36+.22*k);
 // The two visible faces of a leaf hinge around the radial spine.
 C ink=inks[(int)id];
 if(id<15){
   poly({p,p2,p3,p4},ink);
   if((int)id%3==2)poly({p2,p3,tip},dark(ink,.28));
   if((int)id%4==0)poly({p,p4,tip},stock,.19);
   if(id==3||id==9||id==12){
     push();path({p,p2,p3,p4});clip();
     for(int k=0;k<36;k++)line(start+6*k,-174,start+83+6*k,192,icon,2.1,.48);
     pop();
   }
 }else{
   poly({p,p2,p3,p4},icon);
   for(int j=0;j<3;j++)line(start+28,-4+7*j,radius-6,-61+j*18,stock,1.9);
 }
 pop();
}
void printWord(D t){
 static const string name="Coscribe";
 cairo_select_font_face(cr,"Liberation Sans",0,1);
 cairo_set_font_size(cr,300);
 D sizes[9],span=0;
 for(int k=0;k<8;k++){
   double dims[6];char ch[]={name[k],0};
   cairo_text_extents(cr,ch,dims);sizes[k]=span;span+=dims[4]-16;
 }
 D scale=1008/(span+16);
 D x0=800-(1008+236)/2.;
 D cx=x0+225;
 D instant=E(3.01,4.16,t);
 push();tr(cx,398+88*scale);
 sc(scale);
 for(int j=0;j<8;j++){
    double s0=2.86+.118*j;
    D ri=E(s0,s0+.78,t);
    if(!j){
      if(t>3.03){M(0,0);cairo_text_path(cr,"C");end(icon,E(3.03,3.17,t));}
      continue;
    }
    if(ri<=.0001)continue;
    D offset=(1-ri)*((j%2==1)?-1:1);
    D drift=75*bump((t-s0-.50)/.238);
    char c[]={name[j],0};
    double dims[6];cairo_text_extents(cr,c,dims);
    push();
    D angle=offset*.32;
    D shape=1-.08*sin(pi*ri);
    tr(sizes[j]+dims[4]*.5+100*(1.-ri),offset*652.-86);
    rot(angle);sc(shape,1+.77*sin(ri*pi));
    for(int k=3;k>=0;k--){
      if(k&&drift<.56)continue;
      M(-.5*dims[4]-k*.05*drift,86-drift*.35*k*((j%2==1)?-1:1));
      cairo_text_path(cr,c);end(k==3?verm:k==2?cad:k==1?corn:icon);
    }
    pop();
 }
 pop();
 // The original paper-plane logo returns at its unmodified proportions.
 D land=E(3.50,4.50,t);
 if(land>.0001){
   D u=1-land;
   D x=x0+112-338*u-28*bump((t-4.23)/.156);
   D y=388+535*u-21*bump((t-4.28)/.129);
   D a=(.58*u-.117*bump((t-4.22)/.17));
   dart(x,y,172+94*u,a,0,0,0,true);
 }
}
void draw(D t){
 bg(stock);
 D first=E(-.082,.68,t);
 D fan=E(.21,1.97,t);
 D rotateEnd=E(2.0,3.32,t);
 D revolve=E(2.18,3.11,t); D tx=800-230*fan-68*revolve;
 D ty=400+16*fan-32*revolve;
 D z=1.-.676*revolve;
 push();tr(tx,ty);rot(.16*(1-fan)-.114*fan+.114*revolve);sc(z);
 D w=1-E(2.64,3.03,t);
 D r=941-667*first;
 if(t>2.2&&t<3.17){D g=E(2.33,3.02,t);sector(274*mix(.562,.622,g),274,mix(.58,.404,g),tau-mix(.58,.404,g),icon,1-E(3.03,3.17,t));}
 if(w>.0001){
    D gap=.00001+.58*E(.57,1.56,t);
    D d=1-first;
    // Expanding register marks turn the dot into the counter of C.
    for(int j=5;j>=1;j--){
      D rr=r+(j*44+8)*first;
      D start=gap+E(1.19,1.91,t)*.059*j;
      D stop=tau-gap;
      C col=j==1?verm:j==2?cad:j==3?corn:j==4?aqua:icon;
      sector((rr-(j==5?4:46)*first)*w,rr*w,start+.2*d,stop+.2*d,col);
    }
    thickC(0,r*w,gap,icon,.562*first);
    circ(0,0,154*(1.-E(.4,1.58,t)),icon);
    circ(0,0,142*(1.-E(.78,1.32,t)),stock);
    for(int j=0;j<16;j++)pinwheel(t,j,fan);
    circ(0,0,(106+4*sin(t*5))*fan*w,stock);
    circ(0,0,77*fan*w,icon);
    circ(0,0,26*fan*w,stock);
 }
 pop();
 // A small group of long, diagonal staves gives the paper its direction.
 D sweep=E(.6,2.03,t),hide=E(2.2,3.24,t);
 if(sweep>0&&hide<1){
   push();tr(584,428);rot(-.29);
   for(int j=0;j<6;j++){
    D x=318+48*j+1000*(1-E(.67+.051*j,1.82+.043*j,t))+1210*hide;
    D y=-71+43*j;
    box(x,y,1030,6,j==1?verm:icon);
   }
   pop();
   D k=E(.99,1.85,t)*(1.-hide);
   burst(1345,604,52*k,17*k,10,icon,1.15*t);
   if(k>.01){
    star(1225,548,42*k,corn,1);star(1436,530,21*k,verm,.98);
    circ(1050,111,21*k,verm);
   }
 }
 if(t>.88&&t<3.46){
   D lift=E(.88,1.96,t),leave=E(2.16,3.46,t);
   D x=602+407*lift+1150*leave;
   D y=428-105*lift-520*leave;
   D size=316*lift*(1+.17*leave);
   if(size>.1){
    D a=.46+.38*(1-lift)-.28*leave;
    for(int n=2;n>=1;n--){
      D dist=n*(12+51*bump((t-2.62)/.3));
      dart(x-dist,y+dist*.55,size,a,n==2?stock:icon,n==2?stock:icon,n==2?stock:icon);
    }
    dart(x,y,size,a,verm,cad,corn);
   }
 }
 printWord(t);
}
}
