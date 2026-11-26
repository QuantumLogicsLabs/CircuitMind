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
            st.success(f"✅ {result.get('circuit_name', 'Circuit Generated')}")

            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Components:**")
                for c in result.get("components", []):
                    st.markdown(f"- {c}")

            with col2:
                st.markdown("**Connections:**")
                for c in result.get("connections", []):
                    st.markdown(f"- {c}")

            st.caption(
                f"Source: {result.get('source', '')} | Confidence: {result.get('confidence', '')}"
            )

            # ── EXPORT SVG VIA API ──
            svg_res = export_module(json.dumps(result), export_format="svg")

            if svg_res.get("status") == "success" and "svg_markup" in svg_res:
                st.markdown("**Schematic Diagram:**")

                b64 = base64.b64encode(svg_res["svg_markup"].encode()).decode()
                st.markdown(
                    f'<img src="data:image/svg+xml;base64,{b64}" '
                    f'style="max-width:400px;width:100%;background:white;padding:16px;border-radius:8px;">',
                    unsafe_allow_html=True,
                )

            st.markdown("**Circuit JSON:**")
            st.code(json.dumps(result, indent=2), language="json")


# ── TAB 2: EXPLAIN ─────────────────────────────────────────────────────────────
with tab2:
    st.subheader("Explain Circuit")
    json_input = st.text_area("Paste circuit JSON", height=250, key="explain")

    if st.button("Explain", type="primary"):
        try:
            data = json.loads(json_input)

            if isinstance(data, dict) and "circuit_json" in data:
                data = data["circuit_json"]

            result = explain_circuit(data)

            if not result or "error" in result:
                st.error(result.get("error", "Explain failed"))
            else:
                st.success("**Explanation:**")
                st.write(result.get("explanation", "No explanation"))

                if result.get("flow_description"):
                    st.markdown(f"**Flow:** {result['flow_description']}")

                if result.get("component_details"):
                    st.markdown("**Components:**")
                    for comp in result["component_details"]:
                        st.markdown(
                            f"- **{comp['name']}** — {comp['role']}: {comp['description']}"
                        )

                for w in result.get("warnings", []):
                    st.warning(w)

        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON: {e}")


# ── TAB 3: DIAGNOSE ────────────────────────────────────────────────────────────
with tab3:
    st.subheader("Diagnose Circuit")
    json_input2 = st.text_area("Paste circuit JSON", height=200, key="diag")

    if st.button("Diagnose", type="primary"):
        try:
            data = json.loads(json_input2)

            if isinstance(data, dict) and "circuit_json" in data:
                data = data["circuit_json"]

            result = diagnose_circuit(data)

            if not result:
                st.error("Diagnosis failed")
            elif result.get("error"):
                st.error(result["error"])
            elif result.get("passed"):
                st.success("✅ No issues found. Circuit looks valid.")
            else:
                st.error(f"❌ {len(result.get('issues', []))} issue(s) found:")
                for issue in result.get("issues", []):
                    if issue.startswith("Error"):
                        st.error(issue)
                    elif issue.startswith("Warning"):
                        st.warning(issue)
                    else:
                        st.info(issue)

        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON: {e}")


# ── TAB 4: EXPORT ──────────────────────────────────────────────────────────────
with tab4:
    st.subheader("Export Circuit")
    json_input3 = st.text_area("Paste circuit JSON", height=200, key="export_area")

    fmt = st.radio("Export Format", ["spice", "svg", "gate_json"], horizontal=True)

    if st.button("Export", type="primary"):
        try:
            data = json.loads(json_input3)

            if isinstance(data, dict) and "circuit_json" in data:
                data = data["circuit_json"]

            result = export_module(json.dumps(data), export_format=fmt)

            st.session_state["export_result"] = result
            st.session_state["export_format"] = fmt

        except json.JSONDecodeError as e:
            st.session_state["export_result"] = {
                "status": "error",
                "message": f"Invalid JSON: {e}",
            }

    if "export_result" in st.session_state:
        result = st.session_state["export_result"]
        fmt_used = st.session_state.get("export_format", "spice")

        if result.get("error") or result.get("status") == "error":
            message = result.get("error") or result.get("message") or "Export request failed"
            st.error(message)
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