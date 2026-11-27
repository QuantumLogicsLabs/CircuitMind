"""DC modified nodal analysis for linear resistors and independent voltage/current sources.
Values are SI units; current sources flow from p to n; voltage source currents
are positive from p to n. No semiconductor or transient simulation is implied.
"""
import math

def solve_dc(netlist):
    if not isinstance(netlist,dict) or not isinstance(netlist.get('elements'),list):
        raise ValueError('Expected an object with an elements list.')
    elements=netlist['elements']
    if not 1 <= len(elements) <= 100: raise ValueError('Use 1–100 elements.')
    nodes=set(); names=set(); sources=[]; parts=[]
    for e in elements:
        if not isinstance(e,dict): raise ValueError('Each element must be an object.')
        name,kind,p,n,v=(e.get(k) for k in ('id','type','p','n','value'))
        if not all(isinstance(x,str) and x.strip() and len(x)<=80 for x in (name,p,n)) or name in names or p==n or kind not in ('R','V','I'):
            raise ValueError('Invalid element ID, type or terminals.')
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or abs(v)>1e12 or (kind=='R' and v<1e-9): raise ValueError('Invalid element value.')
        names.add(name); nodes.update((p,n)); parts.append((name,kind,p,n,float(v)))
        if kind=='V': sources.append(name)
    if '0' not in nodes: raise ValueError('Ground node 0 is required.')
    idx={n:i for i,n in enumerate(sorted(nodes-{'0'}))}; offset=len(idx); size=offset+len(sources)
    a=[[0.0]*(size+1) for _ in range(size)]; vs={s:offset+i for i,s in enumerate(sources)}
    for name,kind,p,n,v in parts:
        i,j=idx.get(p),idx.get(n)
        if kind=='R':
            g=1/v
            for x,y,sign in ((i,i,1),(j,j,1),(i,j,-1),(j,i,-1)):
                if x is not None and y is not None: a[x][y]+=sign*g
        elif kind=='I':
            if i is not None: a[i][-1]-=v
            if j is not None: a[j][-1]+=v
        else:
            k=vs[name]
            for x,sign in ((i,1),(j,-1)):
                if x is not None: a[x][k]+=sign; a[k][x]+=sign
            a[k][-1]=v
    # Scaled partial pivoting for numerical stability.
    scales=[max(abs(x) for x in row[:-1]) for row in a]
    if any(s==0 for s in scales): raise ValueError('Singular circuit: check floating nodes or ideal sources.')
    for k in range(size):
        pivot=max(range(k,size),key=lambda r:abs(a[r][k])/scales[r])
        if abs(a[pivot][k])/scales[pivot]<1e-12: raise ValueError('Singular or ill-conditioned circuit.')
        a[k],a[pivot]=a[pivot],a[k]; scales[k],scales[pivot]=scales[pivot],scales[k]
        for r in range(k+1,size):
            f=a[r][k]/a[k][k]
            for c in range(k+1,size+1): a[r][c]-=f*a[k][c]
            a[r][k]=0
    x=[0.0]*size
    for k in reversed(range(size)): x[k]=(a[k][-1]-sum(a[k][j]*x[j] for j in range(k+1,size)))/a[k][k]
    volts={'0':0.0,**{n:x[i] for n,i in idx.items()}}; results=[]
    for name,kind,p,n,v in parts:
        drop=volts[p]-volts[n]; current=drop/v if kind=='R' else v if kind=='I' else x[vs[name]]
        results.append({'id':name,'voltage_v':drop,'current_a':current,'power_w':drop*current})
    if not all(math.isfinite(v) for v in volts.values()) or not all(math.isfinite(r[k]) for r in results for k in ('voltage_v','current_a','power_w')): raise ValueError('Nonfinite solution.')
    return {'node_voltages_v':volts,'elements':results}

DIVIDER={'elements':[{'id':'V1','type':'V','p':'in','n':'0','value':10},{'id':'R1','type':'R','p':'in','n':'out','value':1000},{'id':'R2','type':'R','p':'out','n':'0','value':1000}]}
