from pathlib import Path
s=Path('../city.h').read_text()
s=s.replace('namespace Travel{','''namespace Travel{
static int windows=0, windowErrors=0, windowMorph=0, roofHits=0, approach=0, starCount=0, frame=0;
static double minStarDist=1e5, minTower=1e5, minSeam=1e5, archClear=1e5, minHead=1e5,minTip=1e5;
static map<tuple<int,double,int,int>,pair<double,double>> observed;
''')
s=s.replace('    rect(rx,(.58+j)*py,window,high);','''   {
      ++windows;
      D gap=min(rx-start,(side?seam:m)-rx-window);
      minSeam=min(minSeam,gap);
      double y=top+(.58+j)*py;
      if(gap<=0||y+high>=545||y+high>=top+height)++windowErrors;
      auto key=make_tuple(seed,m,i,j);
      auto previous=observed.find(key);
      if(previous!=observed.end() && (abs(previous->second.first-rx)>1e-6||abs(previous->second.second-y)>1e-6))++windowMorph;
      observed[key]={rx,y};
      rect(rx,(.58+j)*py,window,high);
   }''')
s=s.replace(' D ca=cos(.265),sa=sin(.265);',''' D ca=cos(.265),sa=sin(.265);
 vector<V> points;
 for(int j=0;j<3;j++){
   D X=sunX+ca*meteors[j].x+sa*meteors[j].y;
   D Y=sunY+45-sa*meteors[j].x+ca*meteors[j].y;
   D g=skylineGap(X,Y);
   if(g<0)fprintf(stderr,"head %d near skyline f%d (%.1f,%.1f),gap %.1f\\n",j,frame,X,Y,g);
 }
''')
s=s.replace('  if(r<.24)continue;','''  if(r<.24)continue;
  for(auto p:points)minStarDist=min(minStarDist,hypot(x-p.x,y-p.y));
  points.push_back({x,y});
  for(auto m:meteors)minHead=min(minHead,hypot(ca*u-sa*v-m.x,sa*u+ca*v-m.y));
  D scaleStar=(i==2||i==8||i==13||i==20)?4.1*1.17:1.;
  minTower=min(minTower,skylineGap(x,y)-scaleStar*r);
  ++starCount;
''')
s=s.replace('   M(x,1300);L(x,y+226);','''   for(int k=0;k<=150;k++){
    D a=k/150.,b=1-a;
    D Y=b*b*b*(y+226)+3*b*b*a*(y-13)+3*b*a*a*(farY+1)+a*a*a*(farY+226);
    D X=x+285*(a*a*a+3*b*a*a);
    archClear=min(archClear,Y-floorY(X)-23);
   }
   M(x,1300);L(x,y+226);''')
s=s.replace('if(radius>.35)star(x,y,radius,paper,1.04);','if(radius>.35){ minTip=min(minTip,skylineGap(tipX,tipY)-1.04*radius); star(x,y,radius,paper,1.04); }')
Path('instrument.h').write_text(s)
Path('metrics.cpp').write_text('''#include "press.h"
#include "instrument.h"
using namespace Travel;
int main(){
 surface=cairo_image_surface_create(1,10,10);cr=cairo_create(surface);
 for(frame=0;frame<132;frame++)draw((frame+.5)/24.);
 printf("frames=132 lightRects=%d crossing=%d changingRelativeCoords=%d minWindowBoundaryGap=%.3f\\n",windows,windowErrors,windowMorph,minSeam);
 printf("starCenters=%.2f minStarEdgeToRoof=%.2f starToMeteorCenter=%.2f minArchToRoadbed=%.2f minMeteorEdgeToRoof=%.2f\\n",minStarDist,minTower,minHead,archClear,minTip);
}
''')
