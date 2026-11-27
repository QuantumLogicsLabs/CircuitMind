"""Fixed-step backward Euler MNA for ideal linear RLC networks (SI units)."""
import math
from utils.ac_analysis import _linear, _number


def solve_transient(netlist, stop_s, steps=200):
    stop = _number(stop_s, 'stop time', 1e-9, 1e4)
    if type(steps) is not int or not 2 <= steps <= 1000:
        raise ValueError('Use 2–1000 time steps.')
    if not isinstance(netlist, dict) or not isinstance(netlist.get('elements'), list) or not 1 <= len(netlist['elements']) <= 20:
        raise ValueError('Use a netlist with 1–20 elements.')
    parts, names, nodes = [], set(), set()
    for e in netlist['elements']:
        if not isinstance(e, dict): raise ValueError('Invalid element.')
        name, kind, p, n = (e.get(k) for k in ('id','type','p','n'))
        if not all(isinstance(x,str) and x.strip() == x and 0 < len(x) <= 80 for x in (name,p,n)) or name in names or p == n or kind not in ('R','L','C','V','I'):
            raise ValueError('Invalid or duplicate element ID, type or terminals.')
        passive = kind in ('R','L','C')
        value = _number(e.get('value'), 'element value', 1e-15 if passive else -1e12, 1e12)
        initial = _number(e.get('initial',0), 'initial voltage/current', -1e12, 1e12)
        if 'initial' in e and kind not in ('L','C'): raise ValueError('Initial state is only for capacitors and inductors.')
        waveform = e.get('waveform','dc')
        if waveform not in ('dc','step','sine','pulse') or (passive and 'waveform' in e): raise ValueError('Invalid waveform; only sources may specify one.')
        delay = _number(e.get('delay_s',0),'delay',0,1e4)
        frequency = _number(e.get('frequency_hz',1),'frequency',1e-6,1e9)
        duty = _number(e.get('duty',0.5),'duty cycle',0.001,0.999)
        offset = _number(e.get('offset',0),'offset',-1e12,1e12)
        if passive and any(k in e for k in ('delay_s','frequency_hz','duty','offset')): raise ValueError('Source parameters on passive element.')
        parts.append((name,kind,p,n,value,waveform,delay,frequency,duty,offset,initial))
        names.add(name); nodes.update((p,n))
    if '0' not in nodes: raise ValueError('Ground node 0 is required.')
    dt=stop/steps
    idx={n:i for i,n in enumerate(sorted(nodes-{'0'}))}
    vs={part[0]:len(idx)+i for i,part in enumerate(p for p in parts if p[1]=='V')}
    size=len(idx)+len(vs)
    state={p[0]:p[-1] for p in parts if p[1] in ('C','L')}
    rows=[]
    for k in range(1,steps+1):
        t=k*dt; a=[[0.0]*(size+1) for _ in range(size)]; models={}
        for name,kind,p,n,v,wave,delay,freq,duty,offset,initial in parts:
            i,j=idx.get(p),idx.get(n); g=0.0; h=0.0
            if kind=='R': g=1/v
            elif kind=='C': g=v/dt; h=-g*state[name]
            elif kind=='L': g=dt/v; h=state[name]
            else:
                age=t-delay
                signal=v if wave=='dc' else 0.0 if age<0 else v if wave=='step' else v*math.sin(2*math.pi*freq*age) if wave=='sine' else v if (age*freq)%1<duty else 0.0
                signal+=offset
                if kind=='V':
                    b=vs[name]
                    for x,sign in ((i,1),(j,-1)):
                        if x is not None: a[x][b]+=sign; a[b][x]+=sign
                    a[b][-1]=signal
                else: h=signal
            if kind!='V':
                for x,y,sign in ((i,i,1),(j,j,1),(i,j,-1),(j,i,-1)):
                    if x is not None and y is not None: a[x][y]+=sign*g
                if i is not None: a[i][-1]-=h
                if j is not None: a[j][-1]+=h
                models[name]=(g,h)
        x=_linear(a); volts={'0':0.0,**{n:float(x[i].real) for n,i in idx.items()}}; currents={}
        for name,kind,p,n,*_ in parts:
            drop=volts[p]-volts[n]
            current=float(x[vs[name]].real) if kind=='V' else models[name][0]*drop+models[name][1]
            currents[name]=current
            if kind=='C': state[name]=drop
            elif kind=='L': state[name]=current
        if not all(math.isfinite(z) for z in (*volts.values(),*currents.values())): raise ValueError('Nonfinite transient result.')
        rows.append({'time_s':t,'node_voltages_v':volts,'branch_currents_a':currents})
    return {'method':'backward_euler','step_s':dt,'rows':rows}

RC_STEP={'elements':[{'id':'V1','type':'V','p':'in','n':'0','value':5,'waveform':'step'},{'id':'R1','type':'R','p':'in','n':'out','value':1000},{'id':'C1','type':'C','p':'out','n':'0','value':1e-6}]}
