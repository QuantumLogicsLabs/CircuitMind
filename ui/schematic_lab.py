"""Import visual schematics and run existing numerical solvers."""
import json
import streamlit as st
from utils.schematic import compile_schematic, DIVIDER
from utils.analog import solve_dc
from utils.ac_analysis import solve_ac
from utils.transient import solve_transient
from utils.nonlinear import solve_nonlinear


def render_schematic_lab():
    st.info('Start the API with uvicorn api.app:app --reload and open http://localhost:8000/studio/. Save your schematic JSON and upload it here.')
    uploaded=st.file_uploader('Open schematic JSON',type=['json'])
    try:
        if uploaded and uploaded.size>1_000_000: raise ValueError('File exceeds 1 MB.')
        design=json.load(uploaded) if uploaded else DIVIDER
        netlist=compile_schematic(design)
    except (ValueError,UnicodeError) as exc:
        st.error(str(exc)); return
    st.caption('Default example: 10 V voltage divider.' if not uploaded else 'Imported schematic')
    st.json(netlist)
    st.download_button('Download netlist',json.dumps(netlist,indent=2),'netlist.json','application/json')
    mode=st.radio('Analysis',['DC','AC','Transient','Nonlinear DC'],horizontal=True)
    freq=st.number_input('Frequency (Hz)',min_value=0.001,value=1000.) if mode=='AC' else None
    stop=st.number_input('Duration (seconds)',min_value=1e-9,max_value=1e4,value=.005,format='%.9g') if mode=='Transient' else None
    if st.button('Simulate schematic',type='primary'):
        try:
            result=solve_nonlinear(netlist) if mode=='Nonlinear DC' else solve_dc(netlist) if mode=='DC' else solve_ac(netlist,freq) if mode=='AC' else solve_transient(netlist,stop,200)
            if mode=='Transient':
                import pandas as pd
                st.line_chart(pd.DataFrame([{'time_s':r['time_s'],**r['node_voltages_v']} for r in result['rows']]).set_index('time_s'))
            st.json(result)
        except (ValueError,OverflowError) as exc: st.error(str(exc))
