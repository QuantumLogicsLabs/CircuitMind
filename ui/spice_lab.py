import csv
import io
import json
import streamlit as st
from utils.spice import EXAMPLE, import_spice, export_spice
from utils.parameter_sweep import parameter_sweep


def render_spice_lab():
    st.subheader('SPICE & parameter laboratory')
    st.caption('Strict SPICE subset: title, R/L/C, independent DC V/I and .end. No directives or external execution.')
    text=st.text_area('SPICE netlist',EXAMPLE,height=220)
    try: netlist=import_spice(text)
    except ValueError as exc:
        st.error(str(exc)); return
    st.download_button('Download native netlist',json.dumps(netlist,indent=2),'netlist.json','application/json')
    st.download_button('Download normalized SPICE',export_spice(netlist),'circuit.cir','text/plain')
    with st.expander('Native netlist'):
        st.json(netlist)
    st.caption('DC sweeps support R/V/I. RLC netlists can be used in the AC and transient laboratories via JSON.')
    if any(e['type'] not in ('R','V','I') for e in netlist['elements']): return
    ids=[e['id'] for e in netlist['elements']]; nodes=sorted({e[k] for e in netlist['elements'] for k in ('p','n')})
    with st.form('sweep_form'):
        element=st.selectbox('Sweep component',ids,index=min(1,len(ids)-1))
        node=st.selectbox('Measurement node',nodes,index=len(nodes)-1)
        start=st.number_input('Start value (SI)',value=100.)
        stop=st.number_input('Stop value (SI)',value=2000.)
        points=st.slider('Points',2,60,21)
        log=st.checkbox('Logarithmic spacing')
        run=st.form_submit_button('Run parameter sweep')
    key=(text,element,node,start,stop,points,log)
    if run:
        st.session_state.pop('spice_sweep',None)
        try: st.session_state.spice_sweep=(key,parameter_sweep(netlist,element,start,stop,points,node,log))
        except ValueError as exc: st.error(str(exc))
    saved=st.session_state.get('spice_sweep')
    if saved and saved[0]==key:
        import pandas as pd
        rows=saved[1]['rows']; st.line_chart(pd.DataFrame(rows),x='value',y='voltage_v'); st.dataframe(rows,hide_index=True)
        buf=io.StringIO(); writer=csv.DictWriter(buf,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
        st.download_button('Download sweep CSV',buf.getvalue(),'sweep.csv','text/csv')
