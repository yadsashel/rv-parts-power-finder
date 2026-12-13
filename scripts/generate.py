import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html import escape

DATA_QUEUE_FILE = "data/topic_queue.json"
COMPONENTS_FILE = "data/component_records.json"
COMPAT_FILE = "data/compatibility.json"

PUBLIC_DIR = "public"
SITE_NAME = "RV Parts & Power Finder"
SITE_URL = os.environ.get("SITE_URL", "https://rvfitment.vercel.app").rstrip("/")
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "1"))
REFRESH_EXISTING = os.environ.get("REFRESH_EXISTING", "1").strip() in ("1", "true", "yes")

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

AD_TOP_CODE = os.environ.get("AD_TOP_CODE", "").strip()
AD_MID_CODE = os.environ.get("AD_MID_CODE", "").strip()
AD_BOTTOM_CODE = os.environ.get("AD_BOTTOM_CODE", "").strip()
AD_POPUNDER_CODE = os.environ.get("AD_POPUNDER_CODE", "").strip()
ADS_TXT_CONTENT = os.environ.get("ADS_TXT_CONTENT", "").strip()
INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY", "").strip()

MARKET_PARTNERS = {
    "US": ("RV Parts Giant (US)", "https://www.rvpartsgiant.com/", "RV parts, 12V components, converters & power accessories"),
    "UK": ("Camper Nation (UK)", "https://www.campernation.co.uk/", "Campervan & caravan equipment and touring gear"),
    "CA": ("Power Queen Canada", "https://ca.ipowerqueen.com/", "12V LiFePO4 batteries and charging solutions in Canada"),
    "AU": ("VicOffroad (AU)", "https://www.vicoffroad.com.au/", "12V power, solar, battery and touring equipment in Australia"),
}

os.makedirs(PUBLIC_DIR, exist_ok=True)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def clean_json(raw: str) -> str:
    txt = (raw or "").strip()
    txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*```$", "", txt).strip()
    s, e = txt.find("{"), txt.rfind("}")
    return txt[s : e + 1] if s != -1 and e > s else txt


def generate_explanation_and_faqs(title: str, compat: dict, target_comp: dict, rec_comp: dict) -> dict:
    default_pack = {
        "explanation": (
            f"This reference page compares {rec_comp.get('name', 'the replacement component')} against "
            f"{target_comp.get('name', 'the target model')} using documented specifications ({rec_comp.get('specs', '')}). "
            "Always verify physical clearances, electrical ratings, and manufacturer documentation before purchasing."
        ),
        "faqs": [
            {
                "q": f"What should I verify before acting on {title}?",
                "a": "Confirm existing amperage ratings, physical fitment, wiring gauge/connectors, and battery chemistry requirements against manufacturer manuals."
            },
            {
                "q": "Does AI decide compatibility automatically?",
                "a": "No. Fitment and cross-reference notes come from structured records and manufacturer documentation—never guessed by AI."
            },
            {
                "q": "When should I consult a qualified RV technician?",
                "a": "Always consult a qualified technician for 120V AC shore power, high-current DC wiring, or unfamiliar charging setups."
            }
        ]
    }

    prompt = (
        "Return strictly valid JSON only with keys 'explanation' (2-3 factual sentences) and 'faqs' (list of 3 objects with 'q' and 'a').\n"
        f"Topic: {title}\n"
        f"Status: {compat.get('status', '')}\n"
        f"Direct Answer: {compat.get('direct_answer', '')}\n"
        "Do not invent compatibility facts or give unsafe high-voltage/gas repair steps."
    )

    if GROQ_API_KEY:
        try:
            payload = {
                "model": "llama-3.3-70b-versatile",
                "temperature": 0.2,
                "max_tokens": 900,
                "messages": [
                    {"role": "system", "content": "Respond ONLY with valid JSON."},
                    {"role": "user", "content": prompt},
                ],
            }
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                    "User-Agent": "RVPartsFinder/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                raw = body["choices"][0]["message"]["content"]
                parsed = json.loads(clean_json(raw))
                if isinstance(parsed.get("explanation"), str) and isinstance(parsed.get("faqs"), list) and len(parsed["faqs"]) >= 3:
                    return parsed
        except Exception as e:
            print(f"   [groq notice] {e}", flush=True)

    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
            payload = {"contents": [{"parts": [{"text": prompt}]}]}
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                raw = body["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(clean_json(raw))
                if isinstance(parsed.get("explanation"), str) and isinstance(parsed.get("faqs"), list) and len(parsed["faqs"]) >= 3:
                    return parsed
        except Exception as e:
            print(f"   [gemini notice] {e}", flush=True)

    return default_pack


def render_ad_box(code: str, slot_id: str) -> str:
    cleaned = (code or "").strip()
    if not cleaned:
        return ""
    return (
        f'<div id="{slot_id}" data-ad-slot="{slot_id}" '
        f'class="my-6 p-3 rounded-2xl bg-[#111115] border border-zinc-800/90 '
        f'flex flex-col justify-center items-center min-h-[90px] overflow-hidden">{cleaned}</div>'
    )


def render_header() -> str:
    return """  <header class="border-b border-zinc-800/90 bg-[#09090b]/95 backdrop-blur sticky top-0 z-20">
    <div class="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
      <a href="/" class="flex items-center gap-2.5 font-bold tracking-tight text-white text-base sm:text-lg">
        <span class="w-2.5 h-2.5 rounded-full bg-amber-400"></span>
        <span>RV Parts &amp; Power Finder</span>
      </a>
      <nav class="flex items-center gap-5 text-xs sm:text-sm text-zinc-300">
        <a href="/" class="hover:text-amber-400 transition">Finder</a>
        <a href="/about.html" class="hover:text-amber-400 transition">About</a>
        <a href="/affiliate-disclosure.html" class="hover:text-amber-400 transition">Disclosure</a>
        <a href="/sitemap.xml" class="hover:text-amber-400 transition">Sitemap</a>
      </nav>
    </div>
  </header>"""


def render_footer(year: int) -> str:
    pop = f'\n  <div id="ad-popunder" class="hidden">{AD_POPUNDER_CODE}</div>' if AD_POPUNDER_CODE else ""
    return f"""  <footer class="border-t border-zinc-800/90 py-8 text-xs text-zinc-400 mt-12">
    <div class="max-w-6xl mx-auto px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-4">
      <p>&copy; {year} {SITE_NAME}. Reference information only; verify exact part fitment with manufacturer documentation.</p>
      <div class="flex flex-wrap items-center gap-5">
        <a href="/" class="hover:text-white transition">Home</a>
        <a href="/about.html" class="hover:text-white transition">About</a>
        <a href="/affiliate-disclosure.html" class="hover:text-white transition">Affiliate Disclosure</a>
        <a href="/privacy-policy.html" class="hover:text-white transition">Privacy</a>
        <a href="/disclaimer.html" class="hover:text-white transition">Disclaimer</a>
        <a href="/sitemap.xml" class="hover:text-white transition">Sitemap</a>
      </div>
    </div>
  </footer>{pop}"""


def render_page(item: dict, compat: dict, target_comp: dict, rec_comp: dict, pack: dict, published: list) -> str:
    title = escape(item["title"])
    category = escape(item.get("category", "RV Fitment"))
    slug = item["slug"]
    canon = f"{SITE_URL}/{slug}.html"
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    year = datetime.now(timezone.utc).year

    checks_html = "\n".join(
        f"        <li class='text-sm text-zinc-300 leading-relaxed'>{escape(c)}</li>"
        for c in compat.get("checks_before_buying", [])
    )
    faqs_html = "\n".join(
        f"        <div class='p-4 rounded-xl bg-[#09090b] border border-zinc-800'>"
        f"<h3 class='font-semibold text-white text-sm sm:text-base'>{escape(f.get('q', ''))}</h3>"
        f"<p class='text-sm text-zinc-300 mt-1.5 leading-relaxed'>{escape(f.get('a', ''))}</p></div>"
        for f in pack.get("faqs", [])[:3]
    )
    related_items = [p for p in published if p.get("slug") != slug][:5]
    related_html = "\n".join(
        f"        <a href='/{escape(p['slug'])}.html' class='block p-4 rounded-xl bg-[#09090b] border border-zinc-800 hover:border-amber-400/60 transition'>"
        f"<div class='text-[11px] font-semibold uppercase tracking-wider text-amber-400'>{escape(p.get('category', 'RV Fitment'))}</div>"
        f"<div class='text-sm font-bold text-white mt-1 leading-snug'>{escape(p['title'])}</div></a>"
        for p in related_items
    )

    top_ad = render_ad_box(AD_TOP_CODE, "ad-top")
    mid_ad = render_ad_box(AD_MID_CODE, "ad-mid")
    bottom_ad = render_ad_box(AD_BOTTOM_CODE, "ad-bottom")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} (2026 Fitment &amp; Specs) — {SITE_NAME}</title>
  <meta name="description" content="{escape(compat.get('direct_answer', title))[:158]}" />
  <link rel="canonical" href="{escape(canon)}" />
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-[#09090b] text-zinc-100 min-h-screen flex flex-col antialiased selection:bg-amber-400/25 selection:text-amber-200">
{render_header()}

  <main class="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-8 sm:py-10 space-y-6">
    <div class="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
      <a href="/" class="hover:text-white transition">Home</a>
      <span>/</span>
      <span class="text-amber-400 font-semibold">{category}</span>
      <span>/</span>
      <span>Verified {today}</span>
    </div>

    <div class="space-y-3">
      <span class="inline-block text-[11px] font-bold uppercase tracking-widest px-3 py-1 rounded-full bg-amber-400/15 text-amber-300 border border-amber-400/30">
        {category}
      </span>
      <h1 class="text-2xl sm:text-4xl font-bold text-white tracking-tight leading-tight">{title}</h1>
    </div>

    <section class="p-6 rounded-2xl bg-[#111115] border border-zinc-800 space-y-2.5">
      <div class="text-xs font-bold uppercase tracking-wider text-emerald-400">
        Direct Answer • {escape(compat.get("status", ""))}
      </div>
      <p class="text-sm sm:text-base text-zinc-200 leading-relaxed">
        {escape(compat.get("direct_answer", ""))}
      </p>
    </section>

    <section class="p-6 rounded-2xl bg-[#111115] border border-zinc-800 space-y-4">
      <h2 class="text-lg font-bold text-white">Component &amp; Fitment Table</h2>
      <div class="overflow-x-auto">
        <table class="w-full text-left text-sm border-collapse">
          <thead>
            <tr class="border-b border-zinc-800 text-xs uppercase tracking-wider text-zinc-400">
              <th class="py-2.5 pr-4">Role</th>
              <th class="py-2.5 pr-4">Model</th>
              <th class="py-2.5">Documented Specifications</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-800/80">
            <tr>
              <td class="py-3 pr-4 font-semibold text-zinc-300">Target Unit</td>
              <td class="py-3 pr-4 font-bold text-white">{escape(target_comp.get("brand", ""))} {escape(target_comp.get("name", ""))}</td>
              <td class="py-3 text-zinc-300">{escape(target_comp.get("specs", ""))}</td>
            </tr>
            <tr>
              <td class="py-3 pr-4 font-semibold text-amber-400">Replacement / Reference</td>
              <td class="py-3 pr-4 font-bold text-white">{escape(rec_comp.get("brand", ""))} {escape(rec_comp.get("name", ""))}</td>
              <td class="py-3 text-zinc-300">{escape(rec_comp.get("specs", ""))}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="p-6 rounded-2xl bg-[#111115] border border-amber-400/35 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="text-lg font-bold text-white">Regional Availability &amp; Retailer Routing</h2>
          <p id="partner-focus" class="text-xs text-zinc-400 mt-0.5"></p>
        </div>
        <label class="text-xs text-zinc-300 flex items-center gap-2">
          <span>Region:</span>
          <select id="region-select" class="bg-[#09090b] border border-zinc-700 rounded-lg px-3 py-1.5 text-white font-medium focus:outline-none focus:border-amber-400">
            <option value="US">United States (US)</option>
            <option value="UK">United Kingdom (UK)</option>
            <option value="CA">Canada (CA)</option>
            <option value="AU">Australia (AU)</option>
          </select>
        </label>
      </div>
      <p id="partner-line" class="text-sm text-zinc-200"></p>
      <p class="text-xs text-zinc-400">
        Affiliate disclosure: We may earn a commission on qualifying purchases through partner links at no extra cost to you. See our <a href="/affiliate-disclosure.html" class="underline hover:text-white">Affiliate Disclosure</a>.
      </p>
    </section>

    {top_ad}

    <section class="p-6 rounded-2xl bg-[#111115] border border-zinc-800 space-y-4">
      <h2 class="text-lg font-bold text-white">What to Check Before Buying</h2>
      <ul class="list-disc pl-5 space-y-2">{checks_html}</ul>

      <h3 class="text-base font-bold text-white pt-2">Technical Explanation</h3>
      <p class="text-sm text-zinc-300 leading-relaxed">{escape(pack.get("explanation", ""))}</p>

      <div class="p-4 rounded-xl bg-amber-950/30 border border-amber-800/50 text-xs sm:text-sm text-amber-200 leading-relaxed">
        <strong>Safety Notice:</strong> {escape(compat.get("safety_note", ""))}
      </div>
    </section>

    {mid_ad}

    <section class="p-6 rounded-2xl bg-[#111115] border border-zinc-800 space-y-4">
      <h2 class="text-lg font-bold text-white">Frequently Asked Questions</h2>
      <div class="space-y-3">{faqs_html}</div>
    </section>

    {f"<section class='p-6 rounded-2xl bg-[#111115] border border-zinc-800 space-y-4'><h2 class='text-lg font-bold text-white'>Related Guides</h2><div class='grid sm:grid-cols-2 lg:grid-cols-3 gap-3.5'>{related_html}</div></section>" if related_html else ""}

    {bottom_ad}
  </main>

{render_footer(year)}

  <script>
    (function() {{
      const routes = {json.dumps(MARKET_PARTNERS)};
      const sel = document.getElementById("region-select");
      const line = document.getElementById("partner-line");
      const focus = document.getElementById("partner-focus");
      function updatePartner() {{
        const code = sel.value || "US";
        const info = routes[code] || routes["US"];
        focus.textContent = "Focus: " + info[2];
        line.innerHTML = 'Regional retailer reference: <a href="' + info[1] + '" target="_blank" rel="sponsored nofollow noopener" class="text-amber-400 underline font-semibold">' + info[0] + '</a> — verify exact model/part numbers and shipping terms before ordering.';
      }}
      sel.addEventListener("change", updatePartner);
      updatePartner();
    }})();
  </script>
</body>
</html>"""


def write_legal_pages(year: int) -> list[str]:
    pages = {
        "about.html": (
            f"About — {SITE_NAME}",
            f"About {SITE_NAME}: structured RV 12V, charging, and replacement compatibility references.",
            "About RV Parts & Power Finder",
            f"<p class='text-sm text-zinc-300 leading-relaxed'>{SITE_NAME} organizes model-specific RV power, converter, battery charging, and diagnostic reference pages so owners can verify key specs and check regional retailers clearly.</p>"
        ),
        "affiliate-disclosure.html": (
            f"Affiliate Disclosure — {SITE_NAME}",
            f"Affiliate disclosure for {SITE_NAME}.",
            "Affiliate Disclosure",
            f"<p class='text-sm text-zinc-300 leading-relaxed'>Some outbound retailer links on {SITE_NAME} may earn a commission when you make a qualifying purchase, at no additional cost to you. Compatibility notes are based on documented specifications rather than commission rates.</p>"
        ),
        "privacy-policy.html": (
            f"Privacy Policy — {SITE_NAME}",
            f"Privacy policy for {SITE_NAME}.",
            "Privacy Policy",
            f"<p class='text-sm text-zinc-300 leading-relaxed'>{SITE_NAME} does not require accounts or store personal calculation inputs. Standard analytics or advertising partners may use browser storage or cookies according to their policies.</p>"
        ),
        "disclaimer.html": (
            f"Disclaimer — {SITE_NAME}",
            f"Informational disclaimer for {SITE_NAME}.",
            "Informational Disclaimer",
            f"<p class='text-sm text-zinc-300 leading-relaxed'>Content on {SITE_NAME} is provided for general reference only. Always confirm electrical ratings, clearances, and safety procedures with official manuals or a qualified RV technician.</p>"
        ),
    }
    created = []
    for fname, (ptitle, pdesc, h1, body) in pages.items():
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{escape(ptitle)}</title>
  <meta name="description" content="{escape(pdesc)}" />
  <link rel="canonical" href="{SITE_URL}/{fname}" />
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-[#09090b] text-zinc-100 min-h-screen flex flex-col">
{render_header()}
  <main class="flex-1 max-w-4xl w-full mx-auto px-4 sm:px-6 py-10 space-y-5">
    <h1 class="text-3xl font-bold text-white">{escape(h1)}</h1>
    <div class="p-6 rounded-2xl bg-[#111115] border border-zinc-800">{body}</div>
  </main>
{render_footer(year)}
</body>
</html>"""
        with open(f"{PUBLIC_DIR}/{fname}", "w", encoding="utf-8") as f:
            f.write(html)
        created.append(fname)
    return created


def rebuild_index_and_seo(published: list, components: dict, compat_map: dict) -> None:
    year = datetime.now(timezone.utc).year
    legal_files = write_legal_pages(year)

    for ver_file in ("google1dca411aa188f10d.html", "BingSiteAuth.xml"):
        if os.path.exists(ver_file):
            with open(ver_file, "r", encoding="utf-8") as src:
                with open(f"{PUBLIC_DIR}/{ver_file}", "w", encoding="utf-8") as dst:
                    dst.write(src.read())
    for ver_file in ("google1dca411aa188f10d.html", "BingSiteAuth.xml", "sw.js"):
        if os.path.exists(ver_file):
            with open(ver_file, "r", encoding="utf-8") as src:
                 with open(f"{PUBLIC_DIR}/{ver_file}", "w", encoding="utf-8") as dst:
                      dst.write(src.read())

    for p in published:
        c_key = p.get("compat_key") or p.get("slug")
        compat = compat_map.get(c_key)
        if not compat:
            continue
        target_comp = components.get(compat.get("target_model", ""), {})
        rec_comp = components.get(compat.get("recommended_model", ""), {})
        pack = p.get("pack") or generate_explanation_and_faqs(p["title"], compat, target_comp, rec_comp)
        if REFRESH_EXISTING:
            html = render_page(p, compat, target_comp, rec_comp, pack, published)
            with open(f"{PUBLIC_DIR}/{p['slug']}.html", "w", encoding="utf-8") as f:
                f.write(html)

    categories = sorted({p.get("category", "RV Fitment") for p in published})
    cat_buttons = [
        '<button type="button" data-cat="ALL" class="cat-btn px-3.5 py-1.5 rounded-lg text-xs font-bold bg-amber-400 text-zinc-950 cursor-pointer">All</button>'
    ] + [
        f'<button type="button" data-cat="{escape(c)}" class="cat-btn px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-[#111115] text-zinc-200 border border-zinc-800 hover:border-amber-400 cursor-pointer">{escape(c)}</button>'
        for c in categories
    ]

    cards = "\n".join(
        f'<a href="/{escape(p["slug"])}.html" data-cat="{escape(p.get("category", "RV Fitment"))}" data-q="{escape(p["title"].lower())}" '
        f'class="guide-card block p-5 rounded-2xl bg-[#111115] border border-zinc-800 hover:border-amber-400/60 transition">'
        f'<div class="text-[11px] font-bold uppercase tracking-wider text-amber-400">{escape(p.get("category", "RV Fitment"))}</div>'
        f'<h2 class="text-base font-bold text-white mt-1.5 leading-snug">{escape(p["title"])}</h2>'
        f'<p class="text-xs text-zinc-400 mt-2">Specs table • Pre-buy checklist • Regional routing</p></a>'
        for p in published
    )

    top_ad = render_ad_box(AD_TOP_CODE, "ad-top")
    bottom_ad = render_ad_box(AD_BOTTOM_CODE, "ad-bottom")

    index_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{SITE_NAME} — RV &amp; 12V Compatibility Reference</title>
  <meta name="description" content="Structured RV component compatibility, replacement lookup, and 12V charging guides." />
  <link rel="canonical" href="{SITE_URL}/" />
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-[#09090b] text-zinc-100 min-h-screen flex flex-col antialiased">
{render_header()}
  <main class="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-10 space-y-6">
    <section class="max-w-3xl space-y-3">
      <p class="text-xs font-bold uppercase tracking-widest text-amber-400">RV &amp; 12V Fitment Index</p>
      <h1 class="text-3xl sm:text-5xl font-bold text-white tracking-tight leading-tight">Verify RV parts &amp; power fitment fast.</h1>
      <p class="text-sm sm:text-base text-zinc-300 leading-relaxed">Model-specific cross-references, 12V converter &amp; lithium charging notes, and pre-purchase checks across US, UK, Canada, and Australia.</p>
      <div class="pt-2">
        <input id="search-box" type="search" placeholder="Search by model, brand, converter, solar, or fault code..." class="w-full px-4 py-3 rounded-xl bg-[#111115] border border-zinc-700 text-sm text-white placeholder-zinc-400 focus:outline-none focus:border-amber-400" />
      </div>
      <div class="flex flex-wrap gap-2 pt-1">{"".join(cat_buttons)}</div>
    </section>

    {top_ad}

    <section id="guides-grid" class="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
      {cards or "<p class='text-zinc-400 text-sm'>Run the publisher workflow to generate your first guides.</p>"}
    </section>

    {bottom_ad}
  </main>
{render_footer(year)}
  <script>
    (function() {{
      const box = document.getElementById("search-box");
      const cards = Array.from(document.querySelectorAll(".guide-card"));
      const btns = Array.from(document.querySelectorAll(".cat-btn"));
      let active = "ALL";
      function filterCards() {{
        const q = (box ? box.value : "").trim().toLowerCase();
        cards.forEach(c => {{
          const okCat = active === "ALL" || c.dataset.cat === active;
          const okQ = !q || (c.dataset.q || "").includes(q) || (c.dataset.cat || "").toLowerCase().includes(q);
          c.style.display = (okCat && okQ) ? "" : "none";
        }});
      }}
      btns.forEach(b => b.addEventListener("click", () => {{
        active = b.dataset.cat;
        btns.forEach(x => x.className = "cat-btn px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-[#111115] text-zinc-200 border border-zinc-800 hover:border-amber-400 cursor-pointer");
        b.className = "cat-btn px-3.5 py-1.5 rounded-lg text-xs font-bold bg-amber-400 text-zinc-950 cursor-pointer";
        filterCards();
      }}));
      if (box) box.addEventListener("input", filterCards);
    }})();
  </script>
</body>
</html>"""

    with open(f"{PUBLIC_DIR}/index.html", "w", encoding="utf-8") as f:
        f.write(index_html)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    locs = [f"<url><loc>{SITE_URL}/</loc><lastmod>{today}</lastmod><priority>1.0</priority></url>"]
    for lf in legal_files:
        locs.append(f"<url><loc>{SITE_URL}/{escape(lf)}</loc><lastmod>{today}</lastmod><priority>0.5</priority></url>")
    for p in published:
        locs.append(f"<url><loc>{SITE_URL}/{escape(p['slug'])}.html</loc><lastmod>{today}</lastmod><priority>0.8</priority></url>")

    with open(f"{PUBLIC_DIR}/sitemap.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(locs) + "\n</urlset>\n")

    with open(f"{PUBLIC_DIR}/robots.txt", "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")

    if ADS_TXT_CONTENT:
        with open(f"{PUBLIC_DIR}/ads.txt", "w", encoding="utf-8") as f:
            f.write(ADS_TXT_CONTENT + "\n")

    if INDEXNOW_KEY:
        with open(f"{PUBLIC_DIR}/{INDEXNOW_KEY}.txt", "w", encoding="utf-8") as f:
            f.write(INDEXNOW_KEY)


def ping_indexnow(urls: list[str]) -> None:
    if not INDEXNOW_KEY or not urls:
        return
    payload = {
        "host": SITE_URL.replace("https://", "").replace("http://", ""),
        "key": INDEXNOW_KEY,
        "keyLocation": f"{SITE_URL}/{INDEXNOW_KEY}.txt",
        "urlList": list(dict.fromkeys(urls))[:100],
    }
    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"IndexNow status: {resp.status}", flush=True)
    except Exception as e:
        print(f"IndexNow notice: {e}", flush=True)


def main() -> None:
    with open(DATA_QUEUE_FILE, "r", encoding="utf-8") as f:
        queue_data = json.load(f)
    with open(COMPONENTS_FILE, "r", encoding="utf-8") as f:
        components = json.load(f)
    with open(COMPAT_FILE, "r", encoding="utf-8") as f:
        compat_map = json.load(f)

    pending = queue_data.get("pending", [])
    published = queue_data.get("published", [])
    newly_added: list[str] = []

    batch = pending[:BATCH_SIZE]
    remaining = pending[BATCH_SIZE:]

    for item in batch:
        c_key = item.get("compat_key") or item.get("slug") or slugify(item["title"])
        compat = compat_map.get(c_key)
        if not compat:
            print(f"Skipping '{item['title']}': missing compatibility entry '{c_key}'.", flush=True)
            continue

        target_comp = components.get(compat.get("target_model", ""), {})
        rec_comp = components.get(compat.get("recommended_model", ""), {})
        pack = generate_explanation_and_faqs(item["title"], compat, target_comp, rec_comp)

        slug = item.get("slug") or slugify(item["title"])
        published.append({
            "slug": slug,
            "title": item["title"],
            "category": item.get("category", "RV Fitment"),
            "compat_key": c_key,
            "pack": pack,
        })
        newly_added.append(f"{SITE_URL}/{slug}.html")

    queue_data["pending"] = remaining
    queue_data["published"] = published
    with open(DATA_QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(queue_data, f, indent=2, ensure_ascii=False)

    rebuild_index_and_seo(published, components, compat_map)
    if newly_added:
        ping_indexnow([f"{SITE_URL}/"] + newly_added)

    print(f"Published total: {len(published)} | Remaining pending: {len(remaining)}", flush=True)


if __name__ == "__main__":
    main()
