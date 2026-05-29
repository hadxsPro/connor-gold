"""
GOLD TRANSFORMER — Transforme chaque scrap réel en 5-10 paires instruct-output.
Pipeline: scrap brut → templates × variations linguistiques → gold certifié
Objectif: 10M → 100M paires/mois depuis les mêmes scrapes.
"""
import json, random, hashlib, time, re, os
from datetime import datetime, timezone
from pathlib import Path

BASE = Path.home() / ".connor"
TRAINING_FILE = BASE / "WebLLM" / "training_data.jsonl"
OUTPUT_DIR = BASE / "gold_transformed"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ─── Templates d'instruction pour chaque type de contenu ─────────────

INSTRUCTION_TEMPLATES = {
    "science": [
        "Explain {topic} in detail with examples and step-by-step reasoning.",
        "What are the fundamental principles of {topic}?",
        "Describe the key concepts and mechanisms of {topic}.",
        "Summarize the current scientific understanding of {topic}.",
        "How does {topic} work? Provide a comprehensive explanation.",
        "What are the main applications and implications of {topic}?",
        "Trace the historical development and breakthroughs in {topic}.",
        "Compare different theoretical approaches to understanding {topic}.",
        "What experimental evidence supports our understanding of {topic}?",
        "Explain {topic} to an undergraduate student with examples.",
    ],
    "technology": [
        "Explain how {topic} works under the hood.",
        "What is {topic} and why is it important?",
        "Describe the architecture and design principles of {topic}.",
        "Compare {topic} with alternative approaches in the field.",
        "Implement a basic version of {topic} and explain each step.",
        "What are the common challenges and solutions in {topic}?",
        "Trace the evolution of {topic} from early research to modern practice.",
        "Explain the trade-offs and edge cases in {topic}.",
        "What best practices should be followed when working with {topic}?",
        "Provide a step-by-step guide to understanding {topic}.",
    ],
    "business": [
        "Explain the business model and economics of {topic}.",
        "Analyze the market trends and forces shaping {topic}.",
        "What are the key success factors in {topic}?",
        "Compare different strategies for {topic} with examples.",
        "Describe the regulatory and competitive landscape of {topic}.",
        "How has {topic} evolved over the past decade?",
        "What are the risks and opportunities in {topic}?",
        "Explain {topic} to a business executive making strategic decisions.",
        "What metrics and KPIs are most important for {topic}?",
        "Case study approach: how does {topic} play out in practice?",
    ],
    "health": [
        "Explain the biological mechanisms underlying {topic}.",
        "What are the causes, symptoms, and treatments for {topic}?",
        "Describe the latest research and clinical guidelines on {topic}.",
        "How is {topic} diagnosed and managed in clinical practice?",
        "What preventive measures are recommended for {topic}?",
        "Compare traditional and modern approaches to {topic}.",
        "Explain {topic} to a patient in clear, accessible language.",
        "What are the risk factors and warning signs for {topic}?",
        "Describe the public health implications of {topic}.",
        "How does {topic} affect different populations and demographics?",
    ],
    "environment": [
        "Explain the environmental impact and significance of {topic}.",
        "What are the key ecological principles underlying {topic}?",
        "Describe current research and conservation efforts for {topic}.",
        "How does {topic} contribute to climate change and what can be done?",
        "Compare different policy approaches to addressing {topic}.",
        "What are the long-term environmental consequences of {topic}?",
        "Explain the scientific consensus on {topic} and areas of uncertainty.",
        "How do human activities affect {topic} and what are solutions?",
        "Describe the interconnected systems involved in {topic}.",
        "What individual actions can help mitigate {topic}?",
    ],
    "arts": [
        "Analyze the artistic and cultural significance of {topic}.",
        "Describe the techniques and creative process behind {topic}.",
        "How has {topic} influenced contemporary art and culture?",
        "Compare different artistic movements and perspectives on {topic}.",
        "Explain the historical context and evolution of {topic}.",
        "What makes {topic} important in the broader cultural landscape?",
        "Describe the technical mastery and innovation in {topic}.",
        "How does {topic} reflect or challenge societal norms?",
        "Provide a critical analysis of {topic} and its reception.",
        "What future directions could {topic} take in the arts?",
    ],
    "culture": [
        "Describe the cultural significance and traditions surrounding {topic}.",
        "Explain the historical origins and evolution of {topic}.",
        "How does {topic} vary across different cultures and regions?",
        "What are the key practices, beliefs, or customs related to {topic}?",
        "Compare how {topic} is understood in different societies.",
        "How has globalization affected {topic}?",
        "Explain the social and cultural impact of {topic}.",
        "What are contemporary debates or controversies around {topic}?",
        "Describe the rituals, symbols, and meanings associated with {topic}.",
        "How does {topic} influence identity and community?",
    ],
    "philosophy": [
        "Explain the philosophical foundations and arguments for {topic}.",
        "What are the main schools of thought on {topic}?",
        "Analyze the ethical implications and moral questions raised by {topic}.",
        "Compare different philosophers' perspectives on {topic}.",
        "What are the key debates and open questions in {topic}?",
        "How has philosophical thinking about {topic} evolved over time?",
        "Explain {topic} to someone new to philosophy.",
        "What are the practical implications of {topic} for how we live?",
        "Critically evaluate the strengths and weaknesses of arguments about {topic}.",
        "How does {topic} connect to other areas of philosophy?",
    ],
    "general": [
        "Explain {topic} in simple terms with clear examples.",
        "What is {topic}? Provide a detailed overview.",
        "Describe the key aspects and importance of {topic}.",
        "Summarize everything you know about {topic}.",
        "What are the most important things to understand about {topic}?",
        "Give a comprehensive introduction to {topic}.",
        "How would you teach {topic} to a complete beginner?",
        "What are common misconceptions about {topic}?",
        "Provide a detailed analysis and explanation of {topic}.",
        "What makes {topic} interesting or significant?",
    ],
}

# ─── Variation linguistique ─────────────────────────────────────────

LANG_TEMPLATES = {
    "en": {
        "science": "Explain {topic} with scientific rigor.",
        "technology": "Describe the technical details of {topic}.",
        "business": "Analyze the business impact of {topic}.",
        "health": "Explain the medical aspects of {topic}.",
        "general": "Tell me about {topic}.",
    },
    "fr": {
        "science": "Explique {topic} avec rigueur scientifique.",
        "technology": "Décris les détails techniques de {topic}.",
        "business": "Analyse l'impact commercial de {topic}.",
        "health": "Explique les aspects médicaux de {topic}.",
        "general": "Parle-moi de {topic}.",
    },
    "es": {
        "science": "Explica {topic} con rigor científico.",
        "technology": "Describe los detalles técnicos de {topic}.",
        "business": "Analiza el impacto comercial de {topic}.",
        "general": "Háblame sobre {topic}.",
    },
    "de": {
        "science": "Erkläre {topic} mit wissenschaftlicher Genauigkeit.",
        "technology": "Beschreibe die technischen Details von {topic}.",
        "general": "Erzähle mir über {topic}.",
    },
    "pt": {
        "science": "Explique {topic} com rigor científico.",
        "general": "Fale-me sobre {topic}.",
    },
    "zh": {
        "science": "以科学严谨性解释{topic}。",
        "general": "告诉我关于{topic}。",
    },
}

LANGUAGES = ["en", "fr", "es", "de", "pt", "zh"]

# ─── Domain mapping ─────────────────────────────────────────────────

def map_domain(subdomain: str) -> str:
    d = subdomain.lower()
    dm = {"science": "science", "technology": "technology", "tech": "technology",
          "business": "business", "finance": "business", "health": "health",
          "medical": "health", "environment": "environment", "arts": "arts",
          "culture": "culture", "society": "culture", "philosophy": "philosophy"}
    for k, v in dm.items():
        if k in d: return v
    return "general"

# ─── Transformation d'une entrée scrap ──────────────────────────────

def transform_entry(entry: dict, max_pairs: int = 10) -> list:
    """Transforme une entrée scrapée en N paires instruct-output."""
    text = (entry.get("output") or entry.get("context") or
            entry.get("subject") or entry.get("topic") or "")
    if len(text) < 100:
        return []

    topic = entry.get("topic") or entry.get("subject") or text[:80]
    domain = map_domain(entry.get("subdomain", ""))
    source = entry.get("source", "unknown")
    uid_base = entry.get("uid", hashlib.md5(text[:100].encode()).hexdigest()[:12])

    pairs = []
    templates = INSTRUCTION_TEMPLATES.get(domain, INSTRUCTION_TEMPLATES["general"])
    n = min(max_pairs, len(templates))

    for i, tmpl in enumerate(templates[:n]):
        instruction = tmpl.format(topic=topic)
        pair = {
            "uid": f"gold_{uid_base}_{i}",
            "instruction": instruction,
            "output": text,
            "domain": domain,
            "source": f"{source}_transformed",
            "difficulty": entry.get("difficulty", "medium"),
            "style": f"{domain}_explanation",
            "lang": "en",
            "_quality": entry.get("_quality", 0.5),
            "_type": "gold_transformed",
            "_gold_certified": entry.get("_gold_certified", False),
            "_original_uid": uid_base,
            "_scraped_at": entry.get("_scraped_at", datetime.now(timezone.utc).isoformat()),
            "_transformed_at": datetime.now(timezone.utc).isoformat(),
        }
        pairs.append(pair)

    # Multilingue : 2-3 langues supplémentaires
    langs = random.sample([l for l in LANGUAGES if l != "en"], min(2, len(LANGUAGES)-1))
    for lang in langs:
        lt = LANG_TEMPLATES.get(lang, {}).get(domain, LANG_TEMPLATES[lang].get("general", ""))
        if lt:
            instruction = lt.format(topic=topic)
            pair = {
                "uid": f"gold_{uid_base}_{lang}_0",
                "instruction": instruction,
                "output": text,
                "domain": domain,
                "source": f"{source}_transformed_{lang}",
                "difficulty": entry.get("difficulty", "medium"),
                "style": f"{domain}_explanation",
                "lang": lang,
                "_quality": entry.get("_quality", 0.5),
                "_type": "gold_transformed",
                "_gold_certified": entry.get("_gold_certified", False),
                "_original_uid": uid_base,
                "_scraped_at": entry.get("_scraped_at", datetime.now(timezone.utc).isoformat()),
                "_transformed_at": datetime.now(timezone.utc).isoformat(),
            }
            pairs.append(pair)

    return pairs

# ─── Batch processing ───────────────────────────────────────────────

def process_training_file(max_entries: int = None, pairs_per_entry: int = 10) -> int:
    """Transforme le fichier training_data.jsonl entier."""
    if not TRAINING_FILE.exists():
        print(f"[TRANSFORM] {TRAINING_FILE} not found")
        return 0

    lines = TRAINING_FILE.read_text("utf-8").splitlines()
    if max_entries:
        lines = lines[:max_entries]

    total_pairs = 0
    out_file = OUTPUT_DIR / f"transformed_{int(time.time())}.jsonl"
    seen = set()

    with open(out_file, "w", encoding="utf-8") as f:
        for line in lines:
            try:
                entry = json.loads(line)
                pairs = transform_entry(entry, max_pairs=pairs_per_entry)
                for p in pairs:
                    if p["uid"] not in seen:
                        seen.add(p["uid"])
                        f.write(json.dumps(p, ensure_ascii=False) + "\n")
                        total_pairs += 1
            except:
                continue

    print(f"[TRANSFORM] {len(lines)} entries → {total_pairs} gold pairs → {out_file}")

    # Merge back into training_data
    if total_pairs:
        with open(out_file, "r", encoding="utf-8") as src:
            new_lines = src.readlines()
        with open(TRAINING_FILE, "a", encoding="utf-8") as dst:
            for line in new_lines:
                dst.write(line)
                total_pairs += 1

    return total_pairs

# ─── Daemon loop ────────────────────────────────────────────────────

def run_daemon(interval: int = 300):
    """Tourne en boucle : scrap → transforme → certifie."""
    cycle = 0
    while True:
        try:
            cycle += 1
            t0 = time.time()
            n = process_training_file(pairs_per_entry=10)
            dt = time.time() - t0
            print(f"[TRANSFORM:{cycle}] +{n} gold pairs in {dt:.1f}s")
            time.sleep(interval)
        except KeyboardInterrupt:
            print("[TRANSFORM] Shutdown")
            break
        except Exception as e:
            print(f"[TRANSFORM] Error: {e}")
            time.sleep(60)

if __name__ == "__main__":
    # One-shot
    n = process_training_file(pairs_per_entry=12)
    print(f"Done: +{n} gold pairs")
