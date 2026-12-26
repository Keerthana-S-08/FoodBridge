import math
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

def haversine_km(lat1, lon1, lat2, lon2):
    """Approximate straight-line distance in kilometres."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    radius = 6371.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dlat = math.radians(float(lat2) - float(lat1))
    dlon = math.radians(float(lon2) - float(lon1))
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))

def recommend_ngos(donation, ngos):
    """Rank eligible NGOs using food text compatibility, distance and availability."""
    eligible = []
    for ngo in ngos:
        accepted = (ngo["accepted_food_types"] or "Vegetarian").lower()
        food_type = (donation["food_type"] or "").lower()
        if food_type not in accepted and "both" not in accepted and "all" not in accepted:
            continue
        if ngo["availability_status"] != "available":
            continue
        eligible.append(ngo)

    if not eligible:
        return []

    donation_text = " ".join([
        donation["food_name"] or "",
        donation["food_category"] or "",
        donation["food_type"] or "",
        donation["description"] or ""
    ])
    ngo_texts = [
        " ".join([n["ngo_name"] or "", n["description"] or "",
                  n["food_preferences"] or "", n["accepted_food_types"] or ""])
        for n in eligible
    ]

    corpus = [donation_text] + ngo_texts
    try:
        matrix = TfidfVectorizer(stop_words="english").fit_transform(corpus)
        similarities = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
    except ValueError:
        similarities = [0.0] * len(eligible)

    results = []
    for ngo, similarity in zip(eligible, similarities):
        distance = haversine_km(
            donation["latitude"], donation["longitude"],
            ngo["latitude"], ngo["longitude"]
        )
        # Similarity is the main component. Distance adds a modest tie-break benefit.
        distance_score = max(0.0, 1 - min(distance or 25, 25) / 25)
        score = (0.75 * float(similarity) + 0.25 * distance_score) * 100
        results.append({
            "ngo": ngo,
            "score": round(score, 1),
            "distance": round(distance, 1) if distance is not None else None,
            "similarity": round(float(similarity) * 100, 1)
        })
    return sorted(results, key=lambda item: item["score"], reverse=True)
