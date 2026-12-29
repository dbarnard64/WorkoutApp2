"""Pack the exercise data into form/. See README.md."""
import json,gzip,os,struct,shutil,sys
from concurrent.futures import ProcessPoolExecutor as X
D=sys.argv[1].rstrip('/')+'/data/';H=os.path.dirname(os.path.abspath(__file__));O=H+'/../../form/';W=H+'/hands/'
def put(out,b):
    with open(O+out,'wb') as f:f.write(gzip.compress(b,9,mtime=0))
def clip(id):put(f'c/{id}.gz',open(f'{D}clips/{id}-male.bin','rb').read())
def pair(a):
    d,n,o,src=a;h=json.dumps(json.load(open(f'{D}{d}/{n}.json')),separators=(',',':')).encode();h+=b' '*(-(8+len(h))%16)
    put(f'{o}/{n}.gz',b'TTF1'+struct.pack('<I',8+len(h))+h+open(f'{src}{n}.bin','rb').read())
if __name__=='__main__':
    for d in 'cer':os.makedirs(O+d,exist_ok=True)
    ids=[l[1] for l in json.load(open(O+'lifts.json'))]
    need=set();rigs=set()
    for i in ids:
        b=open(f'{D}clips/{i}-male.bin','rb').read();h=json.loads(b[8:struct.unpack('<I',b[4:8])[0]])
        rigs.add(h['rig']);need|={x for x in[h.get('prop'),h.get('stationary')]if x}|{p[0] for p in h.get('pieces',[])}|set(h.get('rigid',[]))
    fx=[r for r in rigs if os.path.exists(W+r+'.bin')];print(rigs,'fixed',fx,len(need),'equipment')
    with X() as x:
        list(x.map(clip,ids,chunksize=8));list(x.map(pair,[('equipment',n,'e',D+'equipment/')for n in need],chunksize=8))
    for r in rigs:pair(('rigs',r,'r',W if r in fx else D+'rigs/'))
    shutil.copy(D+'skins/male.jpg',O+'male.jpg')
