namespace Gaze{
constexpr C scarlet=0xf34425,coal=0x141518,ivory=0xffefcc, blush=0xf890a1, amber=0xffbf32, cobalt=0x183ec1;
V cubic(V a,V b,V c,V d,D v){return ler(ler(ler(a,b,v),ler(b,c,v),v),ler(ler(b,c,v),ler(c,d,v),v),v);}
V tangent(V a,V b,V c,V d,D v){V n=ler(ler(b-a,c-b,v),ler(c-b,d-c,v),v);return n*(1/hypot(n.x,n.y));}
void bez(V a,V b,V c){B(a.x,a.y,b.x,b.y,c.x,c.y);}
V fly(D u){
 if(u<.35){D k=u/.35;return cubic({-1350,243},{-1140,411},{-737,449},{-493,194},k);}
 if(u<.68){D k=(u-.35)/.33;return cubic({-493,194},{-314,-1},{-218,-115},{78,-40},k);}
 D k=(u-.68)/.32;return cubic({78,-40},{484,69},{663,-157},{1062,-515},k);
}
void stream(D u){
 for(int j=0;j<3;j++){
  D v=min(1.,u-j*.011);
  if(v<.03)continue;
  D w=(j==1?9:5);
  D tail=.28*S(.03,.38,v)*(1-S(1.,1.11,u));
  if(tail<.001)continue;
  auto rail=[&](D f,D sign){
    D a=v-tail*(1-f);V p=fly(a),tang=fly(a+.001)-p;
    V n=V{-tang.y,tang.x}*(1/hypot(tang.x,tang.y));
    return p+n*((j-1)*mix(26,5,f)+sign*(w*f*.7+1.2));
  };
  M(rail(0,1));for(int i=0;i<52;i++)L(rail(i/51.,1));for(int i=51;i>=0;i--)L(rail(i/51.,-1));end(j==0?blush:j==1?coal:amber);
 }
}
void draw(D t){
 bg(scarlet);
 D life=E(.02,.87,t),open=.0001+.9999*E(.39,1.11,t);
 D close=E(1.66,1.89,t)*(1-E(1.89,2.12,t));
 D second=E(3.49,3.68,t)*(1-E(3.68,3.98,t));
 open*=1-.9999*max(close,second);
 D cx=-71-131*E(.8,1.71,t)-36*E(1.95,2.16,t)+262*E(2.25,3.1,t)+211*E(3.19,3.84,t)-161*E(3.96,4.68,t);
 D cy=19-43*E(.59,1.43,t)+52*E(1.92,2.21,t)-66*E(2.41,3.22,t)+48*E(3.82,4.44,t);
 D last=E(4.19,5.65,t);
 D angle=-.089+.037*sin(t*1.5)+.12*last;
 D zoom=1.17-.20*E(.47,1.56,t)+.12*E(1.89,2.55,t)-.185*E(2.77,3.92,t)+sq(last)*7.75;
 push();tr(808,406);rot(angle);sc(zoom);tr(-cx*last,-cy*last);
 D lid=133-340*open,lo=174+113*open,fall=42*(1-open);
 V a={-541,23},d={537,-27},b={-279,lid*1.49+27},c={133,lid*1.52-58};
 V e={232,lo-102+fall*.22},f={-210,lo-77};
 // An off-centre, screen-printed shadow falling across the temple.
 M(-1315,-660);L(-484,-668);B(-710,-317,-368,-317,-254,-592);B(-492,113,-548,330,-1154,554);end(0xdb2421);
 M(1295,-742);L(552,-628);B(592,-202,950,-239,492,615);L(1335,592);end(0xd02523);
 push();M(-1265,-500);L(-815,-552);B(-573,-292,-363,-143,-578,169);L(-1138,536);clip();
 pattern(-1115,-539,737,1050,11.7,3.46,coal,.72,-.33);pop();
 push();M(251,673);L(1090,-296);L(1032,660);clip();
 pattern(196,-501,935,1200,11.9,3.72,coal,.83,-.33);pop();
 // Narrow top stroke from outside of frame
 push();tr(-1650*(1-life),-37-16*open);
 M(-816,-122);B(-394,-446,165,-442,722,-116);B(199,-398,-402,-328,-738,-118);end(coal);
 pop();
 // Lower lid with four cut-paper shadows
 push();tr(0,5);
 M(-475,103);B(-173,336,203,287,278,195);B(53,277,-197,270,-475,103);end(coal,.87);
 for(int i=0;i<6;i++){
  D u=.08+.087*i;
  V r=cubic(d,e,f,a,u);
  D len=(137-14*i)*open+18;
  V q=r+unit(.66+.183*i)*len;
  poly({r+V{-25,0},q,r+V{19,-11}},coal);
 }
 pop();
 // Upper lashes grow from the same moving cubic as the eyeliner.
 for(int i=0;i<10;i++){
   D k=.226+i*.074;
   V p=cubic(a,b,c,d,k);
   D ang=-2.11+i*.174+.025*sin(t*2.1+.65*i)+.54*(1-open);
   D reach=(99+46*pow((i-3.)/6,2)+26*R(i,14))*(.48+.52*open)*S(.17+.039*i,.5+.039*i,t);
   if(reach<5)continue;
   V q=p+unit(ang)*reach;
   V tang=tangent(a,b,c,d,k);
   D width=10+14*R(i,664);
   V p1=p-tang*width,p2=p+tang*(width*.94);
   M(p1);L(q);L(p2);L(p+V{0,13});end(coal);
 }
 // Hand-drawn outer canthus and weighty eyeliner
 M(-733,138-105*open);B(-569,80,-451,lid*.86,-299,lid*.99+10);
 B(-55,lid*1.37-90,172,lid*1.21-54,480,-68);
 L(692,-190*open-37);B(552,30,484,-24+fall,288,98+fall);L(-456,103);end(coal,.0);
 V B1={b.x-8,b.y-72},C1={c.x,c.y-101},A1={a.x-28,a.y+2};
 M(-686,71);B(-603,28,-601,36,A1.x,A1.y);bez(B1,C1,{d.x+23,d.y-29});
 L(732,-189*open-92);B(662,-93,606,-34,571,-11);bez({e.x,e.y+17},{f.x,f.y+52},a);L(-686,71);end(coal);
 // White cutout, radial iris engraving and a migrating reflection
 push();M(a);bez(b,c,d);bez(e,f,a);clip();bg(ivory);
 M(a);bez(b,c,d);B(280,-160,-150,-91,-526,55);end(0xe7c89e,.55*open);
 push();tr(cx,cy);
 D beat=S(1.72,2.10,t)*S(2.81,2.00,t);D rad=229-18*E(.99,1.58,t)+13*E(2.31,2.83,t)+18*E(3.6,4.4,t)+24*beat;
 C iris=t<3.68?cobalt:amber;
 circ(0,0,rad+9,coal);
 circ(0,0,rad,iris);
 push();arc(0,0,rad,0,tau);clip();rot(t*.15+E(1.94,3.65,t)*.53);
 for(int i=0;i<107;i++){
    D ang=tau*i/107;D l=rad*(.81+.18*R(i,19));
    D u=R(i,44)*.027+.004;
    poly({unit(ang)*l,unit(ang+u)*(rad+5),unit(ang+u*1.74)*(rad+5)},coal,.78);
    if(i%4==0)line(0,0,cos(ang)*(rad-10),sin(ang)*(rad-10),ivory,2,.33);
 }
 pop();
 D pupil=116+13*sin(t*1.83)+24*E(3.65,4.85,t);
 circ(0,0,pupil,coal);
 D z=1.25-S(4.27,4.65,t)*1.25;
 star(-62,-73,52*z,ivory,1.16,-.084);
 circ(-121,-25,9.3*z,ivory);
 if(t<1.91){
   D g=S(.62,1.26,t); push();rot(-.43*g);tr(-5,3);sc(.05+g*.68);
   dart(15,28,117,.03,ivory,scarlet,amber);pop();
 }
 if(t>3.68){D r=1.-S(4.3,4.6,t);star(82,56,r*20,amber);}
 pop();pop();
 // Redraw the leading edge as the eye blinks, cap at full closure.
 M(a);bez(b,c,d);stroke(coal,7);
 if(open<.49){M(a);bez(b,c,d);bez(e,f,a);end(coal,1-S(.04,.46,open));}
 if(t>1.92&&t<3.89){
    D v=ramp(1.76,3.65,t);
    V pos=fly(v);
    D ang=atan2(fly(v+.0001).y-pos.y,fly(v+.0001).x-pos.x);
    D mag=94+99*bump((t-2.84)/.46);
    stream(v+.11*S(3.63,3.85,t));
    dart(pos.x-9,pos.y+8,mag+5,.67+ang,coal,coal,coal);
    dart(pos.x,pos.y,mag,.67+ang,amber,scarlet,coal);
 }
 pop();
 if(t<.23)box(0,0,W,H,scarlet,1-S(0,.23,t)); if(t>5.27)box(0,0,W,H,coal,S(5.27,5.5,t));
}
}
