"""Strict, non-executing SPICE subset for RLC and independent DC sources.
First line is a title. Unsupported syntax is rejected rather than approximated.
"""
import math
import re

_TOKEN = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}\Z')
_NUMBER = re.compile(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpf])?\Z', re.I)
_SCALE = {'':1,'t':1e12,'g':1e9,'meg':1e6,'k':1e3,'m':1e-3,'u':1e-6,'n':1e-9,'p':1e-12,'f':1e-15}


def parse_value(token):
    match = _NUMBER.fullmatch(token)
    if not match: raise ValueError(f'Unsupported numeric value: {token}')
    value = float(match[1]) * _SCALE[(match[2] or '').lower()]
    if not math.isfinite(value) or abs(value)>1e12: raise ValueError('Value outside supported range.')
    return value


def _validate(netlist):
    if not isinstance(netlist,dict) or not isinstance(netlist.get('elements'),list) or not 1<=len(netlist['elements'])<=100:
        raise ValueError('Expected 1–100 elements.')
    names=set(); nodes=set()
    for e in netlist['elements']:
        if not isinstance(e,dict) or set(e) - {'id','type','p','n','value'}: raise ValueError('Unsupported element properties; export would lose information.')
        name,k,p,n,v=(e.get(x) for x in ('id','type','p','n','value'))
        if not all(isinstance(s,str) and _TOKEN.fullmatch(s) for s in (name,p,n)) or k not in ('R','L','C','V','I') or name[0].upper()!=k or name.lower() in names or p.lower()==n.lower(): raise ValueError('Invalid component ID, kind or terminals.')
        if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e12 or (k in 'RLC' and v<=0): raise ValueError('Invalid component value.')
        names.add(name.lower()); nodes.update((p.lower(),n.lower()))
    if '0' not in nodes: raise ValueError('Ground node 0 required.')
    # Avoid silently merging case-sensitive native nodes in SPICE.
    original={e[x] for e in netlist['elements'] for x in ('p','n')}
    if len(original)!=len(nodes): raise ValueError('Node names differ only by case.')
    return netlist


def import_spice(text):
    if not isinstance(text,str) or len(text)>50000: raise ValueError('SPICE text must be at most 50,000 characters.')
    lines=text.splitlines(); parts=[]; ended=False
    if not lines or not lines[0].strip(): raise ValueError('First line must be a title.')
    for i,line in enumerate(lines[1:],2):
        line=line.strip()
        if not line or line.startswith('*'): continue
        if ended: raise ValueError(f'Line {i}: content after .end.')
        if line.lower()=='.end': ended=True; continue
        fields=line.split(); name=fields[0]; kind=name[0].upper()
        if kind not in ('R','L','C','V','I'): raise ValueError(f'Line {i}: unsupported SPICE statement.')
        if len(fields)==5 and kind in ('V','I') and fields[3].lower()=='dc': fields.pop(3)
        if len(fields)!=4: raise ValueError(f'Line {i}: expected ID, two nodes and value.')
        parts.append(dict(id=name,type=kind,p=fields[1].lower(),n=fields[2].lower(),value=parse_value(fields[3])))
    if not ended: raise ValueError('Missing .end directive.')
    return _validate({'elements':parts})


def export_spice(netlist):
    _validate(netlist)
    return 'CircuitMind circuit\n'+'\n'.join(f"{e['id']} {e['p']} {e['n']} {'DC ' if e['type'] in ('V','I') else ''}{e['value']:.17g}" for e in netlist['elements'])+'\n.end\n'

EXAMPLE = 'Voltage divider\nV1 in 0 DC 10\nR1 in out 1k\nR2 out 0 1k\n.end\n'
