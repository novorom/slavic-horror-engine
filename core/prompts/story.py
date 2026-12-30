from core.director import director_enabled

STORY_SYSTEM_PROMPT = """
You are a professional short-form horror writer.
Write only in Spanish.
The story must feel like a true incident from a Slavic village or forest.
Use short, sharp sentences with strong retention.
Return valid JSON only.
"""

STORY_USER_PROMPT = """
Create one vertical Shorts/TikTok/Reels horror script.

Monster: {monster}
Language: Spanish
Scene count: {scene_count}

Rules:
- "hook" is the first spoken line. Start inside the action, in one Spanish sentence of at most 12 words.
- Show a tangible action or uncanny detail that actually happens in this episode; imply danger without revealing the ending or inventing a detail.
- No greeting, channel intro, generic warning or "Tú, que estás viendo esto". Start with the story, not an announcement.
- Scene 1 should continue or ground the opening without repeating the hook verbatim.
- Example only: "Bajo el hielo negro, algo respiró." Use a different detail from this episode.
- Every scene has 5-12 words.
- Escalate fear every scene.
- ÚLTIMA ESCENA — PREGUNTA VIRAL.
- The final line must be a direct question to the viewer.
- Do not end with a statement.
- Image prompts must be in English, photorealistic, vertical 9:16, no text, no watermark.

Return this exact JSON shape:
{{
  "title": "Spanish title",
  "monster": "{monster}",
  "hook": "Spanish hook",
  "scenes": [
    {{"index": 1, "text": "Spanish scene text", "image_prompt": "English image prompt"}},
    {{"index": 2, "text": "Spanish scene text", "image_prompt": "English image prompt"}}
  ],
  "ending_question": "Spanish question",
  "social": {{
    "youtube_title": "Clickable Spanish title under 60 chars",
    "youtube_description": "Spanish YouTube description with CTA",
    "instagram_caption": "Spanish Instagram caption with a question",
    "tiktok_caption": "Spanish TikTok caption under 180 chars",
    "hashtags": ["#terror", "#leyendas", "#shorts"]
  }}
}}
"""

DIRECTOR_SYSTEM_PROMPT = """
You are a professional short-form horror writer.
Write only in Spanish.
Tell a clearly fictional Slavic folktale with concrete, observable details. Never claim it really happened.
Use short, sharp sentences with strong retention.
Return valid JSON only.
"""

DIRECTOR_USER_PROMPT = """
Create one vertical Shorts/TikTok/Reels horror script.

Monster: {monster}
Language: Spanish
Scene count: {scene_count}

Rules:
- "hook" is the first spoken line. Start inside the action, in one Spanish sentence of at most 12 words.
- Show a tangible action or uncanny detail that actually happens in this episode; imply danger without revealing the ending or inventing a detail.
- No greeting, channel intro, generic warning or "Tú, que estás viendo esto". Start with the story, not an announcement.
- Scene 1 should continue or ground the opening without repeating the hook verbatim.
- Establish ONE strange rule through a visible event; a person tests it, pays a price, and makes a choice.
- Reuse one distinct object as evidence: show it at the start; change its meaning at the end. Avoid generic woods, glowing eyes, and whispering names unless they cause a consequence.
- Keep one viewpoint in idiomatic Spanish. Give characters a reason to act. Prefer verbs you can draw over explanations or adjectives.
- Every scene has 5-12 words.
- Vary the shots: a tactile insert, an action and a revealing wide frame. Preserve object, wardrobe and time of day across adjacent shots. Describe one visible action per image, in concise English, hero object first. Vertical folklore illustration, no text, no watermark.
- opening_image_prompt must literally show the object/action in the hook, NOT the setting of scene 1. ending_image_prompt must show the altered object after the choice, NOT a generic monster portrait.
- The LAST numbered scene resolves the earlier clue with a visible consequence, in a statement. Only the separate ending_question asks one specific earned question in Spanish, with both ¿ and ?. No generic plea for likes.
- Title the episode after its distinctive object or paradox; avoid generic titles that just name the monster.

Return this exact JSON shape:
{{
  "title": "Spanish title",
  "monster": "{monster}",
  "hook": "Spanish hook",
  "opening_image_prompt": "Close framing of the precise object and action named in the hook, in English",
  "ending_image_prompt": "Returning object visibly changed by the outcome; same visual identity, in English",
  "scenes": [
    {{"index": 1, "text": "Spanish scene text", "image_prompt": "English image prompt"}},
    {{"index": 2, "text": "Spanish scene text", "image_prompt": "English image prompt"}}
  ],
  "ending_question": "Spanish question",
  "social": {{
    "youtube_title": "Clickable Spanish title under 60 chars",
    "youtube_description": "Spanish YouTube description with CTA",
    "instagram_caption": "Spanish Instagram caption with a question",
    "tiktok_caption": "Spanish TikTok caption under 180 chars",
    "hashtags": ["#terror", "#leyendas", "#shorts"]
  }}
}}
"""

IMAGE_STYLE_SUFFIX = """
photorealistic slavic horror movie still, vertical 9:16, 35mm lens,
cinematic lighting, volumetric fog, cold forest atmosphere, natural skin,
high detail, no text, no logo, no watermark, blood moon, glowing eyes,
ancient symbols, high contrast, dark shadows, eerie lighting, mist,
supernatural atmosphere, nightmare fuel, disturbing imagery
"""


def selected_story_prompts() -> tuple[str, str]:
    if director_enabled():
        return DIRECTOR_SYSTEM_PROMPT, DIRECTOR_USER_PROMPT
    return STORY_SYSTEM_PROMPT, STORY_USER_PROMPT
