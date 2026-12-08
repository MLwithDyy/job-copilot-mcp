import json
from datetime import datetime, timezone
import pandas as pd
import streamlit as st
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.storage.db import deduplicate_and_repair_jobs, get_connection, init_db

st.set_page_config(page_title="Job Copilot MCP Tracker", layout="wide")
init_db()

header_left, header_right = st.columns([4, 1])
with header_left:
    st.title("Job Copilot MCP — Application Pipeline")
with header_right:
    st.write("")
    if st.button("Bersihkan Duplikat", use_container_width=True):
        stats = deduplicate_and_repair_jobs()
        st.toast(
            f"Selesai: {stats['removed_dups']} duplikat & {stats['removed_junk']} halaman non-loker dihapus, "
            f"{stats['repaired_companies']} nama company diperbaiki."
        )
        st.rerun()

with get_connection() as conn:
    df = pd.read_sql_query(
        """
        SELECT id, semantic_score, platform, title, company, location,
               status, url, llm_summary, cover_letter, screening_qa, updated_at
        FROM jobs
        ORDER BY semantic_score DESC
        """,
        conn,
    )

if df.empty:
    st.info("Database masih kosong. Jalankan scraper terlebih dahulu.")
    st.stop()

# Ringkasan Metrik Funnel
col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Lowongan", len(df))
col2.metric("Siap Dilamar (PREPARED)", int((df["status"] == "PREPARED").sum()))
col3.metric("Sudah Dilamar (APPLIED)", int((df["status"] == "APPLIED").sum()))
col4.metric("Skor Tertinggi", f"{df['semantic_score'].max():.3f}")

# Filter Status
status_filter = st.multiselect(
    "Filter Status",
    options=["NEW", "RANKED", "PREPARED", "APPLIED", "SKIPPED"],
    default=["PREPARED", "RANKED", "APPLIED"],
)
filtered = df[df["status"].isin(status_filter)] if status_filter else df

st.dataframe(
    filtered[["id", "semantic_score", "platform", "title", "company", "location", "status"]],
    use_container_width=True,
    hide_index=True,
)

if filtered.empty:
    st.info("Tidak ada lowongan untuk filter status yang dipilih.")
    st.stop()

# Inspector Detail Lowongan
st.divider()
selected_id = st.selectbox(
    "Pilih Job ID untuk inspeksi draf lamaran:",
    options=filtered["id"].tolist(),
    format_func=lambda x: f"[{x}] {filtered.loc[filtered['id'] == x, 'title'].values[0]} — {filtered.loc[filtered['id'] == x, 'company'].values[0]}",
)

job = filtered[filtered["id"] == selected_id].iloc[0]
left, right = st.columns([1, 1])

with left:
    st.subheader("Analisis Kecocokan")
    st.write(job["llm_summary"] or "_Belum dianalisis oleh agent._")
    st.markdown(f"**Link Lowongan:** [{job['url']}]({job['url']})")

    new_status = st.selectbox(
        "Ubah Status:",
        options=["NEW", "RANKED", "PREPARED", "APPLIED", "SKIPPED"],
        index=["NEW", "RANKED", "PREPARED", "APPLIED", "SKIPPED"].index(job["status"]),
    )
    if st.button("Simpan Status"):
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, now, int(selected_id)),
            )
        st.success(f"Status ID {selected_id} diperbarui ke {new_status}.")
        st.rerun()

with right:
    st.subheader("Cover Letter (Siap Copy)")
    st.text_area("Cover Letter", value=job["cover_letter"] or "", height=200)
    st.subheader("Referensi Jawaban Screening")
    st.code(job["screening_qa"] or "{}", language="json")