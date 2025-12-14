# ===============================================
# Medical Device Compliance Checker + Chatbot UI
# Full version with ISO 14971 check, Biomedical Radar, and MySQL Storage
# ===============================================

import streamlit as st
import pdfplumber
import requests
import os
import re
from datetime import datetime
from fpdf import FPDF
import plotly.graph_objects as go
import mysql.connector

# ----------- CONFIGURATION ----------- #
st.set_page_config(page_title="📋 Compliance Checker + Chatbot", page_icon="🧠", layout="wide")
OLLAMA_MODEL = "llama2"
OLLAMA_API_URL = "http://localhost:11434/api/generate"
REGULATIONS_DIR = "regulations"
MAX_TOKENS = 400

# ----------- MYSQL DATABASE ----------- #
def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",  # Add your MySQL password
        database="compliance_db"
    )

def insert_report(filename, score, result):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO history (filename, timestamp, score, result)
        VALUES (%s, %s, %s, %s)
    """, (filename, datetime.now(), score, result))
    conn.commit()
    cursor.close()
    conn.close()

def fetch_report_history():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM history ORDER BY timestamp DESC")
    history = cursor.fetchall()
    cursor.close()
    conn.close()
    return history

# ----------- SESSION INIT ----------- #
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

# ----------- UTILITIES ----------- #
@st.cache_data
def extract_text_from_pdf(uploaded_file):
    with pdfplumber.open(uploaded_file) as pdf:
        text = "\n".join([page.extract_text() or "" for page in pdf.pages])
    return clean_text(text)

def clean_text(text):
    lines = text.split("\n")
    return "\n".join([line for line in lines if line.strip() and len(line.strip()) > 5])

def filter_relevant_lines(text):
    keywords = ["CE", "EMC", "compliance", "risk", "label", "safety", "ISO", "UDI", "directive", "standard"]
    return "\n".join([line for line in text.split("\n") if any(kw.lower() in line.lower() for kw in keywords)])

def truncate_text(text, max_tokens=MAX_TOKENS):
    return ' '.join(text.split()[:max_tokens])

def load_regulation_text(selected_files):
    texts = []
    for file in selected_files:
        with open(os.path.join(REGULATIONS_DIR, file), "r", encoding="utf-8") as f:
            content = f.read().split("\n")[:60]
            texts.append(f"--- {file} ---\n" + "\n".join(content))
    return "\n\n".join(texts)

def build_prompt(spec_text, reg_text):
    return f"""
You are an expert in medical device compliance for FDA, CE, EMC, and WEEE.

Compare the following device specification to the regulatory requirements. Focus only on the most critical 5-7 compliance points.

Format your response as a table:

| Requirement | Compliance (Yes / No / Partial) | Justification |
|-------------|----------------------------------|---------------|

DEVICE SPECIFICATIONS:
{truncate_text(filter_relevant_lines(spec_text))}

REGULATORY REQUIREMENTS:
{truncate_text(filter_relevant_lines(reg_text))}

Respond now:
"""

def run_llama3(prompt):
    response = requests.post(OLLAMA_API_URL, json={
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False
    })
    return response.json().get("response", "⚠️ No response received from LLaMA.")

def estimate_compliance_score(text):
    matches = re.findall(r"\|\s*(.*?)\s*\|\s*(Yes|No|Partial)\s*\|", text, re.IGNORECASE)
    if not matches:
        return 0
    total = len(matches)
    score = sum(1 if status.lower() == "yes" else 0.5 if status.lower() == "partial" else 0 for _, status in matches)
    return round((score / total) * 100, 2)

def export_to_pdf(text, score, filename):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    pdf.set_fill_color(240, 240, 240)

    pdf.set_font("Arial", 'B', 14)
    pdf.cell(0, 10, "Medical Device Compliance Report", ln=True, align="C")
    pdf.ln(5)

    pdf.set_font("Arial", '', 12)
    pdf.cell(0, 10, f"Compliance Score: {score}%", ln=True)
    pdf.ln(5)

    pdf.set_font("Arial", 'B', 12)
    pdf.cell(60, 10, "Requirement", 1, 0, 'C', 1)
    pdf.cell(40, 10, "Compliance", 1, 0, 'C', 1)
    pdf.cell(90, 10, "Justification", 1, 1, 'C', 1)

    pdf.set_font("Arial", '', 11)
    rows = re.findall(r"\|\s*(.*?)\s*\|\s*(Yes|No|Partial)\s*\|\s*(.*?)\s*\|", text)
    line_height = 8

    for req, status, reason in rows:
        y_before = pdf.get_y()
        x = pdf.get_x()

        pdf.multi_cell(60, line_height, req, border=1)
        y_after = pdf.get_y()
        pdf.set_xy(x + 60, y_before)
        pdf.multi_cell(40, line_height, status, border=1, align='C')
        pdf.set_xy(x + 100, y_before)
        pdf.multi_cell(90, line_height, reason, border=1)
        pdf.set_y(max(y_after, pdf.get_y()))

    if not rows:
        pdf.set_font("Arial", 'I', 11)
        pdf.cell(0, 10, "No structured table found in response.", ln=True)

    pdf.output(filename)

def highlight_table_rows(text):
    table_pattern = r"\|.*\|.*\|.*\|"
    lines = text.split("\n")
    highlighted = []
    for line in lines:
        if re.match(table_pattern, line):
            if "| No |" in line:
                highlighted.append(f'<div style="background-color:#f8d7da;padding:6px;border-radius:4px">{line}</div>')
            elif "| Partial |" in line:
                highlighted.append(f'<div style="background-color:#fff3cd;padding:6px;border-radius:4px">{line}</div>')
            elif "| Yes |" in line:
                highlighted.append(f'<div style="background-color:#d4edda;padding:6px;border-radius:4px">{line}</div>')
            else:
                highlighted.append(line)
        else:
            highlighted.append(line)
    return "\n".join(highlighted)

def render_score_badge(score):
    if score >= 85:
        return f'<span style="background-color:#28a745;color:white;padding:6px 10px;border-radius:5px">🟢 Compliance Score: {score}%</span>'
    elif score >= 60:
        return f'<span style="background-color:#ffc107;color:black;padding:6px 10px;border-radius:5px">🟡 Compliance Score: {score}%</span>'
    else:
        return f'<span style="background-color:#dc3545;color:white;padding:6px 10px;border-radius:5px">🔴 Compliance Score: {score}%</span>'

# ----------- MAIN INTERFACE ----------- #
st.title("📋 Medical Device Compliance Checker")

uploaded_file = st.file_uploader("Upload a PDF specification sheet", type=["pdf"])
if uploaded_file:
    spec_text = extract_text_from_pdf(uploaded_file)
    st.success("✅ PDF extracted successfully")

    selected_regs = st.multiselect("Select regulations to compare", os.listdir(REGULATIONS_DIR))
    if selected_regs:
        reg_text = load_regulation_text(selected_regs)

        if st.button("🧠 Run Compliance Check"):
            with st.spinner("Running LLaMA compliance check..."):
                prompt = build_prompt(spec_text, reg_text)
                response = run_llama3(prompt)
                score = estimate_compliance_score(response)

                st.markdown(render_score_badge(score), unsafe_allow_html=True)
                st.markdown(highlight_table_rows(response), unsafe_allow_html=True)

                filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
                export_to_pdf(response, score, filename)
                insert_report(filename, score, response)
                with open(filename, "rb") as f:
                    st.download_button("📄 Download PDF Report", f, file_name=filename)
