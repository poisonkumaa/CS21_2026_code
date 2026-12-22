"""固定直積と、成績に依存しない層別探索。JSON上の不活性な因子を除く。"""
import random,hashlib,json,math,itertools
from collections import Counter,defaultdict
from baseline import OUT,dump,read,verify
P=itertools.product
S,L=100001,1000001
BASE=dict(N=160,e=4,b=4,k=3,rule='H',mut=.2,op='swap',cross=.9,cp=.5,
          mode='A',T=10.,end=.01,rate=.98,L=360,K=200,target='best')
SHAPES={4:[[4]*3,[2,3,7],[7,3,2],[1,1,10]],8:[[4]*7,[2,2,3,3,4,6,8],[8,6,4,3,3,2,2],[1,1,1,6,6,6,7]]}
RULES=['H','R','J','rank','half','weighted']
TIMING=['p25','p75','fade','rise']+[f'{k}{v}' for k in ['early','late'] for v in [25,50,75]]+[
        'unique95','unique98','unique99','low10','low20','low30','stall2','stall5','stall10']
CPS=[0.,.1,.25,.5,.75,.9,1.]
TEMP=[2.,5.,10.,20.,50.]
FLOOR=[.001,.01,.1]
INTERVAL=[90,180,360,720,1440,2880]
LENGTH=[50,100,200,400,800,1600,3200]
Q=[200,500,1000,2000,5000,10000,50000]
GROUPS=['reset','continue','hybridTail','gaTail']
def canonical(raw):
    c=dict(raw)
    if 'solo' in c: return c
    c={**BASE,**c}
    n,e=c['N'],c['e']
    if 'widths' not in c: c['widths']=[c['b']]*(e-1)
    c.pop('b')
    if c['rule'] in ('top','skip') or all(w==1 for w in c['widths']):
        if c['rule']!='skip': c['rule']='top'
        c['widths']=[1]*(e-1)
    verify(1<=e<n and len(c['widths'])==e-1 and sum(c['widths'])<n and all(w>0 for w in c['widths']),'候補範囲が不正です')
    if c.get('Q'): c.pop('rate',None)
    if not c['K']:
        for key in ['T','end','target','cp','L','mode','Q','rate','reheat']: c.pop(key,None)
    if c.get('mode') not in ['B','D'] or not c.get('reheat'): c.pop('reheat',None)
    if not c['mut']: c.pop('op',None)
    if not c.get('second'): c.pop('second',None)
    if c.get('chains')==1: c.pop('diverse',None)
    if not c.get('diverse'): c.pop('diverse',None)
    if not c.get('shuffle'): c.pop('shuffle',None)
    if c['rule']!='fixed': c.pop('prob',None)
    return c

def uid(c):
    return hashlib.sha256(json.dumps(c,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:16]
def relative(e,cap):
    size,extra=divmod(cap-1,e-1)
    return [size+int(i<extra) for i in range(e-1)]
def solo(cp=0.,T=10.,end=.01,cycles=1): return dict(solo=True,cp=cp,T=T,end=end,cycles=cycles)
def tail(fraction,chains,cp,T=10.,end=.01,cycles=1,diverse=False):
    return dict(fraction=fraction,chains=chains,tailcp=cp,tailT=T,tailEnd=end,cycles=cycles,diverse=diverse)
class Plan:
    def __init__(self):
        self.cfg={}
        self.groups={str(b):defaultdict(list) for b in (S,L)}
        self.refs={}
    def add(self,group,params,budgets=(S,L)):
        c=canonical(params)
        i=uid(c)
        verify(self.cfg.setdefault(i,c)==c,'設定IDが衝突しました')
        for b in budgets:
            ids=self.groups[str(b)][group]
            if i not in ids: ids.append(i)
        return i
    def fixed(self):
        for label,c in [('FULL',{}),('FULL-noH',dict(rule='R')),('TUNED',dict(cp=0.)),('H40',dict(N=40,cp=0.)),
                        ('SA',solo()),('SA-CP',solo(.5)),('GA-H',dict(K=0)),('GA-R',dict(K=0,rule='R'))]:
            self.refs[label]=self.add('base',c)
        for n,e,b,r,cp in P([320,160],[8,4],[4,8],['R','p50','H'],[0.,.5]):
            self.add('G0',dict(N=n,e=e,b=b,rule=r,cp=cp))
        for n,e,b,k,r in P([40,80,120,160,240,320,480,640],[2,4,8,16],[1,2,4,8],[2,3,5],['H','R']):
            if 1+(e-1)*b<=n: self.add('G1',dict(N=n,e=e,b=b,k=k,rule=r),(S,))
        for n,f,cap,k,r in P([80,160,320,640],[.025,.05,.1],[.25,.5,.75],[2,4],['H','R']):
            e=round(n*f)
            self.add('G1rel',dict(N=n,e=e,widths=relative(e,round(n*cap)),k=k,rule=r),(S,))
        for n,r,cp,mode,q in P([40,160,320],['H','R'],[0.,.25,.5,.75],'ABCD',[1000,2000,10000]):
            self.add('G2',dict(N=n,rule=r,cp=cp,mode=mode,Q=q))
        for n,r,f,m,cp in P([160,320],['H','R'],[.05,.1,.2,.4,.6,.8],[1,4],[0.,.25,.5,.75]):
            self.add('G3',dict(N=n,rule=r,**tail(f,m,cp)))
        for n,e,k,cp,r in P([160,320],[4,8],[2,3],[0.,.5],RULES):
            self.add('G4',dict(N=n,e=e,k=k,cp=cp,rule=r))
        for n,k,x,m,op in P([160,320],[2,3],[.6,.8,.9,1.],[.05,.2,.4,.6,.8],['swap','insert','mix']):
            self.add('G5',dict(N=n,k=k,cross=x,mut=m,op=op),(S,))
        for n,e,cp,sh in P([160,320],[4,8],[0.,.5],[True,False]):
            background=dict(N=n,cp=cp,shuffle=sh)
            for widths,r in P(SHAPES[e],['H','R','first','last','distinct','near']):
                self.add('G6',dict(**background,e=e,widths=widths,rule=r))
            for count,r in [(e,'top'),(1,'top'),(2,'top'),(e,'skip')]:
                self.add('G6',dict(**background,e=count,rule=r))
        for n,e,b,cp,r in P([160,320],[4,8],[4,8],[0.,.5],TIMING+['H','R','p50']):
            self.add('G7',dict(N=n,e=e,b=b,cp=cp,rule=r))
        for T,end,cp,cycles in P(TEMP,FLOOR,CPS,[1,2,4]): self.add('solo',solo(cp,T,end,cycles))
        for n,r,mode,cp,f in P([320,160],['H','R','rank'],'AD',[.25,.5,.75],[0,.1,.2]):
            options=dict(e=8,k=2,cross=1.,mut=.8) if n==320 else {}
            self.add('explicit',dict(N=n,rule=r,mode=mode,cp=cp,Q=2000,**options,**(tail(f,1,cp) if f else {})))
        for interval,length in zip(INTERVAL,LENGTH): self.add('quota',dict(L=interval,K=length))
    def initial(self):
        rng=random.Random(12212026)
        for group in GROUPS:
            for b,size in [(S,1024),(L,128)]:
                ids=[]
                for j in range(size//4*3):
                    paired=j<size//4
                    while True:
                        c=draw(rng,group,paired,j)
                        block=[canonical(dict(c,rule=r)) for r in ('H','R')] if paired else [c]
                        if not any(uid(v) in self.cfg for v in block): break
                    ids.extend(self.add(group,v,(b,)) for v in block)
                if b==S:
                    # 32ペアと64単独を長期にも割り当てる。
                    pairs=rng.sample(range(256),32)
                    singles=rng.sample(range(512,768),32)+rng.sample(range(768,1024),32)
                    for i in [2*x+j for x in pairs for j in [0,1]]+singles:
                        self.add(group,self.cfg[ids[i]],(L,))

def draw(rng,group,paired=False,j=None):
    pick=rng.choice
    if j is None: j=rng.randrange(1024)
    n=pick([40,64,80,100,120,160,200,240,320,400,480,640,800,960])
    special=not paired and j%2==0
    if special and j%4==0:
        e=pick([4,8])
        widths=pick(SHAPES[e][1:])
    else:
        while True:
            raw=pick([2,4,6,8,12,16,24,32,.025,.05,.1,.15])
            e=raw if raw>=1 else max(2,math.floor(n*raw+.5))
            b=pick([2,3,4,6,8,12,16,.1,.2,.33,.5,.75])
            if b<1:
                cap=math.floor(b*n+.5)
                if cap<=e: continue
                widths=relative(e,cap)
            else: widths=[b]*(e-1)
            if sum(widths)<n: break
    r='H' if paired else pick(TIMING if special and j%4 else (RULES[2:]+['gen50','genDown','genUp']+([] if special else ['top'])))
    if paired and min(widths)==max(widths)==1: return draw(rng,group,paired,j)
    c=dict(N=n,e=e,widths=widths,rule=r,k=pick([2,3,4,5,7]),second=pick([True,False]),
           cross=pick([.6,.8,.9,1.]),mut=pick([0.,.05,.2,.4,.6,.8,1.]),op=pick(['swap','insert','mix']),
           target=pick(['best','cycle','alternate','stale']),L=pick(INTERVAL),K=pick(LENGTH),
           T=pick(TEMP),end=pick(FLOOR),mode='A' if group=='reset' else pick('BCD' if group=='continue' else 'ABCD'),
           reheat=pick([0,3,10]),cp=pick(CPS+['down','up']))
    if rng.random()<.5: c['Q']=pick(Q)
    else: c['rate']=pick([.95,.98,.995,.999])
    if group in ['hybridTail','gaTail']:
        c.update(tail(pick([.05,.1,.15,.2,.3,.4,.6,.8]),pick([1,2,4,8]),pick(CPS+['down','up']),
                      pick(TEMP),pick(FLOOR),pick([1,2,4]),pick([True,False])))
    if group=='gaTail': c['K']=0
    return canonical(c)

def generate():
    plan=Plan()
    plan.fixed()
    plan.initial()
    dump(OUT/'plan.json',vars(plan))
    for b,g in plan.groups.items():
        print(b,{k:len(v) for k,v in g.items()},'実効',len(set().union(*g.values())))
    print('初回横断共通',len(set().union(*(plan.groups[str(S)][k] for k in GROUPS)) &
                         set().union(*(plan.groups[str(L)][k] for k in GROUPS))))
if __name__=='__main__':generate()
