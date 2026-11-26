"""CircuitMind 2.0 — modular local engineering workspace."""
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

with st.sidebar:
    st.title('⚡ CircuitMind')
    st.caption('ENGINEERING STUDIO / V2.0')
    page = st.radio('Workspace', ['Overview', 'Generate', 'Circuit editor', 'Analyze', 'Export', 'Logic tutor', 'Truth table', 'AI assistant', 'Image recognition'])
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
            st.json(result)

            if fmt_used == "spice" and "spice_netlist" in result:
                st.download_button(
                    label="⬇️ Download SPICE File",
                    data=result["spice_netlist"],
                    file_name="circuit.sp",
                    mime="text/plain",
                )

            elif fmt_used == "svg" and "svg_markup" in result:
                b64 = base64.b64encode(result["svg_markup"].encode()).decode()
                st.markdown(
                    f'<img src="data:image/svg+xml;base64,{b64}" '
                    f'style="max-width:400px;width:100%;background:white;padding:16px;border-radius:8px;">',
                    unsafe_allow_html=True,
                )

                st.download_button(
                    label="⬇️ Download SVG File",
                    data=result["svg_markup"],
                    file_name=f"{result.get('circuit_name', 'circuit').replace(' ', '_')}.svg",
                    mime="image/svg+xml",
                )


# ── TAB 5: CHATBOT ─────────────────────────────────────────────────────────────
with tab5:
    st.subheader("💬 CircuitMind Assistant")
    st.write("Ask me anything about circuits or electronics!")

    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "Hello! I'm CircuitMind Assistant. Ask me anything about circuits or electronics! 😊",
            }
        ]

    if st.button("🗑️ Clear Chat"):
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "Hello! I'm CircuitMind Assistant. Ask me anything about circuits or electronics! 😊",
            }
        ]
        st.rerun()

    chat_container = st.container(height=450)

    with chat_container:
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.write(message["content"])

    user_input = st.chat_input("Ask about any circuit or electronics topic...")

    if user_input:
        st.session_state.messages.append({"role": "user", "content": user_input})

        api_key = os.environ.get("GROQ_API_KEY")

        if not api_key:
            response = "⚠️ GROQ_API_KEY not set. Please add it to your .env file."
        else:
            try:
                from groq import Groq

                client = Groq(api_key=api_key)

                system_msg = {
                    "role": "system",
                    "content": (
                        "You are CircuitMind Assistant — an expert AI for electronics and circuits. "
                        "Help users understand components, design circuits, explain how circuits work, "
                        "and diagnose problems. Keep answers clear, helpful, and concise."
                    ),
                }

                history = [
                    {"role": m["role"], "content": m["content"]}
                    for m in st.session_state.messages[-6:]
                ]

                completion = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[system_msg] + history,
                    max_tokens=500,
                )

                response = completion.choices[0].message.content

            except Exception as e:
                response = f"Sorry, I couldn't connect right now. Error: {e}"

        st.session_state.messages.append({"role": "assistant", "content": response})
        st.rerun()


# ── SIDEBAR ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚡ CircuitMind")
    st.markdown("AI-powered electronics assistant")
    st.caption("Built by Team Delta")

st.caption("CircuitMind Project")