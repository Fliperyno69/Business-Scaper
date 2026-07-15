from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import requests
from bs4 import BeautifulSoup
import time
from urllib.parse import urlparse

app = FastAPI(title="Zero-Cost B2B Technical Audit Engine")


# --- 1. Data Models ---
class AuditRequest(BaseModel):
    query: str  # e.g., "bakery", "restaurant", "plumber"
    location: str = "Praha"  # Works best with local language names in OSM


class TechnicalReport(BaseModel):
    has_website: bool
    status_code: int | None = None
    load_time_sec: float | None = None
    has_ssl: bool = False
    has_mobile_viewport: bool = False
    has_seo_tags: bool = False
    critical_flaws: list[str]


class BusinessLead(BaseModel):
    name: str
    phone: str | None = None
    website: str | None = None
    audit: TechnicalReport
    lead_score: int


# --- 2. The OpenStreetMap Discovery Engine ---
class FreeDiscoveryEngine:
    def __init__(self):
        self.url = "http://overpass-api.de/api/interpreter"

    def search(self, query: str, location: str, limit: int = 10):
        """Builds an Overpass QL query to find local businesses without API keys."""
        # This query searches for nodes/ways where the name, shop, amenity, or craft matches the query
        overpass_query = f"""
        [out:json][timeout:25];
        area[name="{location}"]->.searchArea;
        nwr[~"name|shop|amenity|craft"~"{query}",i](area.searchArea);
        out center {limit};
        """

        try:
            response = requests.post(self.url, data={'data': overpass_query})
            response.raise_for_status()
            data = response.json()

            leads = []
            for element in data.get('elements', []):
                tags = element.get('tags', {})
                name = tags.get('name')

                if name:  # Only keep results that actually have a business name
                    leads.append({
                        "name": name,
                        "website": tags.get('website') or tags.get('contact:website'),
                        "phone": tags.get('phone') or tags.get('contact:phone')
                    })
            return leads
        except requests.exceptions.RequestException as e:
            raise Exception(f"Overpass API Error: {str(e)}")


# --- 3. The Audit Engine (Unchanged) ---
class AuditEngine:
    def __init__(self, timeout=4):
        self.timeout = timeout
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    def run_diagnostics(self, url: str) -> TechnicalReport:
        if not url:
            return TechnicalReport(has_website=False, critical_flaws=["No website listed in OpenStreetMap"])

        flaws = []
        parsed = urlparse(url)
        # Ensure URL has a scheme before requesting
        if not parsed.scheme:
            url = "http://" + url
            parsed = urlparse(url)

        has_ssl = parsed.scheme == "https"
        if not has_ssl:
            flaws.append("Unsecure connection (Missing SSL / HTTP only)")

        try:
            start = time.time()
            res = requests.get(url, headers=self.headers, timeout=self.timeout, allow_redirects=True)
            elapsed = time.time() - start

            if res.status_code >= 400:
                return TechnicalReport(has_website=True, status_code=res.status_code,
                                       critical_flaws=[f"Broken layout (Status {res.status_code})"])

            if elapsed > 2.0: flaws.append(f"Load time bottleneck: {round(elapsed, 2)}s")

            soup = BeautifulSoup(res.text, "html.parser")
            has_viewport = bool(soup.find("meta", attrs={"name": "viewport"}))
            has_seo = bool(soup.find("meta", attrs={"name": "description"})) or bool(soup.find("title"))

            if not has_viewport: flaws.append("Missing mobile viewport")
            if not has_seo: flaws.append("Missing SEO meta tags")

            return TechnicalReport(
                has_website=True, status_code=res.status_code, load_time_sec=round(elapsed, 2),
                has_ssl=has_ssl, has_mobile_viewport=has_viewport, has_seo_tags=has_seo, critical_flaws=flaws
            )

        except requests.exceptions.RequestException:
            return TechnicalReport(has_website=True, critical_flaws=["Domain exists but is unreachable/timeout"])

    def calculate_score(self, report: TechnicalReport) -> int:
        if not report.has_website: return 100
        if "unreachable" in "".join(report.critical_flaws): return 95

        score = 0
        if report.load_time_sec and report.load_time_sec > 2.0: score += 30
        if not report.has_ssl: score += 25
        if not report.has_mobile_viewport: score += 25
        if not report.has_seo_tags: score += 20
        return min(score, 100)


discovery = FreeDiscoveryEngine()
auditor = AuditEngine()


# --- 4. API Endpoints ---
@app.post("/audit", response_model=list[BusinessLead])
def perform_market_audit(req: AuditRequest):
    try:
        raw_businesses = discovery.search(query=req.query, location=req.location, limit=8)

        processed_leads = []
        for biz in raw_businesses:
            report = auditor.run_diagnostics(biz["website"])
            score = auditor.calculate_score(report)

            processed_leads.append(BusinessLead(
                name=biz["name"],
                phone=biz["phone"],
                website=biz["website"],
                audit=report,
                lead_score=score
            ))

        return sorted(processed_leads, key=lambda x: x.lead_score, reverse=True)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)