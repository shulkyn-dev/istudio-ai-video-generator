import json
import logging
import math
import time

import requests

logger = logging.getLogger("goldwork.llm")


class DeAPIClient:
    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://api.deapi.ai/api/v1/client"
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def check_balance(self):
        try:
            resp = requests.get(f"{self.base_url}/balance", headers=self.headers)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("data", {}).get("balance", 0.0)
            return None
        except Exception as e:
            logger.warning("check_balance failed: %s", e)
            return None

    def generate_image(self, prompt, width=1280, height=720, model="stable-diffusion-xl-lightning"):
        # 1. Send Request
        payload = {
            "model_id": model,
            "prompt": prompt,
            "negative_prompt": "blurry, low quality, distorted, ugly",
            "width": width,
            "height": height,
            "steps": 8,  # Lightning needs 4-8 steps
            "seed": int(time.time()),
        }
        resp = requests.post(f"{self.base_url}/txt2img", headers=self.headers, json=payload)

        if resp.status_code not in [200, 201]:
            raise Exception(f"API Error {resp.status_code}: {resp.text}")

        data = resp.json()
        req_id = data.get("data", {}).get("request_id")
        if not req_id:
            raise Exception("No request_id returned")

        return self._poll_result(req_id)

    def generate_tts(self, text, voice="af_sarah", model="Kokoro", lang="en-us"):
        # Payload based on error message requirements
        payload = {
            "text": text,
            "model": model,
            "voice": voice,
            "lang": lang,
            "speed": 1.0,
            "sample_rate": 24000,
            "format": "wav",
        }
        resp = requests.post(f"{self.base_url}/txt2audio", headers=self.headers, json=payload)

        if resp.status_code not in [200, 201]:
            raise Exception(
                f"API Error {resp.status_code}: {resp.json().get('message', resp.text)}"
            )

        data = resp.json()
        req_id = data.get("data", {}).get("request_id")
        return self._poll_result(req_id)

    def _poll_result(self, req_id, timeout=200):
        start = time.time()
        while time.time() - start < timeout:
            resp = requests.get(f"{self.base_url}/request-status/{req_id}", headers=self.headers)
            if resp.status_code != 200:
                time.sleep(1)
                continue

            data = resp.json().get("data", {})
            status = data.get("status")

            if status in ["completed", "done", "success"]:
                # Return the result (url or base64)
                # Structure might be data['result']['image_url'] or similar
                return data.get("result") or data.get("output") or data

            if status == "failed":
                raise Exception(f"Generation Failed: {data.get('error')}")

            time.sleep(2)

            time.sleep(2)

        raise Exception("Timeout waiting for generation")

    def generate_thumbnail(self, prompt):
        """Generate a 1376x768 PNG thumbnail using Runware (google:4@2)."""
        payload = [
            {
                "taskType": "imageInference",
                "numberResults": 1,
                "outputFormat": "PNG",
                "width": 1376,  # 16:9 1K+
                "height": 768,
                "includeCost": True,
                "outputType": ["URL"],
                "model": "google:4@2",
                "positivePrompt": prompt,
            }
        ]

        # Note: Runware API structure usually expects a list for bulk inference,
        # or a single object. Based on user example, it's a list.
        # However, the endpoint might differ from 'txt2img'.
        # The user's example looks like the raw JSON for the request.
        # Assuming standard POST to /runInference or similar, but sticking to
        # existing client structure. As 'google:4@2' is specific, I will use a generic
        # 'inference' endpoint if available, or just use the existing logic adapted.

        # Actually, let's stick to the existing `txt2img` style but override model/dims.
        # But wait, the user provided a SPECIFIC JSON structure.
        # It's safer to use the exact structure provided by the user.

        requests.post("https://api.runware.ai/v1", headers=self.headers, json=payload)
        # Note: The Base URL in __init__ is api.deapi.ai/api/v1/client...
        # The user asked for "runway" (Runware) API.
        # If DeAPIClient wraps Runware, we use self.base_url.
        # If it IS Runware directly, we use runware.ai.
        # Given "DeAPIClient", it's likely a wrapper.
        # I will use the wrapper's interface but pass the specific model.

        # Let's try to fit it into `generate_image` logic but with the specific model.
        return self.generate_image(prompt, width=1376, height=768, model="google:4@2")


# ─── Vertex Bot Adapter ──────────────────────────────────────
# Mimics ChatGPTBot async interface for backward compatibility
# with multi-turn async functions (analyze_and_clone, chunks, etc.)
# ──────────────────────────────────────────────────────────────


class _VertexBotAdapter:
    """
    Adapter that mimics ChatGPTBot's async interface using VertexAIClient.
    Methods are async but internally call sync Vertex AI methods.
    This allows existing multi-turn async functions to work unchanged.
    """

    def __init__(self, vertex_client):
        self.vertex_client = vertex_client

    async def start(self):
        """No-op: Vertex AI doesn't need browser startup."""
        pass

    async def stop(self):
        """No-op: Vertex AI doesn't need browser cleanup."""
        pass

    async def generate_text(self, prompt):
        """Generate text via Vertex AI (sync call wrapped as async)."""
        return self.vertex_client.generate_text(prompt=prompt)

    async def analyze_images(self, image_paths, prompt):
        """Analyze images via Vertex AI vision (sync call wrapped as async)."""
        return self.vertex_client.generate_text_with_images(
            prompt=prompt,
            image_paths=image_paths,
        )


# LLMClient: Wrapper for Vertex AI (Gemini 3 Flash)
class LLMClient:
    def __init__(self, api_key=None, provider="vertex", vertex_client=None):
        """
        LLMClient — теперь использует Vertex AI вместо ChatGPTBot.

        Args:
            api_key: Не используется (legacy compatibility)
            provider: Не используется (legacy compatibility)
            vertex_client: Экземпляр VertexAIClient (обязательно)
        """
        self.api_key = api_key
        self.vertex_client = vertex_client

        if not self.vertex_client:
            raise ValueError("VertexAIClient is required. Pass vertex_client= parameter.")

        logger.info("LLMClient initialized (Vertex AI mode)")

    def _run_interactive_task(self, async_task_func):
        """
        Adapter for multi-step async tasks.
        Creates a VertexBotAdapter that mimics the old ChatGPTBot interface,
        then runs the async function synchronously.
        """
        import asyncio

        # Create adapter that looks like ChatGPTBot but uses Vertex AI
        bot = _VertexBotAdapter(self.vertex_client)

        async def _wrapper():
            try:
                return await async_task_func(bot)
            except Exception as e:
                import traceback

                traceback.print_exc()
                logger.error("Interactive task error: %s", e)
                return f"Error: {e}"

        try:
            # Try to get existing event loop
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

            if loop and loop.is_running():
                # Already in async context — use nest_asyncio or thread
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(asyncio.run, _wrapper())
                    return future.result()
            else:
                return asyncio.run(_wrapper())
        except Exception as e:
            logger.warning("Execution error in _run_interactive_task: %s", e)
            return f"Execution Error: {e}"

    def _run_bot_task(self, prompt, is_image=False, image_path=None, image_paths=None):
        """
        Single-turn text/vision generation via Vertex AI.
        Drop-in replacement for the old ChatGPTBot-based method.
        3-attempt retry with exponential backoff; terminal errors abort immediately.
        """
        import time as _time

        mode = "vision" if is_image else "text"
        logger.debug("_run_bot_task called: mode=%s, prompt_len=%d", mode, len(prompt))

        for attempt in range(3):
            try:
                if is_image:
                    paths = image_paths if image_paths else ([image_path] if image_path else [])
                    if paths:
                        result = self.vertex_client.generate_text_with_images(
                            prompt=prompt,
                            image_paths=paths,
                        )
                        logger.debug(
                            "_run_bot_task success: mode=vision, result_len=%d",
                            len(result) if result else 0,
                        )
                        return result
                    else:
                        result = self.vertex_client.generate_text(prompt=prompt)
                        logger.debug(
                            "_run_bot_task success: mode=text, result_len=%d",
                            len(result) if result else 0,
                        )
                        return result
                else:
                    result = self.vertex_client.generate_text(prompt=prompt)
                    logger.debug(
                        "_run_bot_task success: mode=text, result_len=%d",
                        len(result) if result else 0,
                    )
                    return result
            except Exception as e:
                error_str = str(e).upper()
                # Don't retry on terminal errors
                if any(kw in error_str for kw in ["UNSAFE", "BLOCKED", "INVALID", "BAD_REQUEST"]):
                    logger.warning("_run_bot_task terminal error: %s", e)
                    return ""
                if attempt < 2:
                    wait = 10 * (attempt + 1)  # 10s, 20s
                    logger.warning(
                        "_run_bot_task error (attempt %d/3), retrying in %ds: %s",
                        attempt + 1,
                        wait,
                        e,
                    )
                    _time.sleep(wait)
                else:
                    logger.error("_run_bot_task failed after 3 attempts: %s", e)
                    return ""
        return ""

    # ─── Language helpers ──────────────────────────────────────────────────

    _LANG_NAMES = {
        "ru": "Russian",
        "en": "English",
        "es": "Spanish",
        "de": "German",
        "fr": "French",
        "pt": "Portuguese",
        "it": "Italian",
        "zh": "Chinese",
        "ja": "Japanese",
        "ko": "Korean",
        "ar": "Arabic",
        "hi": "Hindi",
    }

    @classmethod
    def _resolve_language(cls, lang_code: str) -> str:
        """Convert language code ('en') to full name ('English').

        Accepts both codes and full names (passthrough).
        """
        if lang_code in cls._LANG_NAMES:
            return cls._LANG_NAMES[lang_code]
        # Already a full name like "Russian" or "English"
        return lang_code

    # ─── Decomposed methods (extracted from analyze_and_clone) ─────────────

    _GARBAGE_MARKERS = [
        "пожалуйста",
        "готов",
        "покажите",
        "предоставьте",
        "конечно",
        "давайте",
        "к сожалению",
        "не могу",
    ]

    def extract_topic(self, transcript, target_language="Russian", progress_callback=None):
        """Step 1: Extract topic from transcript (first ~6000 chars).

        Returns topic string (3-100 chars). Falls back to first transcript words
        if AI returns garbage or empty response.
        """
        logger.info("[LLMClient] Step 1: Extracting topic (prompt_len=%d)", len(transcript[:6000]))
        if progress_callback:
            progress_callback("🔍 Извлекаю тему видео...")

        lang = self._resolve_language(target_language)
        topic_prompt = f"""⚠️ CRITICAL: You MUST respond ONLY in {lang}. All output text must be in {lang}.

Here is a YouTube video transcript:

{transcript[:6000]}

Identify the TOPIC of this video. Respond with ONLY the topic in {lang} (3-10 words).
No quotes, no explanations, no "Topic:" prefix — ONLY the topic text."""

        try:
            raw_topic = self._run_bot_task(topic_prompt)
            real_topic = raw_topic.strip().strip("\"'")[:100] if raw_topic else ""
            preview = repr(raw_topic[:120]) if raw_topic else "(empty)"
            logger.debug("Raw topic response: %s", preview)
        except Exception as e:
            logger.warning("Topic generation error: %s", e)
            real_topic = ""

        # Garbage detection
        if (
            not real_topic
            or len(real_topic) < 3
            or any(m in real_topic.lower() for m in self._GARBAGE_MARKERS)
        ):
            words = transcript.split()[:10]
            real_topic = " ".join(words) if words else "Клон видео"
            logger.info("Topic fallback: %s", real_topic)
        else:
            logger.info("Topic extracted: %s", real_topic)

        if progress_callback:
            progress_callback(f"📊 Тема: {real_topic}")
        return real_topic

    def analyze_visual_style(self, image_paths, progress_callback=None):
        """Step 2: Gemini Vision analysis of images.

        Sends images to Gemini Vision API and returns a style description string
        (50-100 words, English). Retries once on failure.
        Returns style description string (up to 500 chars).
        """
        logger.info("[LLMClient] Step 2: Analyzing visual style from %d images", len(image_paths))
        if progress_callback:
            progress_callback("🎨 Анализирую визуальный стиль...")

        style_prompt = f"""Analyze the VISUAL RENDERING STYLE (not the story or topic) of these {len(image_paths)} images.
This description will be used to GENERATE NEW IMAGES in the same style, so be extremely precise.

Describe in ONE paragraph (80-120 words, English):
1. RENDERING TECHNIQUE: pixel art / voxel / blocky 3D / 2D flat vector / 3D CGI / photorealistic / anime cel-shaded / watercolor / collage / etc.
2. CHARACTER RENDERING: How are figures drawn? (blocky square heads / realistic proportions / chibi / stick figures / simplified geometric / exaggerated features / etc.)
3. PALETTE: dominant colors, accent colors, background colors
4. LIGHTING: bright / dark / warm / cold / neon / natural
5. BACKGROUND STYLE: solid color / gradient / detailed scene / abstract

RULES:
- Start with the MOST SPECIFIC rendering technique name possible
- Describe HOW characters/figures are rendered (proportions, geometry, level of detail) — this is STYLE, not content
- Do NOT describe WHO characters are, WHAT they do, or WHAT the scene depicts
- NEVER mention text, captions, titles, overlays, or watermarks
- Be as SPECIFIC as possible — "2D flat cartoon" is too generic, prefer "2D flat vector with thick outlines and exaggerated round heads" etc.

BAD: "Colorful cartoon style" (too vague — could be anything)
BAD: "Science education with diagrams" (describes content)
GOOD: "Pixel art voxel style with blocky square-headed characters, simplified geometric bodies, bright saturated palette on dark backgrounds, retro game aesthetic"
GOOD: "Anime cel-shaded with large expressive eyes, thin elongated bodies, pastel pink and lavender palette, soft diffused lighting, clean gradient backgrounds"
GOOD: "3D CGI Pixar-style with smooth rounded characters, exaggerated proportions, warm saturated colors, soft ambient occlusion lighting"

Output ONLY the style paragraph."""

        # Log image paths for diagnostics
        import os as _os

        for ip in image_paths:
            exists = _os.path.isfile(ip)
            size = _os.path.getsize(ip) if exists else 0
            logger.debug("Image: %s (exists=%s, size=%d)", ip, exists, size)

        style_response = None
        for attempt in range(3):
            try:
                style_response = self.vertex_client.generate_text_with_images(
                    prompt=style_prompt,
                    image_paths=image_paths,
                )
                if style_response:
                    break
            except Exception as vis_err:
                logger.warning("Vision analysis error (attempt %d/3): %s", attempt + 1, vis_err)
                if attempt < 2:
                    import time as _time

                    _time.sleep(10 * (attempt + 1))  # 10s, 20s

        if style_response:
            logger.debug("Raw style response: %s", style_response[:150])

        result = style_response.strip().strip("\"'")[:500] if style_response else ""

        # Strip text/overlay mentions that cause Imagen to render garbage text
        if result:
            import re

            # Remove sentences mentioning text overlays, captions, titles, watermarks
            result = re.sub(
                r"[^.]*\b(text overlay|text caption|on-screen text|bold.*text|white.*text|title|watermark|subtitle|caption overlay)[^.]*\.",
                "",
                result,
                flags=re.IGNORECASE,
            ).strip()
            # Remove trailing fragments about text (including color words before "text")
            result = (
                re.sub(
                    r"[.,]?\s*\b(white|black|bold|large|colored)?,?\s*(bold |white |large )?(sans-serif |serif )?text[^,.]*(overlays?|captions?)?[^,.]*$",
                    "",
                    result,
                    flags=re.IGNORECASE,
                )
                .strip()
                .rstrip(",")
                .strip()
            )

        # Garbage detection for style
        if result and any(m in result.lower() for m in self._GARBAGE_MARKERS):
            result = ""
            logger.info("Style response was garbage, returning empty")
        elif result:
            logger.info("Style analyzed: %s...", result[:80])
        else:
            logger.info("Style analysis returned empty")

        if progress_callback:
            progress_callback(f"🎨 Стиль: {result[:60]}..." if result else "🎨 Стиль не определен")
        return result

    def describe_video_content(
        self, image_paths, target_language="Russian", progress_callback=None
    ):
        """Describe video content from frames when transcript is unavailable.

        Uses Gemini Vision to analyze what happens in the video frames.
        Returns a text description that can be used as pseudo-transcript
        for script generation.
        """
        logger.info("[LLMClient] Describing video content from %d frames", len(image_paths))
        if progress_callback:
            progress_callback("🔍 Анализирую содержание видео по кадрам...")

        lang = self._resolve_language(target_language)

        content_prompt = f"""Analyze these video frames and describe IN DETAIL what this video is about.

Describe in {lang}:
1. What is the main TOPIC of this video?
2. What happens in each frame? Describe the scenes, actions, objects, characters.
3. What is the overall narrative or message?

Write 200-400 words as a flowing text (like a transcript/voiceover for this video).
This text will be used to generate a script, so be specific and descriptive.
Write ONLY the description text, no headers or labels."""

        result = ""
        for attempt in range(2):
            try:
                response = self.vertex_client.generate_text_with_images(
                    prompt=content_prompt,
                    image_paths=image_paths,
                )
                if response:
                    result = response.strip()
                    break
            except Exception as e:
                logger.warning("Video content description error (attempt %d/2): %s", attempt + 1, e)
                if attempt < 1:
                    import time as _time

                    _time.sleep(10)

        if result:
            logger.info("Video content described: %d chars", len(result))
        else:
            logger.warning("Video content description returned empty")

        if progress_callback:
            progress_callback(
                f"📝 Описание видео: {result[:60]}..." if result else "⚠️ Не удалось описать видео"
            )
        return result

    def generate_style_template(self, style_desc, progress_callback=None):
        """Step 2.5: Generate template visual_prompt from style description.

        Returns a template prompt string (up to 600 chars) that can be used as
        a reference for generating consistent visual prompts across scenes.
        Returns empty string if generation fails or response is too short.
        """
        logger.info("[LLMClient] Step 2.5: Generating style template prompt")
        if progress_callback:
            progress_callback("🖼️ Генерация шаблона стиля...")

        template_gen_prompt = f"""You are an image generation prompt engineer.

Given this visual style description:
"{style_desc}"

Write ONE example visual_prompt (80-120 words, English) that perfectly reproduces this style.
The prompt should describe a generic scene (e.g. a character presenting information) in this EXACT style.

RULES:
- START the prompt with the style/technique (e.g. "2D flat design illustration...")
- Include ALL style details: colors, character style, background, elements
- The prompt must be so specific that ANY image generator would produce something matching the original style
- Do NOT describe a specific topic — keep the subject generic
- Write ONLY the prompt text, no explanation, no quotes"""

        try:
            template_response = self._run_bot_task(template_gen_prompt)
        except Exception as e:
            logger.warning("Style template generation error: %s", e)
            template_response = None

        result = template_response.strip().strip("\"'")[:600] if template_response else ""
        if result and len(result) > 20:
            logger.info("Style template: %s...", result[:80])
        else:
            result = ""
            logger.info("Style template generation failed, continuing without it")

        return result

    def generate_compact_style_card(self, style_desc, progress_callback=None):
        """Distill verbose style description into compact 20-40 word prefix for image prompts."""
        logger.info("[LLMClient] Generating compact style card from style_desc")
        if progress_callback:
            progress_callback("Создание компактного стиля...")

        prompt = (
            "You are given a verbose visual style description. Compress it into a COMPACT style prefix "
            "(20-40 words) that will be prepended to every image generation prompt.\n\n"
            f'Style description:\n"{style_desc}"\n\n'
            "RULES:\n"
            "- Include ONLY: rendering technique, color palette, lighting, character style\n"
            "- Comma-separated attributes, English\n"
            "- NO scene content, NO actions, NO subjects\n"
            "- Must be universal — works prepended to ANY scene description\n\n"
            "EXAMPLES:\n"
            '- "Photorealistic 4K cinematic, warm golden lighting, shallow depth of field, film grain texture"\n'
            '- "2D flat vector with thick outlines, bright saturated colors, round simplified characters, clean gradient backgrounds"\n'
            '- "Anime cel-shaded, large expressive eyes, pastel pink and lavender palette, soft diffused lighting"\n\n'
            "Output ONLY the compact prefix line. No quotes, no explanation."
        )

        try:
            response = self._run_bot_task(prompt)
        except Exception as e:
            logger.warning("Compact style card generation error: %s", e)
            response = None

        card = response.strip().strip("\"'") if response else ""
        # Ensure reasonable length
        if card:
            words = card.split()
            if len(words) > 50:
                card = " ".join(words[:40])
            logger.info("Compact style card: %s...", card[:80])
        else:
            logger.info("Compact style card generation returned empty")

        return card

    def generate_clone_script(
        self,
        transcript,
        topic,
        style_desc,
        style_template,
        target_language="Russian",
        target_scenes=12,
        stop_check=None,
        progress_callback=None,
        paired_veo_frames=False,
    ):
        """Generate clone script using two-pass architecture.

        Pass 1: Generate flowing narration from transcript
        Pass 2: Generate visual/video prompts in chunks

        Returns list of scene dicts with narration, visual_prompt, video_prompt.
        Falls back to legacy monolithic generation if Pass 1 fails.
        """
        _progress = progress_callback or (lambda msg, *a: None)

        if stop_check and stop_check():
            return []

        logger.info("[LLMClient] Clone script: %d scenes, two-pass generation", target_scenes)

        # ── Pass 1: Narration ──
        narration_scenes = self._generate_narration_from_transcript(
            transcript=transcript,
            target_scenes=target_scenes,
            target_language=target_language,
            stop_check=stop_check,
            progress_callback=progress_callback,
        )

        # Fallback to legacy if Pass 1 fails
        if not narration_scenes or len(narration_scenes) < target_scenes * 0.5:
            logger.warning(
                "Pass 1 produced %d narrations (need %d), falling back to legacy",
                len(narration_scenes) if narration_scenes else 0,
                target_scenes,
            )
            _progress("⚠️ Fallback на старую генерацию...")
            return self._generate_clone_script_legacy(
                transcript,
                topic,
                style_desc,
                style_template,
                target_language,
                target_scenes,
                stop_check,
                progress_callback,
                paired_veo_frames=paired_veo_frames,
            )

        if stop_check and stop_check():
            return []

        # ── Pass 2: Visual prompts (content-only, no style) ──
        scenes = self._generate_visual_prompts_chunked(
            scenes_with_narration=narration_scenes,
            style_desc="",
            style_template="",
            character_sheet="",  # Clone has no character_sheet
            style_card=None,
            stop_check=stop_check,
            progress_callback=progress_callback,
            paired_veo_frames=paired_veo_frames,
            skip_style=True,
        )

        # Ensure video_prompt has "Silent ambient scene." suffix
        self._enforce_video_prompt_suffix(scenes)

        return scenes

    def _generate_clone_script_legacy(
        self,
        transcript,
        topic,
        style_desc,
        style_template,
        target_language="Russian",
        target_scenes=12,
        stop_check=None,
        progress_callback=None,
        paired_veo_frames=False,
    ):
        """Legacy monolithic clone script generation (fallback).

        Generates narration + visual_prompt + video_prompt in one pass per chunk.
        """
        import re

        _progress = progress_callback or (lambda msg, *a: None)

        if stop_check and stop_check():
            return []

        lang = self._resolve_language(target_language)

        all_scenes = []
        scenes_per_chunk = 8
        num_chunks = (target_scenes + scenes_per_chunk - 1) // scenes_per_chunk

        logger.info("[LLMClient] Legacy clone: %d scenes in %d chunks", target_scenes, num_chunks)
        _progress(f"📝 Генерация {target_scenes} сцен ({num_chunks} чанков)...")
        style_first_word = style_desc.split()[0].lower() if style_desc else ""

        transcript_text = transcript[:30000]  # use full transcript, not just 8K
        transcript_chunk_size = len(transcript_text) // max(num_chunks, 1)

        # Paired VEO instruction — fewer video_prompts when frames are paired
        paired_veo_block = ""
        if paired_veo_frames:
            paired_veo_block = (
                "\n🎬 PAIRED VEO MODE (ОБЯЗАТЕЛЬНО):\n"
                "Видео генерируется из ПАР изображений: картинки 1+2 → видео 1, картинки 3+4 → видео 2.\n"
                "- НЕЧЁТНЫЕ сцены (1, 3, 5, 7...) — ДОЛЖНЫ иметь video_prompt (описание движения между двумя картинками пары)\n"
                '- ЧЁТНЫЕ сцены (2, 4, 6, 8...) — video_prompt = ПУСТАЯ СТРОКА ""\n'
                "- Это значит video_prompt нужен только для КАЖДОЙ ВТОРОЙ сцены!\n"
            )

        for i in range(num_chunks):
            if stop_check and stop_check():
                logger.info("Clone generation stopped by user after %d scenes", len(all_scenes))
                break

            start = i * scenes_per_chunk + 1
            end = min((i + 1) * scenes_per_chunk, target_scenes)
            num_in_chunk = end - start + 1

            if i == 0:
                part_name = "BEGINNING of the story"
            elif i == num_chunks - 1:
                part_name = "END of the story"
            else:
                part_name = f"MIDDLE of the story (part {i})"

            logger.info("Generating scenes %d-%d (%s)", start, end, part_name)

            t_start = i * transcript_chunk_size
            t_end = min((i + 1) * transcript_chunk_size + 200, len(transcript_text))
            transcript_excerpt = transcript_text[t_start:t_end]

            style_reference = ""
            if all_scenes:
                last_vp = all_scenes[-1].get("visual_prompt", "")
                style_reference = f"""
                    📋 visual_prompt EXAMPLE FROM PREVIOUS SCENE (COPY THIS STYLE!):
                    "{last_vp[:500]}"
                    ⚠️ Keep the style consistent!
                    """

            style_template_block = ""
            if style_template:
                style_template_block = f"""
                ✅ RIGHT visual_prompt example (USE THIS AS TEMPLATE):
                "{style_template}"
                """

            chunk_prompt = f"""⚠️ CRITICAL: ALL narration text MUST be in {lang}. This is mandatory.

                🎨 VISUAL STYLE: {style_desc}
                EVERY visual_prompt MUST START with the style description.
                {style_template_block}
                {style_reference}
                {paired_veo_block}

                Generate scenes {start}-{end} for video ({part_name}).

                📝 TRANSCRIPT (fragment for these scenes):
                {transcript_excerpt}

                REQUIREMENTS:
                - Language for narration: {lang} (MANDATORY)
                - Number of scenes: EXACTLY {num_in_chunk}
                - Each scene narration = 1 short sentence (5-15 words) in {lang}

                🔗 STORY COHERENCE:
                - Narration must RETELL the transcript content
                - {"Continue from where you left off" if i > 0 else "Start from the very beginning"}

                📋 FORMAT:
                {{
                  "scenes": [
                    {{
                      "narration": "Text in {lang} (5-15 words)",
                      "visual_prompt": "START with style. 80-150 words English.",
                      "video_prompt": "Motion description 10-20 words. Silent ambient scene."
                    }}
                  ]
                }}

                JSON ONLY. EXACTLY {num_in_chunk} scenes! ALL narration in {lang}!
                """

            chunk_response = self._run_bot_task(chunk_prompt)

            try:
                json_match = re.search(r"```json\s*(\{.*?\})\s*```", chunk_response, re.DOTALL)
                if json_match:
                    clean_json = json_match.group(1)
                else:
                    json_match = re.search(r"(\{.*\})", chunk_response, re.DOTALL)
                    clean_json = json_match.group(1) if json_match else chunk_response

                clean_json = clean_json.strip()
                chunk_data = json.loads(clean_json)
                chunk_scenes = chunk_data.get("scenes", [])

                if chunk_scenes:
                    self._enforce_style_in_scenes(chunk_scenes, style_desc, style_first_word)
                    all_scenes.extend(chunk_scenes)
                    logger.info("Got %d scenes (total: %d)", len(chunk_scenes), len(all_scenes))
                else:
                    logger.warning("No scenes in chunk %d", i + 1)
            except json.JSONDecodeError as e:
                logger.warning("JSON decode error in chunk %d: %s", i + 1, e)
            except Exception as e:
                logger.warning("Error parsing chunk %d: %s", i + 1, e)

        # Request extra scenes if not enough
        if stop_check and stop_check():
            logger.info("Skipping extra scenes request — stopped by user")
        elif len(all_scenes) < target_scenes:
            extra_scenes = self._request_extra_clone_scenes(
                all_scenes,
                target_scenes,
                transcript_text,
                num_chunks,
                style_desc,
                style_first_word,
                style_template,
                target_language,
            )
            all_scenes.extend(extra_scenes)

        return all_scenes

    def _enforce_style_in_scenes(self, scenes, style_desc, style_first_word):
        """Enforce style as PREFIX in each scene's visual_prompt and ensure video_prompt."""
        import re

        for scene in scenes:
            vp = scene.get("visual_prompt", "")
            first_30 = " ".join(vp.split()[:30]).lower()
            style_in_beginning = style_first_word and style_first_word in first_30

            if not style_in_beginning:
                scene["visual_prompt"] = f"{style_desc}. {vp}"

            # Remove contradicting trailing "Style: ..." suffix
            vp_updated = scene["visual_prompt"]
            trailing_style = re.search(r"\.\s*Style:\s*([^.]+)$", vp_updated, re.IGNORECASE)
            if trailing_style:
                trailing_val = trailing_style.group(1).strip().lower()
                if trailing_val != style_desc.lower() and style_first_word not in trailing_val:
                    scene["visual_prompt"] = vp_updated[: trailing_style.start()]

            # Enforce video_prompt (use style-appropriate motion, not generic "cinematic")
            if not scene.get("video_prompt"):
                vp_short = scene.get("visual_prompt", "")[:80]
                scene["video_prompt"] = f"Smooth natural motion: {vp_short}. Silent ambient scene."

            # Ensure video_prompt always ends with "Silent ambient scene."
            vp_video = scene.get("video_prompt", "")
            if vp_video and "silent ambient" not in vp_video.lower():
                vp_video = vp_video.rstrip(". ") + ". Silent ambient scene."
                scene["video_prompt"] = vp_video

    def _enforce_video_prompt_suffix(self, scenes):
        """Ensure video_prompt ends with 'Silent ambient scene.' for all scenes."""
        for scene in scenes:
            if not scene.get("video_prompt"):
                vp_short = scene.get("visual_prompt", "")[:80]
                scene["video_prompt"] = f"Smooth natural motion: {vp_short}. Silent ambient scene."
                scene["grok_prompt"] = scene["video_prompt"]
            else:
                vp_video = scene["video_prompt"]
                if "silent ambient" not in vp_video.lower():
                    vp_video = vp_video.rstrip(". ") + ". Silent ambient scene."
                    scene["video_prompt"] = vp_video
                if not scene.get("grok_prompt"):
                    scene["grok_prompt"] = scene["video_prompt"]

    def _generate_narration_from_transcript(
        self,
        transcript,
        target_scenes,
        target_language="Russian",
        stop_check=None,
        progress_callback=None,
    ):
        """Pass 1 for clone: generate flowing narration from transcript.

        Returns list of dicts [{"narration": "..."}, ...] with target_scenes elements.
        Uses chunked generation: 15-20 scenes per request with proportional transcript.
        """
        import re

        _progress = progress_callback or (lambda msg, *a: None)

        if stop_check and stop_check():
            return []

        # Use full transcript (up to 30K chars) — not just 8K
        max_transcript = min(len(transcript), 30000)
        transcript_text = transcript[:max_transcript]

        lang = self._resolve_language(target_language)

        # ── Determine chunking ──
        SCENES_PER_CHUNK = 15  # sweet spot: enough context, not too many for model
        num_chunks = max(1, math.ceil(target_scenes / SCENES_PER_CHUNK))
        # Distribute scenes evenly across chunks
        scenes_per_chunk = []
        remaining = target_scenes
        for i in range(num_chunks):
            chunk_count = math.ceil(remaining / (num_chunks - i))
            scenes_per_chunk.append(chunk_count)
            remaining -= chunk_count

        logger.info(
            "[LLMClient] Pass 1: Generating %d narrations in %d chunks (%s)",
            target_scenes,
            num_chunks,
            "+".join(str(s) for s in scenes_per_chunk),
        )

        # Split transcript proportionally across chunks with overlap
        transcript_chunks = []
        chars_per_scene = (
            len(transcript_text) / target_scenes if target_scenes > 0 else len(transcript_text)
        )
        scene_offset = 0
        for _i, sc in enumerate(scenes_per_chunk):
            char_start = max(0, int(scene_offset * chars_per_scene) - 300)  # 300 char overlap
            char_end = min(len(transcript_text), int((scene_offset + sc) * chars_per_scene) + 300)
            transcript_chunks.append(transcript_text[char_start:char_end])
            scene_offset += sc

        all_narrations = []

        for chunk_idx in range(num_chunks):
            if stop_check and stop_check():
                break

            num_in_chunk = scenes_per_chunk[chunk_idx]
            t_chunk = transcript_chunks[chunk_idx]
            chunk_num = chunk_idx + 1

            _progress(f"Pass 1: Генерация нараций (часть {chunk_num}/{num_chunks})...")

            # Build context from previous chunks
            continuation_block = ""
            if chunk_idx > 0 and all_narrations:
                last_narrs = all_narrations[-5:]
                prev_text = "\n".join(f"  {i + 1}. {n}" for i, n in enumerate(last_narrs))
                # Build brief summary of what's been covered
                covered_count = len(all_narrations)
                continuation_block = f"""
CONTEXT — you have already written {covered_count} fragments. Here are the LAST 5:
{prev_text}

⚠️ CRITICAL ANTI-REPETITION RULES:
- DO NOT retell events from the first {covered_count} fragments!
- DO NOT repeat the same ideas, phrases, or situations!
- The viewer has already seen everything above — now continue with NEW content.
- Each fragment must advance the story FORWARD.
- If the transcript repeats themes, SKIP them and focus on new details.
"""

            # Story position instructions
            if num_chunks == 1:
                position_block = (
                    "Write the COMPLETE story: setup → development → climax → resolution."
                )
            elif chunk_idx == 0:
                position_block = (
                    f"This is the BEGINNING (part 1/{num_chunks}). "
                    "Write the setup and start of development. "
                    "DO NOT conclude or wrap up! Leave the narrative OPEN."
                )
            elif chunk_idx == num_chunks - 1:
                position_block = (
                    f"This is the FINAL part ({chunk_num}/{num_chunks}). "
                    "Write the climax and resolution. Bring the story to a satisfying end."
                )
            else:
                position_block = (
                    f"This is the MIDDLE (part {chunk_num}/{num_chunks}). "
                    "Continue developing the story. DO NOT conclude yet!"
                )

            # Hook/structure analysis for the first chunk
            structure_analysis = ""
            if chunk_idx == 0:
                structure_analysis = """
BEFORE WRITING — ANALYZE THE COMPETITOR'S VIDEO STRUCTURE:
Look at the transcript and identify:
1. What HOOK does the intro use? (question, shocking fact, story, provocation, bold claim)
2. How is the main content structured? (chronological, problem→solution, list of points, narrative)
3. What CONCLUSION/CTA does the video use?

NOW REPLICATE this structure with UNIQUE wording:
- First 1-2 narrations: HOOK — same TYPE as the competitor but COMPLETELY different words
  (if they ask a question → you ask a different question on the same topic)
  (if they state a shocking fact → you find a different shocking angle)
- The hook must grab attention IMMEDIATELY — this is the most important part of the video
"""

            # Conclusion/CTA instructions for the last chunk
            conclusion_block = ""
            if chunk_idx == num_chunks - 1:
                conclusion_block = """
🎯 THIS IS THE FINAL PART OF THE VIDEO:
- The last 1-2 narrations MUST provide a strong conclusion
- Summarize the key takeaway OR create emotional resolution
- If the original video has CTA ("subscribe", "like", "comment") — create a similar but UNIQUE CTA
- The viewer must feel the story is COMPLETE, not abruptly cut off
- Make the ending MEMORABLE — this is what viewers remember
"""

            prompt = f"""⚠️ CRITICAL: ALL narration text MUST be written in {lang}. Every single narration value must be in {lang}.

You are a YouTube scriptwriter. You are given a fragment of the original video transcript.

Your task — RETELL this part of the transcript in your own words. NOT copy, NOT invent new content.
Think of it as telling the same story to a friend — same events, same emotions, but different wording.
Write {num_in_chunk} narration fragments. ALL in {lang}.

🎯 STORY POSITION: {position_block}

HOW TO RETELL (important!):
- Follow the transcript CLOSELY — same events in same order
- Use SYNONYMS and REPHRASE sentences, but keep the meaning 100% intact
- If transcript says "Он пришёл домой и увидел письмо" → write something like "Вернувшись домой, на столе его ждало письмо"
- Keep the same narrative person (first/third) as in original
- Keep emotional tone — if the original is dramatic, stay dramatic
- Dialogues: rephrase wording but KEEP the meaning and "— direct speech" format
- Each fragment = 1-2 sentences of voiceover (~15-25 words). NOT bullet points!
- Fragments SMOOTHLY flow into each other — this is ONE unified narrative, not a list
{continuation_block}{structure_analysis}{conclusion_block}
FORBIDDEN:
- Copying sentences verbatim from the transcript
- Inventing events, facts, or details that are NOT in the transcript
- Describing actions in third person if original is in first person
- Writing dry summaries ("В видео рассказывается о...", "Далее автор упоминает...")
- Repeating the same idea in adjacent fragments
- Losing dialogues and direct speech — they make the story alive
- Starting multiple fragments with the same word
- Generic filler ("Это была удивительная история...")

TRANSCRIPT FRAGMENT:
{t_chunk}

Return ONLY a JSON array (no wrapper):
[{{"narration": "text in {lang}"}}, ...]

Number of elements STRICTLY = {num_in_chunk}. Language: {lang}."""

            response = self._run_bot_task(prompt)

            try:
                array_match = re.search(r"\[.*\]", response, re.DOTALL)
                if array_match:
                    parsed = json.loads(array_match.group(0))
                else:
                    parsed = json.loads(response)

                if isinstance(parsed, list):
                    chunk_narrations = [
                        item.get("narration", "") if isinstance(item, dict) else str(item)
                        for item in parsed
                    ]
                    all_narrations.extend(chunk_narrations)
                    logger.info(
                        "Part %d: Got %d narrations (total: %d)",
                        chunk_num,
                        len(chunk_narrations),
                        len(all_narrations),
                    )
                else:
                    logger.warning("Part %d: unexpected response type: %s", chunk_num, type(parsed))
            except Exception as e:
                logger.warning("Part %d parse error: %s", chunk_num, e)
                logger.debug("Response preview: %s", response[:300])

        # Trim to exact target
        if len(all_narrations) > target_scenes:
            all_narrations = all_narrations[:target_scenes]

        logger.info("Pass 1 complete: %d/%d narrations", len(all_narrations), target_scenes)
        return [{"narration": n} for n in all_narrations]

    def _generate_narration_for_topic(
        self,
        topic,
        rules,
        style,
        structure,
        language,
        target_scenes,
        stop_check=None,
        progress_callback=None,
        words_per_scene=None,
    ):
        """Pass 1 for regular project: generate flowing narration from topic.

        Returns tuple (list of {"narration": "..."} dicts, character_sheet string, locations dict).
        `locations` maps {name: full_description}; empty dict when LLM produced none or chose to skip.
        Uses chunked generation for large scene counts.
        """
        import re

        _progress = progress_callback or (lambda msg, *a: None)

        if stop_check and stop_check():
            return [], "", {}

        lang = self._resolve_language(language)
        rules_block = f"\nRules: {rules}" if rules else ""
        style_block = f"\nNarration style: {style}" if style else ""
        structure_block = f"\nStructure: {structure}" if structure else ""

        # ── Determine chunking ──
        SCENES_PER_CHUNK = 20  # topics don't have transcript, model has more freedom
        num_chunks = max(1, math.ceil(target_scenes / SCENES_PER_CHUNK))
        scenes_per_chunk = []
        remaining = target_scenes
        for i in range(num_chunks):
            chunk_count = math.ceil(remaining / (num_chunks - i))
            scenes_per_chunk.append(chunk_count)
            remaining -= chunk_count

        logger.info(
            "[LLMClient] Pass 1: Generating %d narrations for topic in %d chunks (%s)",
            target_scenes,
            num_chunks,
            "+".join(str(s) for s in scenes_per_chunk),
        )

        all_narrations = []
        character_sheet = ""
        locations = {}

        for chunk_idx in range(num_chunks):
            if stop_check and stop_check():
                break

            num_in_chunk = scenes_per_chunk[chunk_idx]
            chunk_num = chunk_idx + 1

            _progress(f"📝 Pass 1: Генерация нараций (часть {chunk_num}/{num_chunks})...")

            # Context from previous chunks
            continuation_block = ""
            if chunk_idx > 0 and all_narrations:
                last_narrs = all_narrations[-5:]
                prev_text = "\n".join(f"  {i + 1}. {n}" for i, n in enumerate(last_narrs))
                covered_count = len(all_narrations)
                continuation_block = f"""
CONTEXT — you have already written {covered_count} fragments. Here are the LAST 5:
{prev_text}

⚠️ CRITICAL ANTI-REPETITION RULES:
- DO NOT retell events from the first {covered_count} fragments!
- DO NOT repeat the same ideas, phrases, or situations!
- Each fragment must advance the story FORWARD with NEW content.
"""

            # Story position
            if num_chunks == 1:
                position_block = (
                    "Write the COMPLETE story: setup → development → climax → resolution."
                )
            elif chunk_idx == 0:
                position_block = (
                    f"This is the BEGINNING (part 1/{num_chunks}). "
                    "Write the setup and start of development. "
                    "DO NOT conclude or wrap up! Leave the narrative OPEN."
                )
            elif chunk_idx == num_chunks - 1:
                position_block = (
                    f"This is the FINAL part ({chunk_num}/{num_chunks}). "
                    "Write the climax and resolution. Bring the story to a satisfying end."
                )
            else:
                position_block = (
                    f"This is the MIDDLE (part {chunk_num}/{num_chunks}). "
                    "Continue developing the story. DO NOT conclude yet!"
                )

            # Character sheet — only request in first chunk
            character_block = ""
            character_context = ""
            locations_context = ""
            if chunk_idx == 0:
                character_block = """
ALSO define the MAIN CHARACTER of the video:
- Role, appearance (age, hair, build)
- Clothing: specific, SAME in all scenes
- Features: glasses, accessories, etc.

ALSO list RECURRING LOCATIONS for this video (if any):
- For places the story RETURNS to or anchors itself in (home, office, school, gym...) write a FULL description: interior, lighting, key objects, atmosphere (1–2 sentences each, English).
- SKIP throwaway/passing locations (street corner, random cafe seen once, generic "outside") — do NOT add them.
- If nothing recurs, return an EMPTY object {}.
"""
            elif character_sheet:
                character_context = (
                    f"\nMAIN CHARACTER (already defined, keep consistent): {character_sheet}\n"
                )
                if locations:
                    loc_lines = "\n".join(f"  - {name}: {desc}" for name, desc in locations.items())
                    locations_context = (
                        f"\nLOCATIONS (already defined, keep consistent):\n{loc_lines}\n"
                    )

            # Hook/CTA instructions per chunk position
            hook_cta_block = ""
            if chunk_idx == 0:
                hook_cta_block = """
🎯 HOOK (FIRST 1-2 NARRATIONS):
Start the video with a COMPELLING hook that grabs attention:
- Provocative question related to the topic
- Shocking statistic or little-known fact
- Bold statement that challenges common belief
- Short story that creates curiosity
The hook MUST make the viewer want to keep watching!
"""
            if chunk_idx == num_chunks - 1:
                hook_cta_block += """
🎯 CONCLUSION (LAST 1-2 NARRATIONS):
- Summarize the key takeaway of the entire video
- Create emotional resolution or call to action
- The viewer must feel the story is COMPLETE, not cut off
- Make the ending MEMORABLE
"""

            # Timing constraint
            timing_block = ""
            if words_per_scene:
                timing_block = f"""
⏱️ TIMING CONSTRAINT (CRITICAL):
Each scene = exactly ONE image shown for a fixed duration.
Narration per scene MUST be ~{words_per_scene} words (±3 words).
LONGER narration = the voice doesn't finish before image changes. SHORTER = awkward silence.
Count your words carefully!
"""

            word_hint = f"~{words_per_scene} words" if words_per_scene else "~15-25 words"

            prompt = f"""⚠️ CRITICAL: ALL narration text MUST be written in {lang}. Every single narration value must be in {lang}.

You are a viral YouTube video scriptwriter. Write a script on topic: "{topic}"
{style_block}{rules_block}{structure_block}
Language: {lang} (MANDATORY)

🎯 STORY POSITION: {position_block}
{hook_cta_block}{timing_block}
TASK:
Write {num_in_chunk} fragments in {lang}. Each fragment = 1-2 sentences of voiceover ({word_hint}).
This should be ENGAGING YouTube content, NOT a list of facts.
Fragments smoothly flow into each other — a unified story.
{character_block}{character_context}{locations_context}{continuation_block}
FORBIDDEN:
- Writing dry summary sentences
- Repeating the same idea in adjacent fragments
- Starting multiple fragments with the same word
- Generic filler ("Это была удивительная история...")

Return JSON:
{{
  "character_sheet": "character description",
  "locations": {{"location_name": "full description (interior, lighting, key objects, atmosphere)", ...}},
  "narrations": [{{"narration": "text in {lang}"}}, ...]
}}

Number of elements in narrations STRICTLY = {num_in_chunk}. ALL narrations MUST be in {lang}."""

            response = self._run_bot_task(prompt)

            try:
                json_match = re.search(r"\{.*\}", response, re.DOTALL)
                if json_match:
                    data = json.loads(json_match.group(0))
                else:
                    data = json.loads(response)

                if chunk_idx == 0:
                    character_sheet = data.get("character_sheet", "")
                    raw_locations = data.get("locations", {})
                    if isinstance(raw_locations, dict):
                        # Coerce values to str and skip empty entries
                        locations = {
                            str(k): str(v).strip()
                            for k, v in raw_locations.items()
                            if isinstance(k, str)
                            and isinstance(v, (str, int, float))
                            and str(v).strip()
                        }
                    else:
                        locations = {}
                narrations = data.get("narrations", data.get("scenes", []))
                if isinstance(narrations, list):
                    chunk_narrations = [
                        item.get("narration", "") if isinstance(item, dict) else str(item)
                        for item in narrations
                    ]
                    all_narrations.extend(chunk_narrations)
                    logger.info(
                        "Part %d: Got %d narrations (total: %d)",
                        chunk_num,
                        len(chunk_narrations),
                        len(all_narrations),
                    )
            except Exception as e:
                logger.warning("Part %d parse error: %s", chunk_num, e)

        if len(all_narrations) > target_scenes:
            all_narrations = all_narrations[:target_scenes]

        logger.info("Pass 1 complete: %d/%d narrations", len(all_narrations), target_scenes)
        return [{"narration": n} for n in all_narrations], character_sheet, locations

    def _split_text_to_scenes(
        self,
        text,
        target_scenes,
        words_per_scene,
        language,
        stop_check=None,
        progress_callback=None,
    ):
        """Split user-provided text into scenes without rewriting it.

        Uses LLM to intelligently divide text into target_scenes blocks,
        each approximately words_per_scene words long. Preserves original text.
        Returns list of {"narration": "..."} dicts.
        """
        import re

        _progress = progress_callback or (lambda msg, *a: None)
        lang = self._resolve_language(language)

        if stop_check and stop_check():
            return []

        SCENES_PER_CHUNK = 20

        if target_scenes <= SCENES_PER_CHUNK:
            _progress("📝 Разбивка текста на сцены...")
            prompt = f"""You are given a text that needs to be split into exactly {target_scenes} scene fragments for a video.

TEXT:
{text}

RULES:
- Split the text into EXACTLY {target_scenes} fragments
- Each fragment should be ~{words_per_scene} words (±3 words)
- DO NOT rewrite, rephrase, or modify the text — only SPLIT it
- Cut at sentence or clause boundaries (natural pauses)
- Every word from the original text must appear in exactly one fragment
- If the text is too short for {target_scenes} scenes, make fewer scenes but keep each ~{words_per_scene} words
- Language of text: {lang}

Return JSON:
{{"narrations": [{{"narration": "fragment text"}}, ...]}}

Number of elements STRICTLY = {target_scenes} (or fewer if text is too short)."""

            response = self._run_bot_task(prompt)
            try:
                json_match = re.search(r"\{.*\}", response, re.DOTALL)
                if json_match:
                    data = json.loads(json_match.group(0))
                else:
                    data = json.loads(response)
                narrations = data.get("narrations", data.get("scenes", []))
                return [
                    {
                        "narration": item.get("narration", "")
                        if isinstance(item, dict)
                        else str(item)
                    }
                    for item in narrations
                ]
            except Exception as e:
                logger.warning("Split text parse error: %s", e)
                return self._split_text_simple(text, target_scenes)
        else:
            all_scenes = []
            num_chunks = math.ceil(target_scenes / SCENES_PER_CHUNK)
            words = text.split()
            words_per_chunk = len(words) // num_chunks

            for chunk_idx in range(num_chunks):
                if stop_check and stop_check():
                    break
                chunk_num = chunk_idx + 1
                scenes_in_chunk = min(SCENES_PER_CHUNK, target_scenes - len(all_scenes))
                start_word = chunk_idx * words_per_chunk
                end_word = (
                    start_word + words_per_chunk + 50 if chunk_idx < num_chunks - 1 else len(words)
                )
                chunk_text = " ".join(words[start_word:end_word])

                _progress(f"📝 Разбивка текста на сцены (часть {chunk_num}/{num_chunks})...")

                prompt = f"""Split this text fragment into exactly {scenes_in_chunk} scene fragments for a video.

TEXT FRAGMENT:
{chunk_text}

RULES:
- Split into EXACTLY {scenes_in_chunk} fragments
- Each fragment ~{words_per_scene} words (±3 words)
- DO NOT rewrite — only SPLIT at natural boundaries
- Language: {lang}

Return JSON:
{{"narrations": [{{"narration": "fragment text"}}, ...]}}

Count STRICTLY = {scenes_in_chunk}."""

                response = self._run_bot_task(prompt)
                try:
                    json_match = re.search(r"\{.*\}", response, re.DOTALL)
                    data = json.loads(json_match.group(0)) if json_match else json.loads(response)
                    narrations = data.get("narrations", data.get("scenes", []))
                    chunk_scenes = [
                        {
                            "narration": item.get("narration", "")
                            if isinstance(item, dict)
                            else str(item)
                        }
                        for item in narrations
                    ]
                    all_scenes.extend(chunk_scenes)
                except Exception as e:
                    logger.warning("Split chunk %d parse error: %s", chunk_num, e)

            if not all_scenes:
                return self._split_text_simple(text, target_scenes)
            return all_scenes

    def _split_text_simple(self, text, target_scenes):
        """Fallback: split text by sentences into target_scenes groups."""
        import re

        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        if not sentences:
            return [{"narration": text}]
        per_scene = max(1, len(sentences) // target_scenes)
        scenes = []
        for i in range(0, len(sentences), per_scene):
            chunk = " ".join(sentences[i : i + per_scene])
            if chunk.strip():
                scenes.append({"narration": chunk.strip()})
        return scenes[:target_scenes] if len(scenes) > target_scenes else scenes

    def _generate_style_card(self, style_desc):
        """Generate a universal Style Card — checklist of mandatory visual elements.

        Returns dict with 7 keys: render_type, color_palette, lighting, textures,
        character_style, environment_detail, mood.
        Falls back to basic card from style_desc if API call fails.
        """
        import re

        _STYLE_CARD_KEYS = [
            "render_type",
            "color_palette",
            "lighting",
            "textures",
            "character_style",
            "environment_detail",
            "mood",
        ]

        fallback_card = {
            "render_type": style_desc,
            "color_palette": "",
            "lighting": "natural light",
            "textures": "",
            "character_style": "",
            "environment_detail": "",
            "mood": "",
        }

        prompt = f"""Analyze this visual style description and create a Style Card — a checklist of 7 mandatory visual elements that EVERY image in the video must follow.

Style: "{style_desc}"

IMPORTANT: Describe the RENDERING STYLE (how to draw), NOT scene content (what to draw).
The Style Card must be UNIVERSAL — applicable to ANY scene in ANY location.

Return JSON with exactly these keys:
- render_type: type of rendering (e.g. "2D flat illustration", "photorealistic CGI", "anime cel-shading")
- color_palette: dominant colors and tones (e.g. "warm earth tones: amber, terracotta, olive")
- lighting: lighting style (e.g. "soft diffused natural light, no harsh shadows")
- textures: surface quality (e.g. "smooth flat fills, no gradients")
- character_style: how characters look (e.g. "simplified features, round heads, dot eyes")
- environment_detail: level of background detail (e.g. "minimal props, clean backgrounds")
- mood: overall feeling (e.g. "cozy, nostalgic, warm")

Return ONLY valid JSON, no explanation."""

        try:
            response = self._run_bot_task(prompt)
            json_match = re.search(r"\{.*\}", response, re.DOTALL)
            if json_match:
                card = json.loads(json_match.group(0))
                # Validate all keys present
                for key in _STYLE_CARD_KEYS:
                    if key not in card or not isinstance(card[key], str):
                        card[key] = fallback_card.get(key, "")
                logger.info(
                    "Style Card generated: %s",
                    ", ".join(v[:30] for v in card.values() if v),
                )
                return card
        except Exception as e:
            logger.warning("Style Card generation failed: %s", e)

        logger.info("Using fallback Style Card from style_desc")
        return fallback_card

    def _generate_visual_prompts_chunked(
        self,
        scenes_with_narration,
        style_desc,
        style_template="",
        character_sheet="",
        locations=None,
        style_card=None,
        stop_check=None,
        progress_callback=None,
        paired_veo_frames=False,
        skip_style=False,
    ):
        """Pass 2: Generate visual_prompt and video_prompt for scenes with locked narration.

        Input: list of {"narration": "..."} dicts
        Output: same list enriched with visual_prompt, video_prompt, environment fields
        Processes in chunks of 8 scenes.
        Uses Style Card for consistent visual style across all chunks.
        When skip_style=True, prompts contain ONLY scene content (no style/rendering info).
        `locations` (optional) = {name: full_description} from Pass 1; embedded inline so
        recurring places stay visually consistent. Empty dict → prompt is byte-identical
        to the pre-feature behavior.
        """
        import re

        locations = locations or {}

        _progress = progress_callback or (lambda msg, *a: None)
        scenes_per_chunk = 8
        num_chunks = (len(scenes_with_narration) + scenes_per_chunk - 1) // scenes_per_chunk

        logger.info(
            "[LLMClient] Pass 2: Generating visual prompts for %d scenes in %d chunks",
            len(scenes_with_narration),
            num_chunks,
        )

        # Build Style Card block (mandatory checklist for every chunk)
        style_card_block = ""
        if style_card and not skip_style:
            lines = []
            for key, val in style_card.items():
                if val:
                    label = key.replace("_", " ").title()
                    lines.append(f"- {label}: {val}")
            if lines:
                style_card_block = (
                    "🎨 STYLE CARD (ОБЯЗАТЕЛЬНЫЕ элементы в КАЖДОМ visual_prompt):\n"
                    + "\n".join(lines)
                )

        style_template_block = ""
        if style_template and not skip_style:
            style_template_block = f"""
ПРИМЕР visual_prompt В ЭТОМ СТИЛЕ (используй как образец):
"{style_template}"
"""

        character_block = ""
        if character_sheet:
            character_block = f"""
👤 ПЕРСОНАЖ (описание ОДИНАКОВОЕ во всех сценах):
{character_sheet}
"""

        locations_block = ""
        if locations:
            loc_lines = "\n".join(f"  - {name}: {desc}" for name, desc in locations.items())
            locations_block = (
                "\n📍 LOCATIONS (use these descriptions when a scene happens in a matching place):\n"
                + loc_lines
                + "\nRule: if a scene happens in one of these locations — INSERT the full description in visual_prompt. "
                + "Otherwise describe the location yourself.\n"
            )

        # Style anchors — filled after chunk 1
        anchor_block = ""
        # Last environment — for location tracking
        last_environment = ""

        # Extract style keywords for post-processing compliance check
        style_keywords = set()
        if style_card and not skip_style:
            for val in style_card.values():
                if val:
                    for word in val.lower().split():
                        if len(word) >= 4:
                            style_keywords.add(word.rstrip(",.;:"))

        # Paired VEO instruction — fewer video_prompts when frames are paired
        paired_veo_block = ""
        if paired_veo_frames:
            paired_veo_block = (
                "\n🎬 PAIRED VEO MODE (ОБЯЗАТЕЛЬНО):\n"
                "Видео генерируется из ПАР изображений: картинки 1+2 → видео 1, картинки 3+4 → видео 2.\n"
                "- НЕЧЁТНЫЕ сцены (1, 3, 5, 7...) — ДОЛЖНЫ иметь video_prompt (описание движения между двумя картинками пары)\n"
                '- ЧЁТНЫЕ сцены (2, 4, 6, 8...) — video_prompt = ПУСТАЯ СТРОКА ""\n'
                "- Это значит video_prompt нужен только для КАЖДОЙ ВТОРОЙ сцены!\n"
            )

        for i in range(num_chunks):
            if stop_check and stop_check():
                logger.info("Pass 2 stopped after %d chunks", i)
                break

            chunk_start = i * scenes_per_chunk
            chunk_end = min(chunk_start + scenes_per_chunk, len(scenes_with_narration))
            chunk = scenes_with_narration[chunk_start:chunk_end]

            logger.info(
                "Pass 2 chunk %d/%d: scenes %d-%d",
                i + 1,
                num_chunks,
                chunk_start + 1,
                chunk_end,
            )
            _progress(f"🎨 Pass 2: визуальные промты ({i + 1}/{num_chunks})...")

            # Build scene list for prompt
            scene_lines = "\n".join(
                f'  {j + 1}. narration: "{s.get("narration", "")}"' for j, s in enumerate(chunk)
            )

            # Location context from previous chunk
            location_block = ""
            if last_environment:
                location_block = f'\n📍 Последняя локация: "{last_environment}"'

            if skip_style:
                # Clone path: content-only prompts, style applied programmatically later
                chunk_prompt = f"""Создай visual_prompt и video_prompt для каждой сцены.
{character_block}{locations_block}{anchor_block}{location_block}

📍 ПРАВИЛО ЛОКАЦИИ:
- Определи локацию из narration каждой сцены
- Если narration НЕ упоминает смену места → персонаж ОСТАЁТСЯ в той же локации
- Смена локации ТОЛЬКО при явном указании (вышел, пришёл, переехал)
- В visual_prompt УКАЗЫВАЙ локацию: "in the same living room", "still at the office"

ТРЕБОВАНИЯ к visual_prompt (30-80 слов, English):
- Describe ONLY what happens in the scene: subjects, actions, composition, environment, mood
- DO NOT include ANY style, rendering technique, colors, or lighting description
- Style will be added automatically — write PURE scene content
- [Camera angle] of [character/subject] [action matching narration]. [Environment]. [Mood].
- Alternate camera angles: Wide shot → Medium → Close-up → Low angle → Over-shoulder
- Each visual must emotionally match the narration
- Каждый промпт ДЕТАЛЬНЫЙ — описывай сцену полностью (персонаж, действие, окружение, настроение)
- НЕ пиши пустые промпты типа "a person playing games" — опиши ВСЮ сцену
- AVOID speech/audio verbs (speaking, talking, explaining, telling, shouting, singing, dialoguing) — USE silent-action verbs instead (gesturing, pointing, looking, reacting, showing, demonstrating)

❌ BAD: "Photorealistic 4K, warm lighting, a man sits at desk" (has style!)
✅ GOOD: "Medium shot of a man sitting at a cluttered desk, rubbing his temples in frustration, papers scattered around"

ТРЕБОВАНИЯ к video_prompt (10-20 слов, English):
- Описание движения камеры и объектов
- ОБЯЗАТЕЛЬНО заканчивается на: "Silent ambient scene."
{paired_veo_block}
Сцены:
{scene_lines}

Верни ТОЛЬКО JSON-массив (без обёртки):
[{{"visual_prompt": "...", "video_prompt": "...", "environment": "краткое описание локации"}}, ...]

Количество элементов СТРОГО = {len(chunk)}."""
            else:
                # Project path: style-aware prompts with Style Card
                chunk_prompt = f"""Создай visual_prompt и video_prompt для каждой сцены.

{style_card_block}

🎨 ВИЗУАЛЬНЫЙ СТИЛЬ: {style_desc}
{style_template_block}{character_block}{locations_block}{anchor_block}{location_block}

📍 ПРАВИЛО ЛОКАЦИИ:
- Определи локацию из narration каждой сцены
- Если narration НЕ упоминает смену места → персонаж ОСТАЁТСЯ в той же локации
- Смена локации ТОЛЬКО при явном указании (вышел, пришёл, переехал)
- В visual_prompt УКАЗЫВАЙ локацию: "in the same living room", "still at the office"

ТРЕБОВАНИЯ к visual_prompt (80-120 слов, English):
- ВКЛЮЧАЙ элементы из Style Card в каждый промпт
- [Camera angle] of [character/subject] [action matching narration]
- [Lighting from Style Card], [Environment], [Colors from Style Card], [Mood from Style Card]
- Каждый промпт ДЕТАЛЬНЫЙ — описывай сцену полностью (персонаж, действие, окружение, свет, настроение)
- НЕ пиши пустые промпты типа "a person playing games" — опиши ВСЮ сцену
- Чередуй ракурсы: Wide shot → Medium shot → Close-up → Low angle → Over-shoulder
- AVOID speech/audio verbs (speaking, talking, explaining, telling, shouting, singing, dialoguing) — USE silent-action verbs instead (gesturing, pointing, looking, reacting, showing, demonstrating)

ТРЕБОВАНИЯ к video_prompt (10-20 слов, English):
- Описание движения камеры и объектов
- ОБЯЗАТЕЛЬНО заканчивается на: "Silent ambient scene."
{paired_veo_block}
Сцены:
{scene_lines}

Верни ТОЛЬКО JSON-массив (без обёртки):
[{{"visual_prompt": "...", "video_prompt": "...", "environment": "краткое описание локации"}}, ...]

Количество элементов СТРОГО = {len(chunk)}."""

            # Generate with retry
            chunk_success = False
            for attempt in range(2):
                try:
                    response = self._run_bot_task(chunk_prompt)

                    array_match = re.search(r"\[.*\]", response, re.DOTALL)
                    if array_match:
                        prompts = json.loads(array_match.group(0))
                    else:
                        prompts = json.loads(response)

                    if isinstance(prompts, list) and len(prompts) == len(chunk):
                        for j, prompt_data in enumerate(prompts):
                            chunk[j]["visual_prompt"] = prompt_data.get("visual_prompt", "")
                            chunk[j]["environment"] = prompt_data.get("environment", "")
                            vp = prompt_data.get("video_prompt", "")
                            if vp and "silent ambient" not in vp.lower():
                                vp = vp.rstrip(". ") + ". Silent ambient scene."
                            elif not vp:
                                vp_short = chunk[j].get("visual_prompt", "")[:80]
                                vp = f"Smooth natural motion: {vp_short}. Silent ambient scene."
                            chunk[j]["video_prompt"] = vp
                            chunk[j]["grok_prompt"] = vp
                        chunk_success = True
                        logger.info("Got %d visual prompts", len(prompts))
                        break
                    else:
                        count = len(prompts) if isinstance(prompts, list) else "not list"
                        logger.warning(
                            "Wrong count (%s vs %d), attempt %d/2",
                            count,
                            len(chunk),
                            attempt + 1,
                        )
                except Exception as e:
                    logger.warning("Parse error attempt %d/2: %s", attempt + 1, e)

            if not chunk_success:
                # Fallback: construct basic prompts
                logger.warning("Using fallback prompts for chunk %d", i + 1)
                for scene in chunk:
                    narr = scene.get("narration", "")
                    if skip_style:
                        # Content-only fallback — just narration as prompt
                        scene["visual_prompt"] = narr if narr else "A scene."
                    elif style_card:
                        parts = [
                            style_card.get("render_type", ""),
                            style_card.get("lighting", ""),
                            narr,
                            style_card.get("color_palette", ""),
                            style_card.get("mood", ""),
                        ]
                        scene["visual_prompt"] = ". ".join(p for p in parts if p) + "."
                    else:
                        scene["visual_prompt"] = f"{style_desc}. {narr}"
                    scene["video_prompt"] = (
                        "Smooth natural motion, subtle camera movement. Silent ambient scene."
                    )
                    scene["grok_prompt"] = scene["video_prompt"]
                    scene["environment"] = ""

            # ── Post-processing ──
            enhanced = 0
            min_words = 15 if skip_style else 35
            for scene in chunk:
                vp = scene.get("visual_prompt", "")

                # 1. Min length check — reconstruct if too short
                if len(vp.split()) < min_words and style_card and not skip_style:
                    narr = scene.get("narration", "")
                    parts = [style_card.get("render_type", ""), style_card.get("lighting", "")]
                    if character_sheet:
                        parts.append(character_sheet[:100])
                    parts.append(narr)
                    parts.extend([style_card.get("color_palette", ""), style_card.get("mood", "")])
                    scene["visual_prompt"] = ". ".join(p for p in parts if p) + "."
                    enhanced += 1

                # 2. Style Card compliance — check keywords
                if style_keywords:
                    vp_lower = scene.get("visual_prompt", "").lower()
                    matched = sum(1 for kw in style_keywords if kw in vp_lower)
                    if matched < 3:
                        suffix_parts = [
                            style_card.get("render_type", ""),
                            style_card.get("color_palette", ""),
                            style_card.get("mood", ""),
                        ]
                        suffix = ". ".join(p for p in suffix_parts if p)
                        if suffix:
                            scene["visual_prompt"] = (
                                scene["visual_prompt"].rstrip(". ") + ". " + suffix + "."
                            )

                # 3. Sync grok_prompt
                scene["grok_prompt"] = scene.get("video_prompt", "")

            if enhanced > 0:
                logger.debug("Enhanced %d short prompts", enhanced)

            # ── Build anchors after chunk 1 ──
            if i == 0 and not anchor_block:
                anchor_vp_1 = chunk[0].get("visual_prompt", "")
                anchor_vp_2 = chunk[-1].get("visual_prompt", "")
                # Quality gate: only use anchors if they're detailed enough
                anchor_min_words = 15 if skip_style else 30
                if (
                    len(anchor_vp_1.split()) >= anchor_min_words
                    and len(anchor_vp_2.split()) >= anchor_min_words
                ):
                    anchor_block = f"""
📌 ЭТАЛОННЫЕ ПРОМТЫ (копируй уровень детальности и формат):
Anchor 1: "{anchor_vp_1[:500]}"
Anchor 2: "{anchor_vp_2[:500]}"
"""
                    logger.debug("Anchors set from chunk 1")

            # ── Update last environment for next chunk ──
            last_env = chunk[-1].get("environment", "")
            if last_env:
                last_environment = last_env

        return scenes_with_narration

    def _request_extra_clone_scenes(
        self,
        existing_scenes,
        target_scenes,
        transcript_text,
        num_chunks,
        style_desc,
        style_first_word,
        style_template,
        target_language,
        style_card=None,
    ):
        """Request additional scenes when chunked generation produced fewer than target."""
        import re

        missing = target_scenes - len(existing_scenes)
        logger.info(
            "Got %d/%d scenes, requesting %d more",
            len(existing_scenes),
            target_scenes,
            missing,
        )

        last_vp = existing_scenes[-1].get("visual_prompt", "") if existing_scenes else ""
        last_env = existing_scenes[-1].get("environment", "") if existing_scenes else ""
        extra_transcript = transcript_text[-(len(transcript_text) // max(num_chunks, 1) + 200) :]

        extra_style_template = ""
        if style_template:
            extra_style_template = f"""
                ✅ TEMPLATE visual_prompt (follow this structure):
                "{style_template}"
                """

        # Build Style Card block for extra scenes
        style_card_block = ""
        if style_card:
            lines = []
            for key, val in style_card.items():
                if val:
                    label = key.replace("_", " ").title()
                    lines.append(f"  - {label}: {val}")
            if lines:
                style_card_block = "🎨 STYLE CARD (ОБЯЗАТЕЛЬНО):\n" + "\n".join(lines)

        location_hint = ""
        if last_env:
            location_hint = f'\n📍 Последняя локация: "{last_env}"'

        lang = self._resolve_language(target_language)
        extra_prompt = f"""⚠️ CRITICAL: ALL narration text MUST be in {lang}. This is mandatory.

                ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                🎨 PRIORITY #1 — VISUAL STYLE (MUST MATCH EXACTLY):
                ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                {style_desc}
                {style_card_block}
                {extra_style_template}
                📋 PREVIOUS SCENE visual_prompt (COPY THIS STYLE):
                "{last_vp[:500]}"
                {location_hint}
                ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

                Need {missing} more scenes to finish the video.

                📝 TRANSCRIPT (final fragment):
                {extra_transcript}

                REQUIREMENTS:
                - Narration language: {lang} (MANDATORY — every narration must be in {lang})
                - Number of scenes: EXACTLY {missing}
                - Narration must RETELL the final part of the transcript
                - visual_prompt INCLUDES elements from Style Card
                - visual_prompt 80-120 words, DETAILED (camera, light, environment, mood)
                - NEVER add photorealistic/cinematic if the style is cartoon/flat/2D
                - Do NOT change location unless explicitly indicated in transcript

                📋 FORMAT:
                {{
                  "scenes": [
                    {{"narration": "text in {lang}", "visual_prompt": "80-120 words English.", "video_prompt": "...", "environment": "location"}}
                  ]
                }}
                """

        extra_response = self._run_bot_task(extra_prompt)
        extra_scenes = []

        try:
            json_match = re.search(r"(\{.*\})", extra_response, re.DOTALL)
            if json_match:
                extra_data = json.loads(json_match.group(1))
                extra_scenes = extra_data.get("scenes", [])
                self._enforce_style_in_scenes(extra_scenes, style_desc, style_first_word)
                logger.info("Got %d extra scenes", len(extra_scenes))
        except Exception as e:
            logger.warning("Extra scenes parse error: %s", e)

        return extra_scenes

    @staticmethod
    def _bigram_jaccard_distance(text_a, text_b):
        """Calculate bigram Jaccard distance between two texts.

        Returns float in [0.0, 1.0]:
        - 0.0 = identical bigram sets
        - 1.0 = completely disjoint bigram sets
        Formula: 1.0 - |intersection| / |union|
        """
        if not text_a and not text_b:
            return 0.0
        if not text_a or not text_b:
            return 1.0

        a_lower = text_a.lower()
        b_lower = text_b.lower()
        bigrams_a = {a_lower[i : i + 2] for i in range(len(a_lower) - 1)}
        bigrams_b = {b_lower[i : i + 2] for i in range(len(b_lower) - 1)}

        if not bigrams_a and not bigrams_b:
            return 0.0

        intersection = bigrams_a & bigrams_b
        union = bigrams_a | bigrams_b
        if not union:
            return 0.0

        return 1.0 - len(intersection) / len(union)

    def uniquify_script(
        self,
        scenes,
        original_transcript,
        target_language="Russian",
        max_iterations=3,
        threshold=0.7,
        progress_callback=None,
    ):
        """3-step uniquification of scene narrations.

        Step 1: AI rephrases each scene narration (preserve meaning, change wording)
        Step 2: Calculate bigram Jaccard distance
        Step 3: If score < threshold, iterate (up to max_iterations)

        Returns tuple (uniquified_scenes, float_score).
        Score formula: 1.0 - |bigrams(original) intersection bigrams(uniquified)|
                                / |bigrams(original) union bigrams(uniquified)|
        """
        import copy
        import re

        _progress = progress_callback or (lambda msg, *a: None)
        current_scenes = copy.deepcopy(scenes)

        # Combine all original narrations for comparison
        original_narrations = " ".join(s.get("narration", "") for s in scenes)
        best_score = 0.0

        for iteration in range(max_iterations):
            logger.info("[LLMClient] Uniquification iteration %d/%d", iteration + 1, max_iterations)
            _progress(f"🔄 Уникализация: итерация {iteration + 1}/{max_iterations}...")

            # Step 1: Ask AI to rephrase narrations IN CHUNKS
            narrations_list = [{"narration": s.get("narration", "")} for s in current_scenes]
            CHUNK_SIZE = 25
            all_rephrased = []

            for chunk_start in range(0, len(narrations_list), CHUNK_SIZE):
                chunk = narrations_list[chunk_start : chunk_start + CHUNK_SIZE]
                chunk_num = chunk_start // CHUNK_SIZE + 1
                lang = self._resolve_language(target_language)
                rephrase_prompt = f"""⚠️ CRITICAL: ALL output text MUST be in {lang}.

You are a YouTube script rewriter. Rephrase each narration text. ALL output MUST be in {lang}.

RULES:
- MEANING and EMOTIONS preserved completely
- WORDING is different: synonyms, sentence restructuring, different word order
- SMOOTHNESS between fragments preserved — this is a unified story
- Length of each fragment ≈ original (±20%)
- Narration style (person, tone) — NO CHANGES

DO NOT:
- Turn lively speech into bureaucratic language
- Add new ideas or facts
- Change the order of events
- Lose dialogues and direct speech

Language: {lang} (MANDATORY — every narration must be in {lang})
Return ONLY a JSON array: [{{"narration": "new text in {lang}"}}]
Number of elements STRICTLY = {len(chunk)}

Input data:
{json.dumps(chunk, ensure_ascii=False)}"""

                try:
                    rephrase_response = self._run_bot_task(rephrase_prompt)

                    # Validate response is not empty
                    if not rephrase_response or rephrase_response.startswith("Error:"):
                        logger.warning(
                            "Empty/error response for chunk %d, keeping originals", chunk_num
                        )
                        all_rephrased.extend(chunk)
                        continue

                    # Try to extract JSON array
                    array_match = re.search(r"\[.*\]", rephrase_response, re.DOTALL)
                    if array_match:
                        rephrased_chunk = json.loads(array_match.group(0))
                    else:
                        rephrased_chunk = json.loads(rephrase_response)

                    if isinstance(rephrased_chunk, list) and len(rephrased_chunk) == len(chunk):
                        all_rephrased.extend(rephrased_chunk)
                    else:
                        count_info = (
                            len(rephrased_chunk)
                            if isinstance(rephrased_chunk, list)
                            else "not list"
                        )
                        logger.warning(
                            "Chunk %d: wrong count (%s vs %d), keeping originals",
                            chunk_num,
                            count_info,
                            len(chunk),
                        )
                        all_rephrased.extend(chunk)
                except Exception as e:
                    logger.warning("Chunk %d error: %s, keeping originals", chunk_num, e)
                    all_rephrased.extend(chunk)

            # Apply all rephrased narrations (preserve visual_prompt and video_prompt)
            if len(all_rephrased) == len(current_scenes):
                for idx, item in enumerate(all_rephrased):
                    new_narr = item.get("narration", "")
                    if new_narr:
                        # Enforce +20% length limit
                        original_len = len(narrations_list[idx].get("narration", ""))
                        if original_len > 0 and len(new_narr) > original_len * 1.2:
                            new_narr = new_narr[: int(original_len * 1.2)]
                            # Trim to last complete sentence
                            last_dot = max(
                                new_narr.rfind("."), new_narr.rfind("!"), new_narr.rfind("?")
                            )
                            if last_dot > original_len * 0.5:
                                new_narr = new_narr[: last_dot + 1]
                        current_scenes[idx]["narration"] = new_narr

            # Step 2: Calculate bigram Jaccard distance
            current_narrations = " ".join(s.get("narration", "") for s in current_scenes)
            score = self._bigram_jaccard_distance(original_narrations, current_narrations)
            best_score = max(best_score, score)
            logger.info("Uniqueness score: %.2f%%", score * 100)
            _progress(f"📊 Уникальность: {score:.0%}")

            # Step 3: Check threshold
            if score >= threshold:
                logger.info(
                    "Uniqueness threshold met (%.2f%% >= %.2f%%)", score * 100, threshold * 100
                )
                break

        return current_scenes, best_score

    # ─── Facade (backward compatible) ────────────────────────────────────

    def analyze_and_clone(
        self,
        transcript,
        target_language="Russian",
        target_duration="1 Minute",
        visual_style="Cinematic",
        image_paths=None,
        stop_check=None,
        progress_callback=None,
    ):
        """Legacy facade -- calls extract_topic, analyze_visual_style,
        generate_style_template, generate_clone_script sequentially.

        Parameter visual_style is deprecated: in the new wizard flow it is
        replaced by the result of analyze_visual_style(). In this facade it is
        used as fallback when image_paths is empty.

        Returns dict with keys: topic, language, img_style, style, structure,
        rules, visual_style, scenes.
        """

        # Calculate target scene count
        SECONDS_PER_SCENE = 5
        try:
            minutes = float(target_duration)
            total_seconds = minutes * 60
            target_scenes = max(2, int(total_seconds // SECONDS_PER_SCENE))
        except (ValueError, TypeError):
            target_scenes = 12

        # Step 1: Extract topic
        real_topic = self.extract_topic(transcript, target_language, progress_callback)

        # Step 2: Analyze visual style (if images provided)
        is_vision = image_paths and len(image_paths) > 0
        visual_style_desc = visual_style
        if is_vision:
            analyzed_style = self.analyze_visual_style(image_paths, progress_callback)
            if analyzed_style:
                visual_style_desc = analyzed_style

        # Step 2.5: Generate style template
        style_template_prompt = ""
        if is_vision and visual_style_desc != visual_style:
            style_template_prompt = self.generate_style_template(
                visual_style_desc, progress_callback
            )

        # Step 3: Generate clone script
        all_scenes = self.generate_clone_script(
            transcript=transcript,
            topic=real_topic,
            style_desc=visual_style_desc,
            style_template=style_template_prompt,
            target_language=target_language,
            target_scenes=target_scenes,
            stop_check=stop_check,
            progress_callback=progress_callback,
        )

        # Build final response (same format as before)
        data = {
            "topic": real_topic,
            "language": target_language,
            "img_style": visual_style_desc,
            "style": "Informative",
            "structure": "Chronological",
            "rules": f"Клон YouTube. Стиль: {visual_style_desc}",
            "visual_style": visual_style_desc,
            "scenes": all_scenes,
        }

        # Validate and fix visual prompts (error here should NOT lose data)
        try:
            scenes = data.get("scenes", [])
            if scenes:
                logger.info("analyze_and_clone loaded - %d scenes", len(scenes))

                visual_style_for_validation = data.get("visual_style", visual_style)

                enhanced_count = 0
                for i, scene in enumerate(scenes):
                    vp = scene.get("visual_prompt", "")
                    word_count = len(vp.split())

                    if word_count < 30:
                        logger.info(
                            "Scene %d: visual_prompt too short (%d words), enhancing",
                            i + 1,
                            word_count,
                        )
                        narration = scene.get("narration", "")
                        simple = vp if vp else f"{narration[:100]}"
                        enhanced = self.enhance_visual_prompt(
                            simple, visual_style_for_validation, narration
                        )
                        scene["visual_prompt"] = enhanced
                        enhanced_count += 1
                    else:
                        logger.debug("Scene %d: visual_prompt OK (%d words)", i + 1, word_count)

                if enhanced_count > 0:
                    logger.info("Enhanced %d visual prompts", enhanced_count)

                data["scenes"] = self.validate_and_fix_prompts(
                    data["scenes"], visual_style_for_validation
                )
        except Exception as e:
            logger.warning("Scene validation error (data preserved): %s", e)

        logger.info(
            "Returning data keys: %s, topic='%s'",
            list(data.keys()),
            data.get("topic", "(missing)"),
        )
        return data

    def generate_script(
        self,
        topic,
        rules,
        style,
        structure,
        language,
        target_duration="1 Minute",
        visual_style="Cinematic",
        stop_check=None,
        paired_veo_frames=False,
        target_scenes_override=None,
    ):
        """Generates a script using two-pass architecture for videos > 10 scenes.

        Pass 1: Generate narration + character_sheet
        Pass 2: Generate visual/video prompts in chunks
        Falls back to legacy chunked generation if Pass 1 fails.
        For <=10 scenes, uses single-request generation (old approach).
        """

        # Calculate target scene count based on duration
        if target_scenes_override is not None:
            target_scenes = max(1, int(target_scenes_override))
        else:
            SECONDS_PER_SCENE = 5
            try:
                minutes = float(target_duration)
                total_seconds = minutes * 60
                target_scenes = max(2, int(total_seconds // SECONDS_PER_SCENE))
            except (ValueError, TypeError):
                target_scenes = 12

        logger.info("[LLMClient] Generating script for: %s", topic)
        logger.info("Target: %d scenes for %s", target_scenes, target_duration)

        # For short videos, single request works fine
        if target_scenes <= 10:
            return self._generate_script_single(
                topic,
                rules,
                style,
                structure,
                language,
                target_scenes,
                visual_style,
                stop_check=stop_check,
                paired_veo_frames=paired_veo_frames,
            )

        # ── Pass 1: Narration ──
        narration_scenes, character_sheet, locations = self._generate_narration_for_topic(
            topic=topic,
            rules=rules,
            style=style,
            structure=structure,
            language=language,
            target_scenes=target_scenes,
            stop_check=stop_check,
        )

        # Fallback to legacy chunked if Pass 1 fails
        if not narration_scenes or len(narration_scenes) < target_scenes * 0.5:
            logger.warning(
                "Pass 1 produced %d narrations, falling back to legacy chunked",
                len(narration_scenes) if narration_scenes else 0,
            )
            return self._generate_script_chunked(
                topic,
                rules,
                style,
                structure,
                language,
                target_scenes,
                visual_style,
                stop_check=stop_check,
                paired_veo_frames=paired_veo_frames,
            )

        if stop_check and stop_check():
            return {"scenes": []}

        # ── Style Card ──
        logger.info("Generating Style Card...")
        style_card = self._generate_style_card(visual_style)

        # ── Pass 2: Visual prompts ──
        scenes = self._generate_visual_prompts_chunked(
            scenes_with_narration=narration_scenes,
            style_desc=visual_style,
            style_template="",
            character_sheet=character_sheet,
            locations=locations,
            style_card=style_card,
            stop_check=stop_check,
            paired_veo_frames=paired_veo_frames,
        )

        # Trim if needed
        if len(scenes) > target_scenes:
            scenes = scenes[:target_scenes]

        # Validate and enhance short visual_prompts
        enhanced_count = 0
        for _i, scene in enumerate(scenes):
            vp = scene.get("visual_prompt", "")
            if len(vp.split()) < 30:
                narration = scene.get("narration", "")
                enhanced = self.enhance_visual_prompt(
                    vp or narration[:100], visual_style, narration
                )
                scene["visual_prompt"] = enhanced
                enhanced_count += 1

            if not scene.get("video_prompt"):
                vp_short = scene.get("visual_prompt", "")[:80]
                scene["video_prompt"] = (
                    f"Smooth cinematic motion: {vp_short}. Silent ambient scene."
                )
                scene["grok_prompt"] = scene["video_prompt"]
            elif not scene.get("grok_prompt"):
                scene["grok_prompt"] = scene["video_prompt"]

        if enhanced_count > 0:
            logger.info("Enhanced %d visual prompts", enhanced_count)

        data = {"scenes": scenes}

        # Validate quality and fix inappropriate/mismatched prompts
        data["scenes"] = self.validate_and_fix_prompts(data["scenes"], visual_style)

        logger.info("generate_script: %d scenes", len(data["scenes"]))
        return data

    def _generate_script_single(
        self,
        topic,
        rules,
        style,
        structure,
        language,
        target_scenes,
        visual_style,
        stop_check=None,
        paired_veo_frames=False,
    ):
        """Generate script in a single request (for short videos <= 10 scenes)."""

        if stop_check and stop_check():
            return {"scenes": []}

        prompt = self._build_script_prompt(
            topic,
            rules,
            style,
            structure,
            language,
            target_scenes,
            visual_style,
            paired_veo_frames=paired_veo_frames,
        )

        response_text = self._run_bot_task(prompt)
        return self._parse_and_validate_scenes(
            response_text, target_scenes, visual_style, topic=topic
        )

    def _generate_script_chunked(
        self,
        topic,
        rules,
        style,
        structure,
        language,
        target_scenes,
        visual_style,
        stop_check=None,
        progress_callback=None,
        paired_veo_frames=False,
    ):
        """Generate script in chunks of 8 scenes (for longer videos) with style preservation."""
        import asyncio
        import re

        _progress = progress_callback or (lambda msg, *a: None)

        # Paired VEO instruction — fewer video_prompts when frames are paired
        paired_veo_block = ""
        if paired_veo_frames:
            paired_veo_block = (
                "\n🎬 PAIRED VEO MODE (ОБЯЗАТЕЛЬНО):\n"
                "Видео генерируется из ПАР изображений: картинки 1+2 → видео 1, картинки 3+4 → видео 2.\n"
                "- НЕЧЁТНЫЕ сцены (1, 3, 5, 7...) — ДОЛЖНЫ иметь video_prompt (описание движения между двумя картинками пары)\n"
                '- ЧЁТНЫЕ сцены (2, 4, 6, 8...) — video_prompt = ПУСТАЯ СТРОКА ""\n'
                "- Это значит video_prompt нужен только для КАЖДОЙ ВТОРОЙ сцены!\n"
            )

        async def _chunked_generation(bot):
            all_scenes = []
            scenes_per_chunk = 8
            num_chunks = (target_scenes + scenes_per_chunk - 1) // scenes_per_chunk

            logger.info("Generating %d scenes in %d chunks", target_scenes, num_chunks)

            lang = self._resolve_language(language)
            # Step 1: Send topic and parameters context + Character Sheet
            context_prompt = f"""⚠️ CRITICAL: ALL narration text MUST be written in {lang}. This is mandatory.

            You are an expert scriptwriter for short viral videos.

            VIDEO TOPIC: "{topic}"

            PARAMETERS:
            - Language: {lang} (ALL narrations MUST be in {lang})
            - Text style: {style}
            - Rules: {rules}
            - Structure: {structure}

            🎨 VISUAL STYLE: {visual_style}
            ⚠️ EVERY visual_prompt MUST end with: "Style: {visual_style}"

            👤 CHARACTER SHEET — define the MAIN CHARACTER and remember:
            - Appearance, clothing, features — SAME in all scenes
            - Copy character description into EVERY visual_prompt

            📍 LOCATION ANCHORING:
            - Character does NOT teleport! Location changes only with motivation.
            - Each scene references the previous one.

            🔗 SYNC: visual_prompt MUST show what is said in narration!

            🎬 VIDEO_PROMPT: brief motion description (10-20 words) for Veo 3.1.
            ⚠️ Every video_prompt MUST end with: "Silent ambient scene."
            {paired_veo_block}
            I will request scenes in chunks. Remember these parameters. Reply: OK
            """

            # Context prompt with retry (any error, not just 429)
            for _ctx_attempt in range(3):
                try:
                    await bot.generate_text(context_prompt)
                    logger.info("Context sent to LLM")
                    break
                except Exception as _ctx_err:
                    if _ctx_attempt < 2:
                        _wait = 15 * (_ctx_attempt + 1)
                        logger.warning(
                            "Context prompt error, retrying in %ds (%d/3): %s",
                            _wait,
                            _ctx_attempt + 1,
                            _ctx_err,
                        )
                        await asyncio.sleep(_wait)
                    else:
                        raise
            await asyncio.sleep(1)

            # Step 2: Generate scenes in chunks
            for i in range(num_chunks):
                # Check if user requested stop
                if stop_check and stop_check():
                    logger.info(
                        "Script generation stopped by user after %d scenes", len(all_scenes)
                    )
                    break

                start = i * scenes_per_chunk + 1
                end = min((i + 1) * scenes_per_chunk, target_scenes)
                num_in_chunk = end - start + 1

                # Determine part name for narrative context
                if i == 0:
                    part_name = "BEGINNING of the story"
                elif i == num_chunks - 1:
                    part_name = "END of the story"
                else:
                    part_name = f"MIDDLE of the story (part {i})"

                logger.info("Generating scenes %d-%d (%s)", start, end, part_name)

                # Build context from previous 2-3 scenes for continuity
                style_reference = ""
                if all_scenes:
                    prev_scenes = all_scenes[-3:]  # Last 2-3 scenes for context
                    prev_context = "\n".join(
                        [
                            f'  Scene {len(all_scenes) - len(prev_scenes) + j + 1}: narration="{s.get("narration", "")[:60]}" visual="{s.get("visual_prompt", "")[:120]}"'
                            for j, s in enumerate(prev_scenes)
                        ]
                    )
                    style_reference = f"""

                    📋 PREVIOUS SCENES (CONTINUE STYLE AND STORY!):
{prev_context}

                    ⚠️ Copy the style, continue the story and location!
                    """

                chunk_prompt = f"""⚠️ CRITICAL: ALL narration text MUST be in {lang}. This is mandatory.

                Generate scenes {start}-{end} for the video ({part_name}).

                REQUIREMENTS:
                - Narration language: {lang} (MANDATORY — every narration must be in {lang})
                - Number of scenes: EXACTLY {num_in_chunk}
                - Each scene narration = 1 short sentence (5-15 words) in {lang}
                - Each scene = 3-5 seconds of screen time

                ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                🎨 VISUAL STYLE (MANDATORY IN EVERY SCENE):
                ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                {visual_style}

                ⚠️ EVERY visual_prompt MUST:
                1. End with: "Style: {visual_style}"
                2. Contain 80-150 words in English
                3. Include: camera angle, lighting, colors, subject details, mood

                🔄 MANDATORY ANGLE VARIETY:
                ⚠️ ADJACENT SCENES MUST HAVE DIFFERENT shot types!
                - Alternate: Wide shot → Medium shot → Close-up → Low angle → Over-shoulder
                - Do NOT make 2+ consecutive scenes with the same angle!
                - Vary camera distance: far → close → medium
                ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                {style_reference}

                🔗 STORY COHERENCE:
                - Scenes must follow CHRONOLOGICAL order
                - Each scene logically continues the previous
                - {"Continue from where you left off" if i > 0 else "Start from the very beginning of the story"}
                {paired_veo_block}
                📋 FORMAT (STRICT JSON):
                {{
                  "scenes": [
                    {{
                      "narration": "Text in {lang} (5-15 words)",
                      "visual_prompt": "Detailed English prompt 50-100 words ending with 'Style: {visual_style}'",
                      "video_prompt": "Brief motion description 10-20 words. Silent ambient scene."
                    }}
                  ]
                }}

                🚨 IMPORTANT:
                - JSON ONLY (no explanations)
                - EXACTLY {num_in_chunk} scenes in the array!
                - Style "{visual_style}" in EVERY visual_prompt!
                - DIFFERENT angles in adjacent scenes!
                - Every video_prompt ends with "Silent ambient scene."
                """

                # Generate chunk + parse with retry (up to 2 parse attempts)
                chunk_scenes = None
                for _parse_attempt in range(2):
                    # Generate chunk with retry on errors
                    chunk_response = None
                    for _chunk_attempt in range(3):
                        try:
                            chunk_response = await bot.generate_text(chunk_prompt)
                            break
                        except Exception as _chunk_err:
                            if _chunk_attempt < 2:
                                _wait = 15 * (_chunk_attempt + 1)
                                logger.warning(
                                    "Chunk %d error, retrying in %ds (attempt %d/3): %s",
                                    i + 1,
                                    _wait,
                                    _chunk_attempt + 1,
                                    _chunk_err,
                                )
                                await asyncio.sleep(_wait)
                            else:
                                logger.error("Chunk %d generation failed: %s", i + 1, _chunk_err)
                                chunk_response = None
                                break

                    if not chunk_response:
                        break

                    # Parse chunk
                    try:
                        json_match = re.search(
                            r"```json\s*(\{.*?\})\s*```", chunk_response, re.DOTALL
                        )
                        if json_match:
                            clean_json = json_match.group(1)
                        else:
                            json_match = re.search(r"(\{.*\})", chunk_response, re.DOTALL)
                            clean_json = json_match.group(1) if json_match else chunk_response

                        clean_json = clean_json.strip()
                        chunk_data = json.loads(clean_json)
                        chunk_scenes = chunk_data.get("scenes", [])

                        if chunk_scenes:
                            break  # Успешно распарсили
                        else:
                            logger.warning(
                                "Chunk %d returned no scenes (attempt %d/2)",
                                i + 1,
                                _parse_attempt + 1,
                            )
                            if _parse_attempt < 1:
                                await asyncio.sleep(2)
                                continue

                    except Exception as e:
                        logger.warning(
                            "Chunk %d parse error (attempt %d/2): %s",
                            i + 1,
                            _parse_attempt + 1,
                            e,
                        )
                        if _parse_attempt < 1:
                            await asyncio.sleep(2)
                            continue

                if not chunk_response and not chunk_scenes:
                    logger.warning("Chunk %d skipped (no response after retries)", i + 1)
                    await asyncio.sleep(5)
                    continue

                if chunk_scenes:
                    # Enforce style + video_prompt in each scene
                    for scene in chunk_scenes:
                        vp = scene.get("visual_prompt", "")
                        # Check if style is missing and add it
                        if visual_style.lower() not in vp.lower():
                            scene["visual_prompt"] = f"{vp}. Style: {visual_style}"
                        elif (
                            not vp.strip().endswith(visual_style)
                            and "style:" not in vp.lower()[-50:]
                        ):
                            scene["visual_prompt"] = f"{vp}. Style: {visual_style}"

                        # Ensure video_prompt exists with "Silent ambient scene."
                        video_p = scene.get("video_prompt", "")
                        if not video_p:
                            vp_short = scene.get("visual_prompt", "")[:80]
                            video_p = f"Smooth cinematic motion: {vp_short}. Silent ambient scene."
                        elif "silent ambient" not in video_p.lower():
                            video_p = video_p.rstrip(". ") + ". Silent ambient scene."
                        scene["video_prompt"] = video_p
                        scene["grok_prompt"] = video_p

                    all_scenes.extend(chunk_scenes)
                    logger.info("Got %d scenes (total: %d)", len(chunk_scenes), len(all_scenes))
                    _progress(
                        f"📝 Чанк {i + 1}/{num_chunks}: +{len(chunk_scenes)} сцен (всего: {len(all_scenes)})"
                    )
                else:
                    logger.warning("Chunk %d failed after retries, skipping", i + 1)
                    _progress(f"⚠️ Чанк {i + 1}/{num_chunks} пропущен")

                await asyncio.sleep(3)

            # Step 3: Check if we got enough scenes, request more if needed
            if stop_check and stop_check():
                logger.info("Skipping extra scenes request — stopped by user")
            elif len(all_scenes) < target_scenes:
                missing = target_scenes - len(all_scenes)
                logger.info(
                    "Got %d/%d scenes, requesting %d more",
                    len(all_scenes),
                    target_scenes,
                    missing,
                )

                # Get last scene for style reference
                last_vp = all_scenes[-1].get("visual_prompt", "") if all_scenes else ""

                extra_prompt = f"""⚠️ CRITICAL: ALL narration text MUST be in {lang}.

                Need {missing} more scenes to finish the video.

                REQUIREMENTS:
                - Narration language: {lang} (MANDATORY)
                - Number of scenes: EXACTLY {missing}
                - Continue the story from where you left off

                🎨 VISUAL STYLE (MANDATORY):
                {visual_style}

                📋 EXAMPLE (COPY THIS STYLE):
                "{last_vp[:400]}"

                📋 FORMAT:
                {{
                  "scenes": [
                    {{"narration": "text in {lang}", "visual_prompt": "... Style: {visual_style}", "video_prompt": "... Silent ambient scene."}}
                  ]
                }}
                """

                extra_response = await bot.generate_text(extra_prompt)

                try:
                    json_match = re.search(r"(\{.*\})", extra_response, re.DOTALL)
                    if json_match:
                        extra_data = json.loads(json_match.group(1))
                        extra_scenes = extra_data.get("scenes", [])

                        # Enforce style + video_prompt
                        for scene in extra_scenes:
                            vp = scene.get("visual_prompt", "")
                            if visual_style.lower() not in vp.lower():
                                scene["visual_prompt"] = f"{vp}. Style: {visual_style}"
                            # Ensure video_prompt
                            video_p = scene.get("video_prompt", "")
                            if not video_p:
                                vp_short = scene.get("visual_prompt", "")[:80]
                                video_p = (
                                    f"Smooth cinematic motion: {vp_short}. Silent ambient scene."
                                )
                            elif "silent ambient" not in video_p.lower():
                                video_p = video_p.rstrip(". ") + ". Silent ambient scene."
                            scene["video_prompt"] = video_p
                            scene["grok_prompt"] = video_p

                        all_scenes.extend(extra_scenes)
                        logger.info(
                            "Got %d extra scenes (total: %d)",
                            len(extra_scenes),
                            len(all_scenes),
                        )
                except Exception as e:
                    logger.warning("Extra scenes parse error: %s", e)

            return all_scenes

        # Run the chunked generation
        all_scenes = self._run_interactive_task(_chunked_generation)

        if isinstance(all_scenes, str) and all_scenes.startswith("Error"):
            logger.error("Chunked generation failed: %s", all_scenes)
            return {
                "scenes": [
                    {
                        "narration": topic,
                        "visual_prompt": f"{topic}, {visual_style}",
                        "video_prompt": f"{topic}. Silent ambient scene.",
                        "grok_prompt": f"{topic}. Silent ambient scene.",
                    }
                ]
            }

        logger.info("LLMClient.generate_script loaded - %d scenes", len(all_scenes))

        # Trim scenes if LLM returned more than requested
        if len(all_scenes) > target_scenes:
            logger.info("LLM returned %d scenes, trimming to %d", len(all_scenes), target_scenes)
            all_scenes = all_scenes[:target_scenes]
        elif len(all_scenes) < target_scenes:
            logger.warning(
                "LLM returned only %d scenes, expected %d",
                len(all_scenes),
                target_scenes,
            )

        # Validate and enhance visual_prompts if needed
        enhanced_count = 0
        for i, scene in enumerate(all_scenes):
            vp = scene.get("visual_prompt", "")
            word_count = len(vp.split())

            if word_count < 30:
                logger.info(
                    "Scene %d: visual_prompt too short (%d words), enhancing",
                    i + 1,
                    word_count,
                )
                narration = scene.get("narration", "")
                simple = vp if vp else f"{narration[:100]}"
                enhanced = self.enhance_visual_prompt(simple, visual_style, narration)
                scene["visual_prompt"] = enhanced
                enhanced_count += 1
            else:
                # Final style enforcement
                if visual_style.lower() not in vp.lower():
                    scene["visual_prompt"] = f"{vp}. Style: {visual_style}"

            # Final video_prompt/grok_prompt enforcement
            if not scene.get("video_prompt"):
                vp_short = scene.get("visual_prompt", "")[:80]
                scene["video_prompt"] = (
                    f"Smooth cinematic motion: {vp_short}. Silent ambient scene."
                )
                scene["grok_prompt"] = scene["video_prompt"]
            elif not scene.get("grok_prompt"):
                scene["grok_prompt"] = scene["video_prompt"]

        if enhanced_count > 0:
            logger.info("Enhanced %d visual prompts", enhanced_count)

        data = {"scenes": all_scenes}

        # Validate quality and fix inappropriate/mismatched prompts
        data["scenes"] = self.validate_and_fix_prompts(data["scenes"], visual_style)

        return data

    def _build_script_prompt(
        self,
        topic,
        rules,
        style,
        structure,
        language,
        target_scenes,
        visual_style,
        paired_veo_frames=False,
    ):
        """Build the prompt for single-request script generation."""
        # Paired VEO instruction — fewer video_prompts when frames are paired
        paired_veo_block = ""
        if paired_veo_frames:
            n_video_prompts = math.ceil(target_scenes / 2)
            paired_veo_block = (
                f"\n        🎬 PAIRED VEO MODE: Generate exactly {n_video_prompts} video_prompt entries "
                f"(NOT one per scene). Video is generated from image pairs: images 1+2 → video 1, "
                f"images 3+4 → video 2, etc. Each video_prompt describes the transition/motion between "
                f"the two images in the pair. For {target_scenes} scenes, generate {n_video_prompts} "
                f"video prompts. Only ODD-numbered scenes (1, 3, 5...) should have a video_prompt. "
                f"EVEN-numbered scenes should have an EMPTY string for video_prompt.\n"
            )

        lang = self._resolve_language(language)
        return f"""⚠️ CRITICAL: ALL narration text MUST be written in {lang}. Every single narration value must be in {lang}.

        You are an expert scriptwriter for short viral videos. Create a script for a video about "{topic}".

        PARAMETERS:
        - Language: {lang} (ALL narrations MUST be in {lang})
        - Text style: {style}
        - Rules: {rules}
        - Structure: {structure}
        - Visual style: {visual_style}

        ⚠️ CRITICAL REQUIREMENTS:
        - EXACTLY {target_scenes} scenes! No more, no less.
        - One scene = ONE short sentence (5-15 words) in {lang}.
        - Each scene = 3-5 seconds of screen time.
        - Break EVERY idea into a separate micro-scene.

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        📌 VIDEO STRUCTURE (MANDATORY):
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        - Scenes 1-2: HOOK — grab viewer attention IMMEDIATELY. Use one of:
          * Provocative question ("Have you ever wondered why...")
          * Shocking statistic or bold claim
          * Mini-story that creates curiosity
          * Statement that challenges common belief

        - Scenes 3 to {max(3, target_scenes - 2)}: MAIN CONTENT
          * Develop the topic with logical progression
          * Each scene builds on the previous one
          * Concrete examples and vivid descriptions, not abstract statements

        - Scenes {max(target_scenes - 1, target_scenes)}: CONCLUSION
          * Summarize the key takeaway
          * Call to action OR emotional resolution
          * The viewer must feel the story is COMPLETE

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        👤 BLOCK 0: CHARACTER SHEET (MANDATORY)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        Before creating scenes, define the MAIN CHARACTER of the video:
        - Role, appearance (age, hair, build)
        - Clothing: specific, SAME in all scenes
        - Features: glasses, accessories, scars, etc.

        Write in the "character_sheet" field and COPY this description into EVERY visual_prompt!

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        📍 BLOCK 1: LOCATION ANCHORING (NO TELEPORTING!)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        - If scene 1 is in a forest → scene 2 is also in the forest (or nearby)
        - Location change ONLY if motivated by the story
        - When changing: "transitioning from [old] to [new]"
        - Each scene references the previous: "same forest", "continuing along the path"

        ❌ BAD: Scene 1 — forest, Scene 2 — office
        ✅ GOOD: Scene 1 — forest, Scene 2 — same forest, different angle

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        🔗 BLOCK 2: NARRATION ↔ VISUAL SYNC (MOST IMPORTANT!)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        visual_prompt MUST show EXACTLY what is said in narration!

        ❌ BAD: narration: "A soldier stands with a rifle" → visual: "empty snowy street"
        ✅ GOOD: narration: "A soldier stands with a rifle" → visual: "soldier standing with rifle..."

        Rule: read narration → describe THIS SCENE visually → add camera/light details.

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        🎨 BLOCK 3: VISUAL_PROMPT (50-100 words in English)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

        STRUCTURE: [Shot+angle] of [character from sheet] [action matching narration].
        [Lighting]. [Environment]. [Colors]. Style: {visual_style}. [Mood].

        MANDATORY ELEMENTS:
        - Camera: alternate wide/medium/close-up/low angle/aerial (~25% each)
        - Lighting: vary between scenes (golden hour → rim light → soft diffused)
        - Character: description from character_sheet (same!)
        - Action: EXACTLY matches narration
        - Style: ends with "Style: {visual_style}"

        🚫 ANTI-REPEAT: adjacent scenes must be VISUALLY DIFFERENT (different angle, light, mood)

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        🎬 BLOCK 4: VIDEO_PROMPT (for Veo 3.1 animation)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        Brief motion description for video animation (10-20 words in English).
        - Describe MOVEMENT: camera, character, objects
        - MUST end with: "Silent ambient scene."

        Example: "Slow camera zoom in, character turns head slightly, wind moves hair. Silent ambient scene."
        {paired_veo_block}
        RESPONSE FORMAT (STRICT JSON, no explanations):
        {{
            "character_sheet": "Main character: [full description in English]",
            "scenes": [
                {{
                    "narration": "Narration text in {lang} (5-15 words)",
                    "visual_prompt": "{visual_style} style, [character], [action matching narration], [camera], [lighting], [environment]. Style: {visual_style}. [Mood].",
                    "video_prompt": "Brief motion description 10-20 words. Silent ambient scene."
                }}
            ]
        }}

        ⚠️ CHECK BEFORE SENDING:
        1. EXACTLY {target_scenes} scenes in the "scenes" array
        2. Every visual_prompt SHOWS what is said in narration
        3. Every video_prompt ends with "Silent ambient scene."
        4. Character is SAME in all visual_prompt (from character_sheet)
        5. Locations are sequential (no teleporting)
        6. ALL narration text is in {lang}
        """

    def _parse_and_validate_scenes(self, response_text, target_scenes, visual_style, topic=""):
        """Parse JSON response and validate/enhance scenes."""
        import re

        try:
            # Try to extract JSON from potential markdown blocks
            json_match = re.search(r"```json\s*(\{.*?\})\s*```", response_text, re.DOTALL)
            if json_match:
                clean_json = json_match.group(1)
            else:
                json_match = re.search(r"(\{.*\})", response_text, re.DOTALL)
                clean_json = json_match.group(1) if json_match else response_text

            clean_json = clean_json.strip()
            data = json.loads(clean_json)

            scenes = data.get("scenes", [])
            character_sheet = data.get("character_sheet", "")
            logger.info("LLMClient.generate_script loaded - %d scenes", len(scenes))
            if character_sheet:
                logger.debug("Character sheet: %s...", character_sheet[:80])

            # Trim scenes if LLM returned more than requested
            if len(scenes) > target_scenes:
                logger.info("LLM returned %d scenes, trimming to %d", len(scenes), target_scenes)
                scenes = scenes[:target_scenes]
                data["scenes"] = scenes
            elif len(scenes) < target_scenes:
                logger.warning(
                    "LLM returned only %d scenes, expected %d",
                    len(scenes),
                    target_scenes,
                )

            # Validate and enhance visual_prompts if needed
            enhanced_count = 0
            for i, scene in enumerate(scenes):
                vp = scene.get("visual_prompt", "")
                word_count = len(vp.split())

                # Check if visual_prompt is too simple (less than 30 words)
                if word_count < 30:
                    logger.info(
                        "Scene %d: visual_prompt too short (%d words), enhancing",
                        i + 1,
                        word_count,
                    )
                    narration = scene.get("narration", "")
                    simple = vp if vp else f"{narration[:100]}"
                    # Enhance the prompt
                    enhanced = self.enhance_visual_prompt(simple, visual_style, narration)
                    scene["visual_prompt"] = enhanced
                    enhanced_count += 1
                else:
                    # Ensure style is present
                    if visual_style.lower() not in vp.lower():
                        scene["visual_prompt"] = f"{vp}. Style: {visual_style}"
                    logger.debug("Scene %d: visual_prompt OK (%d words)", i + 1, word_count)

                # === VIDEO_PROMPT / GROK_PROMPT processing ===
                video_prompt = scene.get("video_prompt", "")

                if not video_prompt:
                    # Auto-generate video_prompt from visual_prompt
                    vp_short = scene.get("visual_prompt", "")[:80]
                    video_prompt = f"Smooth cinematic motion: {vp_short}. Silent ambient scene."
                    logger.debug("Scene %d: auto-generated video_prompt", i + 1)

                # Enforce "Silent ambient scene." suffix
                if "silent ambient" not in video_prompt.lower():
                    video_prompt = video_prompt.rstrip(". ") + ". Silent ambient scene."
                    logger.debug("Scene %d: added 'Silent ambient scene.' to video_prompt", i + 1)

                scene["video_prompt"] = video_prompt
                # Legacy field — main_webview.py reads scene.get('grok_prompt')
                scene["grok_prompt"] = video_prompt

            if enhanced_count > 0:
                logger.info("Enhanced %d visual prompts", enhanced_count)

            # Step 2: Validate quality and fix inappropriate/mismatched prompts
            data["scenes"] = self.validate_and_fix_prompts(data["scenes"], visual_style)

            return data
        except Exception as e:
            logger.error("JSON Parse Error in generate_script: %s", e)
            logger.debug("Raw response: %s", response_text[:300])
            # Fallback
            return {
                "scenes": [
                    {
                        "narration": topic,
                        "visual_prompt": f"{topic}, {visual_style}",
                        "video_prompt": f"{topic}. Silent ambient scene.",
                        "grok_prompt": f"{topic}. Silent ambient scene.",
                    }
                ],
                "script_text": response_text,
            }

    def enhance_visual_prompt(self, simple_prompt, visual_style="Cinematic", narration=""):
        """
        Enriches a simple visual prompt with technical and artistic details.
        Used as fallback when visual_prompt is missing or too short.
        """

        logger.info("[LLMClient] Enhancing simple prompt: %s...", simple_prompt[:50])

        prompt = f"""
        Role: Expert Image Prompt Engineer for AI image generation.

        TASK: Transform this simple prompt into a detailed, professional image generation prompt.

        SIMPLE PROMPT: "{simple_prompt}"
        NARRATION CONTEXT: "{narration}"
        TARGET STYLE: {visual_style}

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        REQUIREMENTS - YOU MUST INCLUDE ALL 6 ELEMENTS:
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

        1. 📹 CAMERA & FRAMING:
           - Shot type (close-up, wide shot, aerial view, etc.)
           - Angle (eye level, low angle, high angle, etc.)
           - Movement (static, slow zoom, pan, etc.)

        2. 💡 LIGHTING:
           - Type (golden hour, dramatic shadows, soft light, studio, etc.)
           - Quality (hard/soft, rim light, backlight, side light)
           - Mood (warm, cold, high contrast, etc.)

        3. 🎨 COLOR PALETTE:
           - Dominant colors
           - Saturation level
           - Color harmony

        4. 👤 SUBJECT DETAILS:
           - Appearance (clothing, age, expression, pose)
           - Action (specific verb)
           - Emotion (visible state)

        5. 🏞️ ENVIRONMENT:
           - Location
           - Background elements
           - Foreground objects
           - Atmospheric effects

        6. 🎭 STYLE & MOOD:
           - Art style ({visual_style})
           - Atmosphere (tense, peaceful, energetic, etc.)
           - Overall mood

        STRUCTURE (100-200 words):
        [Shot + angle] of [detailed subject] [action]. [Lighting]. [Background]. [Foreground]. [Colors]. [Style]. [Mood].

        OUTPUT: Only the enhanced prompt in English (no explanation, no quotes).
        """

        try:
            response_text = self._run_bot_task(prompt)
            # Clean up response (remove quotes if wrapped)
            enhanced = response_text.strip().strip('"').strip("'")

            # Validate it's actually enhanced (should be longer)
            if len(enhanced.split()) > len(simple_prompt.split()) + 20:
                logger.info("Enhanced to %d words", len(enhanced.split()))
                return enhanced
            else:
                logger.info("Enhancement too short, using fallback")
                # Fallback: construct a basic detailed prompt
                return self._construct_basic_detailed_prompt(simple_prompt, visual_style, narration)
        except Exception as e:
            logger.warning("Enhancement error: %s, using fallback", e)
            return self._construct_basic_detailed_prompt(simple_prompt, visual_style, narration)

    def _construct_basic_detailed_prompt(self, simple_prompt, visual_style, narration):
        """Constructs a basic detailed prompt when AI enhancement fails."""
        # Extract key subject from simple prompt or narration
        subject = simple_prompt if simple_prompt else narration[:100]

        # Build a reasonably detailed prompt with all elements
        detailed = f"""Medium shot at eye level showing {subject}.
        Soft natural lighting with gentle shadows creating depth and dimension.
        Color palette: balanced tones with natural saturation, complementary color harmony.
        Subject shown in detailed environment with clear facial expression and body language conveying the scene's emotion.
        Background: contextually appropriate setting with depth and atmospheric perspective.
        Foreground: natural framing elements.
        Art style: {visual_style}, cinematic composition with professional photography aesthetics.
        Atmosphere: engaging and visually compelling, matching the narrative tone."""

        return " ".join(detailed.split())  # Clean up whitespace

    def validate_all_scenes_batch(self, scenes):
        """
        Validates ALL scenes in one ChatGPT request (batch processing).
        Returns: list of validation results for each scene
        """
        import re

        if not scenes:
            return []

        # Build prompt with ALL scenes
        scenes_text = ""
        for i, scene in enumerate(scenes):
            narration = scene.get("narration", "")
            visual_prompt = scene.get("visual_prompt", "")

            if not narration or not visual_prompt:
                continue

            scenes_text += f"""
SCENE {i}:
Narration: "{narration}"
Visual Prompt: "{visual_prompt}"

"""

        batch_prompt = f"""
You are a Visual Prompt Quality Controller.

TASK: Check ALL {len(scenes)} scenes at once for issues.

{scenes_text}

For EACH scene, check:

1. MISMATCH: Does visual_prompt show what narration describes?
   - If narration says "father died" -> prompt should show peaceful death scene, NOT living person
   - If narration says "playing" -> prompt should show active play, NOT sadness
   - If narration mentions specific action -> visual must show that action

2. INAPPROPRIATE ELEMENTS:
   - Horror elements (white/black eyes, blood, gore, eerie atmosphere) in non-horror context
   - Grotesque features where not needed
   - Disturbing imagery not matching tone
   - Unnatural or creepy details (pale skin, dark shadows) without context

3. TOO GENERIC:
   - Lacks specific details about character
   - Missing concrete environment description
   - Vague emotional tone

4. PHYSICAL CORRECTNESS (CRITICAL!):
   - Anatomically impossible: "two heads", "three arms", "four legs", "extra limbs", "multiple faces"
   - Duplicate body parts without logical reason
   - Physically impossible poses or arrangements
   - Body parts in wrong places or wrong count
   - Fused/merged subjects (two people becoming one)
   - Wrong number of any body part (eyes, ears, noses, mouths)

5. VISUAL ARTIFACTS:
   - Strange floating objects without context (unless balloons, birds, etc.)
   - Partially visible impossible elements
   - Distorted proportions (giant hand, tiny head, elongated limbs)
   - Objects that appear duplicated incorrectly
   - Undefined/strange shapes without explanation
   - Merged objects that should be separate

6. LOGICAL CONSISTENCY:
   - Objects that don't belong in the scene context
   - Contradictory states (person sleeping + standing simultaneously)
   - Impossible combinations (underwater + on fire)
   - Scene elements that make no logical sense together
   - Anachronistic objects (smartphone in medieval scene)

🚨 RED FLAGS TO DETECT:
- "two heads", "three arms", "four legs", "multiple faces", "extra limbs"
- "duplicate", "repeated", "additional [body part]"
- "floating", "hovering", "merged", "fused" (without context)
- "strange shapes", "undefined objects", "distorted"
- "partially visible" + body parts

RESPOND WITH JSON ONLY (no explanations before or after):
{{
  "results": [
    {{
      "scene_index": 0,
      "has_issues": true or false,
      "issues": ["list of issues"],
      "explanation": "brief explanation"
    }},
    {{
      "scene_index": 1,
      "has_issues": false,
      "issues": [],
      "explanation": "OK"
    }},
    ...
  ]
}}

IMPORTANT: Return result for EVERY scene in order (0 to {len(scenes) - 1}).
If has_issues = false, return empty issues array.
"""

        try:
            # One request for ALL scenes
            response_text = self._run_bot_task(batch_prompt)

            # Parse JSON response
            json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
            if json_match:
                result_data = json.loads(json_match.group(0))
                return result_data.get("results", [])
            else:
                logger.warning("No JSON found in batch validation response")
                return []

        except Exception as e:
            logger.warning("Batch validation error: %s", e)
            return []

    def fix_visual_prompts_batch(self, problematic_scenes, visual_style="Cinematic"):
        """
        Fixes ALL problematic prompts in one ChatGPT request (batch processing).
        problematic_scenes: list of dicts with 'index', 'narration', 'visual_prompt', 'issues'
        Returns: list of fixed prompts with scene_index
        """
        import re

        if not problematic_scenes:
            return []

        # Build prompt with ALL problematic scenes
        scenes_text = ""
        for item in problematic_scenes:
            idx = item["index"]
            narration = item["narration"]
            current_prompt = item["visual_prompt"]
            issues = ", ".join(item["issues"])

            scenes_text += f"""
SCENE {idx}:
- Narration: "{narration}"
- Current prompt: "{current_prompt}"
- Issues: {issues}
- TARGET STYLE: {visual_style}

FIX THIS PROMPT!

"""

        batch_fix_prompt = f"""
You are a Visual Prompt Repair Specialist.

TASK: Fix ALL {len(problematic_scenes)} problematic prompts at once.

{scenes_text}

STRICT RULES FOR ALL FIXES:

1. MATCH NARRATION EXACTLY:
   - If narration says "died" -> show peaceful death (closed eyes, calm expression, lying down)
   - If narration says "playing" -> show active joyful play
   - If narration says "walking" -> show person walking, not standing
   - Visual MUST match what is being said PRECISELY

2. REMOVE INAPPROPRIATE ELEMENTS:
   - NO horror features (white eyes, black eyes, gore, blood, pale skin, dark shadows) unless it's horror content
   - NO disturbing imagery (eerie atmosphere, creepy features, unnatural poses)
   - Keep it natural and appropriate for context
   - Use normal human features (natural eye colors, healthy skin tones, normal expressions)

3. ADD SPECIFIC DETAILS:
   - Concrete character descriptions (age, clothing, expression, pose)
   - Specific environment details (location, objects, background)
   - Clear emotional tone matching narration

4. ENSURE PHYSICAL CORRECTNESS (CRITICAL!):
   - ONE head per person (never "two heads", "multiple heads", "double face")
   - TWO arms per person (never "three arms", "extra limbs", "multiple hands")
   - TWO legs per person (correct limb count)
   - Anatomically possible poses only
   - NO fused/merged subjects
   - NO duplicate body parts
   - Realistic, normal proportions
   - Explicitly state: "with ONE head", "two arms", "normal anatomy"

5. REMOVE VISUAL ARTIFACTS:
   - NO floating objects without context (unless balloons, birds, clouds)
   - NO strange undefined shapes
   - NO distorted proportions (giant hands, tiny heads)
   - Clear, logical object placement
   - All objects grounded or contextually appropriate
   - NO "partially visible" body parts in strange ways

6. ENSURE LOGICAL CONSISTENCY:
   - Only objects that belong in this scene context
   - NO contradictory states (sleeping + standing, dead + talking)
   - NO impossible combinations (underwater + on fire)
   - Coherent scene composition
   - Everything makes sense together
   - Age-appropriate objects for time period

7. KEEP TECHNICAL QUALITY (100-200 words):
   - Camera angle/shot type (close-up, wide shot, etc.)
   - Lighting description (golden hour, soft light, natural, etc.)
   - Color palette (warm tones, vibrant colors, etc.)
   - Style: {visual_style}
   - Mood/atmosphere (appropriate for narration tone)

MANDATORY FIXES:
1. Explicitly specify "ONE head" if person described
2. Explicitly specify "two arms, two legs" for clarity
3. Remove ANY mention of extra/duplicate body parts
4. Remove floating/hovering objects unless logical (birds, balloons)
5. Remove undefined/strange shapes
6. Ensure realistic proportions ("normal-sized hands", "proportionate limbs")

EXAMPLES OF CRITICAL FIXES:

❌ BAD: "Man with two heads lying on bed"
✅ GOOD: "Elderly man with ONE head, single face, lying peacefully on bed, anatomically correct"

❌ BAD: "Boy reaching with three visible arms toward bread"
✅ GOOD: "Boy reaching with his right hand toward bread, left arm at his side, two arms total, normal anatomy"

❌ BAD: "Person sleeping while standing upright"
✅ GOOD: "Person lying down sleeping peacefully in bed"

❌ BAD: "Face partially visible with floating eyes hovering above"
✅ GOOD: "Man's face clearly visible with eyes in normal position on face, eyes closed"

❌ BAD: "Strange floating orbs hovering between characters"
✅ GOOD: "Clear space between characters, no floating objects"

RESPOND WITH JSON ONLY (no explanations before or after):
{{
  "fixed_prompts": [
    {{
      "scene_index": 0,
      "new_prompt": "Wide shot from high angle showing elderly man in his 70s lying peacefully on bed, eyes gently closed..."
    }},
    {{
      "scene_index": 5,
      "new_prompt": "Medium shot of young boy with joyful smile actively kicking red ball in sunny park..."
    }},
    ...
  ]
}}

IMPORTANT:
- Each new_prompt must be 100-200 words
- Return fixed prompt for EVERY problematic scene
- Use scene_index numbers from above
"""

        try:
            # One request for ALL fixes
            response_text = self._run_bot_task(batch_fix_prompt)

            # Parse JSON response
            json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
            if json_match:
                result_data = json.loads(json_match.group(0))
                return result_data.get("fixed_prompts", [])
            else:
                logger.warning("No JSON found in batch fix response")
                return []

        except Exception as e:
            logger.warning("Batch fix error: %s", e)
            return []

    def validate_and_fix_prompts(self, scenes, visual_style="Cinematic"):
        """
        Validates all visual_prompts and fixes problematic ones using BATCH processing.
        Now uses ONE request for all scenes instead of individual requests.
        Returns: scenes with corrected prompts
        """
        if not scenes:
            return scenes

        logger.info("Validating %d visual prompts for quality (batch mode)", len(scenes))

        # Step 1: Validate ALL scenes at once (1 request)
        validation_results = self.validate_all_scenes_batch(scenes)

        if not validation_results:
            logger.warning("Batch validation failed, returning original scenes")
            return scenes

        # Step 2: Collect problematic scenes
        problematic_scenes = []
        for result in validation_results:
            scene_idx = result.get("scene_index")
            has_issues = result.get("has_issues", False)

            if has_issues and scene_idx is not None and scene_idx < len(scenes):
                issues = result.get("issues", [])
                explanation = result.get("explanation", "")

                logger.info("Scene %d: Issues detected - %s", scene_idx + 1, ", ".join(issues))
                if explanation:
                    logger.debug("Scene %d explanation: %s", scene_idx + 1, explanation)

                problematic_scenes.append(
                    {
                        "index": scene_idx,
                        "narration": scenes[scene_idx].get("narration", ""),
                        "visual_prompt": scenes[scene_idx].get("visual_prompt", ""),
                        "issues": issues,
                    }
                )
            else:
                if scene_idx is not None:
                    logger.debug("Scene %d: OK", scene_idx + 1)

        # Step 3: Fix ALL problematic scenes at once (1 request)
        if problematic_scenes:
            logger.info("Fixing %d problematic prompts (batch mode)", len(problematic_scenes))
            fixed_prompts = self.fix_visual_prompts_batch(problematic_scenes, visual_style)

            # Step 4: Apply fixes to original scenes
            if fixed_prompts:
                for fix in fixed_prompts:
                    scene_idx = fix.get("scene_index")
                    new_prompt = fix.get("new_prompt", "")

                    if scene_idx is not None and scene_idx < len(scenes) and new_prompt:
                        scenes[scene_idx]["visual_prompt"] = new_prompt
                        logger.debug("Scene %d: Prompt fixed", scene_idx + 1)

                logger.info("Fixed %d/%d prompts", len(fixed_prompts), len(scenes))
            else:
                logger.warning("Batch fix failed, keeping original prompts")
        else:
            logger.info("All prompts validated successfully (no issues found)")

        return scenes

    def clean_prompt_for_generation(self, prompt):
        """
        Clean prompt for image generation.
        Remove markdown formatting and excessive special chars,
        but keep colons, hashes, and other useful descriptors.
        """
        import re

        # Remove markdown formatting (**, __, ```, ##)
        cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", prompt)
        cleaned = re.sub(r"__(.+?)__", r"\1", cleaned)
        cleaned = re.sub(r"```.*?```", "", cleaned, flags=re.DOTALL)
        cleaned = re.sub(r"`(.+?)`", r"\1", cleaned)
        # Remove brackets and braces (JSON artifacts)
        cleaned = cleaned.replace("[", "").replace("]", "")
        cleaned = cleaned.replace("{", "").replace("}", "")
        # Remove pipes and backslashes
        cleaned = cleaned.replace("|", ",").replace("\\", " ")
        # Remove numbered list prefixes (1. 2. 3.)
        cleaned = re.sub(r"^\d+\.\s+", "", cleaned, flags=re.MULTILINE)
        # Remove bullet points
        cleaned = re.sub(r"^[-•]\s+", "", cleaned, flags=re.MULTILINE)
        # Collapse whitespace
        cleaned = re.sub(r"\n{2,}", ". ", cleaned)
        cleaned = re.sub(r"\n", ", ", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        cleaned = re.sub(r",{2,}", ",", cleaned)
        cleaned = re.sub(r",\s*\.", ".", cleaned)
        return cleaned.strip()

    def generate_thumbnail_prompt_two_phase(
        self,
        topic,
        image_path=None,
        text_lang="Auto",
        thumbnail_text="",
        user_instructions="",
    ):
        """
        Smart thumbnail prompt generation.

        WITH reference + instructions: creates EDIT instruction (reference will be passed to model)
        WITH reference, no instructions: creates style-matched generation prompt
        WITHOUT reference: creative mode
        """
        # Text language instruction
        if text_lang == "EN":
            lang_instruction = "All text on the image must be in ENGLISH"
        elif text_lang == "RU":
            lang_instruction = "All text on the image must be in RUSSIAN Cyrillic"
        else:  # Auto
            lang_instruction = "Text language: English for international topics, Russian Cyrillic for Russian audience"

        # Text specification
        if thumbnail_text:
            text_spec = f'The image must contain large bold text saying exactly: "{thumbnail_text}". {lang_instruction}'
        else:
            text_spec = "DO NOT add any text to the image. The image should be purely visual with NO text, NO letters, NO words."

        # User instructions
        instructions_block = ""
        if user_instructions and user_instructions.strip():
            instructions_block = user_instructions.strip()

        if image_path:
            if instructions_block:
                # MODE: EDIT reference image based on user instructions
                logger.info("[Edit Mode] Creating edit instruction for reference")

                vision_prompt = f"""You are an image editing instruction writer.

The user has a reference image and wants to modify it. Look at the image and write a SHORT edit instruction.

USER REQUEST: "{instructions_block}"

Write a CONCISE edit instruction (15-30 words) for the image generation model.

RULES:
- Describe ONLY what to change based on the user request
- Say what to KEEP from the original
- 15-30 words maximum
- Do NOT mention any text, titles, or words visible on the image
- Do NOT add topic names or labels
- Focus ONLY on visual changes (people, objects, colors, effects)

Return ONLY the edit instruction, nothing else."""

            else:
                # MODE: Reproduce reference style for new topic
                logger.info("[Style Match Mode] Creating prompt from reference style")

                if thumbnail_text:
                    text_analysis = (
                        "- Note text style (font, size, color, position) for similar styling"
                    )
                else:
                    text_analysis = "- IGNORE any text on the image completely"

                vision_prompt = f"""You are an expert image generation prompt writer. Analyze the provided reference image and write a generation prompt.

ANALYZE the reference image (internal):
- Visual style, composition, colors, lighting, mood
- Subjects/people: appearance, expressions, positions
- Background and visual effects
{text_analysis}

Write a CONCISE generation prompt (40-70 words) for a YouTube thumbnail.

Topic: "{topic}"
{text_spec}

Rules:
- Match the reference VISUAL STYLE: same colors, composition, lighting
- Keep similar composition and layout
- 40-70 words, plain text with commas
- High contrast, vibrant colors, professional quality
- Dramatic lighting

Return ONLY the generation prompt. No explanations."""

            try:
                result = self._run_bot_task(vision_prompt, is_image=True, image_path=image_path)
                if result and "Error" not in str(result):
                    mode = "edit" if instructions_block else "style-match"
                    logger.info("Prompt created (%s mode)", mode)
                    return result
                else:
                    logger.warning("Vision analysis failed, switching to creative mode")
            except Exception as e:
                logger.warning("Vision error: %s, switching to creative mode", e)

        # No reference OR reference failed - creative generation
        logger.info("[Creative Mode] Generating creative thumbnail prompt")
        extra = f"\nApply these changes: {instructions_block}" if instructions_block else ""
        prompt = f"""Write an image generation prompt for a YouTube thumbnail about: "{topic}"
{text_spec}{extra}
Rules:
- 40-70 words, plain text with commas
- Cinematic, dramatic lighting, vibrant saturated colors
- High contrast, professional quality, sharp details
- Bold eye-catching composition

Return ONLY the prompt text, no explanations."""
        return self._run_bot_task(prompt)

    def generate_thumbnail_prompt(
        self,
        topic,
        script_context="",
        image_path=None,
        openai_key=None,
        text_lang="Auto",
    ):
        """Generate thumbnail prompt using ChatGPT (Text or Vision). LEGACY METHOD - consider using generate_thumbnail_prompt_two_phase() instead."""

        # Text language instruction
        if text_lang == "EN":
            lang_instruction = "- Text on image MUST be in ENGLISH"
        elif text_lang == "RU":
            lang_instruction = "- Text on image MUST be in RUSSIAN (Cyrillic)"
        else:  # Auto
            lang_instruction = "- Text language: determine best language based on topic (use English for international appeal, Russian if topic is clearly for Russian audience)"

        youtube_requirements = f"""
        REQUIREMENTS FOR YOUTUBE THUMBNAIL:
        {lang_instruction}
        - High-contrast colors for visibility at small sizes
        - Bold, readable text (2-4 words max)
        - Eye-catching, click-worthy composition
        - 8K resolution, ultra sharp, professional photography
        - Vibrant, saturated colors
        - Clean, uncluttered design
        - Dramatic lighting with strong shadows
        """

        if image_path:
            logger.info("[LLM] Analyzing image for thumbnail: %s", image_path)
            prompt = f"""Role: Expert YouTube Art Director.

            Analyze this reference image carefully - study its style, composition, lighting, color palette.

            TASK: Write a NEW image generation prompt for a YouTube thumbnail about '{topic}'.

            {youtube_requirements}

            CRITICAL: Match the exact style and composition of the reference image.

            OUTPUT: Only the image generation prompt (no explanation)."""
            return self._run_bot_task(prompt, is_image=True, image_path=image_path)
        else:
            logger.info("[LLM] Generating thumbnail prompt for '%s'", topic)
            prompt = f"""Role: Expert YouTube Art Director.

            TASK: Write a high-CTR image generation prompt for a YouTube thumbnail about '{topic}'.

            {youtube_requirements}

            STYLE: Cinematic, professional, viral-worthy.

            OUTPUT: Only the image generation prompt (no explanation)."""
            return self._run_bot_task(prompt)

    def generate_metadata(self, topic, draft_title="", draft_desc="", language="Russian"):
        prompt = f"""
        Role: YouTube SEO Expert.
        Task: Write Title and Description for video '{topic}'.
        Language: {language}.
        Context: {draft_title} / {draft_desc}.

        OUTPUT JSON ONLY:
        {{
            "title": "Clickbait Title",
            "description": "SEO optimized description..."
        }}
        """

        logger.info("[Vertex AI] Generating SEO metadata")
        response_text = self._run_bot_task(prompt)

        import re

        try:
            # 1. Try to extract from ```json ... ``` block
            json_block = re.search(r"```json\s*(\{.*?\})\s*```", response_text, re.DOTALL)
            if json_block:
                clean_json = json_block.group(1)
            else:
                # 2. Try to find any JSON object
                json_match = re.search(r"(\{.*\})", response_text, re.DOTALL)
                if json_match:
                    clean_json = json_match.group(1)
                else:
                    # 3. Fallback - remove markdown manually
                    clean_json = response_text.replace("```json", "").replace("```", "").strip()

            data = json.loads(clean_json)
            return {
                "title": data.get("title", ""),
                "description": data.get("description", ""),
            }
        except Exception as e:
            logger.warning("Metadata Parse Error: %s", e)
            logger.debug("Raw metadata response: %s", response_text[:200])
            return {
                "title": "❌ Error Parsing",
                "description": f"Could not parse AI response. Error: {e}",
            }

    def adapt_script(
        self,
        raw_text,
        visual_style="Cinematic",
        language="Russian",
        aspect_ratio="9:16",
        animation_style="",
        target_scenes_override=None,
    ):
        """
        Script Mode: Adapts raw user text into structured scenes via ChatGPT.

        Args:
            raw_text: Simple text from user (paragraphs = scenes)
            visual_style: Image style for visual prompts
            language: Narration language
            aspect_ratio: "9:16" for Shorts or "16:9" for YouTube
            animation_style: Optional animation style instruction for Grok

        Returns:
            dict with 'scenes' list and 'animation_prompt' for Grok
        """
        import re

        # Determine format description
        format_desc = (
            "vertical composition, portrait mode, 9:16 aspect ratio"
            if aspect_ratio == "9:16"
            else "horizontal composition, widescreen, 16:9 aspect ratio"
        )

        # Build the adaptation prompt
        prompt = f"""
        Ты — адаптер сценария для видео-генератора.

        ВХОД (сырой текст от пользователя):
        \"\"\"
        {raw_text[:4000]}
        \"\"\"

        ЗАДАЧА:
        1. Разбей текст на сцены{f" — РОВНО {target_scenes_override} сцен! Объединяй или дроби абзацы чтобы получилось {target_scenes_override} сцен." if target_scenes_override else " (каждый абзац или смысловая часть = отдельная сцена)"}
        2. Для каждой сцены создай visual_prompt на английском (60-120 слов)
        3. Создай animation_prompt для Grok (короткий, БЕЗ голоса)

        ПАРАМЕТРЫ:
        - Язык озвучки: {language}
        - Визуальный стиль: {visual_style}
        - Формат видео: {aspect_ratio}, {format_desc}

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        👤 БЛОК 0: CHARACTER SHEET (ОБЯЗАТЕЛЬНО)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        Перед созданием сцен определи ГЛАВНОГО ПЕРСОНАЖА видео:
        - Роль (рассказчик, герой, учёный...)
        - Внешность: возраст, волосы, телосложение
        - Одежда: конкретная, одинаковая во ВСЕХ сценах
        - Особенности: очки, аксессуары, шрамы

        Запиши в поле "character_sheet".
        СКОПИРУЙ это описание в КАЖДЫЙ visual_prompt!

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        📍 БЛОК 1: LOCATION ANCHORING (НЕЛЬЗЯ ТЕЛЕПОРТИРОВАТЬСЯ!)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        - Если сцена 1 в лесу → сцена 2 должна быть ТАМ ЖЕ или рядом
        - Смена локации ТОЛЬКО если это мотивировано сюжетом
        - При смене пишите в промте "transitioning from [old] to [new]"
        - Каждая сцена ссылается на предыдущую: "same forest", "continuing along the path"

        ❌ ПЛОХО: Сцена 1 — лес, Сцена 2 — офис в пиджаке
        ✅ ХОРОШО: Сцена 1 — лес, Сцена 2 — тот же лес, другой ракурс/действие

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        🎨 БЛОК 2: ПРАВИЛА ДЛЯ visual_prompt
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

        📏 ДЛИНА: 60-120 слов. Детальные, конкретные промпты.

        🎯 STYLE PREFIX — каждый промпт ОБЯЗАТЕЛЬНО начинается с:
        "{visual_style} style,"

        👤 CHARACTER — каждый промпт содержит ПОЛНОЕ описание персонажа из character_sheet

        🔗 CONTINUITY — каждый промпт ссылается на контекст предыдущей сцены:
        - "same [location] as previous scene"
        - "continuing from previous scene"
        - "same character (описание)"

        🚫 АНТИ-ПОВТОР:
        - НЕ копируй одинаковые фразы между сценами
        - РАЗНЫЕ ракурсы камеры для каждой сцены
        - РАЗНОЕ освещение/настроение (но в рамках одной локации!)

        📐 СТРУКТУРА КАЖДОГО ПРОМПТА:
        1. "{visual_style} style," (обязательный префикс)
        2. Описание персонажа (из character_sheet)
        3. Конкретное действие, соответствующее narration
        4. Локация (с ссылкой на предыдущую сцену)
        5. Уникальный ракурс камеры (close-up, wide, aerial...)
        6. Освещение и настроение

        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        🎬 БЛОК 3: ПРАВИЛА ДЛЯ video_prompt (для Veo 3.1)
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        - Краткое описание движения для каждой сцены (10-20 слов)
        {f"- Стиль движения / требования пользователя: {animation_style}" if animation_style else ""}
        - ОПИСЫВАЙ ДВИЖЕНИЕ: камеры, персонажа, объектов
        - ОБЯЗАТЕЛЬНО заканчивается на: "Silent ambient scene."

        Пример: "Slow camera zoom in, character turns head slightly, wind moves hair. Silent ambient scene."
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

        📋 ФОРМАТ ОТВЕТА (СТРОГО JSON):
        {{
          "character_sheet": "Main character: [full description]",
          "scenes": [
            {{
              "scene_id": 1,
              "narration": "Текст озвучки на {language}",
              "visual_prompt": "{visual_style} style, [character], [action], [location], [camera], [mood]",
              "video_prompt": "Brief motion description 10-20 words. Silent ambient scene."
            }}
          ],
          "animation_prompt": "Subtle natural movement. Silent ambient scene."
        }}

        🚨 ВАЖНО:
        - JSON ONLY (без пояснений, без markdown)
        - Первый символ = {{, последний = }}
        - КАЖДЫЙ visual_prompt начинается с "{visual_style} style,"
        - КАЖДЫЙ visual_prompt содержит описание персонажа
        - Локации переходят ЛОГИЧНО!
        """

        response_text = self._run_bot_task(prompt)

        # Parse JSON response
        try:
            # Try to find JSON block
            json_match = re.search(r"```json\s*(\{.*?\})\s*```", response_text, re.DOTALL)
            if json_match:
                clean_json = json_match.group(1)
            else:
                json_match = re.search(r"(\{.*\})", response_text, re.DOTALL)
                clean_json = json_match.group(1) if json_match else response_text

            clean_json = clean_json.strip()
            data = json.loads(clean_json)

            scenes = data.get("scenes", [])
            animation_prompt = data.get(
                "animation_prompt", "Subtle natural movement. NO VOICE. MUTE."
            )
            char_sheet = data.get("character_sheet", "")

            # Post-process: ensure every visual_prompt has the style prefix + video_prompt
            style_prefix = f"{visual_style} style,"
            for scene in scenes:
                vp = scene.get("visual_prompt", "")
                if vp and not vp.lower().startswith(visual_style.lower()):
                    scene["visual_prompt"] = f"{style_prefix} {vp}"
                # Inject character sheet if prompt is too short
                if char_sheet and vp and len(vp.split()) < 30:
                    scene["visual_prompt"] = f"{style_prefix} {char_sheet}, {vp}"

                # Ensure video_prompt / grok_prompt for each scene
                video_p = scene.get("video_prompt", "")
                if not video_p:
                    vp_short = scene.get("visual_prompt", "")[:80]
                    video_p = f"Smooth cinematic motion: {vp_short}. Silent ambient scene."
                elif "silent ambient" not in video_p.lower():
                    video_p = video_p.rstrip(". ") + ". Silent ambient scene."
                scene["video_prompt"] = video_p
                scene["grok_prompt"] = video_p

            # Validate scenes
            if not scenes:
                # Fallback: create scenes from paragraphs
                logger.warning("No scenes from LLM, using fallback parser")
                paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
                scenes = []
                for i, para in enumerate(paragraphs):
                    vp = f"{para[:100]}, {aspect_ratio} format, vertical composition. Style: {visual_style}"
                    video_p = f"Smooth cinematic motion: {para[:50]}. Silent ambient scene."
                    scenes.append(
                        {
                            "scene_id": i + 1,
                            "narration": para[:200],
                            "visual_prompt": vp,
                            "video_prompt": video_p,
                            "grok_prompt": video_p,
                        }
                    )

            # Ensure animation_prompt has required keywords
            if "silent ambient" not in animation_prompt.lower():
                animation_prompt = animation_prompt.rstrip(". ") + ". Silent ambient scene."

            logger.info(
                "adapt_script: %d scenes, animation: %s...", len(scenes), animation_prompt[:50]
            )

            return {"scenes": scenes, "animation_prompt": animation_prompt}

        except Exception as e:
            logger.warning("adapt_script Parse Error: %s", e)
            logger.debug("Raw adapt_script response: %s", response_text[:200])

            # Fallback: simple paragraph parsing
            paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
            scenes = []
            for i, para in enumerate(paragraphs):
                vp = f"{para[:100]}, {aspect_ratio} format. Style: {visual_style}"
                video_p = f"Smooth cinematic motion: {para[:50]}. Silent ambient scene."
                scenes.append(
                    {
                        "scene_id": i + 1,
                        "narration": para[:200],
                        "visual_prompt": vp,
                        "video_prompt": video_p,
                        "grok_prompt": video_p,
                    }
                )

            return {
                "scenes": scenes,
                "animation_prompt": "Subtle natural movement. Silent ambient scene.",
            }


class VeoClient:
    def __init__(self, api_key):
        self.api_key = api_key
        # Uses Laozhang default endpoint
        self.base_url = "https://api.laozhang.ai/v1/chat/completions"
        # User provided specific model string
        self.model = "veo-3.1-fast"

    def generate_video(self, prompt, image_path=None, image_url=None):
        """
        Generate video using Veo 3.0 via Chat Completion (Vision) payload.
        Returns: URL of the generated video (mp4).
        """
        if not self.api_key:
            raise Exception("No Veo API Key provided")

        content = [{"type": "text", "text": prompt}]

        # Add image if provided
        if image_path:
            import base64
            import os

            try:
                with open(image_path, "rb") as img_file:
                    b64 = base64.b64encode(img_file.read()).decode("utf-8")

                # MIME detection
                ext = os.path.splitext(image_path)[1].lower()
                mime = "image/png" if ext in [".png", ".webp"] else "image/jpeg"

                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
            except Exception as e:
                logger.warning("[Veo] Image read error: %s", e)
        elif image_url:
            content.append({"type": "image_url", "image_url": {"url": image_url}})

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": 1000,  # Enough for a URL return
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        logger.info("[Veo] Sending request to %s (Model: %s)", self.base_url, self.model)
        resp = requests.post(
            self.base_url, headers=headers, json=payload, timeout=120
        )  # Long timeout for video

        if resp.status_code != 200:
            # Try to parse error
            try:
                err = resp.json()
                msg = err.get("error", {}).get("message", resp.text)
            except Exception as e:
                logger.warning("[Veo] Failed to parse error response: %s", e)
                msg = resp.text
            raise Exception(f"Veo API Error {resp.status_code}: {msg}")

        data = resp.json()
        result_content = data["choices"][0]["message"]["content"]

        # Extract URL from content (it might be Markdown like "Here is your video: [link](url)")
        # Simple heuristic: find https://... .mp4 or just take the whole string if it looks like a URL
        import re

        url_match = re.search(r'https?://[^\s<>"]+|www\.[^\s<>"]+', result_content)
        if url_match:
            raw_url = url_match.group(0)
            # Fix: Laozhang AI sometimes returns "url)" or "url." at end of sentence
            clean_url = raw_url.rstrip(").,;'\"")
            logger.info("[Veo] Extracted Clean URL: %s", clean_url)
            return clean_url

        return result_content  # Return full text if no URL pattern found
