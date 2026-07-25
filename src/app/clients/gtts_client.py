"""
Google TTS (gTTS) Client
========================
Бесплатный TTS через Google Translate.
Менее качественный чем Edge TTS, но работает как fallback.

Установка: pip install gTTS
"""

from gtts import gTTS
import asyncio
import os


class GTTSClient:
    """
    Client for Google Text-to-Speech (gTTS).
    Free, simple, works offline-independent from Edge TTS.
    """
    
    # Маппинг названий языков на gTTS коды
    LANG_MAP = {
        "Russian": "ru",
        "English": "en",
        "Spanish": "es",
        "Japanese": "ja",
        "Chinese": "zh-CN",
        "German": "de",
        "French": "fr",
        "Italian": "it",
        "Portuguese": "pt",
        "Polish": "pl",
        "Turkish": "tr",
        "Korean": "ko",
        "Dutch": "nl",
        "Swedish": "sv",
        "Danish": "da",
        "Arabic": "ar",
        "Czech": "cs",
        "Finnish": "fi",
        "Filipino": "tl",
        "Greek": "el",
        "Hindi": "hi",
        "Hungarian": "hu",
        "Indonesian": "id",
        "Malay": "ms",
        "Romanian": "ro",
        "Slovak": "sk",
        "Ukrainian": "uk",
        "Croatian": "hr",
        "Bulgarian": "bg",
    }
    
    def __init__(self, lang="ru"):
        """
        Initialize gTTS client.
        
        Args:
            lang: Language code (e.g. "ru", "en") or language name (e.g. "Russian")
        """
        # Если передали название языка — конвертируем в код
        if lang in self.LANG_MAP:
            self.lang = self.LANG_MAP[lang]
        else:
            self.lang = lang
        print(f"[gTTS] Initialized with language: {self.lang}")
    
    async def generate_audio_async(self, text, output_path):
        """
        Generate audio file from text using gTTS (async wrapper).
        gTTS is synchronous, so we run it in executor.
        
        Args:
            text: Text to convert to speech
            output_path: Path where to save the audio file
        """
        if not text or not text.strip():
            print(f"[gTTS] Warning: Empty text provided for {output_path}")
            return
        
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._generate_sync, text, output_path)
            print(f"[gTTS] Generated: {os.path.basename(output_path)}")
        except Exception as e:
            print(f"[gTTS] Error generating {output_path}: {e}")
            raise
    
    def _generate_sync(self, text, output_path):
        """Synchronous gTTS generation."""
        tts = gTTS(text=text, lang=self.lang)
        tts.save(output_path)
    
    def generate_audio(self, text, output_path):
        """
        Generate audio file from text using gTTS (synchronous).
        
        Args:
            text: Text to convert to speech
            output_path: Path where to save the audio file
        """
        self._generate_sync(text, output_path)
    
    async def generate_batch(self, texts, output_dir):
        """
        Generate multiple audio files sequentially.
        gTTS не поддерживает параллельные запросы хорошо,
        поэтому генерируем последовательно.
        
        Args:
            texts: List of text strings to convert
            output_dir: Directory where to save audio files
            
        Returns:
            List of paths to generated audio files
        """
        if not texts:
            print("[gTTS] Warning: Empty texts list provided")
            return []
        
        os.makedirs(output_dir, exist_ok=True)
        
        paths = []
        print(f"[gTTS] Starting batch generation of {len(texts)} audio files...")
        
        for i, text in enumerate(texts):
            output_path = os.path.join(output_dir, f"s{i}.mp3")
            paths.append(output_path)
            try:
                await self.generate_audio_async(text, output_path)
            except Exception as e:
                print(f"[gTTS] Failed to generate s{i}.mp3: {e}")
        
        # Verify all files were created
        successful = [p for p in paths if os.path.exists(p) and os.path.getsize(p) > 0]
        print(f"[gTTS] Batch complete: {len(successful)}/{len(texts)} files generated")
        
        return paths


if __name__ == "__main__":
    async def test():
        client = GTTSClient(lang="ru")
        
        test_dir = "test_gtts"
        os.makedirs(test_dir, exist_ok=True)
        
        await client.generate_audio_async(
            "Привет! Это тест Google TTS.",
            os.path.join(test_dir, "test_single.mp3")
        )
        
        texts = [
            "Первая сцена видео.",
            "Вторая сцена с другим текстом.",
            "Третья и последняя сцена."
        ]
        
        paths = await client.generate_batch(texts, test_dir)
        print(f"\nGenerated files: {paths}")
    
    asyncio.run(test())
