#include <bits/stdc++.h>
using namespace std;
extern "C" {
typedef void* P;
P cairo_image_surface_create(int,int,int);
P cairo_create(P);
P cairo_pattern_create_linear(double,double,double,double);
P cairo_pattern_create_radial(double,double,double,double,double,double);
void cairo_pattern_add_color_stop_rgba(P,double,double,double,double,double);
void cairo_set_source(P,P);
void cairo_pattern_destroy(P);
void cairo_surface_destroy(P);
void cairo_surface_flush(P);
void cairo_surface_mark_dirty(P);
void cairo_destroy(P);
unsigned char* cairo_image_surface_get_data(P);
void cairo_save(P);void cairo_restore(P);void cairo_paint(P);
void cairo_set_source_rgba(P,double,double,double,double);
void cairo_set_line_width(P,double);
void cairo_set_line_join(P,int);
void cairo_set_line_cap(P,int);
void cairo_new_path(P);void cairo_close_path(P);void cairo_new_sub_path(P);
void cairo_move_to(P,double,double);void cairo_line_to(P,double,double);
void cairo_curve_to(P,double,double,double,double,double,double);
void cairo_arc(P,double,double,double,double,double);void cairo_arc_negative(P,double,double,double,double,double);
void cairo_rectangle(P,double,double,double,double);
void cairo_fill(P);void cairo_fill_preserve(P);void cairo_stroke(P);
void cairo_clip(P);void cairo_reset_clip(P);void cairo_set_fill_rule(P,int);
void cairo_translate(P,double,double);void cairo_rotate(P,double);
void cairo_scale(P,double,double);
void cairo_select_font_face(P,const char*,int,int);
void cairo_set_font_size(P,double);
void cairo_text_path(P,const char*);void cairo_text_extents(P,const char*,double*);
void cairo_set_antialias(P,int);
}
using C=uint32_t;
using D=double;
constexpr D pi=M_PI,tau=2*pi,W=1600,H=800;
constexpr C buff=0xf7eed6,blk=0x141513,car=0xf74427,rose=0xf891ac,ochre=0xffbf29,sky=0x85cfec,ultra=0x2237ce,pine=0x009b64,night=0x0b1231;
P cr,surface;
int ww,hh,sub;
D sq(D x){return x*x;}
D mix(D a,D b,D x){return a+(b-a)*x;}
D sat(D x){return clamp(x,0.,1.);}
D ramp(D a,D b,D x){return sat((x-a)/(b-a));}
D S(D a,D b,D x){x=ramp(a,b,x);return x*x*(3-2*x);}
D E(D a,D b,D x){x=ramp(a,b,x);return x*x*x*(10+x*(-15+6*x));}
D snap(D a,D b,D x){x=ramp(a,b,x);return x<.5 ? 8*sq(x*x) : 1-8*sq(sq(1-x));}
D out(D a,D b,D x){x=1-ramp(a,b,x);return 1-x*x*x;}
D bump(D x){return exp(-x*x);}
D fract(D a){return a-floor(a);}
C blend(C a,C b,D t){C c=0;for(int k=0;k<24;k+=8)c|=C(clamp(mix(a>>k&255,b>>k&255,t),0.,255.))<<k;return c;}
C dark(C a,D t){return blend(a,0,t);}
C mult(C a,C b){C c=0;for(int k=0;k<24;k+=8)c|=C((a>>k&255)*(b>>k&255)/255)<<k;return c;}
unsigned Hs(unsigned h){h=(h^(h>>16))*0x7feb352d;h=(h^(h>>15))*0x846ca68b;return h^(h>>16);}
D R(unsigned n,unsigned s=0){return (Hs(n+s*167677u)>>8)/16777216.;}
struct V{D x,y;V operator+(V a)const{return{x+a.x,y+a.y};}V operator-(V a)const{return{x-a.x,y-a.y};}V operator*(D a)const{return{x*a,y*a};}};
V unit(D a){return {cos(a),sin(a)};}
V ler(V a,V b,D s){return a+(b-a)*s;}
void push(){cairo_save(cr);}
void pop(){cairo_restore(cr);}
void tr(D x,D y){cairo_translate(cr,x,y);}
void tr(V p){tr(p.x,p.y);}
void sc(D a,D b){cairo_scale(cr,a,b);}
void sc(D a){sc(a,a);}
void rot(D a){cairo_rotate(cr,a);}
void pivot(D x,D y,D a,D z=1){tr(x,y);rot(a);sc(z);tr(-x,-y);}
void ink(C c,D a=1){cairo_set_source_rgba(cr,(c>>16)/255.,(c>>8&255)/255.,(c&255)/255.,a);}
P grad(D x,D y,D x2,D y2){return cairo_pattern_create_linear(x,y,x2,y2);}
void stop(P g,D p,C c,D a=1){cairo_pattern_add_color_stop_rgba(g,p,(c>>16)/255.,(c>>8&255)/255.,(c&255)/255.,a);}
void paintGrad(P g){cairo_set_source(cr,g);cairo_pattern_destroy(g);cairo_fill(cr);}
void bg(C c){ink(c);cairo_paint(cr);}
void M(D x,D y){cairo_move_to(cr,x,y);}void M(V p){M(p.x,p.y);}
void L(D x,D y){cairo_line_to(cr,x,y);}void L(V p){L(p.x,p.y);}
void B(D x,D y,D u,D v,D a,D b){cairo_curve_to(cr,x,y,u,v,a,b);}
void arc(D x,D y,D r,D a,D b){cairo_arc(cr,x,y,r,a,b);}
void arcn(D x,D y,D r,D a,D b){cairo_arc_negative(cr,x,y,r,a,b);}
void closepath(){cairo_close_path(cr);}
void clip(){cairo_clip(cr);}
void end(C c,D a=1){ink(c,a);cairo_fill(cr);}
void stroke(C c,D w,D a=1){ink(c,a);cairo_set_line_width(cr,w);cairo_stroke(cr);}
void rect(D x,D y,D w,D h){cairo_rectangle(cr,x,y,w,h);}
void box(D x,D y,D w,D h,C c,D a=1){rect(x,y,w,h);end(c,a);}
void ring(D x,D y,D r,C c,D w,D a=1){arc(x,y,r,0,tau);stroke(c,w,a);}
void circ(D x,D y,D r,C c,D a=1){if(r<=0)return;arc(x,y,r,0,tau);end(c,a);}
void line(D x,D y,D u,D v,C c,D w,D a=1){M(x,y);L(u,v);stroke(c,w,a);}
void path(initializer_list<V>data){M(*data.begin());for(auto it=data.begin()+1;it!=data.end();it++)L(*it);closepath();}
void poly(initializer_list<V> data,C c,D a=1){path(data);end(c,a);}
void star(D x,D y,D r,C c,D ratio=1,D lean=0){
 push();tr(x,y);rot(lean);sc(1,ratio);
 M(-r,0);B(-r*.143,-r*.084,-r*.11,-r*.19,0,-r);B(r*.116,-r*.19,r*.17,-r*.078,r,0);
 B(r*.165,r*.08,r*.117,r*.174,0,r);B(-r*.1,r*.176,-r*.15,r*.08,-r,0);end(c);pop();
}
void burst(D x,D y,D r,D w,int n,C c,D angle=0){
 push();tr(x,y);rot(angle);for(int i=0;i<n;i++){rect(-w/2,-r,w,r+.3);rot(tau/n);}end(c);pop();
}
void dart(D x,D y,D sz,D angle,C a,C b,C c,bool original=false){
 push();tr(x,y);rot(angle);sc(sz/388.);tr(-258,-256);
 path({{452,64},{64,236},{236,300}});
 if(original){P g=grad(150,110,250,300);stop(g,0,0x7ef0e8);stop(g,1,0x2d86d8);paintGrad(g);}else end(a);
 path({{452,64},{235.4,299.7},{300,448}});
 if(original){P g=grad(420,90,270,440);stop(g,0,0xf4a8ee);stop(g,1,0x8446d6);paintGrad(g);}else end(b);
 path({{235.4,299.7},{300,448},{236,392}});
 if(original){P g=grad(236,300,300,448);stop(g,0,0x4b39bd);stop(g,1,0x231f78);paintGrad(g);}else end(c);pop();
}
void pattern(D x,D y,D w,D h,D pitch,D r,C col,D opacity,D a){
 push();rect(x,y,w,h);clip();tr(x+w/2,y+h/2);rot(a);D X=abs(w*cos(a))+abs(h*sin(a)),Y=abs(w*sin(a))+abs(h*cos(a));
 for(int j=-ceil(Y*.5/pitch);j<=ceil(Y*.5/pitch);j++){
  for(int i=-ceil(X*.5/pitch);i<=ceil(X*.5/pitch);i++){cairo_new_sub_path(cr);arc(i*pitch,j*pitch,r,0,tau);}end(col,opacity);
 }pop();
}
