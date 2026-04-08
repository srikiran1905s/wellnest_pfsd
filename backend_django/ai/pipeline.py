from textblob import TextBlob
from collections import Counter


class TextInsightEngine:
    def analyze(self, text: str) -> dict:
        blob = TextBlob(text)
        polarity = float(blob.sentiment.polarity)
        subjectivity = float(blob.sentiment.subjectivity)

        if polarity > 0.2:
            mood = "positive"
        elif polarity < -0.2:
            mood = "negative"
        else:
            mood = "neutral"

        # Keep simple and deterministic for API payloads.
        keywords = [str(w).lower() for w, _ in Counter(blob.noun_phrases).most_common(5)]
        return {
            "mood": mood,
            "polarity": polarity,
            "subjectivity": subjectivity,
            "keywords": keywords,
            "recommendation": self._recommend(mood),
        }

    def _recommend(self, mood: str) -> str:
        if mood == "negative":
            return "Try a 5-minute breathing exercise and message a trusted family member."
        if mood == "positive":
            return "Capture this moment in your Love Archive to reinforce positive routines."
        return "Take a short mindful pause and check in again later today."
