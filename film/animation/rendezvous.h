// The paper garden. One continuous camera move from the crease of an
// opening book to the centre of a cut-paper anemone.
namespace Rendezvous{
constexpr C red=0xf64424,cream=0xfff0d1,white=0xfff7e6,coal=0x11120f,blue=0x2446cd,
  indigo=0x17286a,carmine=0xbd1928,salmon=0xfa9770,gold=0xffba22,midBlue=0x4786df,ice=0x8bcff6;

// Each leaf of the book rotates around its binding. The printing on the
// near edge is clipped by the curling sheet itself.
void page(D angle,D reach,D arch,D thick,C face,C under,int sign,int j,D t){
 if(reach<1)return;
 push();sc(sign,1);
 D lie=abs(cos(angle));
 D rise=sin(angle);

 D bent=arch*(.53+.47*lie);
 D x=reach*lie,y=-reach*rise;
 V right={x,y};
 V n={rise,lie};
 V a=right*.31-n*(bent+14),b=right*.61-n*(bent*.78);
 V d=right+n*thick;
 M(0,0);
 Gaze::bez(a,b,right);
 L(d);
 Gaze::bez(b+n*(thick*.86),a+n*(thick*.98),{0,thick*.13});
 end(under);
 D h=116+sin(angle*2)*51;
 V offset={-102*lie,-h};
 push();M(0,0);Gaze::bez(a,b,right);
 L(right+offset);
 Gaze::bez(b+offset,a+V{0,-h},{0,-h});
 closepath();clip();bg(face);
 // The ink-dark spine gives structure to successive overlapping whites.
 M(0,-h);L(0,3);L(69*lie,-.4*h);end(under,.24);
 if(j>2){
  for(int i=0;i<4;i++){
    V off=offset*(.15+.038*i);
    M(off);Gaze::bez(a+off,b+off,right+off);stroke(under,1.35,.77);
  }
 }
 pop();
 pop();
}
void book(D t){
 D fly=E(-.16,1.96,t),turn=E(.03,1.97,t);
 D y=1281-652*fly-22*E(1.77,3.91,t)+495*pow(1-ramp(0,.65,t),2.24);
 push();tr(800,y);rot(-.07+.07*fly);D zoom=1.14-.15*turn;sc(zoom);
 D shade=E(1.06,1.49,t);
 D sy=-47;
 M(-619,sy+34);L(6,sy-41);L(588,sy-44);L(1564,537);L(66,591);end(carmine,shade);
 // A cloth cover, a gold edge, and ivory folios.
 for(int k:{-1,1}){
   D a=mix(1.355,.069,E(-.23,1.19,t));
   page(a,631,67,34,coal,coal,k,0,t);
   page(a,606,59,18,blue,blue,k,0,t);
   page(a,605,59,4,gold,gold,k,0,t);
 }
 for(int i=0;i<10;i++){
  for(int k:{-1,1}){
    D delay=i*.113+(k==1?.042:0.);
    D f=E(-.21+delay,1.225+delay,t);
    D a=mix(1.53-.017*i,.079+.031*i,f)+.12*sin(3.19*t+.78*i)*sin(f*pi);
    D r=592-3.8*i;
    C front=(i%3==1?0xffe6a1:cream);
    C underside=k==1?indigo:blue;
    if(i==2||i==6){front=k==1?gold:0xff8b29;underside=coal;}
    if(i==9){front=k==1?indigo:blue;underside=coal;}
    page(a,r,74+4*i,6.3,front,underside,k,i,t);
  }
 }
 // Central fold and marker.
 M(-8,-24);L(15,-23);L(38,94);L(9,77);L(-18,98);end(carmine);
 M(-6,1);L(7,-8);L(38,94);L(9,77);end(red);
 pop();
}
void leaf(D x,D y,D theta,D len,D w,D f,bool folded,int side){
 if(f<.0001)return;
 push();tr(x,y);rot(theta+side*.71*(1-f));sc(f,side*sqrt(f));
 V e={len,0};
 M(0,0);B(.39*len,-1.15*w,.76*len,-.65*w,len,0);
 B(.62*len,.1*w,.41*len,1.13*w,0,0);end(folded?indigo:blue);
 M(0,0);B(.39*len,-1.15*w,.76*len,-.65*w,len,0);
 L(e*.4+V{0,-.11*w});end(folded?blue:ice);
 M(0,0);B(.46*len,.12*w,.74*len,-.14*w,len,0);B(.46*len,-.065*w,.37*len,.23*w,0,0);end(folded?gold:coal);
 for(int i=0;i<5;i++){
   D u=.24+i*.081;
   line(u*len,-3,(u+.06)*len,-w*(.37-.025*i),folded?indigo:blue,1.73);
 }
 pop();
}
void petals(D angle,D len,D w,D f,D turn,int index){
 if(f<.001)return;
 push();rot(angle+turn*(1-f));sc(sqrt(f),sqrt(f)*(.38+.62*f));
 // A silhouette with two asymmetrical lobes. Different front and back
 // colours follow the fold and its shadow.
 D curl=(1-f)*1.18;
 D offset=len*.016*sin(index);
 D tip=len*(1-.24*curl);
 D notch=tip-w*.238;
 D hinge=w*(.11-.36*curl);
 auto edge=[&](){
   M(-9,-4);
   B(.19*len,-w*.19,.307*len,-.97*w,.69*len,-w*.92);
   B(.87*len,-w*.88,1.06*tip,-.58*w,tip-offset,-.24*w);
   B(1.02*tip,-.15*w,notch+.023*w,-.1*w,notch,hinge);
   B(notch+.13*w,.20*w,tip+offset,.349*w,tip-.063*len,.53*w);
   B(.83*len,1.06*w,.41*len,.84*w,.271*len,.35*w);
   B(.17*len,.18*w,.06*len,.141*w,-9,4);closepath();
 };
 C face=index%3==0?0xffeba8:index%3==1?white:cream;
 C shade=index%3==0?0xf79c36:index%3==1?0xffc84c:0xffbd3c;
 push();tr(-6,12);edge();end(0x9a1423,.75);pop();
 push();edge();clip();bg(face);
 // Hinged plane.
 M(0,-1);L(notch+8,hinge);B(.95*len,.06*w,.94*len,.41*w,len*1.38,.54*w);
 L(len,2*w);L(-7,w);end(shade);
 M(3,1);B(len*.342,-.013*w,len*.61,-.03*w,notch+5,hinge);
 L(len*.62,.21*w);L(len*.23,.115*w);end(white,.52);
 M(0,0);L(.68*len,.47*w);L(.18*len,.24*w);L(-4,.39*w);end(0xe45625,.67);
 if(index%2==0){
  M(0,0);B(.24*len,-w*.62,.53*len,-.65*w,.69*len,-w*.92);
  B(.63*len,-w*.72,.3*len,-w*.71,0,0);end(shade);
 }
 // Radiating strokes cut into the paper. Group in threes like woodcut ink.
 for(int i=0;i<9;i++){
   D q=.18+i*.081;
   V to=unit(-.54+q*.58)*(len*(.42+.07*R(i,index)+.13*cos(1.2*i)));
   V n=unit(-.54+q*.58+pi/2)*1.7;
   poly({{0,-2},to+n,to+V{.09*len,-.08*w}},i%3?0xe57621:coal,i%3?.58:.88);
 }
 // A turned corner that rotates into the plane of the blossom.
 if(curl>.001){
   M(tip-.66*w*curl,-w);L(tip-.7*w*curl,1.1*w);L(len*1.14,w);L(len*1.14,-w);end(salmon,.8*curl);
 }
 pop();pop();
}
void draw(D t){
 bg(red);
 D one=E(.0,1.5,t),two=E(1.33,3.32,t),three=E(3.24,5.19,t);
 D crash=E(4.99,6.1,t);
 D y=697-267*E(.38,2.69,t)-88*E(2.1,4.51,t);
 D x=800-54*E(1.53,2.16,t)+114*E(2.0,3.42,t)-60*three;
 D tilt=.077*(1-two)-.098*two+.091*three;
 D magn=1.+.072*three+14.63*crash*crash;
 D cx=mix(800.,x,.86*three+.14*crash),cy=mix(400.,y,.72*three+.28*crash);
 push();tr(800,400);sc(magn);rot(tilt);tr(-cx,-cy);
 // Blue foliage follows the rise of the pop-up, down to its paper hinges.
 D hinge=E(2.39,3.48,t);
 book(t);
 leaf(x-20*hinge,y+85*hinge,-2.63,563,149,E(1.19,3.86,t),true,-1);
 leaf(x+2*hinge,y+107*hinge,-.64,562,174,E(1.40,3.44,t),true,1);
 leaf(x+28*hinge,y+41*hinge,-.145,522,126,E(1.98,4.09,t),false,-1);
 leaf(x-3*hinge,y+48*hinge,-2.23,422,116,E(1.69,4.18,t),false,1);
 leaf(x-25*hinge,y+85*hinge,3.09,380,103,E(2.03,4.29,t),false,-1);
 push();tr(x,y);rot(-.29+.38*two-.143*three-.31*crash);
 D open[6]={E(1.22,2.64,t),E(1.89,3.43,t),E(1.46,2.93,t),E(2.12,3.95,t),E(2.28,4.27,t),E(2.47,4.52,t)};
 petals(-1.87,257,167,open[0],.825,0);
 petals(-.97,294,156,open[1],.641,1);
 petals(-2.93,309,174,open[2],1.36,2);
 petals(.11,288,161,open[3],-.97,2);
 petals(2.48,248,161,open[4],-1.38,1);
 petals(1.11,220,158,open[5],1.46,0);
 D centre=E(1.98,3.84,t);
 if(centre>.0001){
   push();sc(centre);rot(.12*three+.11*t);
   for(int j=0;j<36;j++){
     D a=tau*j/36;
     D reach=(90+25*R(j,90))*E(2.35+.035*j,3.52+.026*j,t);
     V to=unit(a)*reach;
     line(0,0,to.x,to.y,coal,2.1);
     if(reach>3){push();tr(to);rot(a);sc(1.62,1);circ(0,0,3.8+2.3*R(j,31),coal);pop();}
   }
   circ(0,0,57+11*three,coal);
   circ(0,0,21-11*crash,cream);
   pop();
 }
 pop();pop();
 if(t>5.81){
  D finish=E(5.81,6.04,t);
  box(0,0,W,H,coal,finish);
  circ(800,400,142,0xf5ecda,finish);
 }
}
}
