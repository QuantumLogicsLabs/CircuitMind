import json
import streamlit as st
from utils.nonlinear import solve_nonlinear, DIODE_EXAMPLE

def render_nonlinear_lab():
    st.write('Nonlinear DC operating point — resistors, sources and Shockley diodes.')
    st.caption('D.value is saturation current in amperes; ideality defaults to 1. No reverse breakdown or thermal model.')
    raw=st.text_area('Operating point netlist',json.dumps(DIODE_EXAMPLE,indent=2),height=350)
    if st.button('Solve operating point',type='primary'):
        st.session_state.pop('nonlinear_result',None)
        try: st.session_state.nonlinear_result=(raw,solve_nonlinear(json.loads(raw)))
        except (ValueError,OverflowError) as exc: st.error(str(exc))
    saved=st.session_state.get('nonlinear_result')
    if saved and saved[0]==raw:
        result=saved[1]
        st.dataframe([{'node':n,'voltage_v':v} for n,v in result['node_voltages_v'].items()],hide_index=True)
        st.dataframe(result['elements'],hide_index=True)
        st.download_button('Export operating point',json.dumps(result,indent=2),'operating_point.json','application/json')
