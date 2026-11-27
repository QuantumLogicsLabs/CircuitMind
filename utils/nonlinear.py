"""DC operating point for R/V/I and Shockley diodes, using damped Newton MNA.
All units SI. D.value is saturation current (A), ideality defaults to 1.
No breakdown, self-heating, series resistance or transistor model.
"""
import math
import numpy as np

THERMAL_VOLTAGE = 0.025852

def solve_nonlinear(netlist):
    if not isinstance(netlist, dict) or not isinstance(netlist.get('elements'), list) or not 1 <= len(netlist['elements']) <= 60:
        raise ValueError('Expected 1–60 elements.')
    parts=[]; nodes=set(); names=set(); sources=[]
    for e in netlist['elements']:
        if not isinstance(e,dict): raise ValueError('Invalid element.')
        name,k,p,n,v=(e.get(key) for key in ('id','type','p','n','value'))
        if not all(isinstance(s,str) and s.strip() and len(s)<=80 for s in (name,p,n)) or name in names or p==n or k not in ('R','V','I','D'):
            raise ValueError('Invalid element type, ID or terminals.')
        if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e9 or (k=='R' and v<1e-6) or (k=='D' and not 1e-30<=v<=1e-2): raise ValueError('Invalid element value.')
        eta=e.get('ideality',1)
        if k=='D' and (type(eta) not in (int,float) or not 0.5<=eta<=4): raise ValueError('Diode ideality must be 0.5–4.')
        names.add(name); nodes.update((p,n)); parts.append((name,k,p,n,float(v),eta))
        if k=='V': sources.append(name)
    if '0' not in nodes: raise ValueError('Ground node 0 required.')
    idx={n:i for i,n in enumerate(sorted(nodes-{'0'}))}; vs={n:len(idx)+i for i,n in enumerate(sources)}; size=len(idx)+len(vs)
    def voltage(x,n): return x[idx[n]] if n!='0' else 0.
    def diode(v,s,eta):
        z=v/(eta*THERMAL_VOLTAGE)
        # Smooth linear continuation avoids overflow during Newton iterations.
        if z>40: return s*(math.exp(40)*(1+z-40)-1),s*math.exp(40)/(eta*THERMAL_VOLTAGE)
        return s*math.expm1(z),s*math.exp(z)/(eta*THERMAL_VOLTAGE)
    def evaluate(x,scale):
        f=np.zeros(size); j=np.zeros((size,size))
        for name,k,p,n,v,eta in parts:
            a,b=idx.get(p),idx.get(n); drop=voltage(x,p)-voltage(x,n)
            if k=='V':
                q=vs[name]; f[q]=drop-v*scale
                for i,sign in ((a,1),(b,-1)):
                    if i is not None: f[i]+=sign*x[q]; j[i,q]+=sign; j[q,i]+=sign
                continue
            current,g=(drop/v,1/v) if k=='R' else (v*scale,0) if k=='I' else diode(drop,v,eta)
            for i,sign in ((a,1),(b,-1)):
                if i is None: continue
                f[i]+=sign*current
                for h,t in ((a,1),(b,-1)):
                    if h is not None: j[i,h]+=sign*t*g
        return f,j
    x=np.zeros(size); iterations=0
    for scale in np.linspace(0,1,21):
        for _ in range(80):
            iterations+=1; f,j=evaluate(x,scale); norm=np.linalg.norm(f,np.inf)
            try: delta=np.linalg.solve(j,-f)
            except np.linalg.LinAlgError as exc: raise ValueError('Singular circuit: check floating nodes or conflicting sources.') from exc
            if norm<1e-10 and np.linalg.norm(delta,np.inf)<1e-8: break
            alpha=1.
            for _ in range(35):
                trial=x+alpha*delta
                if np.linalg.norm(evaluate(trial,scale)[0],np.inf)<norm: x=trial; break
                alpha*=.5
            else: raise ValueError('Operating point did not converge.')
        else: raise ValueError('Operating point iteration limit reached.')
    results=[]
    for name,k,p,n,v,eta in parts:
        drop=float(voltage(x,p)-voltage(x,n))
        if k=='D' and drop/(eta*THERMAL_VOLTAGE)>40: raise ValueError('Diode outside supported exponential model range.')
        current=float(drop/v if k=='R' else v if k=='I' else x[vs[name]] if k=='V' else diode(drop,v,eta)[0])
        results.append({'id':name,'voltage_v':drop,'current_a':current,'power_w':drop*current})
    return {'node_voltages_v':{'0':0.,**{n:float(x[i]) for n,i in idx.items()}},'elements':results,'iterations':iterations,'residual':float(np.linalg.norm(evaluate(x,1)[0],np.inf))}

DIODE_EXAMPLE={'elements':[{'id':'V1','type':'V','p':'in','n':'0','value':5},{'id':'R1','type':'R','p':'in','n':'out','value':1000},{'id':'D1','type':'D','p':'out','n':'0','value':1e-12}]}
