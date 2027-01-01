"""Boolean evaluation of acyclic, explicitly wired digital gate graphs."""
from itertools import product

ARITY = {'INPUT':0,'OUTPUT':1,'BUFFER':1,'NOT':1,'AND':2,'OR':2,'XOR':2,'XNOR':2,'NAND':2,'NOR':2}

MULTI_INPUT = {'AND','OR','XOR','XNOR','NAND','NOR'}

def _arity(gate):
    count = gate.get('inputs')
    return count if gate['type'] in MULTI_INPUT and type(count) is int and 2<=count<=8 else ARITY[gate['type']]

def truth_table(graph):
    gates = graph['gates']; wires = graph['wires']
    if len(gates)>200 or len(wires)>500:
        raise ValueError('Graph exceeds simulator limits.')
    by_id = {g['id']:g for g in gates}
    if len(by_id)!=len(gates): raise ValueError('Duplicate gate ID.')
    labels = [g['label'] for g in gates if g['type'] in ('INPUT','OUTPUT')]
    if len(labels)!=len(set(labels)): raise ValueError('Input/output labels must be unique.')
    inputs = [g for g in gates if g['type']=='INPUT']; outputs = [g for g in gates if g['type']=='OUTPUT']
    if not inputs or not outputs or len(inputs)>8: raise ValueError('Use 1–8 input gates and at least one output.')
    pins = {gid:{} for gid in by_id}
    for g in gates:
        if g['type'] not in ARITY: raise ValueError(f"Unsupported gate: {g['type']}")
    for w in wires:
        source,target,pin = w['fromId'],w['toId'],w['toIndex']
        if source not in by_id or target not in by_id: raise ValueError('Wire references unknown gate.')
        if by_id[source]['type']=='OUTPUT' or type(pin) is not int or not 0<=pin<_arity(by_id[target]) or pin in pins[target]: raise ValueError('Invalid or multiply driven gate input.')
        pins[target][pin]=source
    for gid,g in by_id.items():
        if len(pins[gid])!=_arity(g): raise ValueError(f"Unconnected inputs: {g['label']}")
    remaining=set(by_id); order=[]
    while remaining:
        ready=[gid for gid in by_id if gid in remaining and not (set(pins[gid].values()) & remaining)]
        if not ready: raise ValueError('Feedback loops are not supported by this combinational simulator.')
        order.extend(ready); remaining.difference_update(ready)
    rows=[]
    for bits in product((0,1), repeat=len(inputs)):
        values={g['id']:bool(bit) for g,bit in zip(inputs,bits)}
        for gid in order:
            kind=by_id[gid]['type']
            if kind=='INPUT': continue
            args=[values[pins[gid][i]] for i in range(len(pins[gid]))]
            if kind in ('OUTPUT','BUFFER'): value=args[0]
            elif kind=='NOT': value=not args[0]
            elif kind=='AND': value=all(args)
            elif kind=='NAND': value=not all(args)
            elif kind=='OR': value=any(args)
            elif kind=='NOR': value=not any(args)
            elif kind=='XOR': value=sum(args)%2==1
            else: value=sum(args)%2==0
            values[gid]=value
        rows.append({g['label']:int(values[g['id']]) for g in inputs+outputs})
    return rows
