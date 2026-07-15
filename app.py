import streamlit as st
import requests
from bs4 import BeautifulSoup
import time
from urllib.parse import urlparse

# --- 1. UI Configuration & Stealth Aesthetic ---
st.set_page_config(page_title="Veloxio Audit Desk", layout="wide")

st.markdown("""
    <style>
    /* Subtle neon green accents for high-priority targets */
    .hot-lead { border-left: 4px solid #39ff14; padding-left: 15px; margin-bottom: 10px; }
    .normal-lead { border-left: 4px solid #555; padding-left: 15px; margin-bottom: 10px; }
    </style>
""", unsafe_allow_html=True)


# --- 2. The Fixed Discovery Engine ---
class FreeDiscoveryEngine:
    def __init__(self):
        self.url = "http://overpass-api.de/api/interpreter"
        # THE FIX: A custom User-Agent so Overpass doesn't block the request
        self.headers = {
            "User-Agent": "VeloxioAuditTool/1.0 (automated B2B diagnostic tool)"
        }

    def search(self, query: str, location: str, limit: int = 10):
        overpass_query = f"""
        [out:json][timeout:25];
        area[name="{location}"]->.searchArea;
        nwr[~"name|shop|amenity|craft"~"{query}",i](area.searchArea);
        out center {limit};
        """
        response = requests.post(self.url, data={'data': overpass_query}, headers=self.headers)

        if response.status_code != 200:
            st.error(
                f"API Error {response.status_code}: Try a different location name (e.g., 'Praha' instead of 'Prague')")
            return []

        data = response.json()
        leads = []
        for element in data.get('elements', []):
            tags = element.get('tags', {})
            name = tags.get('name')
            if name:
                leads.append({
                    "name": name,
                    "website": tags.get('website') or tags.get('contact:website'),
                    "phone": tags.get('phone') or tags.get('contact:phone')
                })
        return leads


# --- 3. The Audit Engine ---
class AuditEngine:
    def __init__(self, timeout=4):
        self.timeout = timeout
        self.headers = {"User-Agent": "Mozilla/5.0"}

    def run_diagnostics(self, url: str):
        if not url:
            return {"has_website": False, "score": 100, "flaws": ["No website listed"]}

        flaws = []
        parsed = urlparse(url)
        if not parsed.scheme:
            url = "http://" + url
            parsed = urlparse(url)

        has_ssl = parsed.scheme == "https"
        if not has_ssl:
            flaws.append("Unsecure connection (Missing SSL)")

        try:
            start = time.time()
            res = requests.get(url, headers=self.headers, timeout=self.timeout, allow_redirects=True)
            elapsed = time.time() - start

            if res.status_code >= 400:
                return {"has_website": True, "score": 90, "flaws": [f"Broken layout (Status {res.status_code})"]}

            if elapsed > 2.0: flaws.append(f"Load time bottleneck: {round(elapsed, 2)}s")

            soup = BeautifulSoup(res.text, "html.parser")
            if not soup.find("meta", attrs={"name": "viewport"}): flaws.append("Missing mobile viewport")
            if not (soup.find("meta", attrs={"name": "description"}) or soup.find("title")): flaws.append(
                "Missing SEO tags")

            score = 0
            if elapsed > 2.0: score += 30
            if not has_ssl: score += 25
            if not soup.find("meta", attrs={"name": "viewport"}): score += 25
            if not (soup.find("meta", attrs={"name": "description"}) or soup.find("title")): score += 20

            return {"has_website": True, "score": min(score, 100), "flaws": flaws or ["None - Fully Optimized"]}

        except requests.exceptions.RequestException:
            return {"has_website": True, "score": 95, "flaws": ["Domain unreachable/timeout"]}


# --- 4. The UI Layout ---
st.title("B2B Market Scout & Audit Desk")
st.write("Scan local areas for businesses lacking modern web infrastructure.")

col1, col2 = st.columns(2)
with col1:
    query_input = st.text_input("Business Type (e.g., cafe, mechanic, gym)", value="cafe")
with col2:
    location_input = st.text_input("City/Location", value="Praha")

if st.button("Initialize Scan", type="primary"):
    discovery = FreeDiscoveryEngine()
    auditor = AuditEngine()

    with st.spinner(f"Scouting '{query_input}' in '{location_input}' via Overpass API..."):
        raw_leads = discovery.search(query_input, location_input, limit=8)

    if not raw_leads:
        st.warning("No businesses found. Try a broader search term.")
    else:
        st.success(f"Discovered {len(raw_leads)} targets. Running technical audits...")

        results = []
        progress_bar = st.progress(0)

        for idx, biz in enumerate(raw_leads):
            report = auditor.run_diagnostics(biz["website"])
            results.append({"biz": biz, "audit": report})
            progress_bar.progress((idx + 1) / len(raw_leads))

        results.sort(key=lambda x: x["audit"]["score"], reverse=True)

        # Display the results
        st.subheader("Audit Results")
        for res in results:
            biz = res["biz"]
            audit = res["audit"]

            # Apply visual priority based on score
            css_class = "hot-lead" if audit["score"] >= 70 else "normal-lead"
            priority_label = "🔥 HIGH PRIORITY" if audit["score"] >= 70 else "LOW PRIORITY"

            with st.container():
                st.markdown(f'<div class="{css_class}">', unsafe_allow_html=True)

                exp_title = f"Score: {audit['score']} | {biz['name']} ({priority_label})"
                with st.expander(exp_title, expanded=(audit["score"] >= 70)):
                    st.write(f"**Contact:** {biz['phone'] or 'No phone listed'}")
                    st.write(f"**Current URL:** {biz['website'] or 'No website'}")

                    st.markdown("**Technical Flaws Detected:**")
                    for flaw in audit["flaws"]:
                        st.markdown(f"- ❌ {flaw}")

                st.markdown('</div>', unsafe_allow_html=True)