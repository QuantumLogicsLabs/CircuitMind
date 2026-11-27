"""Linear sinusoidal steady-state MNA. Phasors are RMS; SI units throughout."""
import cmath
import math


def _number(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not low <= value <= high:
        raise ValueError(f'Invalid {label}; expected {low} to {high}.')
    return float(value)


def _prepare(netlist):
    if not isinstance(netlist, dict) or not isinstance(netlist.get('elements'), list):
        raise ValueError('Expected an elements list.')
    if not 1 <= len(netlist['elements']) <= 60:
        raise ValueError('Use 1–60 elements.')
    parts, names, nodes = [], set(), set()
    for e in netlist['elements']:
        if not isinstance(e, dict): raise ValueError('Invalid element.')
        name, kind, p, n = (e.get(k) for k in ('id','type','p','n'))
        if not all(isinstance(x,str) and x.strip() and x == x.strip() and len(x)<=80 for x in (name,p,n)) or name in names or p == n or kind not in ('R','L','C','V','I'):
            raise ValueError('Invalid or duplicate element ID, type or terminals.')
        v = _number(e.get('value'), 'element value', 1e-15 if kind in ('R','L','C') else 0, 1e12)
        phase = _number(e.get('phase_deg',0), 'phase', -360, 360)
        if kind in ('R','L','C') and phase: raise ValueError('Phase is only allowed on sources.')
        parts.append((name,kind,p,n,v,phase)); names.add(name); nodes.update((p,n))
    if '0' not in nodes: raise ValueError('Ground node 0 is required.')
    return parts, sorted(nodes-{'0'})


def _linear(a):
    size = len(a)
    scales = [max(abs(z) for z in row[:-1]) for row in a]
    if not all(scales): raise ValueError('Singular circuit: check floating nodes.')
    for k in range(size):
        pivot = max(range(k,size), key=lambda r: abs(a[r][k])/scales[r])
        if abs(a[pivot][k])/scales[pivot] < 1e-12: raise ValueError('Singular or ill-conditioned circuit.')
        a[k],a[pivot] = a[pivot],a[k]; scales[k],scales[pivot] = scales[pivot],scales[k]
        for r in range(k+1,size):
            if not a[r][k]: continue
            f=a[r][k]/a[k][k]
            for c in range(k+1,size+1): a[r][c] -= f*a[k][c]
            a[r][k]=0j
    x=[0j]*size
    for k in reversed(range(size)):
        x[k]=(a[k][-1]-sum(a[k][j]*x[j] for j in range(k+1,size)))/a[k][k]
    if not all(math.isfinite(z.real) and math.isfinite(z.imag) for z in x): raise ValueError('Nonfinite solution.')
    return x


def _phasor(z):
    return {'real':z.real,'imag':z.imag,'magnitude':abs(z),'phase_deg':math.degrees(cmath.phase(z))}


def _solve(parts,nodes,frequency):
    idx={n:i for i,n in enumerate(nodes)}
    vs={name:len(idx)+i for i,name in enumerate(p[0] for p in parts if p[1]=='V')}
    size=len(idx)+len(vs); a=[[0j]*(size+1) for _ in range(size)]
    w=2*math.pi*frequency; adm={}; src={}
    for name,kind,p,n,v,phase in parts:
        i,j=idx.get(p),idx.get(n)
        if kind in ('R','L','C'):
            g=1/v if kind=='R' else 1/(1j*w*v) if kind=='L' else 1j*w*v
            adm[name]=g
            for x,y,sign in ((i,i,1),(j,j,1),(i,j,-1),(j,i,-1)):
                if x is not None and y is not None: a[x][y]+=sign*g
        else:
            z=cmath.rect(v,math.radians(phase)); src[name]=z
            if kind=='I':
                if i is not None: a[i][-1]-=z
                if j is not None: a[j][-1]+=z
            else:
                k=vs[name]
                for x,sign in ((i,1),(j,-1)):
                    if x is not None: a[x][k]+=sign; a[k][x]+=sign
                a[k][-1]=z
    x=_linear(a); volts={'0':0j,**{n:x[i] for n,i in idx.items()}}; results=[]
    for name,kind,p,n,v,phase in parts:
        drop=volts[p]-volts[n]
        current=drop*adm[name] if name in adm else src[name] if kind=='I' else x[vs[name]]
        power=drop*current.conjugate()
        results.append({'id':name,'voltage_v':_phasor(drop),'current_a':_phasor(current),'real_power_w':power.real,'reactive_power_var':power.imag})
    return {'frequency_hz':frequency,'node_voltages_v':{n:_phasor(z) for n,z in volts.items()},'elements':results}


def solve_ac(netlist, frequency_hz):
    return _solve(*_prepare(netlist),_number(frequency_hz,'frequency',1e-3,1e9))


def frequency_sweep(netlist,start_hz,stop_hz,points,node,reference='in'):
    parts,nodes=_prepare(netlist)
    start=_number(start_hz,'start frequency',1e-3,1e9); stop=_number(stop_hz,'stop frequency',1e-3,1e9)
    if start>=stop or type(points) is not int or not 2<=points<=100: raise ValueError('Use increasing frequencies and 2–100 points.')
    if node not in nodes or reference not in nodes: raise ValueError('Unknown output or reference node.')
    if len(parts)>30: raise ValueError('Sweep supports at most 30 elements.')
    rows=[]
    for i in range(points):
        f=start if i==0 else stop if i==points-1 else start*(stop/start)**(i/(points-1))
        v=_solve(parts,nodes,f)['node_voltages_v']; out=v[node]; ref=v[reference]
        if ref['magnitude']==0: raise ValueError('Reference voltage is zero.')
        ratio=complex(out['real'],out['imag'])/complex(ref['real'],ref['imag'])
        rows.append({'frequency_hz':f,'magnitude':abs(ratio),'gain_db':20*math.log10(abs(ratio)) if ratio else None,'phase_deg':math.degrees(cmath.phase(ratio)) if ratio else None})
    return rows


RC_FILTER={'elements':[{'id':'V1','type':'V','p':'in','n':'0','value':1},{'id':'R1','type':'R','p':'in','n':'out','value':1000},{'id':'C1','type':'C','p':'out','n':'0','value':1e-6}]}
