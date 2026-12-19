#include "coast.h"
#include "rouge.h"
#include "record.h"
#include "hour.h"
#include "drive.h"
#include "flight.h"
#include "rendezvous.h"
void show(D t){
 if(t<262./24) Beacon::draw(t);
 else if(t<524./24) Rouge::draw(t-262./24);
 else if(t<786./24) Vinyl::draw(t-524./24);
 else if(t<1002./24) Platform::draw(t-786./24);
 else if(t<1134./24) Travel::draw(t-1002./24);
 else if(t<1310./24){
   D u=t-1134./24;
   D p=ramp(3.74,176./24,u);
   D unfolding=p*(.79+.21*p)+.057*sin(tau*p);
   Gaze::draw(u<3.74?u:3.74+1.55*unfolding);
 }
 else if(t<1572./24) Riviera::draw(t-1310./24);
 else if(t<1833./24) Wing::draw(t-1572./24);
 else if(t<1978./24) Rendezvous::draw(t-1833./24);
 else {D u=t-1978./24;push();pivot(800,400,0,1-.105*E(4.21,10.16,u));Edition::draw(u);pop();}
}
