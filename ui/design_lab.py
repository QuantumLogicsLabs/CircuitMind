import json
import pandas as pd
import streamlit as st
from utils.analog import DIVIDER
from utils.design_analysis import tolerance_study, optimize_value


def render_design_lab():
    st.subheader('Design reliability & optimization')
    st.caption('Independent uniform tolerances and discrete voltage-target search. Values are SI units.')
    text = st.text_area('Circuit netlist', json.dumps(DIVIDER, indent=2), height=240)
    try:
        netlist = json.loads(text)
        ids = [e['id'] for e in netlist['elements']]
        nodes = sorted({e[k] for e in netlist['elements'] for k in ('p','n')})
        if not ids or not nodes: raise ValueError('Empty circuit')
    except (ValueError, KeyError, TypeError) as exc:
        st.error(f'Invalid netlist: {exc}'); return
    mode = st.radio('Study', ['Tolerance study','Optimize component'])
    node = st.selectbox('Measurement node', nodes, index=nodes.index('out') if 'out' in nodes else 0)
    if mode == 'Tolerance study':
        selected = st.multiselect('Components with tolerance', ids, default=[i for i in ids if i.startswith('R')])
        percent = st.number_input('Tolerance (%)', min_value=0., max_value=99., value=5.)
        samples = st.slider('Samples', 2, 200, 30)
        seed = st.number_input('Random seed', min_value=0, max_value=2**32-1, value=42)
        low = st.number_input('Minimum acceptable voltage', value=4.75)
        high = st.number_input('Maximum acceptable voltage', value=5.25)
        args = (netlist, dict.fromkeys(selected,percent),node,samples,int(seed),low,high)
        run = tolerance_study
    else:
        element = st.selectbox('Component to tune', ids, index=min(1,len(ids)-1))
        start = st.number_input('Start value', value=100.)
        stop = st.number_input('End value', value=3000.)
        target = st.number_input('Target voltage', value=3.3)
        points = st.slider('Search points',2,60,20)
        args = (netlist,element,start,stop,target,points,node)
        run = optimize_value
    key = (mode,json.dumps(args,sort_keys=True))
    if st.button('Run study', type='primary'):
        st.session_state.pop('design_study',None)
        try: st.session_state.design_study = (key,run(*args))
        except (ValueError, OverflowError) as exc: st.error(str(exc))
    saved = st.session_state.get('design_study')
    if not saved or saved[0]!=key: return
    result = saved[1]
    st.json({k:v for k,v in result.items() if k not in ('rows','optimized_netlist')})
    rows = pd.DataFrame(result['rows'])
    if not rows.empty:
        if mode == 'Tolerance study':
            counts = pd.cut(rows.voltage_v,bins=12).value_counts(sort=False)
            st.bar_chart(pd.DataFrame({'count':counts.values},index=counts.index.astype(str)))
        else: st.line_chart(rows,x='value',y='voltage_v')
        st.dataframe(rows,hide_index=True)
        st.download_button('Download CSV',rows.to_csv(index=False),'study.csv','text/csv')
    st.download_button('Download study JSON',json.dumps(result,indent=2),'study.json','application/json')
    if 'optimized_netlist' in result:
        st.download_button('Download optimized netlist',json.dumps(result['optimized_netlist'],indent=2),'optimized.json','application/json')
