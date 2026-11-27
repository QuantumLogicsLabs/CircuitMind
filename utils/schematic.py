"""Explicit pin connectivity for visual schematics; crossings do not imply junctions."""
import math
import re
from html import escape

KINDS = {'R': 1000, 'C': 1e-6, 'L': .001, 'V': 5, 'I': .001, 'G': 0, 'D': 1e-12}

def compile_schematic(design):
    if not isinstance(design, dict): raise ValueError('Expected a schematic object.')
    parts, wires = design.get('components'), design.get('wires')
    if not isinstance(parts, list) or not 1 <= len(parts) <= 60 or not isinstance(wires,list) or len(wires)>240:
        raise ValueError('Use 1–60 components and up to 240 wires.')
    pins, ids, clean = {}, set(), []
    for part in parts:
        if not isinstance(part,dict): raise ValueError('Invalid component.')
        name, kind = part.get('id'),part.get('type')
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}',name) or name in ids or not isinstance(kind,str) or kind not in KINDS:
            raise ValueError('Invalid or duplicate component ID/type.')
        ids.add(name)
        value=part.get('value',KINDS[kind]); x=part.get('x',100); y=part.get('y',100)
        for v in (value,x,y):
            if type(v) not in (float,int) or not -1e12 <= v <= 1e12: raise ValueError('Invalid numeric component field.')
        if kind in ('R','L','C') and value<1e-15: raise ValueError('Passive values must be positive.')
        if kind=='D' and not 1e-30<=value<=1e-2: raise ValueError('Invalid diode saturation current.')
        if not 40<=x<=760 or not 40<=y<=460: raise ValueError('Component outside canvas.')
        clean.append({'id':name,'type':kind,'value':value,'x':x,'y':y})
        for pin in ('p',) if kind=='G' else ('p','n'): pins[f'{name}.{pin}']=f'{name}.{pin}'
    def root(p):
        while pins[p]!=p:
            pins[p]=pins[pins[p]]; p=pins[p]
        return p
    def join(a,b): pins[root(b)]=root(a)
    grounds=[f"{p['id']}.p" for p in clean if p['type']=='G']
    if not grounds: raise ValueError('Place at least one ground component.')
    for g in grounds[1:]: join(grounds[0],g)
    used=set(); seen=set()
    for wire in wires:
        if not isinstance(wire,list) or len(wire)!=2 or not all(isinstance(p,str) and p in pins for p in wire) or wire[0]==wire[1]: raise ValueError('Invalid wire endpoints.')
        key=tuple(sorted(wire))
        if key in seen: raise ValueError('Duplicate wire.')
        seen.add(key); used.update(wire); join(*wire)
    ground=root(grounds[0]); names={ground:'0'}
    elements=[]
    for part in clean:
        if part['type']=='G': continue
        p,n=(f"{part['id']}.{k}" for k in ('p','n'))
        if p not in used or n not in used: raise ValueError(f"Unconnected terminal on {part['id']}.")
        a,b=root(p),root(n)
        if a==b: raise ValueError(f"Shorted terminals on {part['id']}.")
        for node in (a,b):
            if node not in names: names[node]=f'n{len(names)}'
        elements.append({'id':part['id'],'type':part['type'],'p':names[a],'n':names[b],'value':part['value']})
    if not elements: raise ValueError('Add an electrical component.')
    return {'elements':elements}

DIVIDER={'components':[{'id':'V1','type':'V','value':10,'x':100,'y':180},{'id':'R1','type':'R','value':1000,'x':300,'y':90},{'id':'R2','type':'R','value':1000,'x':500,'y':180},{'id':'G1','type':'G','value':0,'x':300,'y':300}], 'wires':[['V1.p','R1.p'],['R1.n','R2.p'],['R2.n','G1.p'],['V1.n','G1.p']]}
