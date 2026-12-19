// No sampled instruments. A small modal bank for struck / plucked strings,
// and a wavetable per player and dynamic for the sustained instruments.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
using namespace std;
constexpr double fs=48000, tau=6.283185307179586, dt=1./fs;
constexpr int N=4096;
inline double sq(double a){return a*a;}
inline double gauss(double f,double m,double w){return exp(-sq((f-m)/w));}
inline double ease(double a){a=clamp(a,0.,1.);return a*a*(3-2*a);}
struct Dice {
    uint32_t seed;
    double u(){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed*2.3283064365386963e-10;}
    double z(){return u()+u()+u()-1.5;}
};
struct Wave {
    double a[N+1]={};
    void add(int partial,double strength,double phase){
        double s=sin(phase)*strength,c=cos(phase)*strength, ds=sin(tau*partial/N),dc=cos(tau*partial/N);
        for(int i=0;i<N;i++){
            a[i]+=s;
            double temp=c*dc-s*ds;s=s*dc+c*ds;c=temp;
        }
        a[N]=a[0];
    }
    double at(double p)const{
        int i=(int)p; double u=p-i; return a[i]+(a[i+1]-a[i])*u;
    }
};
// A section spreads out across the stereo image. Each stand has independent
// bow pressure, vibrato onset, intonation, and a slightly different body.
extern "C" void sustain(float *out,int n,int kind,double pitch,double gate,double att,double rel,
        double glide,double swell,int parts,double width,unsigned seed){
    Dice r{seed};
    bool horn=kind==1, haze=kind==2;
    double f=440*exp2((pitch-69)/12);
    for(int j=0;j<parts;++j){
        Wave soft, bright;
        double delta=r.z(), scale=1+0.092*r.z(), touch=.14+.061*r.z();
        double volume=0;
        for(int k=1;k*f<14900 && k<109;++k){
            double h=k*f*scale;
            double g=.43+.64*gauss(h,445,145)+.87*gauss(h,285,75)+.55*gauss(h,910,337)
                       +.51*gauss(h,1780,448)+.92*gauss(h,2750,680);
            if(f<240) g+=.92*gauss(h,192,125)+.35*gauss(h,109,56);
            if(k==1)g+=.49;
            double pm=tau*r.u();
            double base=g*(.92+.26*r.z())*(.60+.40*abs(sin(k*touch*3.14)))*pow(k,-.93);
            if(horn){
                base=(.94+1.10*gauss(h,690,375)+.64*gauss(h,1290,395))*
                    (k==1?.88:1.12)*pow(k,-.72)*(.96+.09*r.z());
                pm=.9-.83*k+.12*r.z();
            }
            if(haze)base=pow(k,-1.39)*(.7+gauss(h,668,223)+.34*gauss(h,1106,115));
            double s=base*exp(-h/(horn?745:haze?890:2290)),b=base*exp(-h/(horn?1860:haze?1770:5060));
            soft.add(k,s,pm);bright.add(k,b-s,pm);volume+=sq(.55*s+.45*b);
        }
        double lev=1/sqrt(parts*volume);
        double pan=width*((j%2==0?1.:-1.)*(.28+.68*r.u()));
        if(parts==1)pan=0;
        double L=lev*sqrt(1-pan),R=lev*sqrt(1+pan);
        double p=r.u()*N,vphase=tau*r.u(),speed=(horn?4.62:5.38)+r.z()*.64;
        double attack=att*(1+.28*r.z()),length=gate+.033*r.z();
        double depth=(haze?3:horn?10:15)*(1+.34*r.z());
        double tuning=(haze?6.4:horn?3.4:7.9)*delta;
        double delay=r.u()*min(.043,att*.35);
        double drift=tau*r.u();
        double amp=0,colour=.1,rate=f*N/fs;
        for(int i=0;i<n;i+=24){
            double t=(i+12)*dt-delay;
            double vibr=sin(vphase+tau*speed*t+.29*sin(t*6.6+drift));
            double cents=tuning+depth*vibr*ease(t/.39)+3.1*sin(drift+t*6.19)+1.5*sin(vphase+t*16.25);
            cents+=(glide+8*delta)*(1-ease(t/.161));
            double bow=sin(t*5+vphase)+.45*sin(14.2*t+drift)+.32*sin(23.1*t+vphase);
            double vib=.044*bow+.021*vibr+.009*r.z();
            double env=ease(t/attack)*(1-ease((t-length)/rel));
            double pressure=clamp(.54+swell*(ease((t+.03)/(length+.04))-.34)+vib,0.,1.);
            double a=env*(1+vib)*(.55+.84*pressure);
            double b=env*(.09+.91*pressure*pressure);
            double rr=(f*N/fs)*exp2(cents/1200.);
            double da=(a-amp)/24,db=(b-colour)/24,dr=(rr-rate)/24;
            for(int ii=i;ii<min(n,i+24);++ii){
                amp+=da;colour+=db;rate+=dr;
                double val=(soft.at(p)+colour*bright.at(p))*amp;
                out[2*ii]+=val*L;out[2*ii+1]+=val*R;
                p+=rate;if(p>=N)p-=N;
            }
        }
    }
}
// The two damping rates model the fast initial transfer of energy into
// the bridge and a slower decay as the unisons move out of phase.
extern "C" void resonant(float *out,int n,int type,double pitch,double bright,double bend,unsigned seed){
    Dice r{seed};
    double f=440*exp2((pitch-69)/12);
    bool piano=type==0,guitar=type==1,bass=type==2,metal=type==3,harp=type==4;
    int wires=piano?(f<102?1:(f<203?2:3)):1;
    vector<double> body(n);
    double spread=1+.05*r.z();
    for(int string=0;string<wires;++string){
        double fm=f*(1+(string==1?-.00082:string==2?.00094:0)+r.z()*.00012);
        double strike=(piano?.132:guitar?.202:.242)+.014*r.z();
        for(int k=1;k<=70;k++){
            double stiff=piano?.00013+.00014*sq(f/570):guitar?.000061:harp?.000043:.000082;
            double freq=fm*k*sqrt(1+stiff*(k*k-1));
            if(metal){
                constexpr double ratios[]={1,2.004,3.986,5.43,8.95,10.15,13.28};
                if(k>7)break;
                freq=fm*ratios[k-1];
            }
            if(freq>15600)break;
            double h=freq*spread;
            double env=sin(k*strike*3.14159)/sin(strike*3.14159);
            double tone=env*pow(k,-1.13)*(.92+.14*r.z())*(.80+.39*gauss(h,380,166)+.5*gauss(h,990,385));
            double rate=.58+.00086*freq+.105*k;
            double pickup=0;
            if(piano){
                tone*=(1+.31*gauss(h,2300,1000))*exp(-(k-1)/(.65+bright*7.2)-freq/9850.);
                if(k==1 && f<150)tone*=.65;
                rate=.38+.00068*f+.105*k+.000158*freq;
            }
            if(guitar){
                pickup=sin(k*.407);
                tone*=.76*pickup*(1+.45*gauss(h,2260,550))*exp(-freq/(2000+bright*4200));
                rate=.8+.143*k+.00037*freq;
            }
            if(harp){
                tone*=exp(-freq/4300.);rate=1+.221*k+.00022*freq;
            }
            if(bass){
                tone*=.97*exp(-(k-1)/(3.2+bright*2.8))*(1+.43*gauss(h,149,62));
                rate=1.01+.301*k+.00038*freq;
            }
            if(metal){
                constexpr double levels[]={1,.14,.26,.059,.072,.02,.012};
                tone=levels[k-1]*(k==1?1:bright);rate=.59+.00049*freq+.13*(k-1);
            }
            double ph=metal?.15*r.z():.13*r.z()+.00024*freq;
            double fc=tau*freq/fs;
            double c=cos(ph)*tone/wires,s=sin(ph)*tone/wires,dc=cos(fc),ds=sin(fc);
            double fast=1.,slow=1.,d1=exp(-(rate*2.7+1.35)*dt),d2=exp(-rate*dt);
            double step=0, coef=exp(-dt*(guitar?19.:39.));
            double drop=(bend+.7*r.z())*fc*.00057762265;
            for(int i=0;i<n&&slow*fabs(tone)>.000014;i++){
                body[i]+=s*(.54*fast+.46*slow);
                fast*=d1;slow*=d2;
                if((i&31)==0&&i<22272){step=drop;dc=cos(fc+step);ds=sin(fc+step);}
                drop*=coef;
                double temp=c*dc-s*ds;s=s*dc+c*ds;c=temp;
            }
        }
    }
    for(int i=0;i<n;i++)out[i]=body[i];
}
