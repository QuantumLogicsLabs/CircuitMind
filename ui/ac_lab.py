"""Streamlit AC workbench, separate from the approximate AI circuit workspace."""
import json
import csv
import io
import streamlit as st
from utils.ac_analysis import RC_FILTER, solve_ac, frequency_sweep


def render_ac_lab():
    st.write('Analyze linear RLC circuits using sinusoidal RMS phasors, or sweep a frequency range.')
    st.caption('Use SI units, ground node 0, and explicit terminal names. V and I sources accept phase_deg. No nonlinear or transient simulation.')
    raw=st.text_area('AC netlist JSON',json.dumps(RC_FILTER,indent=2),height=340)
    mode=st.radio('Analysis type',['Single frequency','Frequency sweep'],horizontal=True)
    if mode=='Single frequency':
        frequency=st.number_input('Frequency (Hz)',min_value=0.001,max_value=1e9,value=1000.0)
        args=(frequency,)
    else:
        a,b,c=st.columns(3)
        start=a.number_input('Start (Hz)',min_value=0.001,max_value=1e9,value=10.0)
        stop=b.number_input('Stop (Hz)',min_value=0.001,max_value=1e9,value=100000.0)
        points=c.number_input('Points',min_value=2,max_value=100,value=40)
        node=st.text_input('Output node','out'); reference=st.text_input('Reference node','in')
        args=(start,stop,points,node,reference)
    key=(raw,mode,args)
    if st.button('Run AC analysis',type='primary'):
        st.session_state.pop('ac_result',None)
        try:
            netlist=json.loads(raw)
            result=solve_ac(netlist,*args) if mode=='Single frequency' else frequency_sweep(netlist,*args)
            st.session_state.ac_result=(key,result)
        except (ValueError,OverflowError) as exc: st.error(str(exc))
    saved=st.session_state.get('ac_result')
    if not saved or saved[0]!=key: return
    result=saved[1]
    if mode=='Single frequency':
        st.subheader('Node voltage phasors (V RMS)')
        st.dataframe([{'node':n,**v} for n,v in result['node_voltages_v'].items()],hide_index=True)
        st.subheader('Branch results')
        st.dataframe([{'id':e['id'],'current_rms_a':e['current_a']['magnitude'],'current_phase_deg':e['current_a']['phase_deg'],'real_power_w':e['real_power_w'],'reactive_power_var':e['reactive_power_var']} for e in result['elements']],hide_index=True)
    else:
        import pandas as pd
        import altair as alt
        df=pd.DataFrame(result)
        for field,label in [('gain_db','Gain (dB)'),('phase_deg','Phase (degrees)')]:
            chart=alt.Chart(df).mark_line(point=True).encode(x=alt.X('frequency_hz:Q',scale=alt.Scale(type='log'),title='Frequency (Hz)'),y=alt.Y(field+':Q',title=label),tooltip=['frequency_hz',field])
            st.altair_chart(chart,use_container_width=True)
        st.dataframe(df,hide_index=True)
        buffer=io.StringIO(); writer=csv.DictWriter(buffer,fieldnames=list(result[0])); writer.writeheader(); writer.writerows(result)
        st.download_button('Download sweep CSV',buffer.getvalue(),'ac_sweep.csv','text/csv')
    st.download_button('Download analysis JSON',json.dumps(result,indent=2,allow_nan=False),'ac_analysis.json','application/json')
