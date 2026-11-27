"""CircuitMind 9.0 — modular local engineering workspace."""
import json
import os
import base64
from dotenv import load_dotenv
import streamlit as st
from ui import services
from ui.workspace import EXAMPLE, parse_circuit

load_dotenv()
st.set_page_config(page_title='CircuitMind | Engineering Studio', page_icon='⚡', layout='wide')
st.markdown('''<style>
.block-container{max-width:1200px;padding-top:2.5rem} [data-testid="stMetric"]{background:#152238;border:1px solid #263750;padding:16px;border-radius:12px} 
[data-testid="stSidebar"]{border-right:1px solid #263750} div.stButton>button{border-radius:8px} 
</style>''', unsafe_allow_html=True)
if 'circuit' not in st.session_state:
    st.session_state.circuit = parse_circuit(json.dumps(EXAMPLE))
    st.session_state.history = [st.session_state.circuit]

def save(circuit):
    st.session_state.circuit = parse_circuit(json.dumps(circuit))
    st.session_state.history = [st.session_state.circuit] + st.session_state.history[:19]
    st.session_state.pop('analysis_result', None)
    st.session_state.pop('export_result', None)
    st.session_state.pop('truth_result', None)

with st.sidebar:
    st.title('⚡ CircuitMind')
    st.caption('ENGINEERING STUDIO / V9.0')
    page = st.radio('Workspace', ['Overview', 'Generate', 'Circuit editor', 'Analyze', 'Export', 'Logic tutor', 'Truth table', 'AI assistant', 'Image recognition', 'Project library', 'DC simulator', 'AC laboratory', 'Transient laboratory', 'Schematic studio', 'Nonlinear laboratory', 'SPICE laboratory', 'Design reliability'])
    st.divider()
    offline = st.toggle('Offline mode', value=os.getenv('CIRCUITMIND_OFFLINE', '').lower() in {'1','true','yes'}, help='Disable AI calls for this UI session.')
    st.caption('Offline rules' if offline or not os.getenv('GROQ_API_KEY') else 'Groq configured')
    st.caption('Educational tool · not an electrical safety certification.')

circuit = st.session_state.circuit
st.caption('CIRCUITMIND / ' + page.upper())
st.title(page)
st.caption('Active circuit: ' + circuit['circuit_name'])

def download_json():
    st.download_button('Download circuit JSON', json.dumps(st.session_state.circuit, indent=2), 'circuit.json', 'application/json')

if page == 'Overview':
    st.subheader('Your electronics design workspace')
    a,b,c = st.columns(3)
    a.metric('Components', len(circuit['components']))
    b.metric('Connection paths', len(circuit['connections']))
    c.metric('Session revisions', len(st.session_state.history))
    st.info('Generate a circuit, edit its JSON, analyze it, and export it from one shared workspace.')
    st.subheader('Current design')
    st.json(circuit)
    download_json()
    if st.session_state.history:
        idx = st.selectbox('Restore a session revision', range(len(st.session_state.history)), format_func=lambda i: f'{i+1}. {st.session_state.history[i]["circuit_name"]}')
        if st.button('Restore selected revision'):
            save(st.session_state.history[idx]); st.rerun()
elif page == 'Generate':
    st.write('Describe a circuit in plain language or select a starter prompt.')
    sample = st.selectbox('Starter prompt', ['LED circuit', 'Half adder', 'Full adder', 'Motor circuit', '555 timer', 'RC filter', 'XNOR gate'])
    with st.form('generate'):
        prompt = st.text_area('Circuit description', sample, max_chars=1000)
        submitted = st.form_submit_button('Generate circuit', type='primary')
    if submitted:
        with st.spinner('Generating circuit...'):
            result = services.generate_with_rules_ui(prompt) if offline else services.generate_circuit(prompt)
        if result.get('error') or not result.get('components'):
            st.error(result.get('error') or result.get('description', 'No matching circuit.'))
        else:
            try:
                save(result); st.success('Circuit generated and saved to workspace.')
            except ValueError as exc:
                st.error(str(exc))
    st.json(st.session_state.circuit)
    download_json()
elif page == 'Circuit editor':
    uploaded = st.file_uploader('Import circuit JSON', type=['json'])
    if uploaded is not None and st.button('Load uploaded circuit'):
        try:
            save(parse_circuit(uploaded.getvalue().decode('utf-8'))); st.rerun()
        except (ValueError, UnicodeError) as exc:
            st.error(str(exc))
    with st.form('editor'):
        raw = st.text_area('Edit circuit JSON', json.dumps(circuit, indent=2), height=380)
        submitted = st.form_submit_button('Validate and save', type='primary')
    if submitted:
        try:
            save(parse_circuit(raw)); st.success('Saved successfully.')
        except ValueError as exc:
            st.error(str(exc))
    download_json()
elif page == 'Analyze':
    if st.button('Run explanation and diagnosis', type='primary'):
        st.session_state.analysis_result = services.analyze(circuit)
    if 'analysis_result' in st.session_state:
        result = st.session_state.analysis_result
        diag = result['diagnosis']; exp = result['explanation']
        a,b,c = st.columns(3)
        for col, key in zip((a,b,c), ('errors','warnings','info')):
            col.metric(key.title(), diag['summary'][key])
        st.subheader('Explanation'); st.write(exp.get('explanation',''))
        st.write(exp.get('flow_description',''))
        for warning in exp.get('warnings', []): st.warning(warning)
        st.subheader('Diagnosis')
        if diag['passed']: st.success('No blocking issues detected by the available rules.')
        for issue in diag['issues']:
            {'error':st.error,'warning':st.warning}.get(issue['severity'],st.info)(issue['message'])
            st.caption(issue.get('suggestion',''))
        st.download_button('Download analysis', json.dumps(result, indent=2), 'analysis.json', 'application/json')
elif page == 'Export':
    fmt = st.radio('Format', ['svg','spice','gate_json'], horizontal=True)
    st.warning('SVG and SPICE are simplified component-list representations, not verified wiring or simulation results.')
    if st.button('Prepare export', type='primary'):
        st.session_state.export_result = services.export(circuit, fmt)
    result = st.session_state.get('export_result', {})
    if result.get('format') != fmt and result.get('status') != 'error': result = {}
    if result.get('status') == 'error': st.error(result['message'])
    elif result.get('status') == 'success':
        actual = result['format']
        if actual == 'svg':
            data = result['svg_markup']; b64 = base64.b64encode(data.encode()).decode()
            st.markdown(f'<img style="width:100%;max-width:650px;background:white;border-radius:12px" src="data:image/svg+xml;base64,{b64}">', unsafe_allow_html=True)
            st.download_button('Download SVG', data, 'circuit.svg', 'image/svg+xml')
        elif actual == 'spice':
            data = result['spice_netlist']; st.code(data); st.download_button('Download SPICE', data, 'circuit.sp', 'text/plain')
        else:
            data = json.dumps(result['gate_json'], indent=2); st.code(data, language='json'); st.download_button('Download gate JSON', data, 'gates.json', 'application/json')
elif page == 'Logic tutor':
    st.write('Get a non-spoiler hint using a logic problem and your current gates.')
    title = st.text_input('Problem title', 'Half Adder')
    raw = st.text_area('Problem and gate graph JSON', json.dumps({'inputs':['A','B'],'outputs':['S','C'],'gates':[],'wires':[]}, indent=2), height=260)
    if st.button('Get hint', type='primary'):
        try:
            payload = services.validate_hint_ui(json.loads(raw)); payload['problem_title'] = title
            result = services.offline_hint(payload) if offline else services.generate_hint(payload)
            st.info(result['hint']); st.caption(result['source'])
        except (ValueError, TypeError) as exc: st.error(str(exc))
elif page == 'Truth table':
    st.write('Evaluate the active digital circuit as a combinational Boolean graph (up to eight inputs).')
    if st.button('Calculate truth table', type='primary'):
        try:
            from utils.logic_simulator import truth_table
            result = services.export(circuit, 'gate_json')
            rows = truth_table(result['gate_json'])
            st.session_state.truth_result = rows
        except (ValueError, KeyError) as exc:
            st.session_state.pop('truth_result', None); st.error(str(exc))
    if 'truth_result' in st.session_state:
        rows = st.session_state.truth_result
        st.dataframe(rows, use_container_width=True, hide_index=True)
        st.download_button('Download truth table', json.dumps(rows, indent=2), 'truth_table.json', 'application/json')
elif page == 'AI assistant':
    st.caption('Ask an electronics question. Requires a configured Groq key and online mode.')
    messages = st.session_state.setdefault('messages', [])
    if st.button('Clear conversation'): messages.clear()
    for message in messages:
        with st.chat_message(message['role']): st.write(message['content'])
    question = st.chat_input('Ask a question', max_chars=2000)
    if question:
        if offline or not os.getenv('GROQ_API_KEY'): st.warning('Enable online mode and configure GROQ_API_KEY.')
        else:
            messages.append({'role':'user','content':question})
            try:
                from groq import Groq
                response = Groq(api_key=os.environ['GROQ_API_KEY'], timeout=20, max_retries=1).chat.completions.create(model=os.getenv('GROQ_MODEL','llama-3.3-70b-versatile'), messages=[{'role':'system','content':'Explain electronics for education. Do not certify electrical safety.'}]+messages[-8:], max_tokens=600)
                messages.append({'role':'assistant','content':response.choices[0].message.content or 'No response.'})
            except Exception: messages.append({'role':'assistant','content':'AI service unavailable. Check your configuration.'})
            del messages[:-40]; st.rerun()
elif page == 'Image recognition':
    st.write('Detect components from a schematic using the optional trained model.')
    st.warning('Connections are inferred by proximity; review them manually.')
    image = st.file_uploader('Schematic image', type=['png','jpg','jpeg'])
    if image:
        st.image(image)
        if st.button('Detect components', type='primary'):
            try:
                import tempfile
                from pathlib import Path
                from cv_module.topology_extraction import image_to_circuit_json
                model = os.getenv('CIRCUITMIND_MODEL_PATH', 'cv_module/models/best.pt')
                if not Path(model).is_file(): raise ValueError('Custom model weights are missing.')
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / ('image.png' if image.type == 'image/png' else 'image.jpg')
                    path.write_bytes(image.getvalue()); result = image_to_circuit_json(str(path), model)
                if not result['components']: st.warning('No components detected; existing workspace unchanged.')
                else: save(result); st.success('Detected circuit saved. Review all connections.')
            except Exception: st.error('Detection unavailable. Check model weights, image and CV dependencies.')

elif page == 'Project library':
    from pathlib import Path
    from utils.project_store import ProjectStore
    st.caption('Persistent local SQLite storage. All users of this local instance share the library.')
    try:
        store = ProjectStore(os.getenv('CIRCUITMIND_DB', str(Path.home() / '.circuitmind' / 'projects.sqlite3')))
        name = st.text_input('Project name', circuit['circuit_name'], max_chars=100)
        if st.button('Save new revision', type='primary'):
            revision = store.save(name, circuit)
            st.success(f'Saved revision {revision}.')
        projects = store.projects()
        if projects:
            st.dataframe(projects, hide_index=True, use_container_width=True)
            project = st.selectbox('Project', projects, format_func=lambda p: p['name'])
            revisions = store.revisions(project['id'])
            rev = st.selectbox('Revision', revisions, format_func=lambda r: f"#{r['id']} · {r['created']} UTC")
            if st.button('Load revision into workspace'):
                save(store.load(rev['id'])); st.rerun()
        else: st.info('No saved projects yet.')
    except (ValueError, OSError, __import__('sqlite3').Error) as exc:
        st.error(f'Project storage unavailable: {exc}')
elif page == 'DC simulator':
    from utils.analog import solve_dc, DIVIDER
    st.write('Solve a linear DC circuit using explicit node connections. Values use ohms, volts and amperes.')
    st.caption('Independent netlist workspace; this does not simulate the approximate generated circuit JSON. Ground is node 0. R, V and I elements are supported.')
    raw = st.text_area('DC netlist JSON', json.dumps(DIVIDER, indent=2), height=350)
    if st.button('Solve DC circuit', type='primary'):
        try:
            st.session_state.dc_solution = solve_dc(json.loads(raw))
            st.session_state.dc_source = raw
        except (ValueError, OverflowError) as exc:
            st.session_state.pop('dc_solution', None); st.error(str(exc))
    if st.session_state.get('dc_source') == raw and 'dc_solution' in st.session_state:
        result = st.session_state.dc_solution
        st.subheader('Node voltages')
        st.bar_chart(result['node_voltages_v'])
        st.dataframe([{'node':n,'voltage_v':v} for n,v in result['node_voltages_v'].items()], hide_index=True)
        st.subheader('Branch currents and power')
        st.dataframe(result['elements'], hide_index=True)
        st.download_button('Download simulation', json.dumps(result, indent=2), 'dc_result.json', 'application/json')
elif page == 'AC laboratory':
    from ui.ac_lab import render_ac_lab
    render_ac_lab()
elif page == 'Transient laboratory':
    from ui.transient_lab import render_transient_lab
    render_transient_lab()

elif page == 'Schematic studio':
    from ui.schematic_lab import render_schematic_lab
    render_schematic_lab()
elif page == 'Nonlinear laboratory':
    from ui.nonlinear_lab import render_nonlinear_lab
    render_nonlinear_lab()


elif page == 'SPICE laboratory':
    from ui.spice_lab import render_spice_lab
    render_spice_lab()


elif page == 'Design reliability':
    from ui.design_lab import render_design_lab
    render_design_lab()
