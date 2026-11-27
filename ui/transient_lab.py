"""Time-domain simulation workspace."""
import json
import streamlit as st
from utils.transient import solve_transient, RC_STEP


def render_transient_lab():
    st.write('Explore charging, discharging and linear RLC waveforms with a fixed-step solver.')
    st.caption('SI units. Ground = 0. Capacitor initial voltage and inductor initial current default to zero. Results begin at the first time step; refine the step size to check accuracy.')
    raw=st.text_area('Transient netlist JSON',json.dumps(RC_STEP,indent=2),height=340)
    stop=st.number_input('Stop time (seconds)',min_value=1e-9,max_value=1e4,value=0.005,format='%.9g')
    steps=st.number_input('Time steps',min_value=2,max_value=1000,value=200)
    key=(raw,stop,steps)
    if st.button('Run transient simulation',type='primary'):
        st.session_state.pop('transient_result',None)
        try: st.session_state.transient_result=(key,solve_transient(json.loads(raw),stop,steps))
        except (ValueError,OverflowError) as exc: st.error(str(exc))
    saved=st.session_state.get('transient_result')
    if not saved or saved[0]!=key: return
    import pandas as pd
    result=saved[1]
    rows=result['rows']
    for field,title,unit in [('node_voltages_v','Node voltages','V'),('branch_currents_a','Branch currents','A')]:
        df=pd.DataFrame([{'time_s':r['time_s'],**{f'{k} ({unit})':v for k,v in r[field].items()}} for r in rows])
        st.subheader(title)
        signals=st.multiselect('Signals',list(df.columns[1:]),default=list(df.columns[1:])[:4],key=field)
        if signals: st.line_chart(df.set_index('time_s')[signals])
        st.download_button(f'Download {title.lower()} CSV',df.to_csv(index=False),f'{field}.csv','text/csv')
    st.download_button('Download transient JSON',json.dumps(result,allow_nan=False),'transient.json','application/json')
