"""Rebuild the gripping hand from the open one: same mesh, so only hand vertex positions change."""
from rg import *
import sys,os
def sm(t):t=np.clip(t,0,1);return t*t*(3-2*t)
R=.0275; PALM=-.0135; YC=.80
def path(M,L,n=160):
    """Centre line in (z,y) from the knuckle: starts upwards, turns over the bar, wraps round it."""
    t=np.linspace(0,L,n);dt=t[1];best=None
    for f1 in np.linspace(.5,2.3,31):
        for t1 in np.linspace(0,.05,15):
            for k in (1/R,.8/R,.6/R,1.2/R,1.5/R):
                phi=f1*sm(t/.014)+k*np.clip(t-t1,0,None);d=np.stack([np.sin(phi),np.cos(phi)],1);C=M+np.concatenate([[[0,0]],np.cumsum((d[1:]+d[:-1])/2*dt,0)])
                r=np.linalg.norm(C,axis=1);m=t>.012;e=((r[m]-R)**2).mean()+30*(np.clip(R-.0015-r,0,None)**2).mean()+1e-6*max(0,phi[-1]-3.9)
                if best is None or e<best[0]:best=(e,t,C,phi)
    return best[1:]
def frame(t,T,C,phi):
    c=np.stack([np.interp(t,T,C[:,i]) for i in(0,1)],1);over=np.clip(t-T[-1],0,None);p=np.interp(t,T,phi);d=np.stack([np.sin(p),np.cos(p)],1);return c+d*over[:,None],d
def rebuild(g,p,k):
    s=-1 if k=='L' else 1
    G,W,m=hand(g,k);O=hand(p,k)[0];q=O*[-1,1,-1];q[:,0]*=-s   # thumb towards +x, palm towards +z
    A=np.radians(20);q=np.stack([q[:,0]*np.cos(A)+q[:,2]*np.sin(A),q[:,1],q[:,2]*np.cos(A)-q[:,0]*np.sin(A)],1)
    ref=G.copy();ref[:,0]*=-s;ids=np.nonzero(W>.9)[0];tri=g['tri'][(W[g['tri']]>.9).all(1)]
    if k=='L' and '-v' in sys.argv:print('thumb side',np.nanmax(q[:,0]),np.nanmin(q[:,0]))
    # fingers: pieces left when the hand is cut above the webs
    def comps(sel):
        par={v:v for v in np.nonzero(sel)[0]}
        def f(a):
            while par[a]!=a:par[a]=par[par[a]];a=par[a]
            return a
        for a,b,c in tri:
            for x,y in((a,b),(b,c)):
                if sel[x] and sel[y]:par[f(x)]=f(y)
        o={}
        for v in par:o.setdefault(f(v),[]).append(v)
        return sorted((np.array(v) for v in o.values() if len(v)>25),key=lambda v:-q[v,0].mean())
    with np.errstate(invalid='ignore'):F=comps((q[:,1]>.066)&(W>.9))
    assert len(F)==4,[len(f) for f in F]
    knY=[.047,.050,.046,.040];ax=[]
    for f,ky in zip(F,knY):
        tip=q[f][q[f,1]>q[f,1].max()-.012].mean(0);mid=q[f][(q[f,1]<.078)].mean(0);a=(tip-mid)/np.linalg.norm(tip-mid);M=mid+a*(ky-mid[1])/a[1];ax.append((M,a,(q[f]-M)@a))
    new=q.copy();
    thumb=np.zeros(len(q));fin=np.zeros(len(q));owner=np.full(len(q),-1)
    v=ids;x,y=q[v,0],q[v,1]
    xl=np.interp(y,[-.045,0,.02,.05,.07],[.040,.030,.040,.052,.060]);wd=np.interp(y,[0,.02,.05],[.030,.026,.012]);thumb[v]=sm((x-xl)/wd)*(y<.066)*(y>-.045)
    for i,f in enumerate(F):owner[f]=i
    rest=v[owner[v]<0]
    X=np.array([[M[0]+a[0]*(t-M[1])/a[1] for M,a,_ in ax] for t in q[rest,1]]);owner[rest]=np.abs(X-q[rest,0:1]).argmin(1)
    # palm: lower the knuckles a little and rest the palm on the bar
    pal=v[(np.abs(q[v,0])<.03)&(q[v,1]>.005)&(q[v,1]<.04)];front=np.percentile(q[pal,2],90);zs=PALM-front
    def palm(P):
        r=P.copy();r[:,1]=np.where(P[:,1]>-.045,-.045+(P[:,1]+.045)*YC,P[:,1]);r[:,2]=P[:,2]+zs;return r
    new[v]=palm(q[v])
    for i,(M,a,tt) in enumerate(ax):
        o=v[(owner[v]==i)&(thumb[v]<.5)];d=q[o]-M;t=d@a;c=palm(M[None])[0]
        T,C,ph=path(np.array([c[2],c[1]]),tt.max()-.006);cc,dd=frame(np.clip(t,0,None),T,C,ph)
        print(k,i,'len',round(tt.max(),3),'knuckle',c.round(3),'gap',np.linalg.norm(C,axis=1)[::20].round(3)) if '-v' in sys.argv and k=='L' else 0;side=np.array([1,0,0])-a*a[0];side/=np.linalg.norm(side);up=np.cross(side,a);u=d@side;w=d@up    # up: towards the palm side
        if up[2]<0:up=-up;w=-w
        n=np.stack([dd[:,1],-dd[:,0]],1)          # normal towards the bar in (z,y)
        z=cc[:,0]+n[:,0]*w;yy=cc[:,1]+n[:,1]*w;xx=c[0]*.97+u*.96
        b=sm(t/.006+.0)[:,None];new[o]=new[o]*(1-b)+np.stack([xx,yy,z],1)*b
    # thumb: from the ball of the hand under the bar and up over the first two fingers
    o=v[thumb[v]>0];core=v[thumb[v]>.6]
    tip=q[core][q[core,1]>q[core,1].max()-.010].mean(0);base=np.array([.044,.000,np.median(q[core][np.abs(q[core,1])<.012,2])])
    a=(tip-base)/np.linalg.norm(tip-base);L=(tip-base)@a+.004;d=q[o]-base;t=d@a
    e1=np.cross(a,[0,0,1.]);e1/=np.linalg.norm(e1);e2=np.cross(a,e1)
    B0=palm(base[None])[0];K=np.array(TH);K=np.vstack([B0,K]);
    def bez(s):
        s=s[:,None];return (1-s)**3*K[0]+3*s*(1-s)**2*K[1]+3*s*s*(1-s)*K[2]+s**3*K[3]
    S=np.linspace(0,1,400);Pb=bez(S);al=np.concatenate([[0],np.cumsum(np.linalg.norm(np.diff(Pb,axis=0),axis=1))]);sc=al[-1]/L
    if k=='L':print('thumb length open/new',round(L,4),round(al[-1],4))
    Tb=np.gradient(Pb,axis=0);Tb/=np.linalg.norm(Tb,axis=1)[:,None]
    # carry the cross-section along the curve without twist
    rot=lambda u,w:(lambda c,h:np.eye(3)+h+h@h/(1+c))(u@w,np.array([[0,-(x:=np.cross(u,w))[2],x[1]],[x[2],0,-x[0]],[-x[1],x[0],0]]))
    E1=[rot(a,Tb[0])@e1]
    for i in range(1,400):E1.append(rot(Tb[i-1],Tb[i])@E1[-1])
    E1=np.array(E1);E2=np.cross(Tb,E1);tc=np.clip(t,0,L);j=np.clip(np.searchsorted(al,tc*sc),0,399)
    pos=Pb[j]+Tb[j]*(t-tc)[:,None]+E1[j]*(d@e1)[:,None]*.95+E2[j]*(d@e2)[:,None]*.95
    b=(thumb[o]*sm((t+.012)/.034))[:,None];new[o]=new[o]*(1-b)+pos*b
    # the wrist stays exactly as it was
    b=sm((q[v,1]+.058)/.034)[:,None];new[v]=ref[v]*(1-b)+new[v]*b
    # settle the joins, not the fingertips
    e=np.unique(np.sort(np.concatenate([tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]]]),1),axis=0);soft=np.zeros(len(q))
    soft[v]=np.maximum(sm(1-np.abs(q[v,1]-.052)/.02)*(thumb[v]<.3)*.3,4*thumb[v]*(1-thumb[v]));soft[v]*=(q[v,1]>-.05);cnt=np.bincount(e.ravel(),minlength=len(q))[:,None]
    for _ in range(30):
        Sx=np.zeros((len(q),3));np.add.at(Sx,e[:,0],new[e[:,1]]);np.add.at(Sx,e[:,1],new[e[:,0]]);n=cnt[:,0]>0;n&=(soft>0);new[n]+=.5*soft[n,None]*(Sx[n]/cnt[n]-new[n])
    out=G.copy();new[:,0]*=-s;out[v]=new[v];return out,W,m
TH=[[.052,-.020,.016],[.040,-.034,.046],[.010,.008,.046]]
if __name__=='__main__':
    OUT=os.path.dirname(os.path.abspath(__file__))+'/hands';os.makedirs(OUT,exist_ok=True);p=load('body-palm-male')
    for n in('body-grip-male','body-overhead-male'):
        g=load(n);bind=g['bind'].astype('<f4').copy();print(n)
        for k in'LR':
            P,W,m=rebuild(g,p,k);o=g['own'][m];full=W[o]>.9;bind[m[full],:3]=(P[o]*W[o][:,None])[full]
        assert np.isfinite(bind).all();a,l=g['h']['layout']['bind'];b=bytearray(g['b']);b[a:a+l]=bind.tobytes();open(f'{OUT}/{n}.bin','wb').write(b);print(len(b)==len(g['b']),'changed',(np.abs(bind-g['bind'])>1e-6).any(1).sum(),'of',len(bind))
