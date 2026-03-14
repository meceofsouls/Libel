import streamlit as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from main import factcheck


VERDICT_EMOJI = {
    "true": "✅",
    "false": "❌",
    "misleading": "⚠️",
    "unverified": "❓",
}


st.set_page_config(
    page_title="Libel",
    page_icon="🔍",
    layout="centered"
)

st.title("🔍 Libel")
st.subheader("AI Fact Checking Engine")

st.markdown("---")


claim = st.text_area(
    "Enter claim or YouTube URL",
    height=150
)


if st.button("Analyze", use_container_width=True):

    if not claim.strip():

        st.warning("Enter something to analyze")

    else:

        with st.spinner("Analyzing — this may take a minute…"):

            result = factcheck(claim.strip())


        if "error" in result:

            st.error(result["error"])


        elif result.get("type") == "youtube":

            emoji = VERDICT_EMOJI.get(result.get("video_verdict", ""), "❓")
            verdict_text = result.get("video_verdict", "unknown").upper()

            st.success("✅ Video analyzed successfully")

            st.markdown(f"## {emoji} Video Verdict: **{verdict_text}**")

            st.markdown("---")

            st.markdown(f"### 📋 Claims ({len(result.get('claims', []))})")

            for idx, c in enumerate(result.get("claims", []), start=1):

                claim_text = c.get("claim", "N/A")
                claim_verdict = c.get("verdict", "unverified").lower()
                claim_emoji = VERDICT_EMOJI.get(claim_verdict, "❓")
                timestamp = c.get("timestamp", "")
                confidence_raw = c.get("confidence", 0)

                try:
                    confidence_pct = int(float(confidence_raw) * 100)
                except (ValueError, TypeError):
                    confidence_pct = 0

                with st.expander(
                    f"{claim_emoji} Claim {idx}: {claim_text[:80]}{'…' if len(claim_text) > 80 else ''}",
                    expanded=(idx == 1)
                ):

                    st.markdown(f"**Claim:** {claim_text}")

                    if timestamp:
                        st.caption(f"🕐 Timestamp: ~{timestamp}s")

                    col1, col2 = st.columns(2)
                    with col1:
                        st.metric("Verdict", f"{claim_emoji} {claim_verdict.upper()}")
                    with col2:
                        st.metric("Confidence", f"{confidence_pct}%")

                    reasoning = c.get("reasoning", "No reasoning provided")
                    st.info(f"💡 {reasoning}")

                    sources = c.get("sources_used", [])
                    if sources:
                        st.markdown("**Sources:**")
                        for s in sources[:5]:
                            if isinstance(s, str):
                                st.markdown(f"- {s}")
                            elif isinstance(s, dict):
                                st.markdown(f"- [{s.get('title', 'Link')}]({s.get('link', '#')})")


        elif result.get("type") == "text":

            r = result.get("result", {})

            verdict = r.get("verdict", "unverified").lower()
            emoji = VERDICT_EMOJI.get(verdict, "❓")

            st.markdown(f"## {emoji} {verdict.upper()}")

            confidence_raw = r.get("confidence", 0)
            try:
                confidence_pct = int(float(confidence_raw) * 100)
            except (ValueError, TypeError):
                confidence_pct = 0

            st.metric("Confidence", f"{confidence_pct}%")

            st.info(r.get("reasoning", "No reasoning provided"))

            sources = r.get("sources_used", [])
            if sources:
                st.markdown("**Sources:**")
                for s in sources:
                    if isinstance(s, str):
                        st.markdown(f"- {s}")
                    elif isinstance(s, dict):
                        st.markdown(f"- [{s.get('title', 'Link')}]({s.get('link', '#')})")