import json,sys,numpy as np
R=sys.argv[1].rstrip('/')+'/data/rigs/'
def load(n):
    h=json.load(open(R+n+'.json'));b=open(R+n+'.bin','rb').read();g=lambda k,t:np.frombuffer(b[h['layout'][k][0]:sum(h['layout'][k])],t)
    d=dict(h=h,b=b,weld=g('weld','<u2').astype(int),idx=g('indices','<u2').astype(int),uv=g('uv','<u2').reshape(-1,2),spans=g('spans','u1').astype(int),bones=g('bones','u1').astype(int),bind=g('bind','<f4').reshape(-1,4).astype(float))
    d['tri']=d['weld'][d['idx']].reshape(-1,3);d['own']=np.repeat(np.arange(len(d['spans'])),d['spans']);return d
def hand(d,k):
    j=d['h']['joints'].index('grip'+k);m=np.nonzero(d['bones']==j)[0];o=d['own'][m];w=d['bind'][m,3];P=np.full((len(d['spans']),3),np.nan);P[o]=d['bind'][m,:3]/w[:,None];W=np.zeros(len(P));W[o]=w;return P,W,m
