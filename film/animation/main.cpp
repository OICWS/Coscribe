#include "press.h"
#include "city.h"
#include "eye.h"
#include "book.h"
#include "film.h"
extern "C" int cairo_status(P);
float nz(int i,int j){return (Hs(i+39991u*j)>>8)*5.96046448e-8f-.5f;}
float noise(D x,D y){
 int i=floor(x),j=floor(y);float a=x-i,b=y-j;
 a*=a*(3-2*a);b*=b*(3-2*b);
 return (nz(i,j)*(1-a)+nz(i+1,j)*a)*(1-b)+(nz(i,j+1)*(1-a)+nz(i+1,j+1)*a)*b;
}
struct Paper{int edge,reg;float shade,point,flaw;};
vector<Paper>ground;
void mill(){
 ground.resize(ww*hh);
 for(int j=0;j<hh;j++)for(int i=0;i<ww;i++){
  D x=i*1920./ww,y=j*1920./ww;
  D fine=nz(i,j),mid=noise(x*.45,y*.45),fuzz=noise(x*.187,y*.18);
  D z=31*fine+20*mid+10*fuzz+8*noise(x*.062,y*.059)+5*noise(x*.019,y*.022)+7*noise(x*.0067,y*.0067);
  D du=cos((x*.93-y*.37)*tau/5.85),dv=cos((x*.37+y*.93)*tau/5.85);
  D dot=(du+dv)*.5;
  D warp=noise(x*.12+2.4,y*.103+4)*1.42+mid*.81+fine*.52;
  D warp2=noise(x*.146-26,y*.108+31)*1.52+fuzz*.49+nz(j,i)*.48;
  int ix=clamp(int(round(i+warp*ww/1920.)),0,ww-1);
  int jy=clamp(int(round(j+warp2*ww/1920.)),0,hh-1);
  int shift=clamp(int(round(ix+(1.43+.86*warp2+noise(x*.027,y*.01))*ww/1920.)),0,ww-1);
  D flaws=0;
  if(fine<-.45&&mid<-.18)flaws=3*R(j,i);
  if(fine>.47&&fuzz>.23)flaws=-9*R(i,j);
  ground[j*ww+i]={jy*ww+ix,jy*ww+shift,(float)z,(float)dot,(float)flaws};
 }
 for(int k=0;k<8200;k++){
   D x=ww*R(k,49),y=hh*R(k,88),ang=tau*R(k,77);
   D len=(.74+sq(R(k,61))*7)*ww/1920.;float mag=(R(k,50)-.40)*25;
   for(int l=0;l<len&&x>=0&&x<ww&&y>=0&&y<hh;l++){ground[int(y)*ww+int(x)].flaw+=mag;x+=cos(ang);y+=sin(ang);ang+=.037;}
 }
}
vector<unsigned char> buf;
struct RGB{uint16_t b,g,r;};vector<RGB> acc;
void press(int n){
 int tot=ww*hh;
 for(int i=0;i<tot;i++){
    auto d=ground[i];auto a=acc[d.edge],b=acc[d.reg];
    float r=(a.r*.77f+b.r*.23f)/sub,g=(float)a.g/sub,z=(a.b*.92f+b.b*.08f)/sub;
    float lum=.3f*r+.6f*g+.1f*z;
    float dotGain=min(1.f,lum*.012f)*min(1.f,(255-lum)*.012f);
    float noise=d.shade*(.27f+.60f*dotGain)+d.point*dotGain*10.f+d.flaw+nz(i,n/2)*3.1f;
    buf[i*3+0]=clamp(r+noise+.5f,0.f,255.f);buf[i*3+1]=clamp(g+noise+.5f,0.f,255.f);buf[i*3+2]=clamp(z+noise+.5f,0.f,255.f);
 }
}
void render(int n,int id){
 auto p=cairo_image_surface_get_data(surface);fill(acc.begin(),acc.end(),RGB{});
 for(int k=0;k<sub;k++){
  D u=(k+.5)/sub-.5;
  D t=(n+.5+u*.46)/24.;
  push();tr(u*.92,fract(u*2.38+.5)-.5);sc(ww/W);
  show(t); if(cairo_status(cr)){fprintf(stderr,"Cairo error at frame %d\n",n);abort();}
  pop();cairo_surface_flush(surface);
  for(int i=0;i<ww*hh;i++){acc[i].b+=p[4*i];acc[i].g+=p[4*i+1];acc[i].r+=p[4*i+2];}
 }
 press(n);
}
int main(int argc,char**argv){
 if(argc<8)return 2;
 int id=atoi(argv[1]);ww=atoi(argv[2]);hh=ww/2;sub=atoi(argv[3]);int a=atoi(argv[4]),b=atoi(argv[5]),step=atoi(argv[6]);
 surface=cairo_image_surface_create(1,ww,hh);cr=cairo_create(surface);cairo_set_antialias(cr,6);
 mill();acc.resize(ww*hh);buf.resize(3*ww*hh);
 for(int i=a;i<b;i+=step){auto clk=clock();render(i,id);char file[512];sprintf(file,"%s/f%04d.ppm",argv[7],i);auto fp=fopen(file,"wb");if(!fp)abort();
 fprintf(fp,"P6\n%d %d\n255\n",ww,hh);fwrite(buf.data(),1,buf.size(),fp);fclose(fp);
 if(i%24==0)fprintf(stderr,"%c%03d %.3fs\n",'A'+id,i,1.*(clock()-clk)/CLOCKS_PER_SEC);
 }
 cairo_destroy(cr);cairo_surface_destroy(surface);
}
